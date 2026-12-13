"""Prospective InternVL2.5 transfer execution. Commands and clocks come only from frozen plans."""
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
    expected=read(manifest);duration=expected['duration_s'];drain=expected.get('recommended_drain_s',30)
    left=arm_end-time.monotonic()-45
    timeout=min(warm_timeout if warm else duration+drain+40,left)
    common.require(timeout>0,'No time for a declared phase')
    if not warm and expected['arrival_policy']!='serial':
        common.require(left>duration+drain,'Complete measured window and combined drain do not fit')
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
        drain_end=min(run['start_mono_ns']/1e9+duration+drain,arm_end-45)
    pool.drain(drain_end,output.relative_to(pool.root).as_posix().replace('/','-'))
    pool.healthy()
    return run


def pd_measurements(common,root,code,inputs,pool,cpus,specs,stop,arm_end):
    from iv_pd_sweep_runner import pd_measurements as sweep
    return sweep(common,root,code,inputs,pool,cpus,specs,stop,arm_end,profile_fn=profile)


def reduce_closed(common,root,code,inputs,plan,qualification,deployment,phases):
    """Only closed files are reduced; use the exact frozen phase contract."""
    results=[]
    for spec in phases:
        output=root/'profiles'/spec['profile_id'];output.parent.mkdir(parents=True,exist_ok=True)
        command=[sys.executable,'-B',str(code/'cal/reduce_profile.py'),'analyze','--deployment',str(deployment),
                 '--run-dir',str(deployment/spec['run_dir']),'--inputs',str(inputs),'--manifest',str(inputs/spec['manifest']),
                 '--phase',spec['phase'],'--contract',plan['module'].lower(),'--code-root',str(code/'runtime'),
                 '--runtime-qualification',str(root/'qualification/runtime.json'),
                 '--token-log',str(code/'inputs/cpu-traffic-features.json'),'--output',str(output)]
        if spec.get('expected_v') is not None:command+=['--expected-v',str(spec['expected_v'])]
        if plan['module']=='IV25':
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
    sys.path.insert(0,str(code/'cal'));import iv_pd_profile as pd
    inputs=code/plan['inputs'];cpus=qualification['cpu_policy'];dep=root/spec['id']
    arm_end=min(time.monotonic()+spec['cap_seconds'],time.monotonic()+stop-time.time())
    common.require(time.monotonic()+120<arm_end,'No calibration deployment time')
    base=common.deployment_base_port(int(read(root/'allocation.json')['job_id']),index)
    common.probe_deployment_ports(base)
    phases=[];pd_records=[]
    with Pool(dep,root,code/'runtime','e1m4',spec['id'],plan['settings'],cpus,
              min(time.monotonic()+300,arm_end-120),arm_end,mode='on',role_modes={'encoder':'on','pd':'off'},
              calibration_only=bool(spec.get('PD_seeds')),base_port=base,encoder_max_seqs=spec['B'],
              native_profile_roles={'encoder':'on','pd':'off'}) as pool:
        for vi,anchor in enumerate(spec['anchors']):
            common.progress(root,'calibration_anchor',deployment=spec['id'],V=anchor['V'])
            stem=inputs/anchor['directory'];out=dep/('V'+str(anchor['V']))
            profile(common,root,code,inputs,pool,cpus,stem/'warm/manifest.json',out/'warm',stop,arm_end,warm=True,warm_timeout=120)
            if vi==0:pool.source_qualification(code/'runtime/harness/client_v2.py',qualification)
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


