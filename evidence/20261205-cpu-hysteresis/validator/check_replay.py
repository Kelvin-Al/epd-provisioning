"""Independent stdlib arithmetic/trace checker. Never import/execute the runner.

Only run against externally SHA-pinned inputs/source and closed local outputs.
PASS means model-output consistency, never real service/SLO/switching evidence.
"""
import argparse
import ast
import csv
import hashlib
import json
import math
from pathlib import Path
import random

SEEDS = list(range(5202601, 5202633))
FAMILIES = {
    'p4': ['boundary_forecast_jitter', 'persistent_state_changes', 'stable_forecasts',
           'low_arrival', 'misleading_forecasts', 'boundary_noise_002', 'boundary_noise_025'],
    'p8': ['boundary_forecast_stress', 'stable_forecasts', 'low_arrival',
           'misleading_forecasts', 'boundary_noise_002', 'boundary_noise_025'],
}
VERSION = 'independent-eq4-check-1.0.0'


def need(ok, message):
    if not ok:
        raise ValueError(message)


def real(value, label, positive=False):
    need(type(value) in (int,float) and math.isfinite(value), label+' nonfinite/not real')
    need(value>0 if positive else value>=0,label+' invalid sign')
    return float(value)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    path=Path(path).absolute()
    need(not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (path,*path.parents)), 'Aliased input/output')
    need(path.is_file(),'Missing regular input')
    return path.read_bytes()


def parse(raw):
    def pairs(rows):
        out={}
        for key,value in rows:
            need(key not in out,'Duplicate JSON key');out[key]=value
        return out
    def constant(_):
        raise ValueError('Nonfinite JSON constant')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=constant)


def relative(label):
    need(isinstance(label,str) and label and not label.startswith('/') and ':' not in label and '\\' not in label
         and all(x not in ('','..','.') for x in label.split('/')),'Unsafe relative evidence label')
    return label.split('/')


def agree(actual,expected,label):
    if type(expected) is float:
        need(type(actual) in (int,float) and math.isfinite(actual) and math.isclose(actual,expected,rel_tol=2e-12,abs_tol=1e-8),'Numeric mismatch: '+label)
    elif isinstance(expected,dict):
        need(isinstance(actual,dict) and set(actual)==set(expected),'Object schema mismatch: '+label)
        for key,value in expected.items():agree(actual[key],value,label+'/'+key)
    elif isinstance(expected,list):
        need(isinstance(actual,list) and len(actual)==len(expected),'List coverage mismatch: '+label)
        for i,(a,b) in enumerate(zip(actual,expected)):agree(a,b,label+'/'+str(i))
    else:
        need(type(actual) is type(expected) and actual==expected,'Exact mismatch: '+label)


def counts(config,N):
    parts=config.split(':');need(len(parts)==2 and all(x.isdecimal() and str(int(x))==x and int(x)>0 for x in parts),'Bad config')
    n,m=map(int,parts);need(n+m==N,'Wrong GPU count');return n,m


def forecast_rates(window,configs,N):
    arrival=real(window['lambda_pred'],'lambda_pred');r=real(window['r_pred'],'r_pred',True);p=real(window['mu_pd_pred'],'mu_pd_pred',True)
    stage_e=r*p;need(math.isfinite(stage_e),'Predicted stage overflow')
    capacities={}
    for config in configs:
        ne,npd=counts(config,N)
        capacities[config]=min(ne*stage_e,npd*p)
        need(math.isfinite(capacities[config]),'Predicted capacity overflow')
    return capacities,{config:min(arrival,value) for config,value in capacities.items()}


