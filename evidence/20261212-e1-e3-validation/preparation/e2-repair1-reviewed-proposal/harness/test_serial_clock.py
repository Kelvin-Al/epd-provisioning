"""CPU-only serial interval proposal; no real capture or serving calls."""
import ast
import copy
import importlib.util
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


old=load('serial_original_reader',ROOT/'e2/reduce_profile.py')
new=load('serial_proposed_reader',HERE/'reduce_profile.py')
parent=load('serial_parent_fixtures',ROOT/'e2/test_reduce_profile.py')
ROLES={('encoder',1):{},('pd',1):{},('pd',2):{},('pd',3):{}}
NS=10**9


def serial_fixture(offered_n=24):
    start=1000*NS;end=start+17_358_512_436
    run={'start_mono_ns':start,'admission_cutoff_mono_ns':start+120*NS,'end_mono_ns':end,
         'drain_deadline_mono_ns':start+150*NS,'duration_s':120,'primary_start_s':0,'primary_end_s':120,
         'arrival_policy':'serial','max_inflight':1,'slo':{'ttft_ms':2000,'tpot_ms':50,'e2e_ms':None},
         'offered_count':offered_n,'dispatch_count':offered_n,'terminal_count':24}
    known={f'sel4-serial-clock-{i:06d}':{} for i in range(24)}
    outputs={key:8 for key in known};events=[]
    def event(kind,rid,**fields):
        row={'record_seq':len(events),'event':kind,'request_id':rid,**fields};events.append(row);return row
    for i,rid in enumerate(known):
        if i>=offered_n:
            event('result',rid,status='not_dispatched_deadline');continue
        dispatch=start+100_000_000+i*700_000_000;first=dispatch+100_000_000;last=first+70_000_000;done=dispatch+350_000_000
        event('offered',rid,planned_dispatch_mono_ns=dispatch)
        event('dispatch',rid,planned_dispatch_mono_ns=dispatch,actual_dispatch_mono_ns=dispatch)
        event('sse_first_content',rid,time_ns=first)
        event('sse_usage',rid,input_tokens=4100,output_tokens=8)
        event('sse_finish',rid,finish_reason='length')
        sealed=event('final_last_content',rid,time_ns=done,last_content_mono_ns=last,content_chunk_count=8,text_sha256='c'*64)
        event('sse_done',rid,time_ns=done)
        event('result',rid,status='success',http_status=200,planned_dispatch_mono_ns=dispatch,
              actual_dispatch_mono_ns=dispatch,done_mono_ns=done,first_token_mono_ns=first,last_token_mono_ns=last,
              sse_done_marker=True,sse_done_mono_ns=done,finish_reason='length',input_tokens=4100,output_tokens=8,
              content_chunk_count=8,text_sha256='c'*64,last_content_milestone={'record_seq':sealed['record_seq'],'sha256':new.digest(new.encoded(sealed))})
    return run,events,known,outputs


def metrics(run,offsets):
    return [{'role':role,'instance':instance,'end_ns':run['start_mono_ns']+round(t*NS),
             'metrics':[f'vllm:num_requests_waiting {50 if t>=40 else 0}','vllm:num_requests_running 1']}
            for role,instance in ROLES for t in offsets]


