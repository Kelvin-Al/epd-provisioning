"""Prospective E2/E3 execution. Commands and clocks come only from frozen plans."""
from datetime import datetime,timezone
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import time


def read(path):return json.loads(Path(path).read_bytes())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canonical_sha(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def until_epoch(stop,arm_end):
    return min(stop,time.time()+arm_end-time.monotonic()-45)


def profile(common,root,code,inputs,pool,cpus,manifest,output,stop,arm_end,warm=False,action='run-profile',warm_count=12,warm_timeout=45):
    """One complete client clock and its original combined backend-drain fence."""
    expected=read(manifest);duration=expected['duration_s']
    left=arm_end-time.monotonic()-45
    timeout=min(warm_timeout if warm else duration+70,left)
    common.require(timeout>0,'No time for a declared phase')
    if not warm and expected['arrival_policy']!='serial':
        common.require(left>duration+30,'Complete measured window and combined drain do not fit')
    output.parent.mkdir(parents=True,exist_ok=True)
    common.dump(output.parent/(output.name+'-attempt.json'),{'manifest':manifest.relative_to(inputs).as_posix(),
        'manifest_sha256':sha(manifest),'arrival_policy':expected['arrival_policy'],'duration_s':duration,
        'warm':warm,'client_action':action,'scope':'Attempt record, not execution completion'})
    run=common.run_client(root,code,inputs,pool,cpus,manifest,output,until_epoch(stop,arm_end),timeout,action)
    if warm:
        common.require(run['offered_count']==warm_count and run['dispatch_count']==warm_count,'All fixed warm requests must execute')
    if expected['arrival_policy']=='serial':
        common.require(run['offered_count']==len((inputs/expected['schedule_file']).read_bytes().splitlines()),'Fixed serial sequence incomplete')
        drain_end=min(time.monotonic()+15,arm_end-45)
    else:
        common.require(run['end_mono_ns']>=run['start_mono_ns']+round(duration*1e9),'Scientific clock was shortened')
        drain_end=min(run['start_mono_ns']/1e9+duration+30,arm_end-45)
    pool.drain(drain_end,output.relative_to(pool.root).as_posix().replace('/','-'))
    pool.healthy()
    return run


def pd_measurements(common,root,code,inputs,pool,cpus,specs,stop,arm_end):
    """Fixed seed populations; C32 sensitivity cannot replace primary C64."""
    sys.path.insert(0,str(code/'e3'))
    import single_pd_profile as pd
    from pool import affinity_command
    records=[]
    for spec in specs:
        mf=inputs/spec['manifest'];out=pool.root/'PD-seeds'/spec['workload_id']/('o'+str(spec['output_tokens']))
        profile(common,root,code,inputs,pool,cpus,mf,out,stop,arm_end)
        try:
            seed=pd.export_seeds(pool,inputs,mf,out,spec['output_tokens'])
        except (ValueError,OSError) as error:
            failed=pool.root/'PD-seed-failures'/('o'+str(spec['output_tokens'])+'-'+spec['workload_id']+'.json')
            common.dump(failed,{'execution':'source_export_unqualified','error_category':type(error).__name__,
                'workload_id':spec['workload_id'],'output_tokens':spec['output_tokens'],'qualified_reference_rps':None,
                'scientific_verdict':'INCONCLUSIVE','scope':'Preserve first-occurrence failure; no later-success substitution'})
            records.append({'spec':spec,'seed':None,'failure':failed.relative_to(root).as_posix()})
            continue
        for level in (32,64):
            common.require(time.monotonic()+65<arm_end-45,'Complete fixed single-PD level does not fit')
            level_dir=pd.prepare_level(pool,seed,level,pd_instance=1)
            command=[sys.executable,'-B',str(code/'e3/single_pd_profile.py'),'measure','--deployment',str(pool.root),
                     '--level-dir',str(level_dir),'--cpu-affinity',','.join(map(str,cpus['client_logical_ids'])),
                     '--deadline-utc',datetime.fromtimestamp(until_epoch(stop,arm_end),timezone.utc).isoformat()]
            common.invoke(affinity_command(code/'patch',command,cpus['client_logical_ids']),level_dir/'client.log',65)
            run=read(level_dir/'run.json')
            label='PD-'+spec['workload_id']+'-o'+str(spec['output_tokens'])+'-C'+str(level)
            pool.drain(min(run['drain_deadline_mono_ns']/1e9,arm_end-45),label)
            pd.deactivate(pool,level_dir,pool.root/'drains'/(label+'.json'))
            pool.healthy()
        records.append({'spec':spec,'seed':seed.relative_to(root).as_posix()})
    return records


def reduce_closed(common,root,code,inputs,plan,qualification,deployment,phases):
    """Only closed files are reduced; use the exact frozen phase contract."""
    results=[]
    for spec in phases:
        output=root/'profiles'/spec['profile_id'];output.parent.mkdir(parents=True,exist_ok=True)
        command=[sys.executable,'-B',str(code/'e2/reduce_profile.py'),'analyze','--deployment',str(deployment),
                 '--run-dir',str(deployment/spec['run_dir']),'--inputs',str(inputs),'--manifest',str(inputs/spec['manifest']),
                 '--phase',spec['phase'],'--contract',plan['module'].lower(),'--code-root',str(code),
                 '--runtime-qualification',str(root/'qualification/runtime.json'),
                 '--token-log',str(code/'plan/traffic-features.json'),'--output',str(output)]
        if spec.get('expected_v') is not None:command+=['--expected-v',str(spec['expected_v'])]
        if plan['module']=='E3':
            inv=inputs/('runtime-inputs-manifest.json' if spec['phase']=='heldout' else 'prepared-manifest.json')
            command+=['--expected-settings-sha256',canonical_sha(plan['settings']),
                      '--expected-inputs-sha256',sha(inv),'--input-inventory',inv.name]
        common.invoke(command,output.with_suffix('.log'),120)
        results.append({**spec,'file':output.relative_to(root).as_posix(),'sha256':sha(output),
                        'deployment_dir':deployment.relative_to(root).as_posix()})
    return results


def record_pd_kv(common,deployment,pd_helper):
    """Keep literally reported KV metadata; absence is unknown, never inferred bytes."""
    for log in sorted(deployment.glob('pd-*.log')):
        common.dump(deployment/(log.stem+'-KV-metadata.json'),pd_helper.kv_metadata(log))


def run_calibration(common,root,code,plan,qualification,stop,index,spec):
    from pool import Pool
    sys.path.insert(0,str(code/'e3'));import single_pd_profile as pd
    inputs=code/plan['inputs'];cpus=qualification['cpu_policy'];dep=root/spec['id']
    arm_end=min(time.monotonic()+spec['cap_seconds'],time.monotonic()+stop-time.time())
    common.require(time.monotonic()+120<arm_end,'No calibration deployment time')
    base=common.deployment_base_port(int(read(root/'allocation.json')['job_id']),index)
    common.probe_deployment_ports(base)
    phases=[];pd_records=[]
    with Pool(dep,root,code/'patch','e1m4',spec['id'],plan['settings'],cpus,
              min(time.monotonic()+240,arm_end-120),arm_end,mode='on',role_modes={'encoder':'on','pd':'off'},
              calibration_only=True,base_port=base,encoder_max_seqs=spec['B'],
              native_profile_roles={'encoder':'on','pd':'off'}) as pool:
        for vi,anchor in enumerate(plan['anchors']):
            common.progress(root,'calibration_anchor',deployment=spec['id'],V=anchor['V'])
            stem=inputs/anchor['directory'];out=dep/('V'+str(anchor['V']))
            profile(common,root,code,inputs,pool,cpus,stem/'warm/manifest.json',out/'warm',stop,arm_end,warm=True)
            if vi==0:pool.source_qualification(code/'patch/harness/client_v2.py',qualification)
            for phase in ('serial','backlog'):
                mf=stem/phase/'manifest.json'
                profile(common,root,code,inputs,pool,cpus,mf,out/phase,stop,arm_end)
                phases.append({'phase':phase,'expected_v':anchor['V'],'B':'B'+str(spec['B']),
                    'run_dir':(out/phase).relative_to(dep).as_posix(),'manifest':mf.relative_to(inputs).as_posix(),
                    'profile_id':spec['id']+'/V'+str(anchor['V'])+'/'+phase+'.json'})
        if spec.get('PD_seeds'):
            pd_records=pd_measurements(common,root,code,inputs,pool,cpus,spec['PD_seeds'],stop,arm_end)
    record_pd_kv(common,dep,pd)
    result=reduce_closed(common,root,code,inputs,plan,qualification,dep,phases)
    pd_profiles=[]
    for record in pd_records:
        if record['seed'] is None:
            pd_profiles.append({**record['spec'],'file':record['failure'],'sha256':sha(root/record['failure']),
                                'deployment_dir':spec['id'],'B':'shared'})
            continue
        try:
            path=pd.summarize(dep,root/record['seed'])
            # summarize returns the emitted dictionary in some versions; the output path is fixed by the verified seed parent.
            path=(root/record['seed']).parent/'pd-reference.json'
            pd_profiles.append({**record['spec'],'file':path.relative_to(root).as_posix(),'sha256':sha(path),
                                'deployment_dir':spec['id'],'B':'shared'})
        except (ValueError,OSError) as error:
            path=(root/record['seed']).parent/'pd-summary-unqualified.json'
            common.dump(path,{'scientific_verdict':'INCONCLUSIVE','primary_reference_rps':None,'primary_qualification':'INCONCLUSIVE',
                             'error_category':type(error).__name__,'scope':'No replacement of missing or modified evidence'})
            pd_profiles.append({**record['spec'],'file':path.relative_to(root).as_posix(),'sha256':sha(path),
                                'deployment_dir':spec['id'],'B':'shared'})
    return result,pd_profiles


def prospective_variant(common,code,plan):
    """Bind an explicitly frozen E2-only estimator; the baseline path stays empty."""
    variant=plan.get('prospective_calibration_variant')
    if variant is None:return {},[]
    common.require(isinstance(variant,dict) and set(variant)=={'id','source_lock_relative','source_lock_sha256'},
                   'Unknown prospective estimator descriptor')
    common.require(plan['module']=='E2' and variant['id']=='nonnegative_coefficients_v1',
                   'Prospective estimator is E2-only')
    common.require(variant['source_lock_relative']=='predictor/variant-source-lock.json'
                   and isinstance(variant['source_lock_sha256'],str)
                   and re.fullmatch('[0-9a-f]{64}',variant['source_lock_sha256']) is not None,
                   'Prospective source lock locator or digest differs')
    source_lock=code/variant['source_lock_relative']
    common.require(source_lock.is_file() and not source_lock.is_symlink()
                   and source_lock.resolve().is_relative_to(code.resolve()),'Source lock is not owned regular input')
    common.require(sha(source_lock)==variant['source_lock_sha256'],'Prospective source lock changed')
    return {'prospective_variant_source_lock_sha256':variant['source_lock_sha256']},[
        '--source-lock',str(source_lock),'--source-lock-sha256',variant['source_lock_sha256'],
        '--primary-nonnegative-e2']


def publish_fence(common,root,code,plan,stop,calibration_profiles,pd_profiles):
    common.require(not (root/'forecast-publication-ack.json').exists(),'Pre-existing forecast acknowledgement forbidden')
    grouped={}
    for row in calibration_profiles:
        if row['phase'] not in ('serial','backlog'):continue
        key=(row['B'],row['expected_v']);entry=grouped.setdefault(key,{'B':row['B'],'anchor_V':row['expected_v'],'deployment_dir':row['deployment_dir']})
        entry[row['phase']+'_file']=row['file'];entry[row['phase']+'_sha256']=row['sha256']
    index={'schema_version':1,'kind':'explicit_calibration_only_index','profiles':list(grouped.values()),'PD_profiles':pd_profiles,
           'runtime_descriptor':{'file':'qualification/runtime.json','sha256':sha(root/'qualification/runtime.json')},
           'source_roots':{'code':'code','runtime_identity':'qualification'},'stage':plan['module'].lower()}
    binding,variant_cli=prospective_variant(common,code,plan)
    index.update(binding)
    common.dump(root/'calibration-index.json',index)
    forecast=root/'forecast.json'
    command=[sys.executable,'-B',str(code/'predictor/freeze_forecast.py'),'--stage',plan['module'].lower(),
             '--campaign-root',str(root),'--calibration-index',str(root/'calibration-index.json'),
             '--prepared',str(code/plan['inputs']),'--token-log',str(code/'plan/traffic-features.json'),'--output',str(forecast),*variant_cli]
    common.invoke(command,root/'forecast-analysis.log',120)
    frozen={'forecast_sha256':sha(forecast),'source_freeze_commit':read(root/'source-identity.json')['public_commit'],
            'frozen_utc':datetime.now(timezone.utc).isoformat(),'heldout_deployments_started':0}
    common.dump(root/'forecast-frozen.json',frozen);common.progress(root,'awaiting_forecast_publication_ack',**frozen)
    deadline=min(time.time()+plan['publication_idle_cap_seconds'],stop-plan['remaining_heldout_minimum_seconds'])
    while not (root/'forecast-publication-ack.json').exists():
        common.require(time.time()<deadline,'No source-bound public forecast acknowledgement; heldout remains NOT_RUN')
        time.sleep(2)
    ack=read(root/'forecast-publication-ack.json')
    common.require(time.time()<=deadline and sha(forecast)==frozen['forecast_sha256'],
                   'Forecast acknowledgement late or forecast changed after freeze')
    common.require(all(ack.get(k)==v for k,v in frozen.items()) and isinstance(ack.get('public_commit'),str)
                   and re.fullmatch('[0-9a-f]{40}',ack['public_commit']) is not None,'Forecast acknowledgement binding differs')
    common.progress(root,'forecast_publication_verified',**ack)
    return forecast


def run_heldout(common,root,code,plan,qualification,stop,index,spec,inputs):
    from pool import Pool
    sys.path.insert(0,str(code/'e3'));import single_pd_profile as pd
    cpus=qualification['cpu_policy'];dep=root/spec['id']
    arm_end=min(time.monotonic()+spec['cap_seconds'],time.monotonic()+stop-time.time())
    required=sum(read(inputs/row['service_manifest'])['duration_s']+30 for row in spec['waves'])+60
    common.require(arm_end-time.monotonic()>required,'Full heldout windows do not fit')
    base=common.deployment_base_port(int(read(root/'allocation.json')['job_id']),index)
    common.probe_deployment_ports(base);phases=[]
    with Pool(dep,root,code/'patch',spec['config_id'],spec['id'],plan['settings'],cpus,
              min(time.monotonic()+180,arm_end-required),arm_end,mode='on',role_modes={'encoder':'on','pd':'off'},
              base_port=base,encoder_max_seqs=spec['B'],native_profile_roles={'encoder':'on','pd':'off'}) as pool:
        for wi,wave in enumerate(spec['waves']):
            label=wave['id'];out=dep/label
            common.progress(root,'heldout_window',deployment=spec['id'],wave=label)
            if wave.get('warm_manifest'):
                profile(common,root,code,inputs,pool,cpus,inputs/wave['warm_manifest'],out/'warm',stop,arm_end,warm=True,
                        warm_count=wave.get('warm_count',12),warm_timeout=wave.get('warm_timeout_seconds',45))
            else:
                common.require(wi>0,'A fresh deployment must run its fixed warm population before qualification')
            if wi==0:pool.source_qualification(code/'patch/harness/client_v2.py',qualification)
            profile(common,root,code,inputs,pool,cpus,inputs/wave['service_manifest'],out/'service',stop,arm_end,
                    action='run' if plan['module']=='E3' else 'run-profile')
            phases.append({'phase':'heldout','B':'B'+str(spec['B']),'workload_id':wave['workload_id'],
                           'run_dir':(out/'service').relative_to(dep).as_posix(),'manifest':wave['service_manifest'],
                           'profile_id':spec['id']+'/'+label+'.json'})
    record_pd_kv(common,dep,pd)
    return reduce_closed(common,root,code,inputs,plan,qualification,dep,phases)


def run_stage(root,code,plan,qualification,stop,completed,common):
    sys.path.insert(0,str(code/'e2'));sys.path.insert(0,str(code/'e3'));sys.path.insert(0,str(code/'predictor'))
    common.dump(root/'planned-execution.json',{'calibration_deployments':plan['calibration_deployments'],
        'heldout_deployments':plan['heldout_deployments'],'scientific_verdict':'INCONCLUSIVE',
        'scope':'Planned enumeration. Absence of an attempt/completion file means NOT_RUN, never a success.'})
    profiles=[];pd=[]
    for i,spec in enumerate(plan['calibration_deployments']):
        common.progress(root,'calibration_deployment',deployment=spec['id'])
        p,r=run_calibration(common,root,code,plan,qualification,stop,i,spec);profiles+=p;pd+=r
        common.dump(root/'closed-index'/('calibration-'+str(i)+'.json'),{'profiles':p,'PD_profiles':r,'scientific_verdict':'INCONCLUSIVE'})
        completed.append(spec['id']);common.progress(root,'calibration_closed',completed=completed)
    forecast=publish_fence(common,root,code,plan,stop,profiles,pd)
    inputs=code/plan['inputs']
    if plan['module']=='E3':
        common.require(not (root/'runtime-inputs-publication-ack.json').exists(),'Pre-existing input acknowledgement forbidden')
        # Arrival rates and schedules are generated from the already-published source-bound forecast, then require a second immutable publication.
        inputs=root/'runtime_inputs'
        command=[sys.executable,'-B',str(code/'e3/prepare_inputs.py'),'materialize','--static-inputs',str(code/plan['inputs']),
                 '--static-manifest-sha256',sha(code/plan['inputs']/'prepared-manifest.json'),
                 '--forecast',str(forecast),'--forecast-sha256',sha(forecast),'--forecast-source-root',str(root),
                 '--client-source',str(code/'patch/harness/client_v2.py'),'--wire-source',str(code/'patch/harness/wire_v2.py'),
                 '--output',str(inputs)]
        common.invoke(command,root/'materialization.log',180)
        marker={'forecast_sha256':sha(forecast),'runtime_input_inventory_sha256':sha(inputs/'runtime-inputs-manifest.json'),
                'source_freeze_commit':read(root/'source-identity.json')['public_commit'],
                'frozen_utc':datetime.now(timezone.utc).isoformat(),'heldout_deployments_started':0}
        common.dump(root/'runtime-inputs-frozen.json',marker);common.progress(root,'awaiting_runtime_inputs_publication_ack',**marker)
        deadline=min(time.time()+plan['publication_idle_cap_seconds'],stop-plan['remaining_heldout_minimum_seconds'])
        while not (root/'runtime-inputs-publication-ack.json').exists():
            common.require(time.time()<deadline,'No public dynamic-input acknowledgement; heldout remains NOT_RUN')
            time.sleep(2)
        ack=read(root/'runtime-inputs-publication-ack.json')
        common.require(time.time()<=deadline and sha(forecast)==marker['forecast_sha256']
                       and sha(inputs/'runtime-inputs-manifest.json')==marker['runtime_input_inventory_sha256'],
                       'Dynamic acknowledgement late or frozen input/forecast changed')
        common.inventory(inputs,read(inputs/'runtime-inputs-manifest.json'))
        common.require(all(ack.get(k)==v for k,v in marker.items()) and isinstance(ack.get('public_commit'),str)
                       and re.fullmatch('[0-9a-f]{40}',ack['public_commit']) is not None,'Dynamic input acknowledgement differs')
    for j,spec in enumerate(plan['heldout_deployments'],start=len(plan['calibration_deployments'])):
        common.progress(root,'heldout_deployment',deployment=spec['id'])
        closed=run_heldout(common,root,code,plan,qualification,stop,j,spec,inputs);profiles+=closed
        common.dump(root/'closed-index'/('heldout-'+str(j)+'.json'),{'profiles':closed,'scientific_verdict':'INCONCLUSIVE'})
        completed.append(spec['id']);common.progress(root,'heldout_closed',completed=completed)
    common.dump(root/'profile-index.json',{'profiles':profiles,'PD_profiles':pd,'scientific_verdict':'INCONCLUSIVE'})
    return completed