def independent_simulation(platform,windows,configs,initial,W,T):
    """Enumerate supported capacities; directly account stay/switch volumes."""
    W=real(W,'W',True);T=real(T,'T');need(initial in configs,'Unsupported initial')
    modes=['no_hysteresis','cost_amortized','fixed_initial']+['fixed_'+x for x in configs]
    all_rows=[];summaries={}
    for policy in modes:
        current=initial;rows=[]
        for index,window in enumerate(windows):
            old=current;caps,q=forecast_rates(window,configs,platform['gpu_count'])
            # Capacity candidate is chosen BEFORE useful-rate clipping.
            candidate=max(configs,key=lambda c:caps[c]);best=q[candidate]
            if policy.startswith('fixed_'):
                current=initial if policy=='fixed_initial' else policy[len('fixed_'):]
                reason='fixed_reference_same_initial_and_switch_cost'
            elif q[old]==best:
                reason='current_already_max_useful_rate'
            elif policy=='cost_amortized' and W<=T:
                reason='window_not_longer_than_decision_cost'
            elif policy=='no_hysteresis' or T==0:
                current=candidate;reason='strict_predicted_useful_rate_benefit'
            elif (W-T)*best>W*q[old]:
                current=candidate;reason='strict_amortized_forecast_benefit'
            else:
                reason='no_strict_amortized_forecast_benefit'
            state=platform['states'][window['actual_state']]
            lam=real(state['lambda_actual'],'actual lambda')
            new_response=real(state['response_rates'][current],'new observed response',True)
            old_response=real(state['response_rates'][old],'old observed response',True)
            switched=old!=current;charged=T if switched else 0.0
            available=max(W-charged,0.0);useful=min(lam,new_response)
            volume=available*useful;stay=W*min(lam,old_response)
            row={'window':index,'policy':policy,'old_config':old,'chosen_config':current,'switched':switched,
                 'actual_state':window['actual_state'],'lambda_actual':state['lambda_actual'],'response_actual':state['response_rates'][current],
                 **{key:window[key] for key in ['lambda_pred','r_pred','mu_pd_pred']},'W':W,'T_score':T,
                 'T_decision':T if policy=='cost_amortized' else 0.0,'reason':reason,
                 'predicted_current_useful_rate':q[old],'predicted_chosen_useful_rate':q[current],
                 'predicted_current_capacity':caps[old],'predicted_chosen_capacity':caps[current],
                 'predicted_best_candidate':candidate,'modeled_volume':volume,'window_local_downtime_s':min(W,T) if switched else 0.0,
                 'charged_switch_seconds':charged,'available_seconds':available,'actual_useful_rate':useful,
                 'actual_stay_volume':stay,'ex_post_nonbeneficial_switch':bool(switched and volume<=stay)}
            need(math.isfinite(volume) and math.isclose(W*useful-(min(W,charged)*useful),volume,rel_tol=2e-12,abs_tol=1e-8),'Net-volume decomposition')
            rows.append(row)
        all_rows.extend(rows)
        summaries[policy]={'switch_count':sum(1 for x in rows if x['switched']),
            'ex_post_nonbeneficial_switch_count':sum(1 for x in rows if x['ex_post_nonbeneficial_switch']),
            'charged_switch_seconds':math.fsum(x['charged_switch_seconds'] for x in rows),
            'window_local_downtime_s':math.fsum(x['window_local_downtime_s'] for x in rows),
            'net_modeled_volume':math.fsum(x['modeled_volume'] for x in rows),'window_count':len(windows),'initialcfg':initial}
    baseline=summaries['fixed_initial']['net_modeled_volume']
    for record in summaries.values():
        v=record['net_modeled_volume'];record['relative_to_fixed_initial']={'absolute_difference':v-baseline,
            'ratio':None if baseline==0 else v/baseline,'relative_difference':None if baseline==0 else (v-baseline)/baseline,
            'baseline_zero_ratio_undefined':baseline==0}
    fixed={c:summaries['fixed_'+c]['net_modeled_volume'] for c in configs};best=max(fixed.values())
    return {'policies':summaries,'best_supported_fixed_ex_post_reference':{'net_modeled_volume':best,
        'ties_in_fixed_order':[c for c in configs if fixed[c]==best],'all_pay_same_T_when_they_change_from_common_initial':True,
        'scope':'Fixed supported references only; not a physical/full-dynamic oracle.'}},all_rows