class SerialClockTests(unittest.TestCase):
    def test_17_second_serial24_has_actual_coverage_not_120_second_requirement(self):
        run,*_=serial_fixture();m=metrics(run,[-1,2,9,16,18,40,76])
        before=old.queue_summary(m,ROLES,run['start_mono_ns'],run['admission_cutoff_mono_ns'])
        self.assertEqual(before['capture_qualification'],'INCONCLUSIVE')
        lo,hi=new.observation_interval(run,'serial');after=new.queue_summary(m,ROLES,lo,hi)
        self.assertEqual(after['capture_qualification'],'PASS')
        self.assertEqual(hi-lo,17_358_512_436)
        self.assertTrue(all(row['primary_samples']==3 and row['waiting_mean']==0 for row in after['roles'].values()))
    def test_missing_actual_end_bracket_still_INCONCLUSIVE(self):
        run,*_=serial_fixture();lo,hi=new.observation_interval(run,'serial')
        summary=new.queue_summary(metrics(run,[-1,2,9,16]),ROLES,lo,hi)
        self.assertEqual(summary['capture_qualification'],'INCONCLUSIVE')
        self.assertIsNone(summary['sampled_PD_waiting_zero'])
    def test_missing_actual_start_bracket_still_INCONCLUSIVE(self):
        run,*_=serial_fixture();lo,hi=new.observation_interval(run,'serial')
        self.assertEqual(new.queue_summary(metrics(run,[2,9,16,18]),ROLES,lo,hi)['capture_qualification'],'INCONCLUSIVE')
    def test_missing_or_impossible_actual_clock_rejected(self):
        run,*_=serial_fixture()
        for update in ({'end_mono_ns':None},{'end_mono_ns':run['start_mono_ns']},
                       {'end_mono_ns':run['drain_deadline_mono_ns']+1},{'end_mono_ns':float(run['end_mono_ns'])}):
            with self.subTest(update=update),self.assertRaises(new.InvalidEvidence):new.observation_interval({**run,**update},'serial')
    def test_complete24_counters_actual_clock_and_all_serial_rates_remain_null(self):
        run,events,known,outputs=serial_fixture();before=copy.deepcopy(run)
        j=new.journal_account(run,events,known,outputs,'serial')
        self.assertTrue(j['calibration_outcome_eligible']);self.assertEqual(run,before)
        for row in j['windows'].values():
            self.assertAlmostEqual(row['seconds'],17.358512436)
            self.assertEqual(row['SSE_success_DONE_count'],24)
            self.assertIsNone(row['SSE_success_DONE_rps']);self.assertIsNone(row['SSE_protocol_DONE_rps'])
        self.assertEqual(run['duration_s'],120)
        self.assertEqual(run['admission_cutoff_mono_ns']-run['start_mono_ns'],120*NS)
        self.assertEqual(run['drain_deadline_mono_ns']-run['admission_cutoff_mono_ns'],30*NS)
    def test_23_of24_cannot_become_fit_eligible(self):
        args=serial_fixture(23);j=new.journal_account(*args,'serial')
        self.assertFalse(j['calibration_outcome_eligible'])
        self.assertEqual(j['counts']['reserved_unoffered_tail'],1)
        self.assertEqual(j['counts']['actual_offered'],23)
    def test_overlapping_serial_requests_still_rejected(self):
        run,events,known,outputs=serial_fixture()
        first=next(x for x in events if x['event']=='result');first['done_mono_ns']+=NS
        with self.assertRaisesRegex(new.InvalidEvidence,'serial_requests_overlap'):new.journal_account(run,events,known,outputs,'serial')
    def test_backlog_and_heldout_intervals_keep_original_fixed_windows(self):
        for policy,duration,primary,phase in [('closed_loop',40,(5,35),'backlog'),('closed_loop',90,(15,75),'heldout'),('absolute_open_loop',120,(20,100),'heldout')]:
            run={'start_mono_ns':1000*NS,'end_mono_ns':(1000+duration+1)*NS,'admission_cutoff_mono_ns':(1000+duration)*NS,
                 'duration_s':duration,'primary_start_s':primary[0],'primary_end_s':primary[1],'arrival_policy':policy}
            self.assertEqual(new.observation_interval(run,phase),((1000+primary[0])*NS,(1000+primary[1])*NS))
    def test_nonserial_journal_resource_outputs_numerically_identical(self):
        a=parent.fixture();b=copy.deepcopy(a)
        j0=old.journal_account(*a[:4],'backlog');j1=new.journal_account(*b[:4],'backlog')
        r0=old.resource_account(a[0],j0,a[4],a[5],a[6],4,{})
        r1=new.resource_account(b[0],j1,b[4],b[5],b[6],4,{})
        self.assertEqual(j0,j1);self.assertEqual(r0,r1)
    def test_source_delta_does_not_change_other_contract_or_fit_eligibility(self):
        functions=lambda p:{n.name:n for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        a,b=functions(ROOT/'e2/reduce_profile.py'),functions(HERE/'reduce_profile.py')
        changed={name for name in a if ast.dump(a[name],include_attributes=False)!=ast.dump(b[name],include_attributes=False)}
        self.assertEqual(changed,{'journal_account','resource_account','analyze'})
        for target in ('fit_eligible','capture'):
            def assignments(fn):return [ast.dump(n,include_attributes=False) for n in ast.walk(fn) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==target for t in n.targets)]
            self.assertEqual(assignments(a['analyze']),assignments(b['analyze']))
        self.assertEqual(set(b)-set(a),{'observation_interval'})


if __name__=='__main__':unittest.main(verbosity=2)
