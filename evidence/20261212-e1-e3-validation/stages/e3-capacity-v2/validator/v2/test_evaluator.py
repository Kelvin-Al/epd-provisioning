"""Synthetic only. No real result, network, model or transport reads."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import core
import evaluator as e

NS=10**9
PLAN={'schema_version':1,'orders':['R1','R2'],'outputs':[64,192],'duration_s':120,'primary_seconds':[30,120],
      'combined_drain_s':180,'SLO':{'ttft_ms':2000,'tpot_ms':50},'pd_max_num_seqs':128}


def fixture(mode='slo',offsets=(30,60,119),offered=None,done_offsets=None,limit=832):
    plan=copy.deepcopy(PLAN);start=10*NS;events=[];schedule=[];offered=len(offsets) if offered is None else offered
    for i,offset in enumerate(offsets):
        s={'request_id':f'sel4-synthetic-{i:06d}','entity_id':'synthetic-image','index':i,'offset_ns':int(offset*NS),'payload_sha256':'a'*64}
        schedule.append(s)
        def log(kind,fields):
            row={'record_seq':len(events),'event':kind,**fields};events.append(row);return row
        planned=start+int(offset*NS)
        request={**s,'expected_output_tokens':64}
        if i>=offered:
            log('result',{**request,'status':'not_dispatched_deadline','error':'not_dispatched_deadline','planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':None,'done_mono_ns':start+122*NS,'SLO_goodput_eligible':False})
            continue
        log('offered',{**request,'planned_dispatch_mono_ns':planned,'observed_offer_mono_ns':planned,'inflight_at_offer':0})
        actual=planned+10**6;first=actual+10**6;last=first+63*10**6
        done=start+int((done_offsets[i] if done_offsets else offset+.1)*NS)
        log('dispatch',{**request,'planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':actual,'executed_payload_sha256':'a'*64})
        log('sse_first_content',{'request_id':s['request_id'],'time_ns':first})
        log('sse_finish',{'request_id':s['request_id'],'time_ns':last,'finish_reason':'length'})
        log('sse_usage',{'request_id':s['request_id'],'time_ns':last,'input_tokens':99,'output_tokens':64})
        end=log('final_last_content',{'request_id':s['request_id'],'time_ns':done,'sealed_at_ns':done,'last_content_mono_ns':last,'content_chunk_count':2,'text_sha256':'b'*64,'text_utf8_bytes':7})
        fingerprint={'record_seq':end['record_seq'],'sha256':core.digest(core.encode(end))}
        log('sse_done',{'request_id':s['request_id'],'time_ns':done})
        log('result',{**request,'planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':actual,'status':'success','error':None,'http_status':200,
              'done_mono_ns':done,'sse_done_mono_ns':done,'stream_end_mono_ns':done+1,'sse_done_marker':True,'last_content_milestone':fingerprint,
              'finish_reason':'length','input_tokens':99,'output_tokens':64,'offered_ttft_ms':2.,'ttft_ms':1.,'tpot_ms':1.,'SLO_goodput_eligible':True})
    run={'start_mono_ns':start,'admission_cutoff_mono_ns':start+120*NS,'drain_deadline_mono_ns':start+300*NS,
         'end_mono_ns':start+121*NS,'duration_s':120,'primary_start_s':30,'primary_end_s':120,'status':'completed','worker_exception_types':[],
         'arrival_policy':'closed_loop' if mode=='capacity' else 'absolute_open_loop','max_inflight':limit,'phase':mode,
         'planned_count':len(schedule),'offered_count':offered,'dispatch_count':offered,'terminal_count':len(schedule)}
    cell={'mode':mode,'output_tokens':64,'expected_max_inflight':limit}
    return run,events,schedule,cell,plan


def recalc_last(events):
    for x in events:
        if x['event']=='result' and x.get('last_content_milestone'):
            last=events[x['last_content_milestone']['record_seq']]
            x['last_content_milestone']['sha256']=core.digest(core.encode(last))


class Accounting(unittest.TestCase):
    def test_valid_open_and_subwindows(self):
        out,rows=core.replay(*fixture())
        self.assertTrue(out['client_capture_complete']);self.assertEqual(out['primary_offer_cohort']['denominator'],3)
        self.assertEqual([out['completion_windows'][k]['strict_SSE_DONE_count'] for k in ('primary_30_60','primary_60_90','primary_90_120')],[1,1,1])
        self.assertEqual(out['primary_offer_cohort']['good_response_fraction'],1)
    def test_capacity_target_above_old_C128_legal_and_tail_separate(self):
        out,_=core.replay(*fixture('capacity',offered=2,limit=832))
        self.assertTrue(out['client_capture_complete']);self.assertEqual(out['counts']['reserved_unoffered_tail'],1)
        self.assertEqual(out['counts']['actual_offered'],2)
    def test_bank_exhaustion_even_long_drain(self):
        f=fixture('capacity');f[0]['end_mono_ns']=f[0]['start_mono_ns']+200*NS
        out,_=core.replay(*f);self.assertFalse(out['client_capture_complete'])
        self.assertIn('reserved_capacity_schedule_exhausted',out['capture_issues'])
    def test_unoffered_open_in_denominator_not_imputed(self):
        out,_=core.replay(*fixture(offered=2))
        self.assertEqual(out['primary_offer_cohort']['denominator'],3);self.assertAlmostEqual(out['primary_offer_cohort']['good_response_fraction'],2/3)
        self.assertFalse(out['client_capture_complete'])
    def test_DONE_at_right_boundary_is_drain_cohort_still_good(self):
        out,_=core.replay(*fixture(offsets=(119,),done_offsets=(120,)))
        self.assertEqual(out['completion_windows']['primary']['strict_SSE_DONE_count'],0)
        self.assertEqual(out['completion_windows']['drain']['strict_SSE_DONE_count'],1)
        self.assertEqual(out['primary_offer_cohort']['good_responses'],1)
    def test_DONE_excludes_EOF_tail(self):
        f=fixture(offsets=(30,))
        result=f[1][-1];result['stream_end_mono_ns']+=30*NS
        out,_=core.replay(*f);self.assertEqual(out['completion_windows']['primary']['strict_SSE_DONE_count'],1)
        self.assertTrue(out['client_capture_complete'])
    def test_missing_DONE_cannot_trust_terminal(self):
        f=fixture(offsets=(30,));f[1][6]['event']='untrusted_not_DONE'
        out,_=core.replay(*f);self.assertEqual(out['counts']['strict_fixed_output_success'],0);self.assertFalse(out['client_capture_complete'])
    def test_unknown_usage_and_fixed_generation_deviation(self):
        for value in (None,63,True):
            f=fixture(offsets=(30,));usage=next(x for x in f[1] if x['event']=='sse_usage');usage['output_tokens']=value
            out,_=core.replay(*f);self.assertFalse(out['client_capture_complete']);self.assertEqual(out['counts']['strict_fixed_output_success'],0)
    def test_last_milestone_fingerprint_rejects_rehashed_summary_only(self):
        f=fixture(offsets=(30,));next(x for x in f[1] if x['event']=='final_last_content')['last_content_mono_ns']-=100
        out,_=core.replay(*f);self.assertIn('last_content_fingerprint_changed',out['request_issue_counts'])
    def test_planned_clock_includes_client_lag(self):
        f=fixture(offsets=(30,));f[1][0]['planned_dispatch_mono_ns']-=3*NS
        out,_=core.replay(*f);self.assertFalse(out['client_capture_complete'])
    def test_type7_and_missing(self):
        d=core.describe([1,2,10,None],4);self.assertEqual(d['p50'],2);self.assertEqual(d['p90'],8.4);self.assertEqual(d['unobserved_n'],1)
    def test_inflight_integral_known_answer(self):
        v=core.inflight([(0,4),(2,6),(6,8)],0,10,2)
        self.assertEqual(v['maximum'],2);self.assertEqual(v['time_weighted_mean'],1);self.assertEqual(v['time_fraction_at_or_above_manifest_limit'],.2)
    def test_typed_malformed_timestamp_no_success(self):
        f=fixture(offsets=(30,));next(x for x in f[1] if x['event']=='sse_first_content')['time_ns']=True
        out,_=core.replay(*f);self.assertFalse(out['client_capture_complete'])
    def test_queue_PD_active128_not_client256(self):
        rows=[{'role':'pd','instance':1,'start_ns':t,'end_ns':t+1,'metrics':['vllm:num_requests_running 128','vllm:num_requests_waiting 128','vllm:num_preemptions_total 0']} for t in (0,12,20,32)]
        out=core.queue_metrics(rows,10,30,128)['pd-1']
        self.assertTrue(out['before_bracket'] and out['after_bracket']);self.assertEqual(out['running_at_declared_PD_max_samples'],2)
        self.assertEqual(out['waiting']['mean'],128)


def matrix():
    p=copy.deepcopy(PLAN);p['cells']=[]
    for order in p['orders']:
        for layout,(_,pd) in e.LAYOUTS.items():
            for tok in p['outputs']:
                for mode in ('capacity','slo'):
                    dep=f'E3/heldout/{order}/{layout}';label=f'o{tok}-{mode}'
                    p['cells'].append({'order':order,'layout':layout,'output_tokens':tok,'mode':mode,'deployment_relative':dep,'run_relative':dep+'/'+label+'/service',
                      'manifest_relative':f'v2/{order}/{layout}/{label}/manifest.json','input_root_relative':'runtime_inputs','expected_max_inflight':256*pd+64 if mode=='capacity' else 17})
    return p


class Contract(unittest.TestCase):
    def test_local_seal_no_live_ACK_job_and_hash_bound(self):
        hashes={'forecast_sha256':'a'*64,'runtime_input_inventory_sha256':'b'*64,'forecast_marker_sha256':'c'*64,'inputs_marker_sha256':'d'*64,'source_freeze_sha256':'e'*64,'plan_sha256':'1'*64}
        seal={'schema_version':1,'kind':'cluster_local_before_heldout','source_freeze_commit':'f'*40,'job_id':123,'heldout_deployments_started':0,
              'public_acknowledgement':False,'sealed_mono_ns':300,'sealed_utc':'2026-12-13T00:00:00Z',**hashes}
        self.assertEqual(e.check_seal(seal,{'job_id':123},{'frozen_mono_ns':100},{'frozen_mono_ns':200},'f'*40,hashes),300)
        for key,value in [('job_id',124),('forecast_sha256','0'*64),('source_freeze_sha256','0'*64),('plan_sha256','0'*64),('public_acknowledgement',True),('sealed_mono_ns',200),('heldout_deployments_started',1)]:
            bad={**seal,key:value}
            with self.assertRaises(ValueError):e.check_seal(bad,{'job_id':123},{'frozen_mono_ns':100},{'frozen_mono_ns':200},'f'*40,hashes)
    def test_24_cell_contract_and_limits(self):
        self.assertEqual(len(e.validate_plan(matrix())['cells']),24)
        p=matrix();p['cells'][0]['expected_max_inflight']=128
        with self.assertRaises(ValueError):e.validate_plan(p)
    def test_old_clock_or_duplicate_phase_rejected(self):
        for modify in (lambda p:p.update(duration_s=300),lambda p:p['cells'].__setitem__(0,p['cells'][1])):
            p=matrix();modify(p)
            with self.assertRaises(ValueError):e.validate_plan(p)
    def test_no_path_escape_or_nonfinite_or_duplicate_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            for value in ('../escape','C:/private/file','a\\b','/outside'):
                with self.assertRaises(ValueError):e.relative(Path(tmp),value)
        for raw in (b'{"a":1,"a":2}',b'{"a":1e999}',b'{"a":NaN}'):
            with self.assertRaises(ValueError):e.document(raw)
    def test_three_complete_cells_required_zero_oracle_no_ratio(self):
        forecasts={64:{'methods':{'full_lane':{'conditional_hybrid':{'status':'conditional_hybrid_prediction','recommended_split':'2:2'}}}}}
        rows=[{'order':'R1','output_tokens':64,'mode':'slo','layout':layout,'qualified_for_comparison':True,'accounting':{'primary_offer_cohort':{'good_response_fraction':0}}} for layout in e.LAYOUTS]
        out=e.group_rows(rows,forecasts)[0];self.assertTrue(out['complete_three_layout_oracle']);self.assertIsNone(out['methods']['full_lane']['oracle_regret_relative'])
        rows[0]['qualified_for_comparison']=False
        out=e.group_rows(rows,forecasts)[0];self.assertFalse(out['complete_three_layout_oracle']);self.assertIsNone(out['oracle_value'])
    def test_ties_and_ABSTAIN_never_impute_selection(self):
        f={64:{'methods':{'full_lane':{'conditional_hybrid':{'status':'ABSTAIN','recommended_split':None}}}}}
        rows=[{'order':'R1','output_tokens':64,'mode':'capacity','layout':l,'qualified_for_comparison':True,'accounting':{'completion_windows':{'primary':{'strict_SSE_DONE_rps':7}}}} for l in e.LAYOUTS]
        out=e.group_rows(rows,f)[0];self.assertEqual(len(out['oracle_tied_layouts']),3);self.assertIsNone(out['methods']['full_lane']['observed_target'])
    def test_finite_reference_gaps_capacity_only_no_zero_denominator(self):
        forecast={64:{'methods':{'full_lane':{'conditional_hybrid':{'scores':[{'split':'1:3','conditional_response_reference_rps':10}]}}}}}
        rows=[{'output_tokens':64,'mode':mode,'layout':'1e3pd','qualified_for_comparison':True,'accounting':{'completion_windows':{'primary':{'strict_SSE_DONE_rps':value}}}} for mode,value in [('capacity',8),('capacity',0),('slo',8)]]
        result=e.prediction_comparison(rows,forecast);self.assertEqual(result['full_lane']['qualified_positive_observed_cells'],1)
        self.assertEqual(result['full_lane']['mean_absolute_percentage_error'],25)
        self.assertIsNone(rows[1]['frozen_capacity_references']['full_lane']['qualified_relative_gap'])
        self.assertIsNone(rows[2]['frozen_capacity_references']['full_lane']['raw_relative_gap'])
    def test_missing_DEP_explicit_NOT_RUN(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);code=root/'code';code.mkdir();r=e.Reader(root,code);c=matrix()['cells'][0]
            row=e.evaluate_cell(r,c,PLAN,{64:1,192:1});self.assertEqual(row['observation_status'],'NOT_RUN')
    def test_PD_startup_dummy_separate_serving_unknown_and_real_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'code').mkdir();trace=root/'dep/traces/pd-1';trace.mkdir(parents=True);path=trace/'a.jsonl'
            role={'role':'pd','instance':1,'config_sha256':'a'*64,'mode':'off','native_profile_enabled':False}
            ready={'event':'runtime_ready',**role,'time_ns':10,'hook_source_sha256':'b'*64}
            dummy={'event':'physical_forward',**role,'time_ns':11,'members':None,'request_ids':[]}
            for mutation,good in [({},True),({'time_ns':20},False),({'time_ns':None},False),({'members':[{'request_id':'synthetic'}]},False)]:
                path.write_bytes(core.encode(ready)+b'\n'+core.encode({**dummy,**mutation})+b'\n')
                r=e.Reader(root,root/'code');out=e.native_capture(r,'dep',{'roles':[role]},[],'b'*64,20)
                self.assertEqual(out['light_capture_complete'],good)
                self.assertEqual(out['PD_startup_dummy_forwards_before_ready'],int(good))
    def test_empty_drain_stale_and_late_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);code=root/'code';code.mkdir();r=e.Reader(root,code);p=root/'d.json'
            obs=[{'time_ns':t,'queues_zero':True,'light':{'complete':True},'proxy':{'complete':True},'observed_before_deadline':True} for t in (140,150)]
            p.write_bytes(core.encode({'complete':True,'observations':obs}));run={'end_mono_ns':130,'drain_deadline_mono_ns':160}
            self.assertTrue(e.empty_drain(r,p,run,170)['complete'])
            r=e.Reader(root,code);run['end_mono_ns']=145
            with self.assertRaises(ValueError):e.empty_drain(r,p,run,170)


if __name__=='__main__':unittest.main()
