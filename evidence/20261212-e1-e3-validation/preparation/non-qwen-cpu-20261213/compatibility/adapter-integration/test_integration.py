"""Lightweight source-subset/stdlib fixtures; no vLLM, torch or model imports."""
import ast
import asyncio
import copy
from functools import lru_cache
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
NROOT = HERE.parents[1]
PRIVATE = HERE.parent / 'private'
EROOT = NROOT.parent / 'epd-e1-e3-validation-20261212'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c = load('integration_contract_tests', HERE / 'internvl_epd_contract.py')
p = load('proposal_prepare_tests', HERE / 'prepare_proposal.py')
old = load('reviewed_adapter_test_helpers', HERE.parent / 'adapter-proposal/test_adapter.py')
GENERATOR = old.generator
NATIVE = PRIVATE / 'SIF-source/model_executor/models/internvl.py'
PROXY = PRIVATE / 'task-source/proxy/disagg_epd_proxy.py'
SEED = EROOT / 'e3/single_pd_profile.py'
HOOK = EROOT / 'patch/harness/runtime_hook.py'
COLLECTOR = PRIVATE / 'SIF-source/distributed/ec_transfer/ec_connector/utils.py'


def definitions(raw, names, namespace):
    tree = ast.parse(raw)
    selected = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in names]
    if {n.name for n in selected} != set(names):
        raise ValueError('source_definition_not_unique_or_missing')
    body = [ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), *selected]
    exec(compile(ast.fix_missing_locations(ast.Module(body=body, type_ignores=[])), '<pure_inspected_source_subset>', 'exec'), namespace)


def apply_diff(raw, delta):
    """Test-only exact-context unified-diff replay, preserving CRLF bytes."""
    original = raw.splitlines(keepends=True)
    diff = delta.splitlines(keepends=True)
    output, index, cursor = [], 2, 0
    while index < len(diff):
        match = re.fullmatch(rb'@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@\n', diff[index])
        if match is None:
            raise ValueError('bad_diff_hunk')
        start = int(match[1]) - 1
        output.extend(original[cursor:start]); cursor = start; index += 1
        while index < len(diff) and not diff[index].startswith(b'@@ '):
            operation, line = diff[index][:1], diff[index][1:]
            if operation in (b' ', b'-'):
                if original[cursor] != line:
                    raise ValueError('diff_original_context_mismatch')
                cursor += 1
            if operation in (b' ', b'+'):
                output.append(line)
            index += 1
    return b''.join(output + original[cursor:])


def patched_proxy():
    namespace = {'json': json, 'hashlib': hashlib, 'MM_TYPES': {'image_url', 'video_url', 'audio_url', 'input_audio'},
                 'EMBEDS_TYPES': {'image_url': 'image_embeds'}, 'logger': types.SimpleNamespace(info=lambda *args: None)}
    definitions(p.proxy_patch(PROXY.read_bytes()), {'rewrite_for_decode', 'extract_mm_items', 'content_uuid'}, namespace)
    return namespace


