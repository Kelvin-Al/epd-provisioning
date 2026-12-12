"""Independent execution/clock witnesses only; no remote, subprocess or GPU."""
import copy
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'patch/harness'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


host = load('independent_e1_host', ROOT/'patch/execution/host.py')
controller = load('independent_e1_controller', ROOT/'patch/execution/controller.py')
import pool as pool_module
import ownership
PLAN = json.loads((ROOT/'plan/e1-run.json').read_bytes())
CPU = {'allocated_logical_ids': list(range(32)), 'server_logical_ids': list(range(30)), 'client_logical_ids': [30,31]}
SCHEDULER = 'JobId=101 JobState=RUNNING NumNodes=1 NumCPUs=32 AllocTRES=cpu=32,gres/gpu=4 StartTime=2026-12-12T13:00:00 EndTime=2026-12-12T14:07:30 TimeLimit=01:07:30'


class Clock:
    def __init__(self):
        self.wall = host.epoch('2026-12-12T13:00:00Z')
        self.mono = 10000.0
    def advance(self, seconds):
        self.wall += seconds
        self.mono += seconds
    def time(self):
        return self.wall
    def monotonic(self):
        return self.mono


class ExecutionTests(unittest.TestCase):
    def test_frozen_TimeLimit_and_cost(self):
        record = host.allocation_record(SCHEDULER, '101', PLAN, host.epoch('2026-12-12T13:00:01Z'))
        self.assertEqual(record['time_limit_seconds'], 4050)
        self.assertEqual(record['maximum_reserved_gpu_hours'], 4.5)
        for wrong in ('01:07:29','01:07:31','01:30:00'):
            with self.assertRaises(ValueError):
                host.allocation_record(SCHEDULER.replace('TimeLimit=01:07:30','TimeLimit='+wrong), '101', PLAN, host.epoch('2026-12-12T13:00:01Z'))

    def test_calendar_and_effective_end_never_extended(self):
        rounded = SCHEDULER.replace('EndTime=2026-12-12T14:07:30','EndTime=2026-12-12T14:07:32')
        record = host.allocation_record(rounded,'101',PLAN,host.epoch('2026-12-12T12:59:58Z'))
        self.assertEqual(record['allocation_ends_utc'],'2026-12-12T14:07:30+00:00')
        late = SCHEDULER.replace('StartTime=2026-12-12T13:00:00','StartTime=2026-12-12T14:00:01').replace('EndTime=2026-12-12T14:07:30','EndTime=2026-12-12T15:07:31')
        with self.assertRaises(ValueError):
            host.allocation_record(late,'101',PLAN,host.epoch('2026-12-12T14:00:02Z'))
        near_hard = copy.deepcopy(PLAN)
        near_hard['latest_full_job_start_utc'] = '2026-12-12T19:00:00Z'
        text = SCHEDULER.replace('13:00:00','18:00:00').replace('14:07:30','19:07:30')
        self.assertEqual(host.allocation_record(text,'101',near_hard,host.epoch('2026-12-12T18:00:01Z'))['allocation_ends_utc'],
                         '2026-12-12T19:00:00+00:00')

    def test_cumulative_grant_and_unknown_prior_rejected(self):
        plan = copy.deepcopy(PLAN)
        row = {'job_id':1,'state':'FAILED','elapsed_seconds':13950,'gpu_count':4,'reserved_gpu_hours':15.5}
        plan['prior_allocations'] = [row]
        self.assertEqual(host.allocation_record(SCHEDULER,'101',plan,host.epoch('2026-12-12T13:00:01Z'))['cumulative_reserved_gpu_hours_upper_bound'],20)
        for changed in ({**row,'elapsed_seconds':13951,'reserved_gpu_hours':13951*4/3600}, {**row,'state':'RUNNING'},
                        {**row,'reserved_gpu_hours':float('nan')}, {**row,'gpu_count':True}):
            plan['prior_allocations']=[changed]
            with self.assertRaises(ValueError):
                host.allocation_record(SCHEDULER,'101',plan,host.epoch('2026-12-12T13:00:01Z'))

    def test_admission_probe_precedes_failure_no_container(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            (root/'code/plan').mkdir(parents=True)
            (root/'code/plan/protocol.json').write_text(json.dumps(PLAN))
            with mock.patch.dict(os.environ,{'EPD_TASK_ROOT':temporary,'SLURM_JOB_ID':'101'}), \
                 mock.patch.object(host.subprocess,'check_output',return_value=SCHEDULER.replace('RUNNING','FAILED')):
                with self.assertRaises(ValueError):host.main()
            self.assertTrue((root/'admission-probe.json').is_file())
            self.assertFalse((root/'allocation.json').exists())
            self.assertFalse((root/'container.log').exists())

    def client_fixture(self, change=None):
        temporary=tempfile.TemporaryDirectory()
        root=Path(temporary.name)
        manifest=root/'manifest.json'
        expected={'duration_s':240,'primary_start_s':30,'primary_end_s':210,'arrival_policy':'closed_loop','max_inflight':32}
        manifest.write_text(json.dumps(expected))
        calls=[]
        def invoke(command,*_args,**_kwargs):
            calls.append(command)
            # Reproduce exec_affinity's numeric parse independently.
            assigned=[int(value) for value in command[command.index('--cpus')+1].split(',')]
            self.assertEqual(assigned,[30,31])
            self.assertEqual(command[command.index('--cpu-affinity')+1],'30,31')
            output=Path(command[command.index('--output')+1]);output.mkdir()
            run={'status':'completed','worker_exception_types':[],**expected}
            if change:run.update(change)
            (output/'run.json').write_text(json.dumps(run))
        return temporary,root,manifest,calls,invoke

    def test_client_real_field_names_and_affinity_wrapper(self):
        temporary,root,manifest,calls,invoke=self.client_fixture()
        try:
            with mock.patch.object(controller,'invoke',side_effect=invoke):
                result=controller.run_client(root,ROOT,root,types.SimpleNamespace(port=24500,deployment_id='synthetic'),CPU,
                    manifest,root/'service',host.epoch('2026-12-12T19:00:00Z'),300)
            self.assertEqual(result['duration_s'],240)
            self.assertIn('run-profile',calls[0])
            self.assertEqual(calls[0][calls[0].index('--drain')+1],'30')
        finally:temporary.cleanup()

    def test_client_protocol_mismatch_rejected(self):
        temporary,root,manifest,_,invoke=self.client_fixture({'max_inflight':16})
        try:
            with mock.patch.object(controller,'invoke',side_effect=invoke),self.assertRaises(ValueError):
                controller.run_client(root,ROOT,root,types.SimpleNamespace(port=24500,deployment_id='synthetic'),CPU,
                    manifest,root/'service',host.epoch('2026-12-12T19:00:00Z'),300)
        finally:temporary.cleanup()

    def run_matrix(self, remaining_seconds=3960, service_tail=7, wrapper_tail=0.5):
        temporary=tempfile.TemporaryDirectory();root=Path(temporary.name);clock=Clock()
        (root/'allocation.json').write_text(json.dumps({'job_id':101}))
        deployments=[];clients=[];drains=[]
        class FakePool:
            def __init__(self, path, task, code, cfg, workload, settings, cpus, setup_deadline, arm_deadline, **kwargs):
                self.root=Path(path);self.port=kwargs['base_port'];self.deployment_id=self.root.relative_to(task).as_posix()
                self.processes=[types.SimpleNamespace(poll=lambda:None)]
                self.arm_deadline=arm_deadline;self.setup_deadline=setup_deadline
                deployments.append({'id':self.deployment_id,'kwargs':kwargs,'setup_deadline':setup_deadline,'arm_deadline':arm_deadline})
            def __enter__(self):
                self.root.mkdir(parents=True);clock.advance(20);return self
            def __exit__(self,*_):
                clock.advance(10)
                (self.root/'status.json').write_text(json.dumps({'allocated_gpus_idle':True}))
            def drain(self,deadline,label):
                drains.append({'id':self.deployment_id,'label':label,'deadline':deadline,'observed':clock.mono})
                if deadline<=clock.mono:raise TimeoutError('synthetic combined drain exhausted')
                clock.advance(0.1)
            def source_qualification(self,*_):
                pass
        def client(_root,_code,_inputs,instance,_cpus,manifest,output,*_):
            document=json.loads(Path(manifest).read_bytes());output.mkdir()
            clock.advance(1) # Preparation is outside the scientific window.
            begin=round(clock.mono*1e9)
            duration=1 if document['phase']=='warm' else 240+service_tail
            clock.advance(duration)
            record={**document,'start_mono_ns':begin,'end_mono_ns':begin+round(duration*1e9),'offered_count':12,'dispatch_count':12}
            (output/'run.json').write_text(json.dumps(record))
            clients.append({'deployment':instance.deployment_id,'phase':document['phase'],'workload':document['workload_id'],'run':record})
            clock.advance(wrapper_tail)
            return record
        completed=[];failure=None
        try:
            with mock.patch.object(controller.time,'time',side_effect=clock.time),mock.patch.object(controller.time,'monotonic',side_effect=clock.monotonic), \
                 mock.patch.object(pool_module,'Pool',FakePool),mock.patch.object(controller,'run_client',side_effect=client), \
                 mock.patch.object(controller,'probe_deployment_ports'),mock.patch.object(controller,'progress'):
                controller.run_e1(root,ROOT,PLAN,{'cpu_policy':CPU},clock.wall+remaining_seconds,completed)
        except BaseException as error:failure=error
        return temporary,deployments,clients,drains,completed,failure

    def test_ABBA_eight_complete_windows_and_combined_drain(self):
        temporary,deployments,clients,drains,completed,error=self.run_matrix()
        try:
            self.assertIsNone(error)
            self.assertEqual(completed,[row['id'] for row in PLAN['deployment_order']])
            self.assertEqual([row['kwargs']['native_profile_roles']['encoder'] for row in deployments],['on','off','off','on'])
            self.assertTrue(all(row['kwargs']['role_modes']=={'encoder':'on','pd':'off'} for row in deployments))
            services=[row for row in clients if row['phase']=='service']
            self.assertEqual(len(services),8)
            self.assertEqual([row['workload'] for row in services],['N4','cold_mmmu']*4)
            for row in services:
                self.assertEqual((row['run']['duration_s'],row['run']['primary_start_s'],row['run']['primary_end_s']),(240,30,210))
                drain=next(item for item in drains if item['id']==row['deployment'] and item['label']=='service-'+row['workload'])
                self.assertLessEqual(drain['deadline'],row['run']['start_mono_ns']/1e9+270)
        finally:temporary.cleanup()

    def test_no_full_remaining_matrix_means_no_launch(self):
        temporary,deployments,_,_,completed,error=self.run_matrix(remaining_seconds=3600)
        try:
            self.assertIsInstance(error,ValueError)
            self.assertEqual(deployments,[])
            self.assertEqual(completed,[])
        finally:temporary.cleanup()

    def test_backend_drain_does_not_get_fresh_thirty_seconds(self):
        temporary,deployments,_,_,completed,error=self.run_matrix(service_tail=29.9,wrapper_tail=2)
        try:
            self.assertIsInstance(error,TimeoutError)
            self.assertEqual(len(deployments),1)
            self.assertEqual(completed,[])
        finally:temporary.cleanup()

    def test_ownership_stale_pid_does_not_signal_foreign_group(self):
        records={10:{'starttime':2,'pgid':777,'ppid':1},11:{'starttime':3,'pgid':778,'ppid':10}}
        known={10:1}
        self.assertEqual(ownership.discover_owned(records,known),set())
        self.assertNotIn(11,known)
        with mock.patch.object(ownership,'process_snapshot',return_value=records),mock.patch.object(ownership.os,'getpgrp',return_value=42,create=True), \
             mock.patch.object(ownership.os,'killpg',create=True) as signal_group:
            ownership.kill_groups({777},15,known)
            signal_group.assert_not_called()


if __name__=='__main__':unittest.main()
