"""Source-pinned window-local fluid replay. Import is inert; stdlib only."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re

VERSION='eq4-fluid-replay-1.0.0'
ADAPTIVE=('no_hysteresis','cost_amortized')


def require(condition,message):
    if not condition:raise ValueError(message)


def number(value,label,positive=False):
    require(type(value) in (int,float),label+' must be a real number (not bool)')
    try:value=float(value)
    except OverflowError:raise ValueError(label+' is not representable as a finite real') from None
    require(math.isfinite(value),label+' must be finite')
    require(value>0 if positive else value>=0,label+(' must be positive' if positive else ' must be nonnegative'))
    return float(value)


def integer(value,label,minimum=0):
    require(type(value) is int and value>=minimum,label+' must be an integer at least '+str(minimum));return value


def identifier(value,label):
    require(isinstance(value,str) and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',value) is not None,label+' must be a safe nonempty identifier');return value


def fields(obj,required,optional=()):
    require(isinstance(obj,dict),'Object required');require(set(required)<=set(obj),'Required field missing');require(set(obj)<=set(required)|set(optional),'Unknown field')


def config_counts(config,N):
    require(isinstance(config,str) and re.fullmatch('[1-9][0-9]*:[1-9][0-9]*',config) is not None,'Configuration must use canonical n:PD counts')
    n,pd=map(int,config.split(':'));require(n+pd==N,'Configuration does not sum to platform GPU count');return n,pd


def derived(value,label):
    require(math.isfinite(value),label+' overflow/nonfinite');return value


def total(values,label):
    try:value=math.fsum(values)
    except OverflowError:raise ValueError(label+' overflow') from None
    return derived(value,label)


def prediction(forecast,configs,N):
    fields(forecast,('lambda_pred','r_pred','mu_pd_pred'))
    lam=number(forecast['lambda_pred'],'lambda_pred');ratio=number(forecast['r_pred'],'r_pred',True);pd=number(forecast['mu_pd_pred'],'mu_pd_pred',True)
    e=number(derived(ratio*pd,'predicted muE'),'predicted muE',True);q={};capacity={}
    for config in configs:
        n,m=config_counts(config,N);cap=min(derived(n*e,'E predicted capacity'),derived(m*pd,'PD predicted capacity'));capacity[config]=cap;q[config]=min(lam,cap)
    return q,capacity


def decide(current,forecast,configs,N,W,T,policy):
    """No actual state/table is accepted by this decision function."""
    W=number(W,'W',True);T=number(T,'T');require(policy in ADAPTIVE,'Unknown adaptive policy');require(current in configs and len(set(configs))==len(configs) and configs,'Current must belong to unique supported candidates')
    q,caps=prediction(forecast,configs,N);best_capacity=max(caps.values());candidate=next(config for config in configs if caps[config]==best_capacity);best=q[candidate]
    if q[current]==best:chosen=current;reason='current_already_max_useful_rate'
    elif policy=='cost_amortized' and W<=T:chosen=current;reason='window_not_longer_than_decision_cost'
    elif policy=='no_hysteresis' or T==0:chosen=candidate;reason='strict_predicted_useful_rate_benefit'
    elif derived((W-T)*best,'amortized forecast opportunity')>derived(W*q[current],'stay forecast opportunity'):chosen=candidate;reason='strict_amortized_forecast_benefit'
    else:chosen=current;reason='no_strict_amortized_forecast_benefit'
    return chosen,{'reason':reason,'predicted_current_useful_rate':q[current],'predicted_chosen_useful_rate':q[chosen],'predicted_current_capacity':caps[current],'predicted_chosen_capacity':caps[chosen],'predicted_best_candidate':candidate}


def score(W,T,switched,lambda_actual,response_new,response_old):
    W=number(W,'W',True);T=number(T,'T');require(type(switched) is bool,'switch indicator must be bool');lam=number(lambda_actual,'lambda_actual');new=number(response_new,'observed response new',True);old=number(response_old,'observed response old',True)
    downtime=min(W,T) if switched else 0.0;charged=T if switched else 0.0;available=max(0.0,W-charged);q=min(lam,new);stay=derived(W*min(lam,old),'actual stay opportunity');volume=derived(available*q,'modeled completion opportunity')
    return {'modeled_volume':volume,'window_local_downtime_s':downtime,'charged_switch_seconds':charged,'available_seconds':available,'actual_useful_rate':q,'actual_stay_volume':stay,'ex_post_nonbeneficial_switch':switched and volume<=stay}


def supported(platform,order):
    N=platform['gpu_count'];states=platform['states'];unions=set().union(*(set(state['response_rates']) for state in states.values()));intersection=set.intersection(*(set(state['response_rates']) for state in states.values()))
    require(isinstance(order,list) and order,'Nonempty fixed config_order required')
    for config in order:config_counts(config,N)
    require(len(order)==len(set(order)),'Unique fixed config_order required')
    require(unions<=set(order),'Fixed order must cover every measured configuration');candidates=[config for config in order if config in intersection];require(candidates,'No across-state supported configuration intersection')
    return candidates,{'gpu_count':N,'state_supported_configs':{key:list(state['response_rates']) for key,state in states.items()},'declared_config_order':order,'supported_intersection':candidates,'excluded_from_decisions_and_fixed_references':[config for config in order if config not in intersection],'physical_split_count':N-1,'supported_set_is_full_physical_space':len(candidates)==N-1,'reference_scope':'Measured across-state supported intersection only; not a full physical or dynamic oracle.'}


def ratio(value,base):
    if base==0:return None
    return derived(value/base,'relative summary ratio')


def simulate(platform,windows,configs,initial,W,T):
    require(initial in configs,'Initial configuration is not globally supported');N=platform['gpu_count'];policies=[*ADAPTIVE,'fixed_initial',*('fixed_'+config for config in configs)];results={};all_rows=[]
    for policy in policies:
        current=initial;rows=[]
        for index,window in enumerate(windows):
            old=current;forecast={key:window[key] for key in ('lambda_pred','r_pred','mu_pd_pred')}
            if policy in ADAPTIVE:current,decision=decide(old,forecast,configs,N,W,T,policy)
            else:
                current=initial if policy=='fixed_initial' else policy.removeprefix('fixed_');q,caps=prediction(forecast,configs,N);decision={'reason':'fixed_reference_same_initial_and_switch_cost','predicted_current_useful_rate':q[old],'predicted_chosen_useful_rate':q[current],'predicted_current_capacity':caps[old],'predicted_chosen_capacity':caps[current],'predicted_best_candidate':next(config for config in configs if caps[config]==max(caps.values()))}
            state=platform['states'][window['actual_state']];switched=current!=old;scored=score(W,T,switched,state['lambda_actual'],state['response_rates'][current],state['response_rates'][old])
            rows.append({'window':index,'policy':policy,'old_config':old,'chosen_config':current,'switched':switched,'actual_state':window['actual_state'],'lambda_actual':state['lambda_actual'],'response_actual':state['response_rates'][current],**forecast,'W':W,'T_score':T,'T_decision':T if policy=='cost_amortized' else 0.0,**decision,**scored})
        volume=total((row['modeled_volume'] for row in rows),'total modeled volume');results[policy]={'switch_count':sum(row['switched'] for row in rows),'ex_post_nonbeneficial_switch_count':sum(row['ex_post_nonbeneficial_switch'] for row in rows),'charged_switch_seconds':total((row['charged_switch_seconds'] for row in rows),'total charged switch seconds'),'window_local_downtime_s':total((row['window_local_downtime_s'] for row in rows),'total downtime'),'net_modeled_volume':volume,'window_count':len(rows),'initialcfg':initial};all_rows+=rows
    base=results['fixed_initial']['net_modeled_volume']
    for result in results.values():
        value=result['net_modeled_volume'];result['relative_to_fixed_initial']={'absolute_difference':value-base,'ratio':ratio(value,base),'relative_difference':ratio(value-base,base),'baseline_zero_ratio_undefined':base==0}
    fixed={config:results['fixed_'+config]['net_modeled_volume'] for config in configs};best=max(fixed.values())
    return {'policies':results,'best_supported_fixed_ex_post_reference':{'net_modeled_volume':best,'ties_in_fixed_order':[config for config in configs if fixed[config]==best],'all_pay_same_T_when_they_change_from_common_initial':True,'scope':'Fixed supported references only; not a physical/full-dynamic oracle.'}},all_rows


def parse(data):
    def pairs(items):
        result={}
        for key,value in items:require(key not in result,'Duplicate JSON key');result[key]=value
        return result
    def real(value):return derived(float(value),'JSON float')
    def constant(value):raise ValueError('Nonfinite JSON constant')
    return json.loads(data,object_pairs_hook=pairs,parse_float=real,parse_constant=constant)


def sha(data):return hashlib.sha256(data).hexdigest()


def read_input(path):
    path=Path(path).absolute();require(not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (path,*path.parents)),'Aliased input forbidden');require(path.is_file(),'Input regular file missing');return path.read_bytes()


def pin(root,spec):
    fields(spec,('path','sha256'));label=spec['path'];require(isinstance(label,str) and label and not label.startswith('/') and ':' not in label and '\\' not in label and all(x not in ('','..','.') for x in label.split('/')),'Pinned path must be safe relative to config directory');require(isinstance(spec['sha256'],str) and re.fullmatch('[0-9a-f]{64}',spec['sha256']) is not None,'SHA256 pin required')
    path=root.joinpath(*label.split('/'));require(path.resolve().is_relative_to(root.resolve()),'Escaping pinned input');raw=read_input(path);require(sha(raw)==spec['sha256'],'Pinned input bytes differ');return parse(raw),path,raw


def validate_tables(document):
    fields(document,('schema_version','kind','platforms'),('provenance','notes'));require(type(document['schema_version']) is int and document['schema_version']==1 and document['kind']=='finite_response_tables','Response table schema differs');require(isinstance(document['platforms'],list) and document['platforms'],'Nonempty platform list required');platforms={}
    for platform in document['platforms']:
        fields(platform,('platform','gpu_count','states'),('provenance','notes'));name=identifier(platform['platform'],'platform');require(name not in platforms,'Duplicate platform');N=integer(platform['gpu_count'],'gpu_count',2);require(isinstance(platform['states'],list) and platform['states'],'Nonempty state list required');states={}
        for state in platform['states']:
            fields(state,('state','lambda_actual','muPD_ref','r_ref','response_rates'),('provenance','notes'));key=identifier(state['state'],'state');require(key not in states,'Duplicate state');number(state['lambda_actual'],'lambda_actual');number(state['muPD_ref'],'muPD_ref',True);number(state['r_ref'],'r_ref',True);rates=state['response_rates'];require(isinstance(rates,dict) and rates,'Nonempty finite observed response_rates required')
            for config,value in rates.items():config_counts(config,N);number(value,'observed response rate',True)
            states[key]=state
        platforms[name]={'gpu_count':N,'states':states}
    return platforms


def validate(config,tables,traces):
    fields(config,('schema_version','kind','response_tables','traces','W','T','platforms','expected_cases','seeds','windows_per_trace'),('sensitivities','assumptions','notes'));require(type(config['schema_version']) is int and config['schema_version']==1 and config['kind']=='eq4_replay_config','Config schema differs');W=number(config['W'],'W',True);T=number(config['T'],'T');length=integer(config['windows_per_trace'],'windows_per_trace',1);seeds=config['seeds'];require(isinstance(seeds,list) and len(seeds)==32,'Exactly32 declared seeds required')
    for seed in seeds:integer(seed,'seed')
    require(len(set(seeds))==32,'Exactly32 unique declared seeds required')
    platforms=validate_tables(tables);settings={};require(isinstance(config['platforms'],list) and config['platforms'],'Platform settings required')
    for row in config['platforms']:
        fields(row,('platform','initialcfg','mirror_initialcfg','config_order'));name=identifier(row['platform'],'platform setting');require(name in platforms and name not in settings,'Unknown/duplicate platform setting');candidates,coverage=supported(platforms[name],row['config_order']);require(row['initialcfg'] in candidates and row['mirror_initialcfg'] in candidates and row['mirror_initialcfg']!=row['initialcfg'],'Both distinct primary/mirror initialcfg must be supported');settings[name]=row|{'candidates':candidates,'coverage':coverage}
    require(set(settings)==set(platforms),'Every response platform requires explicit settings');expected_cases=[];require(isinstance(config['expected_cases'],list) and config['expected_cases'],'Cases required')
    for case in config['expected_cases']:
        fields(case,('platform','family'));name=identifier(case['platform'],'case platform');family=identifier(case['family'],'case family');require(name in settings and (name,family) not in expected_cases,'Unknown/duplicate case');expected_cases.append((name,family))
    fields(traces,('schema_version','kind','traces'),('provenance','notes'));require(type(traces['schema_version']) is int and traces['schema_version']==1 and traces['kind']=='frozen_eq4_traces' and isinstance(traces['traces'],list),'Trace schema differs');indexed={}
    for trace in traces['traces']:
        fields(trace,('platform','family','seed','windows'),('provenance','notes'));key=(identifier(trace['platform'],'trace platform'),identifier(trace['family'],'trace family'),integer(trace['seed'],'trace seed'));require(key not in indexed and key[:2] in expected_cases and key[2] in seeds,'Unknown/duplicate trace slot');require(isinstance(trace['windows'],list) and len(trace['windows'])==length,'Trace window count differs')
        for window in trace['windows']:
            fields(window,('actual_state','lambda_pred','r_pred','mu_pd_pred'));identifier(window['actual_state'],'actual_state');require(window['actual_state'] in platforms[key[0]]['states'],'Unmeasured actual_state');prediction({x:window[x] for x in ('lambda_pred','r_pred','mu_pd_pred')},settings[key[0]]['candidates'],platforms[key[0]]['gpu_count'])
        indexed[key]=trace
    expected={(name,family,seed) for name,family in expected_cases for seed in seeds};require(set(indexed)==expected,'Missing trace slots; no seed/case filtering permitted');sensitivities=config.get('sensitivities',[]);require(isinstance(sensitivities,list),'Sensitivity list required');seen={'primary'}
    for sensitivity in sensitivities:
        fields(sensitivity,('id','W','T'));name=identifier(sensitivity['id'],'sensitivity id');require(name not in seen,'Duplicate/reserved sensitivity id');seen.add(name);number(sensitivity['W'],'sensitivity W',True);number(sensitivity['T'],'sensitivity T')
    return platforms,settings,expected_cases,seeds,indexed,[{'id':'primary','W':W,'T':T},*sensitivities]


def execute(config_path,output):
    config_path=Path(config_path).absolute();config_raw=read_input(config_path);config=parse(config_raw);fields(config,('schema_version','kind','response_tables','traces','W','T','platforms','expected_cases','seeds','windows_per_trace'),('sensitivities','assumptions','notes'));root=config_path.parent;tables,table_path,table_raw=pin(root,config['response_tables']);traces,trace_path,trace_raw=pin(root,config['traces']);platforms,settings,cases,seeds,indexed,scenarios=validate(config,tables,traces)
    output=Path(output).absolute();require(not output.exists() and not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (output,*output.parents)),'Fresh nonaliased output required');require(not output.resolve().is_relative_to(root.resolve()) and not root.resolve().is_relative_to(output.resolve()),'Output must be disjoint from the input config directory')
    summaries=[];csv_rows=[]
    for platform,family in cases:
        setting=settings[platform]
        for seed in seeds:
            trace=indexed[(platform,family,seed)];record={'platform':platform,'family':family,'seed':seed,'scenarios':{}}
            for scenario in scenarios:
                for initial_kind,initial in (('primary',setting['initialcfg']),('mirror',setting['mirror_initialcfg'])):
                    summary,rows=simulate(platforms[platform],trace['windows'],setting['candidates'],initial,scenario['W'],scenario['T']);record['scenarios'][scenario['id']+'__'+initial_kind]={'W':scenario['W'],'T':scenario['T'],'initial_kind':initial_kind,**summary}
                    if scenario['id']=='primary' and initial_kind=='primary':csv_rows += [{'platform':platform,'family':family,'seed':seed,**row} for row in rows]
            summaries.append(record)
    output.mkdir(parents=True,exist_ok=False);files=[]
    def write(label,data):
        path=output/label;path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as out:out.write(data)
        files.append({'path':label,'bytes':len(data),'sha256':sha(data)})
    def encode(value):return (json.dumps(value,indent=2,allow_nan=False)+'\n').encode()
    for summary in summaries:write(f"summaries/{summary['platform']}__{summary['family']}__seed-{summary['seed']}.json",encode(summary))
    csv_path=output/'windows.csv'
    with csv_path.open('x',encoding='utf-8',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=list(csv_rows[0]));writer.writeheader();writer.writerows(csv_rows)
    csv_data=csv_path.read_bytes();files.append({'path':'windows.csv','bytes':len(csv_data),'sha256':sha(csv_data)})
    write('config.json',config_raw)
    manifest={'schema_version':1,'engine_version':VERSION,'engine_source_sha256':sha(Path(__file__).read_bytes()),'source_inputs':{'config_sha256':sha(config_raw),'response_tables_sha256':sha(table_raw),'traces_sha256':sha(trace_raw)},'coverage':{name:row['coverage'] for name,row in settings.items()},'expected_cases':[{'platform':x,'family':y} for x,y in cases],'seeds':seeds,'all_declared_seeds_processed':True,'seed_summary_count':len(summaries),'primary_perwindow_rows':len(csv_rows),'files':files,'metric':'Modeled window-local completion opportunity, not HTTP completions or SLO measurements','limits':['Finite observed response rates are assumed constant within each window and transferable across this synthetic sequence.','No queue, catch-up, drain, startup carry-over, concurrency or stochastic service simulation. W/T are assumed scenario inputs, not newly measured cold-start costs.','Decisions accept only frozen lambda_pred/r_pred/mu_pd_pred. Actual state/response/r_ref/muPD_ref are never forecast covariates.','Support is the fixed across-state measured intersection, not an unmeasured full physical or adaptive oracle.','All policies use the same initialcfg and scoring T, including a fixed reference initial change. T=0 adaptive choices agree.','Cost amortization is myopic; no global-horizon optimality guarantee. Ex-post nonbeneficial flags are within-model retrospective diagnostics, never online criteria.','All32 seeds and mandatory mirrored initialization are retained; sensitivity scenarios are summaries only.'],'scientific_campaign_verdict':'INCONCLUSIVE'}
    with (output/'manifest.json').open('xb') as out:out.write(encode(manifest))
    return manifest


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--config',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args(argv);manifest=execute(args.config,args.output);print(json.dumps({'engine_version':VERSION,'seed_summary_count':manifest['seed_summary_count'],'primary_perwindow_rows':manifest['primary_perwindow_rows'],'scientific_campaign_verdict':'INCONCLUSIVE'}))


if __name__=='__main__':main()