def body():
    return {'model': 'synthetic-model', 'stream': True, 'ignore_eos': True, 'max_tokens': 64,
            'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': 'synthetic question'},
                {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,c3ludGhldGlj'}, 'uuid': 'synthetic-request-uuid'}]}]}


def producer(tiles):
    class ScalarTensor(old.Tensor):
        def __init__(self, value):
            self.values = value
            self.ndim = 0
            self.shape = ()
            self.dtype = 'int64'
        def tolist(self):
            return self.values
    parser = old.proposed_parser()
    resolver = types.SimpleNamespace(fields_for=parser.placeholder_metadata_fields)
    namespace = {'torch': types.SimpleNamespace(Tensor=old.Tensor,
        atleast_1d=lambda value: old.Tensor([value.values]) if value.ndim == 0 else value),
        'is_list_of': lambda value, accepted: isinstance(value, list) and all(isinstance(x, accepted) for x in value)}
    definitions(COLLECTOR.read_bytes(), {'collect_ec_item_metadata'}, namespace)
    feature = types.SimpleNamespace(modality='image', identifier='synthetic_mm_hash',
        data=types.SimpleNamespace(get_data=lambda: {'image_num_patches': ScalarTensor(tiles)}))
    return namespace['collect_ec_item_metadata']([feature], resolver)


def metadata_features(params):
    return {0: [{'mm_hash': key, **value} for key, value in params.items()]}


def make_seed(tiles=13, hidden=4096):
    params = producer(tiles)
    with mock.patch.dict(sys.modules, {'internvl_epd_contract': c}):
        template = patched_proxy()['rewrite_for_decode'](body(), metadata_features(params))
    template['model'] = 'OpenGVLab/InternVL2_5-8B' if hidden == 4096 else 'OpenGVLab/InternVL3-8B'
    events = {
        'metadata': {'event': 'encoder_metadata', 'role': 'encoder', 'request_id': 'synthetic-source-000000', 'ec_transfer_params': params},
        'actual_tokens': {'event': 'actual_tokens', 'role': 'encoder', 'request_id': 'synthetic-source-000000', 'visual_tokens': tiles * 256},
        'cache_save': {'event': 'cache_save', 'role': 'encoder', 'request_id': 'synthetic-source-000000', 'mm_hash': 'synthetic_mm_hash'},
    }
    seed = {'source_request_id': 'synthetic-source-000000', 'source_mm_hash': 'synthetic_mm_hash',
            'source_event_sha256': {key: c.digest(value) for key, value in events.items()},
            'actual_visual_tokens': tiles * 256, 'embedding_header': {'shape': [tiles * 256, hidden]},
            'source_embedding_sha256': 'a' * 64, 'body_template': template}
    return seed, events


class IntegrationTests(unittest.TestCase):
    def config(self, model='OpenGVLab/InternVL2_5-8B'):
        revision = c.MODELS[model][0]
        path = PRIVATE / 'HF-public-metadata' / model.replace('/', '--') / revision / 'config.json'
        return path, json.loads(path.read_bytes())

    def prepare(self, output, **changes):
        model = 'OpenGVLab/InternVL2_5-8B'
        args = dict(native_source=NATIVE, proxy_source=PROXY, seed_source=SEED, model_config=self.config()[0],
                    model_id=model, revision=c.MODELS[model][0], output=output)
        args.update(changes)
        return p.prepare(**args)

    def test_primary_source_pins_and_immutable_model_AST(self):
        self.assertEqual(hashlib.sha256(NATIVE.read_bytes()).hexdigest(), p.PINS['native_internvl'])
        self.assertEqual(hashlib.sha256(PROXY.read_bytes()).hexdigest(), p.PINS['proxy'])
        self.assertEqual(hashlib.sha256(SEED.read_bytes()).hexdigest(), p.PINS['single_pd_helper'])
        self.assertEqual(hashlib.sha256(COLLECTOR.read_bytes()).hexdigest(), '93da2184e60abb2bd5c4bcede13e9db4ed223f7689ec00cde8882b9260a2ea7d')
        self.assertEqual(hashlib.sha256(HOOK.read_bytes()).hexdigest(), 'a61d2d61fa620db5a81135bd1660e8777e56b2146405b2bb818992ac20759ece')
        before, after = ast.parse(NATIVE.read_bytes()), ast.parse(p.native_patch(NATIVE.read_bytes(), GENERATOR))
        model = lambda tree: next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'InternVLChatModel')
        self.assertEqual(ast.dump(model(before)), ast.dump(model(after)))

    def test_literal_config_not_just_derived_256(self):
        for model, (revision, hidden, _) in c.MODELS.items():
            _, config = self.config(model)
            self.assertEqual(c.validate_model_config(config, model, revision)['hidden_size'], hidden)
            bad = copy.deepcopy(config)
            bad['vision_config']['patch_size'] = 28
            bad['downsample_ratio'] = 1.0  # Still mathematically 256 tokens; inadmissible.
            with self.assertRaises(ValueError):
                c.validate_model_config(bad, model, revision)

    def test_runtime_factory_literal_guard(self):
        tree = ast.parse(p.native_patch(NATIVE.read_bytes(), GENERATOR))
        info = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'BaseInternVLProcessingInfo')
        method = next(n for n in info.body if isinstance(n, ast.FunctionDef) and n.name == 'get_data_parser')
        namespace = {'InternVLPlaceholderDataParser': lambda **kwargs: kwargs}
        ast_module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), method], type_ignores=[])
        exec(compile(ast.fix_missing_locations(ast_module), '<pure_factory>', 'exec'), namespace)
        config = types.SimpleNamespace(vision_config=types.SimpleNamespace(patch_size=14), downsample_ratio=0.5)
        image = types.SimpleNamespace(image_size=448, min_dynamic_patch=1, max_dynamic_patch=12, dynamic_image_size=True, use_thumbnail=True)
        receiver = types.SimpleNamespace(get_hf_processor=lambda: types.SimpleNamespace(image_processor=image, image_seq_length=256),
            get_hf_config=lambda: config, _get_expected_hidden_size=lambda: 4096, allow_missing_mm_embeddings=True)
        self.assertEqual(namespace['get_data_parser'](receiver)['tokens_per_tile'], 256)
        config.vision_config.patch_size, config.downsample_ratio = 28, 1.0
        with self.assertRaises(ValueError):
            namespace['get_data_parser'](receiver)

    def test_exact_collector_proxy_consumer_seam_T1_T3_T13_both_backbones(self):
        with mock.patch.dict(sys.modules, {'internvl_epd_contract': c}):
            rewrite = patched_proxy()['rewrite_for_decode']
            for hidden in (4096, 3584):
                for tiles in (1, 3, 5, 7, 10, 6, 13):
                    original = body()
                    params = producer(tiles)
                    self.assertEqual(params['synthetic_mm_hash']['metadata'], {'image_num_patches': [tiles]})
                    rewritten = rewrite(original, metadata_features(params))
                    item = c.media_items(rewritten)[0]
                    parsed = old.proposed_parser(hidden)._parse_image_data({'image_num_patches': old.Tensor(item['image_embeds']['image_num_patches'])})
                    self.assertEqual(parsed.get_count(), 1)
                    self.assertEqual(item['uuid'], 'synthetic-request-uuid')
                    self.assertEqual(c.media_items(original)[0]['type'], 'image_url')

    def test_exact_native_E_PD_prompt_selection_still_agrees_for_seven_tiles(self):
        def replacement(tree):
            info = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'BaseInternVLMultiModalProcessor')
            return next(n for n in info.body if isinstance(n, ast.FunctionDef) and n.name == '_get_prompt_repl_image')
        previous = ast.parse(GENERATOR.patched(NATIVE.read_bytes()))
        integrated = ast.parse(p.native_patch(NATIVE.read_bytes(), GENERATOR))
        self.assertEqual(ast.dump(replacement(previous)), ast.dump(replacement(integrated)))
        # The already inspected pure native processor/prompt functions are reused,
        # with symbolic tokenizer IDs, never an actual tokenizer/model import.
        old.AdapterTests('test_actual_prompt_replacement_source_preserves_E_PD_placeholder_count').test_actual_prompt_replacement_source_preserves_E_PD_placeholder_count()

    def test_proxy_missing_wrong_or_unreachable_metadata_rejects_no_fallback(self):
        with mock.patch.dict(sys.modules, {'internvl_epd_contract': c}):
            rewrite = patched_proxy()['rewrite_for_decode']
            cases = [{}, {0: []}, {0: [{'modality': 'image', 'mm_hash': 'synthetic', 'metadata': {}}]},
                {0: [{'modality': 'image', 'mm_hash': 'synthetic', 'metadata': {'image_grid_thw': [1, 2, 3]}}]},
                {0: [{'modality': 'image', 'mm_hash': 'synthetic', 'metadata': {'image_num_patches': [2]}}]}]
            for case in cases:
                with self.subTest(case=case), self.assertRaises(ValueError):
                    rewrite(body(), case)

    def test_original_proxy_body_is_exact_nested_and_ast_seed_extractor_works(self):
        old_tree, new_tree = ast.parse(PROXY.read_bytes()), ast.parse(p.proxy_patch(PROXY.read_bytes()))
        original = next(n for n in old_tree.body if isinstance(n, ast.FunctionDef) and n.name == 'rewrite_for_decode')
        wrapped = next(n for n in new_tree.body if isinstance(n, ast.FunctionDef) and n.name == 'rewrite_for_decode')
        nested = next(n for n in wrapped.body if isinstance(n, ast.FunctionDef))
        nested.name = 'rewrite_for_decode'
        # Nesting adds indentation inside its docstring, not executable code.
        original.body = original.body[1:]
        nested.body = nested.body[1:]
        self.assertEqual(ast.dump(original), ast.dump(nested))
        namespace = {'ast': ast, 'Path': Path, 'logging': __import__('logging')}
        definitions(SEED.read_bytes(), {'rewrite_function'}, namespace)
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(sys.modules, {'internvl_epd_contract': c}):
            source = Path(temp) / 'proxy.py'; source.write_bytes(p.proxy_patch(PROXY.read_bytes()))
            rewrite = namespace['rewrite_function'](source)
            self.assertEqual(c.media_items(rewrite(body(), metadata_features(producer(13))))[0]['type'], 'image_embeds')

    def test_actual_proxy_prepare_rejects_NO_REWRITE_before_PD(self):
        namespace = {'time': time, 'NO_REWRITE': True}
        async def primer(*args):
            return metadata_features(producer(3)), {}
        async def prefill(*args):
            self.fail('PD must not be called on NO_REWRITE bypass')
        namespace.update(fanout_encoder_primer=primer, maybe_prefill=prefill)
        definitions(p.proxy_patch(PROXY.read_bytes()), {'prepare_for_decode'}, namespace)
        with self.assertRaisesRegex(ValueError, 'NO_REWRITE'):
            asyncio.run(namespace['prepare_for_decode'](body(), 'synthetic-request', [], '', None))

    def test_physical_T3_T13_is_two_logical_images_not_sixteen(self):
        members = [{'request_id': 'synthetic-1', 'image_index': 0, 'mm_hash': 'synthetic-a'},
                   {'request_id': 'synthetic-2', 'image_index': 0, 'mm_hash': 'synthetic-b'}]
        row = c.normalize_observed_forward(forward_id='synthetic-forward-1', members=members, tile_counts=[3, 13],
            pixel_values_flat_rows=16, output_shapes=[[768, 4096], [3328, 4096]], placeholder_tokens=[768, 3328], hidden_size=4096)
        self.assertEqual(row['logical_image_count'], 2)
        self.assertEqual(row['demand_denominator_images'], 2)
        self.assertEqual(row['pixel_values_flat_rows'], 16)

    def test_wrong_tile_rows_output_or_membership_rejects(self):
        args = dict(forward_id='synthetic-forward', members=[{'request_id': 'synthetic-1', 'image_index': 0, 'mm_hash': 'synthetic-a'}],
                    tile_counts=[13], pixel_values_flat_rows=13, output_shapes=[[3328, 4096]], placeholder_tokens=[3328], hidden_size=4096)
        for change in ({'pixel_values_flat_rows': 1}, {'output_shapes': [[13, 4096]]}, {'placeholder_tokens': [3327]}, {'tile_counts': [True]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                c.normalize_observed_forward(**{**args, **change})

    def test_seed_events_metadata_V_header_binding_and_patch_placement(self):
        for hidden in (4096, 3584):
            seed, events = make_seed(hidden=hidden)
            model = seed['body_template']['model']
            row = c.bind_exported_seed(seed, events, model_id=model, revision=c.MODELS[model][0])
            self.assertEqual((row['logical_images'], row['image_num_patches'], row['actual_visual_tokens']), (1, 13, 3328))
        patched = p.seed_patch(SEED.read_bytes())
        tree = ast.parse(patched)
        export = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'export_seeds')
        self.assertEqual(sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'bind_exported_seed' for n in ast.walk(export)), 1)
        self.assertIn(b"'internvl_metadata_binding'", patched)
        self.assertIn(b"model_id=config['settings']['model'], revision=config['settings']['revision']", patched)

    def test_seed_source_event_or_cache_or_T_mutation_rejects(self):
        model = 'OpenGVLab/InternVL2_5-8B'
        for label in ('metadata', 'actual_tokens', 'cache_save'):
            seed, events = make_seed()
            events[label]['request_id'] = 'synthetic-wrong-request'
            with self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision=c.MODELS[model][0])
        seed, events = make_seed()
        seed['body_template']['messages'][0]['content'][1]['image_embeds']['image_num_patches'] = [3]
        with self.assertRaises(ValueError):
            c.bind_exported_seed(seed, events, model_id=model, revision=c.MODELS[model][0])

    def test_selected_model_binds_header_width_not_observed_header_itself(self):
        for model, (_, expected_hidden, _) in c.MODELS.items():
            wrong_hidden = 3584 if expected_hidden == 4096 else 4096
            seed, events = make_seed(hidden=wrong_hidden)
            seed['body_template']['model'] = model
            with self.subTest(model=model), self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision=c.MODELS[model][0])
            seed, events = make_seed(hidden=expected_hidden)
            with self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision='0' * 40)
            seed['body_template']['model'] = 'synthetic-other-model'
            with self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision=c.MODELS[model][0])

    def test_actual_generic_PD_request_and_hook_body_have_same_metadata_and_UUID(self):
        seed, _ = make_seed()
        gate = {'PD_instance': 1, 'request_prefixes': {'1': 'synthetic-pd-'}, 'max_requests_per_instance': 4,
                'entity_order_by_instance': {'1': ['synthetic-entity']}, 'seeds': {'synthetic-entity': seed}, 'output_tokens': 64}
        ns = {'re': re, 'json': json, 'hashlib': hashlib, 'encoded': c.encoded}
        definitions(SEED.read_bytes(), {'request_body'}, ns)
        hook = {'re': re, 'json': json, 'hashlib': hashlib, 'fail': lambda reason, **kwargs: (_ for _ in ()).throw(ValueError(reason))}
        definitions(HOOK.read_bytes(), {'pd_request_spec'}, hook)
        seen = set()
        for i in range(4):
            request_id = f'synthetic-pd-{i:06d}'
            entity_id, payload, payload_sha = ns['request_body'](gate, request_id)
            spec = hook['pd_request_spec'](request_id, gate, {'instance': 1})
            self.assertEqual(spec['payload_sha256'], payload_sha)
            value = json.loads(payload)
            self.assertEqual(c.validate_pd_body(value, {'image_num_patches': [13]})['metadata_derived_tokens'], 3328)
            self.assertEqual(value['max_tokens'], 64)
            seen.add(c.media_items(value)[0]['uuid'])
        self.assertEqual(len(seen), 4)

    def test_actual_clone_function_preserves_verified_opaque_bytes_and_same_inode(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); source = base / 'seed.bin'; source.write_bytes(b'synthetic opaque seed fixture, not a tensor')
            mapping = base / 'mapping'; mapping.mkdir()
            raw_hash = 'synthetic_runtime_hash'
            route = {'source_embedding_file': 'seed.bin', 'source_embedding_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                     'source_embedding_bytes': source.stat().st_size, 'entity_id': 'synthetic-entity', 'request_id': 'synthetic-pd-000000'}
            (mapping / (raw_hash + '.json')).write_bytes(c.encoded(route))
            events = []
            namespace = {'Path': Path, 'json': json, 'hashlib': hashlib, 'os': os, 're': re, 'lru_cache': lru_cache,
                'state': lambda: {'cache_dir': str(base)}, 'clone_gate': lambda config: {'mapping_dir': 'mapping'},
                'emit': lambda event, **kwargs: events.append({'event': event, **kwargs}),
                'fail': lambda reason, **kwargs: (_ for _ in ()).throw(ValueError(reason))}
            definitions(HOOK.read_bytes(), {'verified_seed', 'ensure_pd_clone'}, namespace)
            target = base / 'aliases' / 'clone.bin'
            namespace['ensure_pd_clone'](raw_hash, str(target))
            self.assertEqual(source.read_bytes(), target.read_bytes())
            self.assertEqual(source.stat().st_ino, target.stat().st_ino)
            self.assertIs(events[0]['same_verified_inode'], True)
            # This tests clone identity only: no real embeddings or cache interface are present.

    def test_fresh_diff_preflight_not_installation_and_every_artifact_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'proposal'
            report = self.prepare(output)
            self.assertIsNone(report['launch_argv'])
            self.assertIs(report['installed'], False)
            self.assertEqual(report['runtime_scientific_verdict'], 'INCONCLUSIVE')
            for label, expected in report['artifact_sha256'].items():
                self.assertEqual(hashlib.sha256((output / label).read_bytes()).hexdigest(), expected)
            sources = {'native_internvl': NATIVE, 'proxy': PROXY, 'single_pd_helper': SEED}
            targets = {'native_internvl': 'vllm/model_executor/models/internvl.py',
                       'proxy': 'source/proxy/disagg_epd_proxy.py', 'single_pd_helper': 'e3/single_pd_profile.py'}
            for label, source in sources.items():
                replayed = apply_diff(source.read_bytes(), (output / (label + '.patch')).read_bytes())
                self.assertEqual(hashlib.sha256(replayed).hexdigest(), report['patched_target_sha256'][targets[label]])
                ast.parse(replayed)
            with self.assertRaises(ValueError):
                self.prepare(output)

    def test_bad_pin_or_alias_or_input_overlap_fails_before_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bad = root / 'native.py'; bad.write_bytes(NATIVE.read_bytes() + b'\n')
            with self.assertRaises(ValueError):
                self.prepare(root / 'rejected', native_source=bad)
            self.assertFalse((root / 'rejected').exists())
        with self.assertRaises(ValueError):
            self.prepare(HERE.parent / 'adapter-proposal' / 'must-not-create')


if __name__ == '__main__':
    unittest.main(verbosity=2)
