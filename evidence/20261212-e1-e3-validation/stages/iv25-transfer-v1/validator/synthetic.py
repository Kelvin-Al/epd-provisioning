"""Paired T6 and T13 validation using the same frozen per-image reader as calibration."""
import argparse,hashlib,json,math,sys,subprocess,tempfile
from pathlib import Path
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def require(ok,reason):
    if not ok:raise ValueError(reason)
def compare(forecast,observed):
    methods={'full_lane':('media_pool','processor','worker_X'),'worker_only':('worker_X',),
             'GPU_inverse':('GPU',),'serial_inverse':('serial_API',)}
    require(set(observed)=={6,13},'both_anchors_required')
    predictions={v['T']:v['predicted_demand_ms'] for v in forecast['synthetic_anchor_forecasts']}
    require(set(predictions)==set(observed),'frozen_tile_targets_required')
    rows=[];errors={key:[] for key in methods}
    for t in [6,13]:
        actual=observed[t]['E_ready_rps']
        require(math.isfinite(actual) and actual>0,'missing_actual_E_ready_rate')
        for name,lanes in methods.items():
            values=[predictions[t].get(lane) for lane in lanes]
            valid=all(type(v) in (float,int) and math.isfinite(v) and v>0 for v in values)
            predicted=1000/max(values) if valid else None
            ape=100*abs(predicted-actual)/actual if valid else None
            if valid:errors[name].append(ape)
            rows.append(dict(method=name,T=t,observed_E_ready_rps=actual,predicted_rps=predicted,
                        APE_percent=ape,status='finite' if valid else 'ABSTAIN'))
    return {'per_tile':rows,'MAPE_percent':{name:math.fsum(vals)/2 if len(vals)==2 else None for name,vals in errors.items()},
            'scope':'Concurrent native E-ready response in the 30s primary C64 interval. Backpressure can depress response. No peak assumption.'}

def evaluate(root,source,freeze):
    code=root/'code';prepared=code/'inputs/prepared';dep=root/'IV25/heldout/synthetic'
    require(sha(code/'freeze.json')==freeze and Path(__file__).resolve()==(code/'validator/synthetic.py').resolve(),'wrong_code')
    for row in read(code/'freeze.json')['files']:
        p=code/row['path']
        require(p.resolve().is_relative_to(code.resolve()) and not p.is_symlink() and sha(p)==row['sha256'],'frozen_inventory_differs')
    sys.path.insert(0,str(code/'cal'))
    from iv_tile_predictor import synthetic_holdout_diagnostics
    seal=read(root/'preheldout-seal.json');identity=read(root/'source-identity.json')
    require(seal['source_freeze_commit']==source==identity['public_commit'] and seal['source_freeze_sha256']==freeze==identity['freeze_sha256']
            and seal['forecast_sha256']==sha(root/'forecast.json') and seal['heldout_deployments_started']==0
            and seal['job_id']==read(root/'allocation.json')['job_id']
            and seal['plan_sha256']==sha(code/'plan/protocol.json') and seal['sealed_mono_ns']<read(dep/'status.json')['started_mono_ns']
            and read(root/'seal-host-witness.json')['seal_sha256']==sha(root/'preheldout-seal.json'),'unbound_or_late_seal')
    forecast=read(root/'forecast.json')
    require(forecast['contract']=='iv25' and forecast['status']=='frozen_conditional_forecasts','missing_frozen_forecast')
    settings=read(code/'plan/protocol.json')['settings']
    pin=hashlib.sha256(json.dumps(settings,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    closed=read(root/'closed-index/synthetic-heldout.json')['profiles']
    require(len(closed)==4,'missing_profile')
    observed={}
    with tempfile.TemporaryDirectory() as temp:
        for t in (6,13):
            phases={}
            for phase in ['serial','backlog']:
                local=Path(temp)/f'T{t}-{phase}.json'
                s,=[r for r in closed if r['expected_v']==256*t and r['phase']==phase]
                path=root/'profiles/IV25/heldout/synthetic'/f'V{256*t}'/(phase+'.json')
                require(path==root/s['file'] and sha(path)==s['sha256'],'profile_changed')
                command=[sys.executable,'-B',str(code/'cal/reduce_profile.py'),'analyze','--deployment',str(dep),
                         '--run-dir',str(dep/f'V{256*t}'/phase),'--inputs',str(prepared),
                         '--manifest',str(prepared/f'heldout/T{t}'/phase/'manifest.json'),
                         '--phase',phase,'--contract','iv25','--code-root',str(code/'runtime'),
                         '--runtime-qualification',str(root/'qualification/runtime.json'),
                         '--token-log',str(code/'inputs/cpu-traffic-features.json'),'--output',str(local),
                         '--expected-v',str(t*256),'--expected-settings-sha256',pin,
                         '--expected-inputs-sha256',sha(prepared/'prepared-manifest.json'),'--input-inventory','prepared-manifest.json']
                subprocess.run(command,check=True)
                a,b=read(path),read(local)
                for q in (a,b):q.pop('reduced_utc',None)
                require(a==b and b['qualification']['calibration_fit_eligible'] is True and b['iv25_native_proof']['qualified'] is True
                        and b['actual_anchor_V']==t*256 and b['actual_native_V_histogram']=={str(256*t):b['counts']['encoded_images']},
                        'ineligible_or_unreproducible_anchor_observation')
                phases[phase]=b
            base=phases['backlog']
            observed[t]={'source_qualified':True,'T':t,'actual_native_V':t*256,'demand_ms':{**base['normalized_lane_ms'],
                         'GPU':base['CUDA_elapsed_ms_per_image'],'serial_API':phases['serial']['serial_api_mean_ms']},
                         'E_ready_rps':base['native_E_ready']['primary_rps'],'SSE_rps':base['completion_windows']['primary']['SSE_success_DONE_rps'],
                         'encoder_only_interpretation':base['encoder_only_interpretation']}
    return {'source':source,'source_freeze_sha256':freeze,'forecast_sha256':sha(root/'forecast.json'),
            'measurements':observed,'native_E_ready_comparison':compare(forecast,observed),
            'demand_comparison':synthetic_holdout_diagnostics(forecast,list(observed.values())),
            'scientific_verdict':'INCONCLUSIVE','scope':'Two synthetic geometries excluded from fit but also used for readiness. Equal anchor weights. No revision after seal.'}
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('capture-root','source-commit','freeze-sha256','output'):p.add_argument('--'+key,required=True)
    args=p.parse_args()
    res=evaluate(Path(args.capture_root).resolve(),args.source_commit,args.freeze_sha256)
    with Path(args.output).open('x',encoding='utf8') as f:json.dump(res,f,allow_nan=False,indent=2)

