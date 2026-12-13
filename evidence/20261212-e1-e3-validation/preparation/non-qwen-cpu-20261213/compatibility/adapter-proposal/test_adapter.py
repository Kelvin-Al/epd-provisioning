"""Pure CPU mocks for a source-bound schema proposal, never model imports."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import types
import unittest

HERE=Path(__file__).resolve().parent
PRIVATE=HERE.parent/'private'


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


generator=load('isolated_generator',HERE/'generate_adapter.py')
contract=load('isolated_contract',HERE/'contracts.py')


def definitions(raw,names,namespace):
    nodes=[node for node in ast.parse(raw).body if isinstance(node,(ast.FunctionDef,ast.ClassDef)) and node.name in names]
    module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),*nodes],type_ignores=[])
    exec(compile(ast.fix_missing_locations(module),'<inspected_pure_source_subset>','exec'),namespace)


class Tensor:
    def __init__(self,values,dtype='int64'):
        self.values=values;self.dtype=dtype
        self.ndim=2 if values and isinstance(values[0],list) else 1
        self.shape=(len(values),len(values[0])) if self.ndim==2 else (len(values),)
    def flatten(self):return Tensor([x for row in self.values for x in row] if self.ndim==2 else self.values,self.dtype)
    def tolist(self):return self.values
    def __len__(self):return len(self.values)


class BaseParser:
    embedding_fields={}
    def __init__(self,expected_hidden_size,allow_missing_mm_embeddings=False):
        self.expected_hidden_size=expected_hidden_size;self.allow_missing_mm_embeddings=allow_missing_mm_embeddings
    def _parse_image_data(self,data):return ('unchanged_raw_parent_path',data)


parse_source=ast.parse((PRIVATE/'SIF-source/multimodal/parse.py').read_bytes())
real_parser=next(x for x in parse_source.body if isinstance(x,ast.ClassDef) and x.name=='MultiModalDataParser')
for name in ['placeholder_metadata_fields','embedding_field_sets']:
    method=copy.deepcopy(next(x for x in real_parser.body if isinstance(x,ast.FunctionDef) and x.name==name))
    module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),method],type_ignores=[])
    namespace={};exec(compile(ast.fix_missing_locations(module),'<actual_parser_methods>','exec'),namespace)
    setattr(BaseParser,name,namespace[name])


class DictItems:
    """Mock the inspected required/optional/field-factory API, not tensors."""
    def __init__(self,data,modality,required_fields,fields_factory,optional_fields=frozenset()):
        if not required_fields or set(required_fields)-set(data):raise ValueError('missing required metadata/value')
        if (set(required_fields)|set(optional_fields))-set(fields_factory(data)):raise ValueError('missing field config')
        self.data=data;self.modality=modality
    def get_count(self):return len(self.data['image_num_patches'])


def proposed_parser(hidden=4096,consumer=True):
    namespace={'MultiModalDataParser':BaseParser,'DictEmbeddingItems':DictItems,
        'torch':types.SimpleNamespace(Tensor=Tensor,int32='int32',int64='int64'),
        'MultiModalFieldConfig':types.SimpleNamespace(batched=lambda *args,**kwargs:('batched',args,kwargs))}
    exec(generator.PARSER,namespace)
    return namespace['InternVLPlaceholderDataParser'](tokens_per_tile=256,valid_tile_counts=contract.VALID_TILES,
        expected_hidden_size=hidden,allow_missing_mm_embeddings=consumer)


def proxy_function():
    source=(PRIVATE/'task-source/proxy/disagg_epd_proxy.py').read_bytes()
    namespace={'json':json,'hashlib':hashlib,'MM_TYPES':{'image_url','video_url','audio_url','input_audio'},
        'EMBEDS_TYPES':{'image_url':'image_embeds'},'logger':types.SimpleNamespace(info=lambda *a:None)}
    definitions(source,{'rewrite_for_decode','extract_mm_items','content_uuid'},namespace)
    return namespace['rewrite_for_decode']


class AdapterTests(unittest.TestCase):
    def test_guarded_patch_parses_and_original_source_stays_exact(self):
        source=PRIVATE/'SIF-source/model_executor/models/internvl.py';raw=source.read_bytes()
        output=generator.patched(raw);ast.parse(output)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),generator.PARENT_SHA)
        self.assertIn(b'InternVLPlaceholderDataParser',output)
        with self.assertRaises(ValueError):generator.patched(raw+b'\n# unreviewed context\n')

    def test_vision_model_and_native_item_to_embedding_split_are_unchanged(self):
        raw=(PRIVATE/'SIF-source/model_executor/models/internvl.py').read_bytes()
        before=ast.parse(raw);after=ast.parse(generator.patched(raw))
        model=lambda tree:next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='InternVLChatModel')
        self.assertEqual(ast.dump(model(before),include_attributes=False),ast.dump(model(after),include_attributes=False))

    def test_new_parser_factory_requires_exact_pinned_default_tile_policy(self):
        raw=generator.patched((PRIVATE/'SIF-source/model_executor/models/internvl.py').read_bytes())
        module=ast.parse(raw)
        cls=next(n for n in module.body if isinstance(n,ast.ClassDef) and n.name=='BaseInternVLProcessingInfo')
        method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='get_data_parser')
        namespace={'InternVLPlaceholderDataParser':lambda **kwargs:kwargs}
        tree=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),method],type_ignores=[])
        exec(compile(ast.fix_missing_locations(tree),'<proposed_parser_factory>','exec'),namespace)
        image=types.SimpleNamespace(image_size=448,min_dynamic_patch=1,max_dynamic_patch=12,dynamic_image_size=True,use_thumbnail=True)
        processor=types.SimpleNamespace(image_processor=image,image_seq_length=256)
        receiver=types.SimpleNamespace(get_hf_processor=lambda:processor,_get_expected_hidden_size=lambda:4096,allow_missing_mm_embeddings=True)
        self.assertEqual(namespace['get_data_parser'](receiver)['valid_tile_counts'],contract.VALID_TILES)
        for key,value in [('image_size',336),('max_dynamic_patch',24),('use_thumbnail',False)]:
            previous=getattr(image,key);setattr(image,key,value)
            with self.subTest(key=key),self.assertRaises(ValueError):namespace['get_data_parser'](receiver)
            setattr(image,key,previous)

    def test_actual_ordinary_InternVL_inherits_empty_EPD_metadata_declaration(self):
        module=ast.parse((PRIVATE/'SIF-source/model_executor/models/internvl.py').read_bytes())
        for cls in [x for x in module.body if isinstance(x,ast.ClassDef) and x.name in ['BaseInternVLProcessingInfo','InternVLProcessingInfo']]:
            self.assertFalse(any(isinstance(x,ast.FunctionDef) and x.name=='get_data_parser' for x in cls.body))
        self.assertEqual(BaseParser.placeholder_metadata_fields('image'),set())

    def test_original_collector_and_proxy_demonstrate_metadata_empty_raw_fallback(self):
        namespace={'torch':types.SimpleNamespace(Tensor=Tensor),'is_list_of':lambda x,t:isinstance(x,list) and all(isinstance(y,t) for y in x)}
        definitions((PRIVATE/'SIF-source/distributed/ec_transfer/ec_connector/utils.py').read_bytes(),{'collect_ec_item_metadata'},namespace)
        feature=types.SimpleNamespace(modality='image',identifier='synthetichash',data=types.SimpleNamespace(get_data=lambda:{'image_num_patches':Tensor([3])}))
        resolver=types.SimpleNamespace(fields_for=lambda _:BaseParser.placeholder_metadata_fields('image'))
        collected=namespace['collect_ec_item_metadata']([feature],resolver)
        self.assertEqual(collected['synthetichash']['metadata'],{})
        body=self.body();metadata={0:[{'modality':'image','mm_hash':'synthetichash','metadata':{}}]}
        self.assertIs(proxy_function()(body,metadata),body)
        with self.assertRaises(ValueError):contract.strict_proxy_rewrite(body,metadata,proxy_function(),actual_visual_tokens=768)

    @staticmethod
    def body():return {'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/png;base64,U1lOVEhFVElD'},'uuid':'source-scoped-uuid'}]}],'max_tokens':64}

    def test_proposal_declares_metadata_role_and_optional_values_only_for_consumer(self):
        parser=proposed_parser();self.assertEqual(parser.placeholder_metadata_fields('image'),{'image_num_patches'})
        self.assertEqual(parser.embedding_field_sets('image'),({'image_num_patches'},{'image_embeds'}))
        self.assertEqual(parser._parse_image_data({'image_num_patches':Tensor([13])}).get_count(),1)
        with self.assertRaises(ValueError):proposed_parser(consumer=False)._parse_image_data({'image_num_patches':Tensor([13])})

    def test_incorrect_missing_empty_or_unreachable_metadata_rejects(self):
        cases=[{}, {'image_grid_thw':Tensor([1,2,3])},{'image_num_patches':Tensor([])},
               {'image_num_patches':Tensor([0])},{'image_num_patches':Tensor([2])},
               {'image_num_patches':Tensor([14])},{'image_num_patches':Tensor([3],dtype='float32')},
               {'image_num_patches':Tensor([[3,4]])},{'image_num_patches':Tensor([3]),'unknown':True}]
        for data in cases:
            with self.subTest(data=data),self.assertRaises(ValueError):proposed_parser()._parse_image_data(data)

    def test_supplied_embeddings_must_match_tiles_tokens_and_hidden_dimension(self):
        good=types.SimpleNamespace(ndim=2,shape=(3328,4096))
        self.assertEqual(proposed_parser()._parse_image_data({'image_num_patches':Tensor([13]),'image_embeds':[good]}).get_count(),1)
        for shape in [(13,4096),(3327,4096),(3328,3584)]:
            with self.subTest(shape=shape),self.assertRaises(ValueError):
                proposed_parser()._parse_image_data({'image_num_patches':Tensor([13]),'image_embeds':[types.SimpleNamespace(ndim=2,shape=shape)]})

    def test_raw_encoder_image_path_delegates_without_relabeling_tiles_as_images(self):
        image=object();self.assertEqual(proposed_parser()._parse_image_data(image),('unchanged_raw_parent_path',image))
        for tiles in (1,3,6,13):
            parsed=proposed_parser()._parse_image_data({'image_num_patches':Tensor([tiles])})
            self.assertEqual(parsed.get_count(),1)

    def test_proxy_no_raw_fallback_and_opaque_seed_header_binding(self):
        for hidden in (4096,3584):
            for tiles in (1,3,5,7,10,6,13):
                metadata={'image_num_patches':[tiles]}
                features={0:[{'modality':'image','mm_hash':'synthetichash','metadata':metadata}]}
                result=contract.strict_proxy_rewrite(self.body(),features,proxy_function(),actual_visual_tokens=tiles*256)
                item=result['messages'][0]['content'][0]
                self.assertEqual(item['type'],'image_embeds');self.assertEqual(item['image_embeds'],metadata)
                record=contract.seed_binding(metadata,actual_visual_tokens=tiles*256,embedding_shape=[tiles*256,hidden],embedding_sha256='a'*64,expected_hidden_size=hidden,request_id='fresh-science-request',source_event_sha256='b'*64)
                self.assertEqual(record['logical_images'],1);self.assertEqual(record['vision_tiles'],tiles)
        with self.assertRaises(ValueError):contract.seed_binding({'image_num_patches':[13]},actual_visual_tokens=3328,embedding_shape=[13,4096],embedding_sha256='a'*64,expected_hidden_size=4096,request_id='fresh',source_event_sha256='b'*64)

    def test_actual_prompt_replacement_source_preserves_E_PD_placeholder_count(self):
        patched=ast.parse(generator.patched((PRIVATE/'SIF-source/model_executor/models/internvl.py').read_bytes()))
        processor=next(n for n in patched.body if isinstance(n,ast.ClassDef) and n.name=='BaseInternVLMultiModalProcessor')
        method=next(n for n in processor.body if isinstance(n,ast.FunctionDef) and n.name=='_get_prompt_repl_image')
        hf=ast.parse((PRIVATE/'SIF-source/transformers_utils/processors/internvl.py').read_bytes())
        cls=next(n for n in hf.body if isinstance(n,ast.ClassDef) and n.name=='InternVLChatProcessor')
        native_replacement=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='get_image_repl')
        def encode(_tokenizer,text,**_kwargs):
            mapping={'<img>':1,'<IMG_CONTEXT>':3,'</img>':2,'<image>':4}
            return [mapping[token] for token in re.findall(r'<img>|<IMG_CONTEXT>|</img>|<image>',text)]
        namespace={'DictEmbeddingItems':DictItems,'ImageEmbeddingItems':type('UnusedTensorImage',(),{}),
            'ImageProcessorItems':type('UnusedRawImage',(),{}),'cached_encode':encode,
            'torch':types.SimpleNamespace(Tensor=Tensor),
            'PromptReplacement':lambda **kwargs:types.SimpleNamespace(**kwargs),
            'PromptUpdateDetails':types.SimpleNamespace(select_token_id=lambda ids,target:{'full_ids':ids,'selected_tokens':ids.count(target)})}
        module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),method,native_replacement],type_ignores=[])
        exec(compile(ast.fix_missing_locations(module),'<actual_placeholder_methods>','exec'),namespace)
        hf_processor=types.SimpleNamespace(image_seq_length=256,ctx_image_token='<IMG_CONTEXT>',start_image_token='<img>',end_image_token='</img>',ctx_image_token_id=3,tokenizer=object())
        hf_processor.get_image_repl=types.MethodType(namespace['get_image_repl'],hf_processor)
        receiver=types.SimpleNamespace(info=types.SimpleNamespace(get_tokenizer=lambda:object()))
        for tiles in (1,3,5,7,10,6,13):
            items=proposed_parser()._parse_image_data({'image_num_patches':Tensor([tiles])})
            mm_items=types.SimpleNamespace(get_items=lambda _modality,allowed:items)
            replacement=namespace['_get_prompt_repl_image'](receiver,mm_items,hf_processor,{'image_num_patches':Tensor([tiles])})
            consumer=replacement.replacement(0)
            producer=hf_processor.get_image_repl(tiles,num_features=tiles*256)
            self.assertEqual(consumer,producer)
            self.assertEqual(consumer['selected_tokens'],tiles*256)
            self.assertEqual(len(consumer['full_ids']),tiles*256+2)

    def test_wrong_native_tokens_or_metadata_cannot_be_silently_rewritten(self):
        metadata={0:[{'modality':'image','mm_hash':'synthetichash','metadata':{'image_num_patches':[3]}}]}
        with self.assertRaises(ValueError):contract.strict_proxy_rewrite(self.body(),metadata,proxy_function(),actual_visual_tokens=256)
        with self.assertRaises(ValueError):contract.strict_proxy_rewrite(self.body(),{},proxy_function(),actual_visual_tokens=768)


if __name__=='__main__':unittest.main(verbosity=2)
