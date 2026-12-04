"""Read only closed calibration/profile/freeze paths; never main/S2/R4 outcomes."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

W=('frontend_png_o8','decoder_jpeg_o64');CONFIGS=('e1m1','e1m4','e2m1','e2m4')
CANDIDATE='7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a'
ALL='b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991'


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b''):h.update(block)
    return h.hexdigest()


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def good(result,expected):
    if result.get('status')!='success' or result.get('sse_done_marker') is not True or result.get('finish_reason') not in ('stop','length'):return False
    first,last,count,prompt,planned=(result.get(k) for k in ('first_token_mono_ns','last_token_mono_ns','output_tokens','input_tokens','planned_dispatch_mono_ns'))
    return all(type(x) is int for x in (first,last,count,prompt,planned)) and count==expected and count>1 and last>=first and (first-planned)/1e6<=2000 and (last-first)/1e6/(count-1)<=50


class Audit:
    def __init__(self,r2,r3):self.roots={'R2':Path(r2),'R3':Path(r3)};self.sources={}
    def path(self,tag,label):
        assert label and not Path(label).is_absolute() and '..' not in Path(label).parts
        path=self.roots[tag]/label;self.sources[tag+'/'+label]=sha(path);return path
    def load(self,tag,label):return json.loads(self.path(tag,label).read_bytes())
    def lines(self,tag,label):
        with self.path(tag,label).open('rb') as stream:
            for line in stream:
                if line.strip():yield json.loads(line)
    def phase(self,tag,dep,phase,manifest_name,w):
        run_label=dep+'/'+phase+'/run.json';run=self.load(tag,run_label);manifest_label=f'prepared-v2/profiles/{w}/{manifest_name}/manifest.json';manifest=self.load(tag,manifest_label)
        entities_label='prepared-v2/'+manifest['entities_file'];entities=list(self.lines(tag,entities_label));expected={e['entity_id']:e['generation']['max_tokens'] for e in entities}
        schedule_label='prepared-v2/'+manifest['schedule_file'];schedule=list(self.lines(tag,schedule_label));start=run['start_mono_ns'];seconds=manifest['duration_s'];cutoff=start+int(seconds*1e9)
        kinds=Counter();outcomes=Counter();offered_status=Counter();offered=set();dispatch=set();terminal=set();done=set();done_window=set();success=success_window=good_window=good_cohort=deviant=disagree=0
        for event in self.lines(tag,dep+'/'+phase+'/events.jsonl'):
            kind=event.get('event');kinds[kind]+=1;rid=event.get('request_id')
            if kind=='offered':offered.add(rid)
            elif kind=='dispatch':dispatch.add(rid)
            elif kind=='sse_done':
                done.add(rid)
                if start<=event['time_ns']<cutoff:done_window.add(rid)
            elif kind=='result':
                terminal.add(rid);status=event.get('status');outcomes[status]+=1
                if rid in offered:offered_status[status]+=1
                is_good=good(event,expected.get(event.get('entity_id')));good_cohort+=is_good;disagree+=event.get('SLO_goodput_eligible') is not is_good
                if status=='success':
                    success+=1;deviant+=event.get('output_tokens')!=expected.get(event.get('entity_id'))
                    if type(event.get('done_mono_ns')) is int and start<=event['done_mono_ns']<cutoff:success_window+=1;good_window+=is_good
        result={'capture':tag,'deployment':dep,'phase':run['phase'],'load_id':run['load_id'],'arrival_policy':run['arrival_policy'],'client_status':run['status'],
                'duration_s':seconds,'primary_interval_s':[run['primary_start_s'],run['primary_end_s']],'completion_denominator_s':seconds,'client_wall_including_drain_s':(run['end_mono_ns']-start)/1e9,'drain_s':run['drain_s'],
                'nominal_offered_rate_rps':manifest['rate_rps'],'realized_planned_rate_rps':len(schedule)/seconds if manifest['arrival_policy']=='absolute_open_loop' else None,'max_inflight':run['max_inflight'],
                'calibration_entities':len(entities),'distinct_scheduled_entities':len({x['entity_id'] for x in schedule}),'schedule_rows':len(schedule),'run_counts':{k:run.get(k) for k in ('planned_count','offered_count','dispatch_count','terminal_count','unoffered_tail_count','offered_denominator')},
                'event_counts':dict(kinds),'distinct_offered':len(offered),'distinct_dispatched':len(dispatch),'distinct_terminal':len(terminal),'terminal_status_counts_including_reserved_tail':dict(outcomes),'offered_terminal_status_counts':dict(offered_status),
                'SSE_DONE_after_drain_cohort':len(done),'SSE_DONE_in_fixed_window':len(done_window),'successful_terminals_after_drain':success,'success_completion_in_fixed_window':success_window,'strict_good_completion_in_fixed_window':good_window,'strict_good_after_drain_cohort':good_cohort,'successful_done_after_window':success-success_window,
                'strict_goodput_rps':good_window/seconds,'SSE_success_rps':success_window/seconds,'strict_generation_deviations_successful':deviant,'recorded_good_eligibility_disagreements':disagree,
                'entity_file_sha256':self.sources[tag+'/'+entities_label],'schedule_sha256':self.sources[tag+'/'+schedule_label],'schedule_entity_payload_sequence_sha256':digest([{k:x[k] for k in ('index','entity_id','payload_sha256')} for x in schedule]),'manifest_sha256':self.sources[tag+'/'+manifest_label],
                'run_source_identity_matches_actual_metadata':run['source_sha256'].get('manifest')==self.sources[tag+'/'+manifest_label] and run['source_sha256'].get('entities')==self.sources[tag+'/'+entities_label] and run['source_sha256'].get('schedule')==self.sources[tag+'/'+schedule_label],
                'manifest_hashes_match_actual_metadata':manifest['entities_sha256']==self.sources[tag+'/'+entities_label] and manifest['schedule_sha256']==self.sources[tag+'/'+schedule_label],
                'run_event_counts_match':run['planned_count']==len(schedule) and run['offered_count']==len(offered) and run['dispatch_count']==len(dispatch) and run['terminal_count']==kinds['result'],
                'SLO':manifest['slo'],'source_sha256':{k:run['source_sha256'][k] for k in ('client','wire')}}
        if phase in ('open-low','open-high'):
            report=self.load(tag,dep+'/'+phase+'-audit.json');result['original_audit_qualification_retained']={k:report.get(k) for k in ('audit_verdict','qualified','capture_complete')};result['recorded_audit_window_matches_recount']=all(report['windows'][key]['SSE_goodput_count']==good_window and report['windows'][key]['SSE_success_count']==success_window and report['windows'][key]['seconds']==seconds and report['windows'][key]['interval_s']==[0,seconds] for key in ('primary','full'))
        return result
    def pool(self,tag,dep,cap):
        status=self.load(tag,dep+'/status.json');q=self.load(tag,dep+'/source-qualification.json')
        return {'capture':tag,'deployment':dep,'declared_inclusive_cap_s':cap,'actual_pool_wall_s':(status['finished_mono_ns']-status['started_mono_ns'])/1e9,'original_execution':status['execution'],'mode':status['mode'],'role_modes':status['role_modes'],'runtime_qualification_sha256':q.get('runtime_qualification_sha256'),'source_qualification_sha256':self.sources[tag+'/'+dep+'/source-qualification.json'],'role_count':len(q['roles']),'qualified_role_modes':dict(Counter(row['mode'] for row in q['roles']))}
    def run(self):
        frozen=self.load('R3','results/all-methods-freeze.json');candidate=self.load('R2','results/candidate-freeze.json');assert self.sources['R3/results/all-methods-freeze.json']==ALL and self.sources['R2/results/candidate-freeze.json']==CANDIDATE
        rule=self.load('R3','code/predictor/rules-v1.json');policy=self.load('R3','code/plan/campaign-policy.json')
        for tag in ('R2','R3'):
            for label in ('code/predictor/predict.py','code/predictor/reduce_empirical.py','code/predictor/reduce_common.py','code/inputs/arrival_windows.py','code/harness/driver.py','code/harness/client_v2.py','code/validator/selection_audit_v2.py'):
                self.path(tag,label)
        index=self.load('R3','results/empirical-index.json');rows=[];pools=[];backlogs=[];reuse=[];comparisons=[]
        for w in W:
            common=f'results/profiles/{w}/common';b=common+'/B'
            for part,cap in (('A',570),('B',390)):pools.append(self.pool('R2',common+'/'+part,cap))
            baseline=self.phase('R2',b,'profile_backlog','backlog',w);rate=self.load('R2',b+'/profile_backlog/rate.json');baseline['rate_file_fixed_reference_rps']=rate['workloads'][w]['common_cold_baseline_sse_rps'];baseline['rate_file_matches_fixed_success_count']=rate['success_completion_count']==baseline['success_completion_in_fixed_window'] and rate['fixed_seconds']==20 and rate['actual_dispatch_count']==baseline['distinct_dispatched'];backlogs.append(baseline)
            old={p.relative_to(self.roots['R2']/b).as_posix():sha(p) for p in (self.roots['R2']/b).rglob('*') if p.is_file()};new={p.relative_to(self.roots['R3']/b).as_posix():sha(p) for p in (self.roots['R3']/b).rglob('*') if p.is_file()};reuse.append({'workload_id':w,'relative_baseline':b,'leaves':len(old),'all_R2_R3_commonB_leaves_identical':old==new,'commonB_tree_inventory_sha256':digest(old)})
            for config in CONFIGS:
                tag='R2' if config=='e1m1' else 'R3';dep=b if config=='e1m1' else f'results/profiles/{w}/empirical/{config}'
                if config!='e1m1':pools.append(self.pool(tag,dep,300))
                profile_entry=next(x for x in index['profiles'] if x['workload_id']==w and x['config_id']==config);profile=self.load('R3',profile_entry['file']);assert self.sources['R3/'+profile_entry['file']]==profile_entry['sha256']
                windows=[self.phase(tag,dep,'open-'+level,'open-'+level,w) for level in ('low','high')]
                score=next(x for x in frozen['workloads'] if x['workload_id']==w);frozen_row=next(x for x in score['ranking'] if x['config_id']==config)
                rows.append({'workload_id':w,'config_id':config,'data_origin':'R2 common B reused unchanged in R3' if config=='e1m1' else 'R3 new other-configuration empirical deployment','profile_sha256':profile_entry['sha256'],'original_profile_qualified_retained':profile['qualified'],'original_frozen_score_rps':frozen_row['mean_two_load_fixed_window_SLO_goodput_rps'],'original_frozen_recommended_config':score['recommended_config'],
                    'count_derived_mean_matches_immutable_score':math.isclose(sum(x['strict_good_completion_in_fixed_window'] for x in windows)/60,frozen_row['mean_two_load_fixed_window_SLO_goodput_rps'],abs_tol=1e-12),'recorded_reducer_windows_match_recount':all(next(p for p in profile['windows'] if p['load_id']==x['load_id'])['SLO_good_completion_count']==x['strict_good_completion_in_fixed_window'] and next(p for p in profile['windows'] if p['load_id']==x['load_id'])['SSE_success_completion_count']==x['success_completion_in_fixed_window'] for x in windows),'windows':windows})
            selected=[row for row in rows if row['workload_id']==w];comparisons.append({'workload_id':w,'same_per_load_nominal_rate':all(len({row['windows'][li]['nominal_offered_rate_rps'] for row in selected})==1 for li in (0,1)),'same_per_load_manifest_schedule_entity_hashes':all(len({tuple(row['windows'][li][key] for key in ('manifest_sha256','schedule_sha256','entity_file_sha256','schedule_entity_payload_sequence_sha256')) for row in selected})==1 for li in (0,1)),'all_open_duration30_primary_full0_30':all(x['duration_s']==30 and x['primary_interval_s']==[0,30] and x['arrival_policy']=='absolute_open_loop' and x['max_inflight']==256 for row in selected for x in row['windows']),'all_scored_deployments_allheavyoff':all(x['mode']=='off' and x['role_modes']=={'encoder':'off','pd':'off'} and x['qualified_role_modes']=={'off':4} for x in pools if x['deployment'].startswith(f'results/profiles/{w}/') and not x['deployment'].endswith('/common/A')),'rates_rps':[selected[0]['windows'][li]['nominal_offered_rate_rps'] for li in (0,1)],'common_backlog_reference_rps':baseline['rate_file_fixed_reference_rps'],'realized_offered_cohort_ceiling_mean_rps':sum(x['schedule_rows'] for x in selected[0]['windows'])/60,'interpretation':'Common fixed loads determined by baseline20s SSE completion reference; no configuration-specific rate sweep or maximum-capacity search.'})
        runtime=[{'capture':tag,**{key:self.load(tag,'qualification/preflight/runtime.json').get(key) for key in ('model_revision','sif_sha256','runtime_manifest_sha256','code_manifest_sha256')}} for tag in ('R2','R3')]
        actual_common=sum(x['actual_pool_wall_s'] for x in pools if '/common/' in x['deployment']);actual_extra=sum(x['actual_pool_wall_s'] for x in pools if '/empirical/' in x['deployment'])
        return {'schema_version':1,'kind':'retrospective_calibration_probe_fairness_scope_audit','scientific_campaign_verdict':'INCONCLUSIVE','scope':'Closed R2 common calibration and closed R3 all-methods calibration/freeze only; no new fitting, recommendation changes, gates, main/S2/R4 outcome reads or experimental execution.','original_candidate_sha256':CANDIDATE,'original_all_methods_sha256':ALL,'original_freeze_generated_utc':frozen['generated_utc'],'configuration_comparisons':comparisons,'empirical_configuration_records':rows,'common_B_finite_backlog_records':backlogs,'baseline_reuse':reuse,'runtime_fingerprints':runtime,'calibration_pool_wall_records':pools,
                'budget_scope':{'frozen_shared_capture_budget':rule['shared_capture_budget'],'frozen_profile_policy':policy['profiles'],'declared_common_total_s':1920,'declared_other_empirical_total_s':1800,'declared_serialization_total_s':120,'declared_global_profile_total_s':3840,'full_shared_common_plus_three_extra_empirical_caps_each_workload_s':1860,'common_pool_caps_each_workload_s':960,'per_method_cap_each_workload_s':1920,'actual_common_pool_wall_s':actual_common,'actual_other_empirical_pool_wall_s':actual_extra,'actual_unique_pool_wall_total_s':actual_common+actual_extra,'actual_pool_sum_excludes':'Offline reducers/auditor/freeze serialization, inter-phase idle/review wait, preflight/postflight and failed earlier allocations; this is not total reservedGPU cost or a standalone method cost measurement.'},
                'interpretation':{'permitted_empirical_name':'Four-configuration calibration-only short open-loop strict-SLO goodput search at two common baseline-derived offered loads;60s useful open-window completion observation per configuration, one deployment per configuration.','not_supported_names':['best possible empirical baseline','per-configuration saturation or stationary capacity oracle','equal actual standalone cost or information budget across methods','replicated randomized contemporaneous calibration capacity comparison'],
                    'common_backlog_vs_open':'Backlog is finite20s closed-loop C32 using only the actually offered prefix of8192 reserved rows; success completions/20 set rates, not strict-SLO goodput and not8192 offered failures. Empirical probes are frozen Poisson absolute arrivals over30s, maxinflight256, strict-SLO DONE completions/30, two rates equally weighted; after-window drain cohort completions excluded from the score.',
                    'comparison_boundary':'Per-configuration open arrival/payload/window definitions are matched, but e1m1 is the earlier reused R2 deployment, other configurations newly run in R3; baseline B uniquely ran the20s backlog after warm and before its open probes, while the six new empirical deployments ran warm then low/high open probes without that backlog preconditioning. This is disclosed shared capture/reuse, not a fresh randomized all-four concurrent or repeated calibration block.',
                    'method_information_and_cost_boundary':'Components/classic/X scores use common serial E demands plus C64 isolated cached-PD reference and action metadata (C32 PD is a sensitivity). Empirical scores use only four direct low/high open profiles; common-B20s SSE reference supplies shared offered loads. The candidate file is a provenance/input-identity dependency, not an empirical-score covariate. Common E/PD resources are not used to score empirical. All methods have a declared32min/workload cap; common16 plus three extra5min empirical caps is a31min shared-workflow upper envelope, not an empirical standalone consumed-cost measurement. Shared physical common capture is charged once; equal actual cost/information or standalone minimum cost was not measured.',
                    'finite_load_ceiling':'A finite offered schedule caps count-based SLO goodput. Near-offered scores cannot demonstrate saturation/headroom or distinguish arbitrarily higher capacities; one or a few fixed-window completions can change close rankings. No repeated-probe uncertainty or request-level replication claim is introduced.'},
                'authorship_limit':'This retrospective source/count audit author also authored upstream client/auditor/legacy utilities. It is not a fully independent scientific certification; original frozen qualifications/recommendations are retained.','source_sha256':self.sources}


def main():
    parser=argparse.ArgumentParser(__doc__)
    for key in ('candidate-root','all-methods-root','output'):parser.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args();assert not args.output.resolve().is_relative_to(args.candidate_root.resolve()) and not args.output.resolve().is_relative_to(args.all_methods_root.resolve());report=Audit(args.candidate_root,args.all_methods_root).run();report['audit_source_sha256']=sha(Path(__file__));args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8') as target:json.dump(report,target,indent=2,allow_nan=False);target.write('\n')
    print(json.dumps({'report_sha256':sha(args.output),'configuration_comparisons':report['configuration_comparisons'],'frozen_score_counts':[{k:row[k] for k in ('workload_id','config_id','original_frozen_score_rps','count_derived_mean_matches_immutable_score')} for row in report['empirical_configuration_records']]},indent=2))


if __name__=='__main__':main()