def trace_contract(platform,family,seed,states):
    """Independent reconstruction of the prespecified generator's 24 windows."""
    rng=random.Random(seed);out=[];default='cold' if platform=='p4' else 'reported_single'
    for index in range(24):
        state=('cold' if (index//6)%2==0 else 'mixed') if family=='persistent_state_changes' else ('low_'+default if family=='low_arrival' else default)
        ref=states[state];r=ref['r_ref'];pd=ref['muPD_ref'];arrival=ref['lambda_actual'];jitter=-0.01+0.02*rng.random()
        if family.startswith('boundary_'):
            amp=0.02 if family.endswith('_002') else (0.25 if family.endswith('_025') else 0.08)
            r=(2.0 if platform=='p4' else 2.5)+amp*(1 if index%2==0 else -1)+jitter
        elif family=='misleading_forecasts':
            if platform=='p4':r=states['mixed']['r_ref'];pd=states['mixed']['muPD_ref']
            else:r=1.8
            r+=jitter
        elif family=='low_arrival':r=(2.0 if platform=='p4' else 2.5)+0.08*(1 if index%2==0 else -1)+jitter
        else:r+=jitter
        out.append({'actual_state':state,'lambda_pred':arrival,'r_pred':r,'mu_pd_pred':pd})
    return out


def campaign_inputs(config,tables,traces):
    need(config['schema_version']==tables['schema_version']==traces['schema_version']==1,'Schema mismatch')
    need(config['kind']=='eq4_replay_config' and tables['kind']=='finite_response_tables' and traces['kind']=='frozen_eq4_traces','Kind mismatch')
    need(config['seeds']==SEEDS and config['windows_per_trace']==24 and config['W']==7200 and config['T']==450,'Frozen primary parameters differ')
    expected=[(p,f) for p,fs in FAMILIES.items() for f in fs]
    need([(x['platform'],x['family']) for x in config['expected_cases']]==expected,'Mandatory13 family coverage/order differs')
    platforms={x['platform']:{'gpu_count':x['gpu_count'],'states':{s['state']:s for s in x['states']}} for x in tables['platforms']}
    need(set(platforms)=={'p4','p8'} and len(tables['platforms'])==2,'Platform coverage')
    need(platforms['p4']['gpu_count']==4 and platforms['p8']['gpu_count']==8,'Platform counts')
    need(set(platforms['p4']['states'])=={'cold','mixed','low_cold'} and set(platforms['p8']['states'])=={'reported_single','low_reported_single'},'Actual/derived state inventory differs')
    for platform in platforms.values():
        for state in platform['states'].values():
            real(state['lambda_actual'],'actual lambda');real(state['r_ref'],'r reference',True);real(state['muPD_ref'],'PD reference',True)
            need(state['response_rates'],'Empty response table')
            for config_id,value in state['response_rates'].items():counts(config_id,platform['gpu_count']);real(value,'response',True)
    need(platforms['p4']['states']['cold']['lambda_actual']==34.27 and platforms['p4']['states']['mixed']['lambda_actual']==15.034
         and platforms['p8']['states']['reported_single']['lambda_actual']==103,'Nominal/assumed offered rates differ')
    for name,original,low in [('p4','cold','low_cold'),('p8','reported_single','low_reported_single')]:
        a=platforms[name]['states'][original];b=platforms[name]['states'][low]
        need(a['response_rates']==b['response_rates'] and b['lambda_actual']==0.5*min(a['response_rates'].values()),'Low-arrival upper-bound assumption differs')
    settings={};coverage={}
    for s in config['platforms']:
        name=s['platform'];need(name not in settings and name in platforms,'Duplicate/unknown setting')
        p=platforms[name];order=s['config_order'];need(len(order)==len(set(order)) and order,'Configuration order duplicate/empty')
        for c in order:counts(c,p['gpu_count'])
        all_sets=[set(x['response_rates']) for x in p['states'].values()];union=set.union(*all_sets);intersection=set.intersection(*all_sets)
        need(union<=set(order),'Config order does not cover observed union');candidates=[c for c in order if c in intersection]
        need(candidates and s['initialcfg'] in candidates and s['mirror_initialcfg'] in candidates and s['initialcfg']!=s['mirror_initialcfg'],'Initial/support intersection')
        need(s['initialcfg']==('2:2' if name=='p4' else '2:6'),'Common initial differs')
        settings[name]={**s,'candidates':candidates}
        coverage[name]={'gpu_count':p['gpu_count'],'state_supported_configs':{k:list(v['response_rates']) for k,v in p['states'].items()},
            'declared_config_order':order,'supported_intersection':candidates,'excluded_from_decisions_and_fixed_references':[c for c in order if c not in intersection],
            'physical_split_count':p['gpu_count']-1,'supported_set_is_full_physical_space':len(candidates)==p['gpu_count']-1,
            'reference_scope':'Measured across-state supported intersection only; not a full physical or dynamic oracle.'}
    need(set(settings)==set(platforms),'Missing platform settings')
    indexed={}
    for t in traces['traces']:
        slot=(t['platform'],t['family'],t['seed']);need(slot not in indexed and slot[:2] in expected and slot[2] in SEEDS,'Duplicate/unknown trace')
        agree(t['windows'],trace_contract(*slot,platforms[slot[0]]['states']),'prespecified_trace/'+str(slot));indexed[slot]=t
    need(set(indexed)=={(p,f,s) for p,f in expected for s in SEEDS},'Missing seed/family trace')
    sensitivities=config.get('sensitivities',[]);seen={'primary'}
    for s in sensitivities:
        need(set(s)=={'id','W','T'} and s['id'] not in seen,'Sensitivity schema/duplicate');seen.add(s['id']);real(s['W'],'sensitivity W',True);real(s['T'],'sensitivity T')
    need(any(s['T']==0 for s in sensitivities) and any(s['W']<=s['T'] for s in sensitivities),'Mandatory T0/W<=T sensitivity missing')
    need(len({s['W'] for s in sensitivities})>1 and len({s['T'] for s in sensitivities})>1,'W/T grid missing')
    # Runner normalizes primary W/T to finite floats; sensitivity JSON retains
    # original integer/float representation in its summary envelope.
    return platforms,settings,indexed,coverage,[{'id':'primary','W':float(config['W']),'T':float(config['T'])},*sensitivities]


def compare_csv(actual,expected,index):
    need(set(actual)==set(expected),'CSV field schema differs')
    for key,value in expected.items():
        text=actual[key]
        if type(value) is bool:need(text==str(value),'CSV bool differs')
        elif type(value) is int:need(text==str(value),'CSV integer differs')
        elif type(value) is float:
            try:parsed=float(text)
            except ValueError:raise ValueError('CSV numeric malformed') from None
            agree(parsed,value,'CSV/'+str(index)+'/'+key)
        elif value is None:need(text=='','CSV null differs')
        else:need(text==value,'CSV text differs: '+key)


def check(config_path,config_sha,runner_path,runner_sha,results):
    config_path=Path(config_path).absolute();raw=read(config_path);need(digest(raw)==config_sha,'External config pin differs');config=parse(raw)
    runner_raw=read(runner_path);need(digest(runner_raw)==runner_sha,'External runner pin differs')
    syntax=ast.parse(runner_raw);version=next(ast.literal_eval(n.value) for n in syntax.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets))
    sources={'config_sha256':digest(raw)};documents={}
    for field in ['response_tables','traces']:
        spec=config[field];path=config_path.parent.joinpath(*relative(spec['path']));data=read(path);need(digest(data)==spec['sha256'],'Pinned input SHA differs')
        sources[field+'_sha256']=digest(data);documents[field]=parse(data)
    platforms,settings,indexed,coverage,scenarios=campaign_inputs(config,documents['response_tables'],documents['traces'])
    results=Path(results).absolute();manifest_raw=read(results/'manifest.json');manifest=parse(manifest_raw)
    need(manifest['schema_version']==1 and manifest['engine_source_sha256']==runner_sha and manifest['engine_version']==version,'Engine output provenance differs')
    agree(manifest['source_inputs'],sources,'source_inputs');agree(manifest['coverage'],coverage,'support_coverage')
    agree(manifest['expected_cases'],config['expected_cases'],'expected_cases');agree(manifest['seeds'],SEEDS,'seeds')
    need(manifest['all_declared_seeds_processed'] is True and manifest['scientific_campaign_verdict']=='INCONCLUSIVE','Output scope/coverage differs')
    file_map={}
    for row in manifest['files']:
        label=row['path'];relative(label);need(label not in file_map,'Duplicate output inventory')
        data=read(results.joinpath(*relative(label)));need(len(data)==row['bytes'] and digest(data)==row['sha256'],'Output bytes/hash differ');file_map[label]=data
    actual_files=set()
    for path in results.rglob('*'):
        need(not path.is_symlink() and not getattr(path,'is_junction',lambda:False)(),'Aliased output tree')
        if path.is_file():actual_files.add(path.relative_to(results).as_posix())
        else:need(path.is_dir(),'Nonregular output leaf')
    need(actual_files==set(file_map)|{'manifest.json'},'Unexpected/missing output leaves')
    need(file_map.get('config.json')==raw,'Copied config differs')
    summaries=0;scenario_count=0;csv_count=0;all_expected_files={'config.json','windows.csv'}
    csv_stream=csv.DictReader(file_map['windows.csv'].decode('utf-8').splitlines())
    for case in config['expected_cases']:
        name,family=case['platform'],case['family'];s=settings[name]
        for seed in SEEDS:
            label=f'summaries/{name}__{family}__seed-{seed}.json';all_expected_files.add(label);need(label in file_map,'Missing seed summary')
            saved=parse(file_map[label]);expected={'platform':name,'family':family,'seed':seed,'scenarios':{}}
            for scenario in scenarios:
                for initial_kind,initial in [('primary',s['initialcfg']),('mirror',s['mirror_initialcfg'])]:
                    summary,rows=independent_simulation(platforms[name],indexed[name,family,seed]['windows'],s['candidates'],initial,scenario['W'],scenario['T'])
                    expected['scenarios'][scenario['id']+'__'+initial_kind]={'W':scenario['W'],'T':scenario['T'],'initial_kind':initial_kind,**summary};scenario_count+=1
                    if scenario['T']==0:
                        a=summary['policies']['no_hysteresis'];b=summary['policies']['cost_amortized']
                        need(a==b,'Zero-cost adaptive equivalence failed')
                    if scenario['W']<=scenario['T']:
                        need(summary['policies']['cost_amortized']['switch_count']==0,'W<=T Eq4 guard failed')
                    if scenario['id']=='primary' and initial_kind=='primary':
                        for row in rows:
                            csv_expected={'platform':name,'family':family,'seed':seed,**row};actual=next(csv_stream,None)
                            need(actual is not None,'CSV window row missing');compare_csv(actual,csv_expected,csv_count);csv_count+=1
            agree(saved,expected,'seed_summary/'+label);summaries+=1
    need(next(csv_stream,None) is None,'Unexpected extra CSV windows')
    need(set(file_map)==all_expected_files and manifest['seed_summary_count']==summaries and manifest['primary_perwindow_rows']==csv_count,'Output slot/count coverage differs')
    return {'schema_version':1,'checker_version':VERSION,'arithmetic_and_source_consistency_verdict':'PASS','scientific_campaign_verdict':'INCONCLUSIVE',
        'source_inputs':sources,'runner_source_sha256':runner_sha,'checker_source_sha256':digest(Path(__file__).read_bytes()),
        'output_manifest_sha256':digest(manifest_raw),'cases':len(config['expected_cases']),'seeds_per_case':32,'seed_summaries_checked':summaries,
        'scenario_initialization_summaries_checked':scenario_count,'primary_CSV_rows_checked':csv_count,'support_coverage':coverage,
        'independence':'No runner or generator math functions imported/executed. Config capacities, useful-rate actions, cost/stay volumes, fixed references, trace RNG/state schedule and all summaries/CSV rows reconstructed here.',
        'numeric_comparison':'Exact actions/config strings/counts; output float serialization checked with rel_tol2e-12/abs_tol1e-8 for numerical rounding only, not a scientific win threshold.',
        'limits':['Input finite responses and their provenance remain externally frozen evidence; this checker validates their use, not a new performance measurement.',
                  'Window-local opportunity excludes queues, startup carry-over, actual SLO latency and real switching downtime.',
                  'All mirror/zero-cost/short-window/grid and13 synthetic trace families are retained; no best seed or favorable initial state selection.',
                  'Same-model analytic agreement is not empirical evidence. Source/arithmetic PASS does not mean a gain or online-service PASS.']}


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--config',required=True,type=Path);parser.add_argument('--config-sha256',required=True)
    parser.add_argument('--runner-source',required=True,type=Path);parser.add_argument('--runner-sha256',required=True)
    parser.add_argument('--results',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args(argv);need(not args.output.exists(),'Review output must be fresh')
    try:
        report=check(args.config,args.config_sha256,args.runner_source,args.runner_sha256,args.results)
    except Exception as error:
        report={'schema_version':1,'checker_version':VERSION,'arithmetic_and_source_consistency_verdict':'FAIL','scientific_campaign_verdict':'INCONCLUSIVE',
                'failure_category':type(error).__name__,'failure':str(error),'checker_source_sha256':digest(Path(__file__).read_bytes())}
        with args.output.open('x',encoding='utf-8') as stream:json.dump(report,stream,indent=2);stream.write('\n')
        raise
    with args.output.open('x',encoding='utf-8') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps({'arithmetic_and_source_consistency_verdict':'PASS','scientific_campaign_verdict':'INCONCLUSIVE',
                      'seed_summaries_checked':report['seed_summaries_checked'],'report_sha256':digest(args.output.read_bytes())}))


if __name__=='__main__':
    main()