def publish_fence(common,root,code,plan,stop,calibration_profiles,pd_profiles):
    common.require(not (root/'forecast-publication-ack.json').exists(),'Pre-existing forecast acknowledgement forbidden')
    grouped={}
    for row in calibration_profiles:
        if row['phase'] not in ('serial','backlog'):continue
        key=(row['B'],row['expected_v']);entry=grouped.setdefault(key,{'B':row['B'],'anchor_T':row['expected_v']//256,'anchor_V':row['expected_v'],'deployment_dir':row['deployment_dir']})
        entry[row['phase']+'_file']=row['file'];entry[row['phase']+'_sha256']=row['sha256']
    index={'schema_version':1,'kind':'explicit_calibration_only_index','profiles':list(grouped.values()),'PD_profiles':pd_profiles,
           'runtime_descriptor':{'file':'qualification/runtime.json','sha256':sha(root/'qualification/runtime.json')},
           'external_source_paths':{'helper':'code/cal/iv_pd_profile.py'},'reducer_source':{'file':'code/cal/reduce_profile.py','sha256':sha(code/'cal/reduce_profile.py')},'source_roots':{'code':'code/runtime','runtime_identity':'qualification'},'stage':plan['module'].lower()}
    common.dump(root/'calibration-index.json',index)
    forecast=root/'forecast.json'
    command=[sys.executable,'-B',str(code/'cal/iv_tile_predictor.py'),
             '--campaign-root',str(root),'--calibration-index',str(root/'calibration-index.json'),
             '--prepared',str(code/plan['inputs']),'--token-log',str(code/'inputs/cpu-traffic-features.json'),'--output',str(forecast)]
    common.invoke(command,root/'forecast-analysis.log',120)
    frozen={'forecast_sha256':sha(forecast),'source_freeze_commit':read(root/'source-identity.json')['public_commit'],
            'frozen_utc':datetime.now(timezone.utc).isoformat(),'frozen_mono_ns':time.monotonic_ns(),'heldout_deployments_started':0}
    common.require(not (root/'IV25/heldout').exists(),'Heldout path already exists')
    common.dump(root/'forecast-frozen.json',frozen)
    for path in (forecast,root/'forecast-frozen.json'):path.chmod(0o444)
    common.require(sha(forecast)==frozen['forecast_sha256'],'Forecast changed')
    common.progress(root,'forecast_frozen_locally',**frozen)
    return forecast


def run_heldout(common,root,code,plan,qualification,stop,index,spec,inputs):
    from pool import Pool
    sys.path.insert(0,str(code/'cal'));import iv_pd_profile as pd
    cpus=qualification['cpu_policy'];dep=root/spec['id']
    arm_end=min(time.monotonic()+spec['cap_seconds'],time.monotonic()+stop-time.time())
    required=sum(read(inputs/row['service_manifest'])['duration_s']+420 for row in spec['waves'])+160
    common.require(arm_end-time.monotonic()>required,'Full heldout windows do not fit')
    base=common.deployment_base_port(int(read(root/'allocation.json')['job_id']),index)
    common.probe_deployment_ports(base);phases=[]
    with Pool(dep,root,code/'runtime',spec['config_id'],spec['id'],plan['settings'],cpus,
              min(time.monotonic()+240,arm_end-required),arm_end,mode='on',role_modes={'encoder':'on','pd':'off'},
              base_port=base,encoder_max_seqs=spec['B'],native_profile_roles={'encoder':'on','pd':'off'}) as pool:
        for wi,wave in enumerate(spec['waves']):
            label=wave['id'];out=dep/label
            common.progress(root,'heldout_window',deployment=spec['id'],wave=label)
            if wave.get('warm_manifest'):
                profile(common,root,code,inputs,pool,cpus,inputs/wave['warm_manifest'],out/'warm',stop,arm_end,warm=True,
                        warm_count=wave.get('warm_count',12),warm_timeout=wave.get('warm_timeout_seconds',45))
            else:
                common.require(wi>0,'A fresh deployment must run its fixed warm population before qualification')
            if wi==0:pool.source_qualification(code/'runtime/harness/client_v2.py',qualification)
            profile(common,root,code,inputs,pool,cpus,inputs/wave['service_manifest'],out/'service',stop,arm_end,
                    action='run')
            phases.append({'phase':'heldout','B':'B'+str(spec['B']),'workload_id':wave['workload_id'],
                           'run_dir':(out/'service').relative_to(dep).as_posix(),'manifest':wave['service_manifest'],
                           'profile_id':spec['id']+'/'+label+'.json'})
    record_pd_kv(common,dep,pd)
    # Score every retained raw wave on CPU after the allocation closes.
    return [{**row,'deployment_dir':spec['id'],'events_sha256':sha(dep/row['run_dir']/'events.jsonl'),
             'run_sha256':sha(dep/row['run_dir']/'run.json')} for row in phases]


def run_stage(root,code,plan,qualification,stop,completed,common):
    sys.path.insert(0,str(code/'cal'))
    common.dump(root/'planned-execution.json',{'calibration_deployments':plan['calibration_deployments'],
        'synthetic_validation':plan['synthetic_validation'],'heldout_deployments':plan['heldout_deployments'],'scientific_verdict':'INCONCLUSIVE',
        'scope':'Planned enumeration. Absence of an attempt/completion file means NOT_RUN, never a success.'})
    profiles=[];pd=[]
    for i,spec in enumerate(plan['calibration_deployments']):
        common.progress(root,'calibration_deployment',deployment=spec['id'])
        p,r=run_calibration(common,root,code,plan,qualification,stop,i,spec);profiles+=p;pd+=r
        common.dump(root/'closed-index'/('calibration-'+str(i)+'.json'),{'profiles':p,'PD_profiles':r,'scientific_verdict':'INCONCLUSIVE'})
        completed.append(spec['id']);common.progress(root,'calibration_closed',completed=completed)
    forecast=publish_fence(common,root,code,plan,stop,profiles,pd)
    inputs=code/plan['inputs']
    if plan['module']=='IV25':
        common.require(not (root/'runtime-inputs-publication-ack.json').exists(),'Pre-existing input acknowledgement forbidden')
        # The forecast precedes dynamic inputs. Both are sealed and checked before service starts.
        inputs=root/'runtime_inputs'
        command=[sys.executable,'-B',str(code/'inputs/prepare_inputs.py'),'materialize',
                 '--static',str(code/plan['inputs']),'--forecast',str(forecast),'--output',str(inputs)]
        common.invoke(command,root/'materialization.log',240)
        marker={'forecast_sha256':sha(forecast),'runtime_input_inventory_sha256':sha(inputs/'runtime-inputs-manifest.json'),
                'source_freeze_commit':read(root/'source-identity.json')['public_commit'],
                'frozen_utc':datetime.now(timezone.utc).isoformat(),'frozen_mono_ns':time.monotonic_ns(),'heldout_deployments_started':0}
        common.dump(root/'runtime-inputs-frozen.json',marker)
        first=read(root/'forecast-frozen.json')
        common.require(first['forecast_sha256']==marker['forecast_sha256'] and first['source_freeze_commit']==marker['source_freeze_commit']
                       and first['frozen_mono_ns']<marker['frozen_mono_ns'] and not (root/'IV25/heldout').exists(),'Forecast order')
        common.inventory(inputs,read(inputs/'runtime-inputs-manifest.json'))
        for p in inputs.rglob('*'):
            if p.is_file():p.chmod(0o444)
        (root/'runtime-inputs-frozen.json').chmod(0o444)
        seal=dict(schema_version=1,kind='cluster_local_before_heldout',source_freeze_commit=marker['source_freeze_commit'],
                  job_id=read(root/'allocation.json')['job_id'],forecast_sha256=sha(forecast),
                  source_freeze_sha256=sha(code/'freeze.json'),plan_sha256=sha(code/'plan/protocol.json'),
                  runtime_input_inventory_sha256=sha(inputs/'runtime-inputs-manifest.json'),
                  forecast_marker_sha256=sha(root/'forecast-frozen.json'),inputs_marker_sha256=sha(root/'runtime-inputs-frozen.json'),
                  heldout_deployments_started=0,sealed_mono_ns=time.monotonic_ns(),sealed_utc=datetime.now(timezone.utc).isoformat(),
                  public_acknowledgement=False)
        common.require(seal['forecast_sha256']==marker['forecast_sha256'] and
                       seal['runtime_input_inventory_sha256']==marker['runtime_input_inventory_sha256'],'Sealed identity changed')
        common.require(seal['source_freeze_sha256']==read(root/'source-identity.json')['freeze_sha256'],'Frozen code digest differs')
        common.inventory(code,read(code/'freeze.json'))
        target=root/'preheldout-seal.json'
        common.dump(target,seal)
        target.chmod(0o444)
        seal_digest=sha(target)
        common.progress(root,'preheldout_seal_written',sha256=seal_digest)
        print('IV25_PREHELDOUT_SHA256',seal_digest,flush=True)
        # Five seconds at most for a separate host-side digest record. No Git credential on cluster.
        wait_until=min(stop,time.time()+5)
        while not (root/'seal-host-witness.json').exists() and time.time()<wait_until:time.sleep(.1)
        if (root/'seal-host-witness.json').exists():
            common.require(read(root/'seal-host-witness.json')['seal_sha256']==seal_digest,'Host witness differs')
    spec=plan['synthetic_validation']
    common.require(sha(target)==seal_digest and sha(forecast)==seal['forecast_sha256'],'synthetic validation requires original seal')
    common.progress(root,'synthetic_validation',deployment=spec['id'],preheldout_sha256=seal_digest)
    synthetic,_=run_calibration(common,root,code,plan,qualification,stop,1,spec)
    common.dump(root/'closed-index/synthetic-heldout.json',{'profiles':synthetic,'scientific_verdict':'INCONCLUSIVE'})
    completed.append(spec['id'])
    for j,spec in enumerate(plan['heldout_deployments'],start=2):
        common.require(sha(target)==seal_digest and sha(forecast)==seal['forecast_sha256']
                       and sha(inputs/'runtime-inputs-manifest.json')==seal['runtime_input_inventory_sha256'],
                       'Refuse deployment after immutable forecast or input identity changes')
        common.inventory(inputs,read(inputs/'runtime-inputs-manifest.json'))
        common.progress(root,'heldout_deployment',deployment=spec['id'],preheldout_sha256=seal_digest)
        closed=run_heldout(common,root,code,plan,qualification,stop,j,spec,inputs);profiles+=closed
        common.dump(root/'closed-index'/('heldout-'+str(j)+'.json'),{'profiles':closed,'scientific_verdict':'INCONCLUSIVE'})
        completed.append(spec['id']);common.progress(root,'heldout_closed',completed=completed)
    common.require(sha(target)==seal_digest and sha(forecast)==seal['forecast_sha256']
                   and sha(inputs/'runtime-inputs-manifest.json')==seal['runtime_input_inventory_sha256'],'Final seal changed')
    common.dump(root/'profile-index.json',{'profiles':profiles,'PD_profiles':pd,'scientific_verdict':'INCONCLUSIVE'})
    return completed
