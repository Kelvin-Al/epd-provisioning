"""Single-allocation staged runner. Predictions are sealed before fresh validation."""
import argparse,hashlib,json,os,random,signal,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
from pool import Pool

def write(p,v): p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(v,indent=2)+'\n')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); a=p.parse_args(); root=a.root; code=root/'code'
    started=time.monotonic(); hard_end=min(started+148*60, time.monotonic()+datetime(2026,12,4,9,55,tzinfo=timezone.utc).timestamp()-time.time())
    ledger={'schema_version':1,'execution':'preparing','started_utc':datetime.now(timezone.utc).isoformat(),'attempts':[],'scientific_verdict':'INCONCLUSIVE'}
    write(root/'progress.json',ledger)
    def stop(sig,frame): raise InterruptedError('allocation_stop')
    for sig in (signal.SIGTERM,signal.SIGINT): signal.signal(sig,stop)
    def command(args,timeout=600,phase_end=None,pool=None):
        if time.monotonic()>=hard_end: raise TimeoutError('main_phase_budget_exhausted')
        limit=min(hard_end,phase_end if phase_end is not None else hard_end)
        end=min(time.monotonic()+timeout,limit)
        child=subprocess.Popen([sys.executable,'-B',*map(str,args)])
        try:
            while child.poll() is None:
                if pool is not None: pool.healthy()
                if time.monotonic()>=end: raise TimeoutError('phase_time_limit')
                time.sleep(.2)
            if child.returncode: raise subprocess.CalledProcessError(child.returncode,args)
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGTERM)
                try: child.wait(timeout=3)
                except subprocess.TimeoutExpired: child.kill(); child.wait()
    predictor=code/'predictor_implementation/predictor.py'
    pred=root/'predictions'; pred.mkdir(); profiles=root/'profiles'; profiles.mkdir()
    command([predictor,'freeze-rule','--output',pred/'rule.json'])
    unit=root/'unit-cost.json'
    command([code/'hook_implementation/unit_cost.py','--fixture',root/'inputs/image-2304-0.jpg','--output',unit,'--samples','20','--warmup','5'])
    unit_data=json.loads(unit.read_text()); ids=unit_data['identities']
    repeats=1
    def config(cell,phase):
        return {'schema_version':1,'case':cell[0],'pool_workers':int(cell[1:]),'request_prefix':'mech3-','repeats':repeats,
            'fixture_path':str(root/'inputs/image-2304-0.jpg'),'fixture_sha256':ids['fixture_sha256'],'fixture_rgb_sha256':ids['fixture_rgb_sha256'],'phase':phase}
    def client(pool,phase,out,tokens=2304,concurrency=32,requests=0,duration=300,trim=60,seed=9120401,phase_end=None):
        command([code/'harness/client.py','run','--inputs',root/'inputs','--output',out,'--endpoint',f'http://127.0.0.1:{pool.port}/v1/chat/completions',
            '--phase',phase,'--cell',pool.cell,'--seed',seed,'--tokens',tokens,'--concurrency',concurrency,'--requests',requests,
            '--duration',duration,'--trim',trim,'--drain','30'],timeout=duration+45,phase_end=phase_end,pool=pool)
        result=json.loads((out/'run.json').read_text())
        if result.get('status')!='completed' or result['admitted_count']!=result['terminal_count']: raise ValueError('Client lifecycle incomplete')
    def review_token(name,artifact):
        write(root/(name+'-ready.json'),{'file':artifact.relative_to(root).as_posix(),'sha256':sha(artifact),'ready_utc':datetime.now(timezone.utc).isoformat()})
        until=min(time.monotonic()+600,hard_end)
        while not (root/(name+'-reviewed')).exists():
            if time.monotonic()>=until: raise TimeoutError('Frozen prediction review absent')
            time.sleep(2)
        token=json.loads((root/(name+'-reviewed')).read_text())
        if token.get('sha256')!=sha(artifact): raise ValueError('Prediction review token mismatch')
    cells=['N1','N4','P1','P4','X1','X4']; remaining=[c for c in cells if c!='N1']; random.Random(9120487).shuffle(remaining)
    try:
        for cell in ['N1']+remaining:
            deployment=root/'calibration'/cell; row={'phase':'calibration','cell':cell,'directory':deployment.relative_to(root).as_posix(),'status':'started','start_utc':datetime.now(timezone.utc).isoformat()}; ledger['attempts'].append(row);write(root/'progress.json',ledger)
            with Pool(deployment,Path(os.environ['EPD_SOURCE']),cell,config(cell,'calibration')) as pool:
                client(pool,'warm',deployment/'warm',concurrency=1,requests=8,duration=90,trim=0)
                for tokens in (1600,3136,5184):
                    client(pool,'serial'+str(tokens),deployment/f'profile-serial-{tokens}',tokens=tokens,concurrency=1,requests=24,duration=120,trim=0)
                    client(pool,'backlog'+str(tokens),deployment/f'profile-backlog-{tokens}',tokens=tokens,duration=20,trim=0)
            command([predictor,'reduce','--cell-dir',deployment,'--cell',cell,'--placement',cell[0],'--pool-workers',cell[1:],'--output',profiles/(cell+'.json')])
            row.update(status='completed',end_utc=datetime.now(timezone.utc).isoformat());write(root/'progress.json',ledger)
            if cell=='N1':
                command([predictor,'freeze-a','--baseline',profiles/'N1.json','--unit-cost',unit,'--output',pred/'freeze-A.json'])
                repeats=json.loads((pred/'freeze-A.json').read_text())['selected_repeats']
                review_token('freeze-A',pred/'freeze-A.json')
        command([predictor,'freeze-b','--profiles',profiles,'--output',pred/'freeze-B.json'])
        frozen_b=json.loads((pred/'freeze-B.json').read_text())
        if len(frozen_b['predictions'])!=6 or any(v.get('status')!='predicted' for v in frozen_b['predictions']): raise ValueError('Incomplete case predictions')
        review_token('freeze-B',pred/'freeze-B.json')
        order=list(cells); random.Random(9120488).shuffle(order)
        remaining_s=hard_end-time.monotonic()
        # Budget decision before validation, independent of scientific outcomes.
        selected=[(9120401,c) for c in order]+[(9120402,c) for c in reversed(order)]
        latest_dispatch=datetime(2026,12,4,9,45,tzinfo=timezone.utc).timestamp()
        if remaining_s<12*540+300 or time.time()+11*540+150+300>latest_dispatch:
            selected=[(9120401,c) for c in order]+[(9120402,c) for c in reversed(order) if c.endswith('1')]
        if hard_end-time.monotonic()<len(selected)*540+300 or time.time()+(len(selected)-1)*540+150+300>latest_dispatch: raise TimeoutError('Insufficient budget for frozen fallback')
        write(root/'selected-validation-matrix.json',{'arms':selected,'remaining_seconds_at_selection':remaining_s,'selection':'calendar/reservation before validation only','repeats':repeats})
        for seed,cell in selected:
            if hard_end-time.monotonic()<540: raise TimeoutError('No room for complete next arm')
            if time.time()+150+300>latest_dispatch: raise TimeoutError('Next complete admission window exceeds last dispatch')
            deployment=root/'validation'/f'{seed}-{cell}'
            row={'phase':'validation','seed':seed,'cell':cell,'directory':deployment.relative_to(root).as_posix(),'status':'started','start_utc':datetime.now(timezone.utc).isoformat()}; ledger['attempts'].append(row);write(root/'progress.json',ledger)
            setup_end=time.monotonic()+150
            with Pool(deployment,Path(os.environ['EPD_SOURCE']),cell,config(cell,'service')) as pool:
                client(pool,'warm',deployment/'warm',concurrency=1,requests=8,duration=90,trim=0,seed=seed,phase_end=setup_end)
                client(pool,'isolated',deployment/'isolated',concurrency=1,requests=24,duration=120,trim=0,seed=seed,phase_end=setup_end)
                client(pool,'service',deployment/'service',seed=seed)
            row.update(status='completed',end_utc=datetime.now(timezone.utc).isoformat());write(root/'progress.json',ledger)
        ledger['execution']='completed'
    except BaseException as e:
        ledger.update(execution='interrupted' if isinstance(e,(InterruptedError,KeyboardInterrupt)) else 'failed',error_category=type(e).__name__)
        raise
    finally:
        ledger.update(finished_utc=datetime.now(timezone.utc).isoformat(),elapsed_s=time.monotonic()-started)
        write(root/'progress.json',ledger)
if __name__=='__main__': main()
