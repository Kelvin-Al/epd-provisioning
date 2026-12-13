"""Synthetic launch/source contracts; no process, GPU, network or real cache."""
import copy
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT/'patch/harness'
sys.path.insert(0, str(HARNESS))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pool = load('issue7_pool', HARNESS/'pool.py')
hook = load('issue7_hook', HARNESS/'runtime_hook.py')
environment = load('issue7_environment', HARNESS/'collect_environment.py')
E1 = {'model': 'Qwen/Qwen2.5-VL-3B-Instruct', 'revision': '66285546d2b821cf421d4f5eb2576359d3770cd3',
      'kv_bytes': 8589934592, 'chunk_tokens': 512, 'max_model_len': 8192,
      'mm_processor_kwargs': {'min_pixels': 784, 'max_pixels': 4064256}, 'pd_gpu_memory_utilization': 0.80}
CPU = {'allocated_logical_ids': list(range(32)), 'server_logical_ids': list(range(30)), 'client_logical_ids': [30, 31]}


class FakeThread:
    def __init__(self, **_):
        pass
    def start(self):
        pass
    def is_alive(self):
        return False
    def join(self, **_):
        pass


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.task = Path(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()
    def construct(self, name='dep', native='on', config='e1m4', B=1, settings=None, **kwargs):
        return pool.Pool(self.task/name, self.task, ROOT/'patch', config, 'E1', copy.deepcopy(E1 if settings is None else settings),
                         CPU, time.monotonic()+1000, time.monotonic()+2000, encoder_max_seqs=B,
                         native_profile_roles={'encoder': native, 'pd': 'off'}, **kwargs)
    def launch(self, **kwargs):
        instance = self.construct(**kwargs)
        calls = []
        def start(label, command, env, cpus):
            calls.append({'label': label, 'command': command, 'environment': env, 'cpus': cpus})
            return types.SimpleNamespace(pid=100+len(calls))
        with mock.patch.dict(os.environ, {'CUDA_VISIBLE_DEVICES': '0,1,2,3', 'VLLM_EPD_PROFILE_DIR': 'synthetic-inherited-profile'}), \
             mock.patch.object(instance, 'start', side_effect=start), mock.patch.object(instance, 'ready'), \
             mock.patch.object(pool.subprocess, 'run', return_value=types.SimpleNamespace(returncode=0, stdout='')), \
             mock.patch.object(pool.threading, 'Thread', FakeThread):
            instance.__enter__()
        return instance, calls
    def ready_rows(self, instance, change=None):
        for index, role in enumerate(instance.roles):
            row = {'event': 'runtime_ready', 'pid': index+10, 'role': role['role'], 'instance': role['instance'],
                   'hook_source_sha256': pool.sha(HARNESS/'runtime_hook.py'), 'mode': role['mode'],
                   'config_sha256': role['config_sha256'], 'effective_logical_cpu_ids': list(range(30)),
                   'native_profile_enabled': role['native_profile_enabled']}
            if change is not None and role['role'] == 'encoder':
                change(row)
            (instance.root/'traces'/f"{role['role']}-{role['instance']}"/'synthetic.jsonl').write_text(json.dumps(row)+'\n')
    def test_E1_broad_MM_policy_accepted(self):
        instance = self.construct()
        self.assertEqual(instance.settings['mm_processor_kwargs'], E1['mm_processor_kwargs'])
        self.assertEqual(instance.role_modes, {'encoder': 'on', 'pd': 'off'})
    def test_native_on_off_changes_flag_not_selection_or_argv(self):
        on, oncalls = self.launch(name='native-on', native='on')
        off, offcalls = self.launch(name='native-off', native='off')
        for index in range(4):
            a, b = oncalls[index], offcalls[index]
            enc = index == 0
            self.assertEqual('VLLM_EPD_PROFILE_DIR' in a['environment'], enc)
            self.assertNotIn('VLLM_EPD_PROFILE_DIR', b['environment'])
            self.assertEqual(a['cpus'], CPU['server_logical_ids'])
            def normalize(command):
                command = list(command)
                where = command.index('--ec-transfer-config')+1
                config = json.loads(command[where])
                config['ec_connector_extra_config']['shared_storage_path'] = '<CACHE>'
                command[where] = json.dumps(config, sort_keys=True)
                return command
            self.assertEqual(normalize(a['command']), normalize(b['command']))
            for current in (on, off):
                role = current.roles[index]
                config = json.loads((current.root/role['config_file']).read_bytes())
                self.assertEqual(config['mode'], 'on' if enc else 'off')
                self.assertEqual(config['native_profile_enabled'], current.native_profile_roles[role['role']] == 'on')
        self.assertEqual(on.status['native_profile_roles'], {'encoder': 'on', 'pd': 'off'})
        self.assertEqual(off.status['native_profile_roles'], {'encoder': 'off', 'pd': 'off'})
    def test_three_splits_and_B1_B4(self):
        for config, counts in [('e1m4', (1,3)), ('e2m4', (2,2)), ('e3m4', (3,1))]:
            for B in (1,4):
                instance = self.construct(name=config+str(B), config=config, B=B)
                self.assertEqual((instance.encoders, instance.pd), counts)
                self.assertEqual(instance.encoder_max_seqs, B)
    def test_9B_auto_KV_omits_override_and_uses_point85(self):
        settings = {**E1, 'model': 'Qwen/Qwen3.5-9B', 'revision': 'a'*40, 'kv_bytes': None, 'pd_gpu_memory_utilization': 0.85}
        instance, calls = self.launch(settings=settings, config='e3m4')
        pd = next(call for call in calls if call['label'] == 'pd-1')['command']
        self.assertNotIn('--kv-cache-memory-bytes', pd)
        self.assertEqual(pd[pd.index('--gpu-memory-utilization')+1], '0.85')
        self.assertEqual(pd[pd.index('--max-num-seqs')+1], '128')
        self.assertEqual(instance.pd, 1)
    def test_explicit_8GiB_and_chunk_retained(self):
        _, calls = self.launch()
        command = next(call for call in calls if call['label'] == 'pd-1')['command']
        self.assertEqual(command[command.index('--kv-cache-memory-bytes')+1], '8589934592')
        self.assertEqual(command[command.index('--max-num-batched-tokens')+1], '512')
    def test_9B_empty_override_preserves_HF_defaults(self):
        settings = {**E1, 'model': 'Qwen/Qwen3.5-9B',
                    'revision': 'c202236235762e1c871ad0ccb60c8ee5ba337b9a',
                    'max_model_len': 32768, 'chunk_tokens': 4096, 'kv_bytes': None,
                    'mm_processor_kwargs': {}, 'pd_gpu_memory_utilization': 0.85}
        instance, calls = self.launch(settings=settings, config='e3m4')
        self.assertEqual(instance.settings['mm_processor_kwargs'], {})
        for call in calls[:4]:
            command = call['command']
            self.assertEqual(json.loads(command[command.index('--mm-processor-kwargs')+1]), {})
            self.assertEqual(command[command.index('--max-model-len')+1], '32768')
        pd = next(call['command'] for call in calls if call['label'] == 'pd-1')
        self.assertEqual(pd[pd.index('--max-num-batched-tokens')+1], '4096')
        self.assertNotIn('--kv-cache-memory-bytes', pd)
    def test_empty_override_other_repository_rejected(self):
        for model in ('Qwen/Qwen2.5-VL-3B-Instruct', 'Example/Unqualified-9B'):
            with self.subTest(model=model), self.assertRaises(ValueError):
                self.construct(settings={**E1, 'model': model, 'mm_processor_kwargs': {}})
    def test_E2_context_explicit_KV_and_pixel_policy_retained(self):
        settings = {**E1, 'max_model_len': 16384,
                    'mm_processor_kwargs': {'min_pixels': 784, 'max_pixels': 6071296}}
        instance, calls = self.launch(settings=settings, config='e2m4', B=4)
        self.assertEqual(instance.settings, settings)
        pd = next(call['command'] for call in calls if call['label'] == 'pd-1')
        self.assertEqual(pd[pd.index('--max-model-len')+1], '16384')
        self.assertEqual(pd[pd.index('--kv-cache-memory-bytes')+1], '8589934592')
        self.assertEqual(pd[pd.index('--max-num-batched-tokens')+1], '512')
    def test_invalid_native_or_selection_modes_rejected(self):
        for native in ({'encoder':'on','pd':'on'}, {'encoder':'on'}, {'encoder':True,'pd':'off'}):
            with self.assertRaises(ValueError):
                pool.Pool(self.task/'dep', self.task, ROOT/'patch', 'e1m4', 'E1', E1, CPU, 1, 2, native_profile_roles=native)
        for modes in ({'encoder':'off','pd':'off'}, {'encoder':'on','pd':'on'}):
            with self.assertRaises(ValueError):
                self.construct(role_modes=modes)
    def test_unpinned_or_invalid_memory_policy_rejected(self):
        for update in ({'revision':'main'}, {'kv_bytes':0}, {'kv_bytes':True}, {'pd_gpu_memory_utilization':float('nan')},
                       {'mm_processor_kwargs':{'min_pixels':1000,'max_pixels':784}},
                       {'model':'Qwen/Qwen3.5-9B','pd_gpu_memory_utilization':0.80}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.construct(settings={**E1, **update})
    def test_source_qualification_checks_actual_native_flag(self):
        instance, _ = self.launch()
        self.ready_rows(instance)
        report = instance.source_qualification(HARNESS/'client_v2.py', {'audit_verdict':'PASS','record_sha256':'b'*64})
        self.assertEqual(report['native_profile_roles'], {'encoder':'on','pd':'off'})
        for value in (False, 1, None):
            self.ready_rows(instance, lambda row: row.update(native_profile_enabled=value))
            with self.assertRaises(ValueError):
                instance.source_qualification(HARNESS/'client_v2.py', {'audit_verdict':'PASS','record_sha256':'b'*64})
    def test_runtime_ready_records_environment_not_declaration(self):
        config = {'schema_version':1,'role':'encoder','instance':1,'mode':'on','request_prefix':'sel4-',
                  'pool_workers':4,'auxiliary_work_calls':0,'encoder_max_seqs':1,'native_profile_enabled':False,
                  'config_id':'e1m4','deployment_id':'synthetic'}
        path = self.task/'config.json'
        path.write_text(json.dumps(config))
        expected = hashlib.sha256(path.read_bytes()).hexdigest()
        for index, value in enumerate(('', 'synthetic-native-profile')):
            hook._load.cache_clear()
            directory = self.task/f'traces-{index}'
            with mock.patch.dict(os.environ, {'VLLM_EPD_PROFILE_DIR':value}):
                state = hook._load(os.getpid(), str(path), expected, str(directory))
            os.close(state['fd'])
            row = json.loads(next(directory.glob('*.jsonl')).read_text().splitlines()[0])
            self.assertIs(row['native_profile_enabled'], bool(value))
            self.assertTrue(row['timing_heavy'])
        hook._load.cache_clear()


class EnvironmentTests(unittest.TestCase):
    def test_explicit_repository_revision_selects_target_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for repo, revision in [('Qwen/Qwen3.5-9B', 'a'*40), ('Qwen/Qwen2.5-VL-3B-Instruct', 'b'*40)]:
                path = root/'hub'/('models--'+repo.replace('/','--'))/'snapshots'/revision
                path.mkdir(parents=True)
            result = environment.resolve_model(root, 'Qwen/Qwen3.5-9B', 'a'*40)
            self.assertEqual(result.name, 'a'*40)
            with self.assertRaises(RuntimeError):
                environment.resolve_model(root, 'Qwen/Qwen3.5-9B', 'b'*40)
    def test_environment_rejects_branch_and_repo_traversal(self):
        for repo, revision in [('../secret','a'*40), ('Qwen/Qwen3.5-9B','main'), ('/absolute','a'*40)]:
            with self.assertRaises(ValueError):
                environment.resolve_model(Path('synthetic'), repo, revision)
    def test_environment_main_retains_actual_weight_source_and_GPU_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model = root/'hf/hub/models--Qwen--Qwen3.5-9B/snapshots'/('a'*40)
            model.mkdir(parents=True)
            weights = b'not-real-weights'
            (model/'model.safetensors').write_bytes(weights)
            source = root/'source'
            (source/'overrides/vllm').mkdir(parents=True)
            (source/'overrides/vllm/test.py').write_text('value=1\n')
            output = root/'environment.json'
            cuda = types.SimpleNamespace(device_count=lambda:4, get_device_name=lambda _: 'synthetic-H800',
                get_device_properties=lambda _:types.SimpleNamespace(total_memory=80*1024**3), get_device_capability=lambda _:(9,0))
            torch = types.SimpleNamespace(__version__='synthetic-torch', version=types.SimpleNamespace(cuda='synthetic-cuda'), cuda=cuda,
                ones=lambda *args, **kwargs:types.SimpleNamespace(sum=lambda:types.SimpleNamespace(item=lambda:8)))
            argv = ['collector','--source',str(source),'--output',str(output),'--model-repository','Qwen/Qwen3.5-9B','--model-revision','a'*40]
            with mock.patch.object(sys,'argv',argv), mock.patch.dict(sys.modules,{'torch':torch}), \
                 mock.patch.dict(os.environ,{'HF_HOME':str(root/'hf')}), \
                 mock.patch.object(environment.os,'sched_getaffinity',return_value=set(range(32)),create=True), \
                 mock.patch.object(environment.importlib.metadata,'version',return_value='synthetic-vllm'), \
                 mock.patch.object(sys,'stdout',io.StringIO()):
                environment.main()
            record = json.loads(output.read_bytes())
            self.assertEqual(record['model_repository'],'Qwen/Qwen3.5-9B')
            self.assertEqual(record['model_manifest'][0]['sha256'],hashlib.sha256(weights).hexdigest())
            self.assertEqual(len(record['source_manifest']),1)
            self.assertEqual(record['gpu_count'],4)
            self.assertEqual(record['cpu_affinity_count'],32)
            self.assertEqual(record['gpu_probe_sum'],8)


if __name__ == '__main__':
    unittest.main()
