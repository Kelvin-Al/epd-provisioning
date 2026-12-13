"""Pure synthetic closed-loop and physical-batch fixtures; no live reads."""
import copy
import importlib.util
from pathlib import Path
import sys
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
spec=importlib.util.spec_from_file_location('e2_independent_replay',HERE/'replay_e2_raw.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
import batch_membership as b


def journal_fixture(output=8,reserved=4,offered=2,done_offset=21):
    schedule=[{'request_id':f'synthetic-{i}','entity_id':f'entity-{i}','index':i,'offset_ns':0,'payload_sha256':'a'*64} for i in range(reserved)]
    events=[]
    for index,item in enumerate(schedule):
        planned=20*10**9+index*10**6
        identity={**item,'planned_dispatch_mono_ns':planned}
        if index>=offered:
            events.append({**item,'event':'result','planned_dispatch_mono_ns':0,'status':'not_dispatched_deadline','SLO_goodput_eligible':False})
            continue
        first=planned+100*10**6;last=first+200*10**6;done=int(done_offset*10**9)+index*10**6
        last_event={'event':'final_last_content','request_id':item['request_id'],'record_seq':len(events)+5,
                    'time_ns':done,'sealed_at_ns':done,'last_content_mono_ns':last}
        events.extend([{**identity,'event':'offered'},
            {**identity,'event':'dispatch','actual_dispatch_mono_ns':planned+10**6,'executed_payload_sha256':'a'*64},
            {'event':'sse_first_content','request_id':item['request_id'],'time_ns':first},
            {'event':'sse_finish','request_id':item['request_id'],'finish_reason':'length'},
            {'event':'sse_usage','request_id':item['request_id'],'input_tokens':100,'output_tokens':output},last_event,
            {'event':'sse_done','request_id':item['request_id'],'time_ns':done},
            {**identity,'event':'result','status':'success','error':None,'http_status':200,
             'sse_done_mono_ns':done,'sse_done_marker':True,'done_mono_ns':done,
             'input_tokens':100,'output_tokens':output,'finish_reason':'length',
             'last_content_milestone':{'record_seq':last_event['record_seq'],'sha256':'pending'},
             'offered_ttft_ms':100.0,'ttft_ms':99.0,'tpot_ms':200.0/(output-1),'SLO_goodput_eligible':True}])
    for index,event in enumerate(events):event['record_seq']=index
    last_by_id={x['request_id']:x for x in events if x['event']=='final_last_content'}
    for event in events:
        if event['event']=='result' and event.get('status')=='success':
            last=last_by_id[event['request_id']]
            event['last_content_milestone']={'record_seq':last['record_seq'],'sha256':r.sha(r.encoded(last))}
    run={'start_mono_ns':0,'admission_cutoff_mono_ns':90*10**9,'drain_deadline_mono_ns':120*10**9,'end_mono_ns':91*10**9,
         'arrival_policy':'closed_loop','duration_s':90,'primary_start_s':15,'primary_end_s':75,'max_inflight':64,
         'planned_count':reserved,'offered_count':offered,'dispatch_count':offered,'terminal_count':reserved}
    return schedule,events,run


def batch_fixture(sizes=(2,1)):
    light=[];native=[];ids=[];at=20*10**9
    for index,size in enumerate(sizes):
        members=[{'request_id':f'synthetic-{index}-{j}','image_index':0,'mm_hash':f'synthetic-hash-{index}-{j}',
                  'actual_visual_tokens':1600 if j%2 else 7744,'modality':'image'} for j in range(size)]
        requests=[m['request_id'] for m in members];ids.extend(requests)
        fid=f'fixture-f{index}';batch=f'fixture-b{index}';a=at+index*10**6*10
        call={'event':'physical_forward','role':'encoder','instance':1,'forward_id':fid,'call_id':fid,'batch_id':batch,
              'resource_id':'worker:1','items':size,'members':members,'status':'completed','start_ns':a+10**6,'end_ns':a+5*10**6,'time_ns':a+5*10**6}
        worker={'event':'worker_span','role':'encoder','request_ids':requests,'batch_id':batch,'resource_id':'worker:1',
                'start_ns':a,'end_ns':a+6*10**6,'status':'completed'}
        light.extend([call,worker]);native.append({'stage':'worker','gpu_forwards':[{'forward_id':fid,'call_id':fid,
            'members':copy.deepcopy(members),'items':size,'gpu_ms':3.0}]})
    return light,native,dict(offered_ids=ids,strict_success_ids=ids,start_ns=0,cutoff_ns=90*10**9,
        primary_start_ns=15*10**9,primary_end_ns=75*10**9,capture_end_ns=120*10**9,maximum=4)


class ClientTests(unittest.TestCase):
    def test_reserved_tail_not_counted_as_offered_failure(self):
        result,_=r.replay_journal(*journal_fixture(),8)
        self.assertEqual(result['counts']['reserved_unoffered_tail'],2)
        self.assertEqual(result['counts']['actual_offered'],2)
        self.assertEqual(result['primary_offer_cohort']['offered_ID_denominator'],2)
        self.assertEqual(result['primary_offer_cohort']['SLO_good_fraction_all_offered_IDs'],1)
        self.assertTrue(result['client_capture_consistent'])

    def test_output8_and64_are_exact_usage_contracts(self):
        for output in (8,64):
            result,_=r.replay_journal(*journal_fixture(output=output),output)
            self.assertEqual(result['counts']['strict_fixed_output_success'],2)
        result,_=r.replay_journal(*journal_fixture(output=7),8)
        self.assertEqual(result['counts']['application_success'],2)
        self.assertEqual(result['counts']['strict_fixed_output_success'],0)

    def test_primary_DONE_upper_endpoint_is_exclusive(self):
        result,_=r.replay_journal(*journal_fixture(done_offset=75),8)
        self.assertEqual(result['completion_windows']['primary']['strict_fixed_output_SSE_DONE'],0)
        self.assertEqual(result['completion_windows']['full']['strict_fixed_output_SSE_DONE'],2)

    def test_drain_completions_remain_separate(self):
        result,_=r.replay_journal(*journal_fixture(done_offset=91),8)
        self.assertEqual(result['completion_windows']['drain']['strict_fixed_output_SSE_DONE'],2)
        self.assertEqual(result['completion_windows']['full']['strict_fixed_output_SSE_DONE'],0)

    def test_terminal_metric_does_not_override_raw_milestone(self):
        schedule,events,run=journal_fixture()
        next(e for e in events if e['event']=='result')['tpot_ms']=0
        result,_=r.replay_journal(schedule,events,run,8)
        self.assertIn('terminal_arithmetic_disagrees:tpot_ms',result['request_issue_counts'])

    def test_partial_missing_tail_terminal_not_silently_complete(self):
        schedule,events,run=journal_fixture();events.pop()
        result,_=r.replay_journal(schedule,events,run,8)
        self.assertFalse(result['client_capture_consistent'])
        self.assertIn('missing_terminal',result['request_issue_counts'])

    def test_type7_known_values_and_no_missing_imputed_zero(self):
        self.assertEqual(r.percentile([0,10],.9),9)
        self.assertEqual(r.distribution([None,10],2)['missing'],1)
        self.assertEqual(r.distribution([None,10],2)['P50'],10)

    def test_buffer_exhaustion_before_fixed_end_is_retained(self):
        schedule,events,run=journal_fixture(reserved=2);run['end_mono_ns']=50*10**9
        result,_=r.replay_journal(schedule,events,run,8)
        self.assertIn('reserved_buffer_exhausted_before_fixed_window_end',result['client_replay_issues'])


class BatchTests(unittest.TestCase):
    def test_real_membership_not_declared4_or_visual_tokens(self):
        result=b.analyze_batches(*batch_fixture()[:2],**batch_fixture()[2])
        self.assertEqual(result['full_prefix_call_size'],{'1':1,'2':1})
        self.assertEqual(result['logical_image_keys'],3)
        self.assertEqual(result['physical_item_sum'],3)
        self.assertTrue(result['B4_multirequest_demonstrated_in_primary'])
        self.assertEqual(result['source_capture_issues'],{})

    def test_B4_flag_alone_does_not_prove_actual_batching(self):
        light,native,args=batch_fixture((1,1))
        result=b.analyze_batches(light,native,**args)
        self.assertFalse(result['B4_multirequest_demonstrated_in_primary'])
        self.assertEqual(result['actual_max_batch_size'],1)

    def test_GPU_elapsed_once_per_call_divided_by_original_images(self):
        light,native,args=batch_fixture()
        result=b.analyze_batches(light,native,**args)
        self.assertEqual(result['CUDA_elapsed_sum_ms_once'],6)
        self.assertEqual(result['CUDA_elapsed_ms_per_encoded_image'],2)
        self.assertEqual(result['worker_X_ms_per_encoded_image'],4)
        self.assertEqual(result['X_minus_G_nonCUDA_residual_ms_per_encoded_image'],2)
        self.assertIn('not CPU thread busy',result['semantics'])

    def test_duplicate_forward_and_image_execution_are_flagged(self):
        light,native,args=batch_fixture();light.append(copy.deepcopy(light[0]))
        result=b.analyze_batches(light,native,**args)
        self.assertIn('duplicate_physical_call_id',result['source_capture_issues'])

    def test_wrong_native_membership_is_missing_not_zero_GPU(self):
        light,native,args=batch_fixture();native[0]['gpu_forwards'][0]['items']=4
        result=b.analyze_batches(light,native,**args)
        self.assertIsNone(result['CUDA_elapsed_sum_ms_once'])
        self.assertIn('native_physical_membership_or_elapsed_disagree',result['source_capture_issues'])

    def test_missing_capture_has_unknown_X_and_G(self):
        _,_,args=batch_fixture()
        result=b.analyze_batches([],[],**args)
        self.assertIsNone(result['worker_X_owned_union_ms_total'])
        self.assertIsNone(result['CUDA_elapsed_ms_per_encoded_image'])
        self.assertIn('strict_success_missing_completed_forward',result['source_capture_issues'])

    def test_per_resource_union_does_not_collapse_parallel_workers(self):
        self.assertEqual(b.union_ns([(0,10),(5,15)]),15)
        light,native,args=batch_fixture((1,1))
        light[2]['resource_id']='worker:2';light[3]['resource_id']='worker:2'
        light[2]['start_ns']=light[0]['start_ns'];light[2]['end_ns']=light[0]['end_ns']
        light[3]['start_ns']=light[1]['start_ns'];light[3]['end_ns']=light[1]['end_ns']
        result=b.analyze_batches(light,native,**args)
        self.assertEqual(result['worker_X_owned_union_ms_total'],12)

    def test_physical_mixed_phase_or_PD_vision_is_not_hidden(self):
        light,native,args=batch_fixture();light[0]['members'][0]['request_id']='synthetic-other-phase'
        result=b.analyze_batches(light,native,**args)
        self.assertIn('cross_phase_physical_members',result['source_capture_issues'])
        light,native,args=batch_fixture();light.append({**light[0],'role':'pd'})
        self.assertEqual(b.analyze_batches(light,native,**args)['PD_vision_calls_observed'],1)


if __name__=='__main__':unittest.main(verbosity=2)
