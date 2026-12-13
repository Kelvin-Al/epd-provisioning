"""Independent CPU boundary and input/hash audit. No model/remote/GPU calls."""
import base64
import copy
import hashlib
import importlib.util
import inspect
import io
import json
import math
from pathlib import Path
import random
import tempfile
import unittest
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('reviewed_traffic',ROOT/'predictor/traffic_features.py')
traffic=importlib.util.module_from_spec(spec);spec.loader.exec_module(traffic)


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def rows(path):return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line.strip()]
def require(ok,message):
    if not ok:raise ValueError(message)


def oracle_geometry(height,width,factor,min_pixels,max_pixels):
    if height<=0 or width<=0 or max(height,width)>200*min(height,width):raise ValueError('aspect')
    rounded=[round(height/factor)*factor,round(width/factor)*factor]
    if math.prod(rounded)>max_pixels:
        scale=math.sqrt(height*width/max_pixels)
        return tuple(max(factor,math.floor(size/scale/factor)*factor) for size in (height,width))
    if math.prod(rounded)<min_pixels:
        scale=math.sqrt(min_pixels/(height*width))
        return tuple(math.ceil(size*scale/factor)*factor for size in (height,width))
    return tuple(rounded)


class BoundaryTests(unittest.TestCase):
    def fixture(self,width=1,height=1):
        temporary=tempfile.TemporaryDirectory();root=Path(temporary.name)
        image=root/'image.jpg';Image.new('RGB',(width,height)).save(image,'JPEG')
        entity={'entity_id':'fixture','image_relative_path':'image.jpg','image_sha256':sha(image),'payload_sha256':'a'*64}
        (root/'entities.jsonl').write_text(json.dumps(entity)+'\n')
        files=[{'path':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in (image,root/'entities.jsonl')]
        (root/'prepared-manifest.json').write_text(json.dumps({'files':files}))
        return temporary,root
    def test_copied_function_exact_source_fingerprint(self):
        record=json.loads((ROOT/'plan/smart-resize-source.json').read_bytes())['found']
        source=inspect.getsource(traffic.smart_resize).rstrip('\n')
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),record['function_sha256'])
        self.assertEqual(source,record['function_source'])
    def test_low_high_9B_default_64_to16384(self):
        self.assertEqual(traffic.smart_resize(1,1,32,65536,16777216),(256,256))
        self.assertEqual(traffic.smart_resize(8192,8192,32,65536,16777216),(4096,4096))
        self.assertEqual(traffic.smart_resize(28,28,28,784,6071296),(28,28))
    def test_negative_boolean_and_zero_policy_fail(self):
        temporary,root=self.fixture()
        try:
            base={'patch_size':16,'merge_size':2,'min_pixels':65536,'max_pixels':16777216}
            for change in ({'min_pixels':-1},{'patch_size':True},{'max_pixels':0}):
                with self.assertRaises(ValueError):traffic.annotate(root,{**base,**change},ROOT/'plan/smart-resize-source.json')
        finally:temporary.cleanup()
    def test_aspect_reject_is_unknown_not_native_zero(self):
        temporary,root=self.fixture(201,1)
        try:
            result=traffic.annotate(root,{'patch_size':16,'merge_size':2,'min_pixels':65536,'max_pixels':16777216},ROOT/'plan/smart-resize-source.json')
            self.assertIsNone(result['entities']['fixture']['visual_tokens'])
            self.assertFalse(result['actual_native_V_populated'])
        finally:temporary.cleanup()
    def test_missing_header_fails_closed(self):
        temporary,root=self.fixture()
        try:
            image=root/'image.jpg';image.write_bytes(b'not an image header')
            entity=rows(root/'entities.jsonl')[0];entity['image_sha256']=sha(image)
            (root/'entities.jsonl').write_text(json.dumps(entity)+'\n')
            (root/'prepared-manifest.json').write_text(json.dumps({'files':[{'path':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in (image,root/'entities.jsonl')]}))
            with self.assertRaises((ValueError,OSError)):
                traffic.annotate(root,{'patch_size':16,'merge_size':2,'min_pixels':65536,'max_pixels':16777216},ROOT/'plan/smart-resize-source.json')
        finally:temporary.cleanup()
    def test_independent_geometry_random_boundaries(self):
        rng=random.Random(71212044)
        for factor,low,high in [(28,784,6071296),(32,65536,16777216)]:
            for _ in range(100):
                h,w=rng.randint(1,9000),rng.randint(1,9000)
                if max(h,w)>200*min(h,w):continue
                self.assertEqual(traffic.smart_resize(h,w,factor,low,high),oracle_geometry(h,w,factor,low,high))


def audit_catalog(directory,feature_file,policy_file):
    inventory=json.loads((directory/'prepared-manifest.json').read_bytes());listed=set()
    for row in inventory['files']:
        path=directory/row['path']
        require(row['path'] not in listed and not path.is_symlink() and path.resolve().is_relative_to(directory.resolve()),'unsafe inventory')
        require(path.stat().st_size==row['bytes'] and sha(path)==row['sha256'],'inventory bytes')
        listed.add(row['path'])
    actual={path.relative_to(directory).as_posix() for path in directory.rglob('*') if path.is_file() and path.name!='prepared-manifest.json'}
    require(actual==listed,'extra/missing input leaves')
    entities=rows(directory/'entities.jsonl');features=json.loads(feature_file.read_bytes());policy=json.loads(policy_file.read_bytes())
    require(0<policy['min_pixels']<=policy['max_pixels'],'actual frozen pixel policy order')
    require(features['prepared_manifest_sha256']==sha(directory/'prepared-manifest.json') and features['entities_sha256']==sha(directory/'entities.jsonl'),'annotation input identity')
    require(features['processor_policy']==policy and features['annotator_source_sha256']==sha(ROOT/'predictor/traffic_features.py'),'annotation source/policy identity')
    require(features['actual_native_V_populated'] is False and features['GPU_calls']==0,'CPU/native distinction')
    images={};values=[]
    for entity in entities:
        name=entity['image_relative_path']
        if name not in images:
            path=directory/name;raw=path.read_bytes()
            with Image.open(path) as image:width,height=image.size
            images[name]=(raw,base64.b64encode(raw).decode('ascii'),width,height,hashlib.sha256(raw).hexdigest())
        raw,data,width,height,digest=images[name]
        require(digest==entity['image_sha256'] and len(raw)==entity['image_bytes'],'entity exact image')
        require(hashlib.sha256(entity['prompt'].encode()).hexdigest()==entity['prompt_sha256'],'prompt identity')
        body={**entity['generation'],'messages':[{'role':'user','content':[{'type':'text','text':entity['prompt']},
                 {'type':'image_url','image_url':{'url':'data:'+entity['image_mime_type']+';base64,'+data}}]}]}
        wire=json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        require(hashlib.sha256(wire).hexdigest()==entity['payload_sha256'] and len(wire)==entity['payload_bytes'],'independent wire reconstruction')
        require(entity['actual_visual_tokens'] is None,'native field must remain null')
        h,w=oracle_geometry(height,width,policy['patch_size']*policy['merge_size'],policy['min_pixels'],policy['max_pixels'])
        expected=(h//(policy['patch_size']*policy['merge_size']))*(w//(policy['patch_size']*policy['merge_size']))
        feature=features['entities'][entity['entity_id']]
        require((feature['height'],feature['width'],feature['resized_height'],feature['resized_width'],feature['visual_tokens'])==(height,width,h,w,expected),'CPU feature replay')
        require(feature['image_sha256']==digest and feature['payload_sha256']==entity['payload_sha256'],'feature payload/hash binding')
        values.append(expected)
    require(len(features['entities'])==len(entities),'annotation entity count')
    return {'inventory_leaves':len(listed),'physical_images':len(images),'entities':len(entities),'CPU_expected_V_range':[min(values),max(values)],
            'unknown_CPU_geometry':0,'all_native_V_null':True,'independent_wire_reconstructions':len(entities)},entities


if __name__=='__main__':unittest.main()
