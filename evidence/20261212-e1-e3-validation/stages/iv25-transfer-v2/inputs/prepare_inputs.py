"""Pinned InternVL2.5 CPU input banks and post-forecast open arrival materializer.

No torch, tokenizer, transformers, network, model import or GPU operation.
Image tiles and V here are CPU expectations, never native observations.
"""
import argparse
import collections
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import stat
import sys
from PIL import Image, __version__ as PILLOW_VERSION
from anchor_recipe import POLICY, describe
from wire_v2 import payload_bytes, encoded, sha

MODEL='OpenGVLab/InternVL2_5-8B'
REVISION='e9e4c0dc1db56bfab10458671519b7fa3dd29463'
PINS={'anchor_manifest':'13d0de7d3641245ffc93265137a9c23bcad4c6c3612fb425633cd334d8a3c518',
      'anchor_recipe':'270a954dee1ded51b671a814bd5987bcd4a5c783b3775c2031e14cbc73b3d61f',
      'source_manifest':'6af6241d76cbb4b503600bb4383b682392c0c6659be845f9155690a39276ea4f',
      'source_entities':'15cd703ba6a3c7c54a4284b8a93e30f75321145bcd3ff93ad21b25f8193afe6e',
      'wire':'7a39d316fa86b862ecfd84bb92853480da4be2b30d28638dc84fe132f1ae4f02',
      'client':'d1538ea1427e013c46b7c93abcae5a7e38ee4005b8ecb98cae68f21a6f91d6c4'}
CAL=[1,3,5,7,10]
HELD=[6,13]
LAYOUTS={'1e3pd':{'encoders':1,'pd':3},'2e2pd':{'encoders':2,'pd':2},'3e1pd':{'encoders':3,'pd':1}}
ORDERS={'R1':list(LAYOUTS),'R2':list(reversed(LAYOUTS))}
SLO={'ttft_ms':2000,'tpot_ms':50,'scope':'Descriptive reference; no prediction/gain/equivalence gate is implied.'}
RESERVED=16384


def require(ok,message):
    if not ok:raise ValueError(message)


def checked(path):
    path=Path(os.path.abspath(path))
    for part in (path,*path.parents):
        try:s=part.lstat()
        except FileNotFoundError:continue
        require(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&1024,'Input/output alias forbidden')
    return path


def relative(root,name):
    require(isinstance(name,str) and name and ':' not in name and '\\' not in name and not Path(name).is_absolute() and '..' not in Path(name).parts,'Unsafe relative path')
    p=checked(root/name);require(p.resolve().is_relative_to(root.resolve()),'Path escapes root');return p


def fresh(output,*sources):
    output=checked(output);require(not os.path.lexists(output),'Output must be fresh')
    for source in sources:
        source=checked(source)
        require(not output.resolve().is_relative_to(source.resolve()) and not source.resolve().is_relative_to(output.resolve()),'Input/output overlap')
    output.mkdir(parents=True,exist_ok=False);return output


def load(path):return json.loads(Path(path).read_bytes())
def write(path,value):Path(path).write_bytes(encoded(value)+b'\n')


def inventory(root,exclude='prepared-manifest.json'):
    rows=[]
    for p in sorted(Path(root).rglob('*')):
        checked(p)
        if p.is_file() and p.relative_to(root).as_posix()!=exclude:
            raw=p.read_bytes();rows.append({'path':p.relative_to(root).as_posix(),'bytes':len(raw),'sha256':sha(raw)})
    return rows


def verify_inventory(root,pin=None,filename='prepared-manifest.json'):
    root=checked(root);raw=(root/filename).read_bytes()
    require(pin is None or sha(raw)==pin,'Manifest SHA differs')
    d=json.loads(raw);names=set()
    require(isinstance(d.get('files'),list) and d['files'],'Empty inventory')
    for row in d['files']:
        require(row['path'] not in names,'Duplicate inventory path');names.add(row['path'])
        data=relative(root,row['path']).read_bytes()
        require(len(data)==row['bytes'] and sha(data)==row['sha256'],'Inventory byte identity differs')
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if checked(p).is_file() and p.name!=filename}
    require(names==actual,'Inventory leaf set differs')
    return d


def generation(output):
    require(type(output) is int and output in (8,64),'Only fixed output8/64')
    return {'model':MODEL,'temperature':0,'seed':0,'max_tokens':output,'ignore_eos':True,
            'stream':True,'stream_options':{'include_usage':True}}


def make_entity(entity_id,workload,relative_image,raw,prompt,output,split,**extra):
    with Image.open(io.BytesIO(raw)) as image:
        width,height=image.size;require(image.format=='JPEG','Expected exact source JPEG bytes')
    tile=describe(width,height)
    row={'entity_id':entity_id,'workload_id':workload,'source_split':split,
         'image_relative_path':relative_image,'image_mime_type':'image/jpeg','image_sha256':sha(raw),'image_bytes':len(raw),
         'width':width,'height':height,'prompt':prompt,'prompt_sha256':sha(prompt.encode()),'generation':generation(output),
         'requested_visual_tokens':tile['cpu_expected_visual_tokens'],'expected_tile_count':tile['cpu_expected_tile_count'],
         'cpu_expected_visual_tokens':tile['cpu_expected_visual_tokens'],'actual_visual_tokens':None,'actual_tile_count':None,
         'original_image_count':1,'CPU_annotation_scope':'Pinned pure InternVL tile geometry; not native model observation.',**extra}
    body=payload_bytes(row,raw);row.update(payload_sha256=sha(body),payload_bytes=len(body))
    return row


def sequence(ids,seed,count):
    rng=random.Random(seed);out=[]
    while len(out)<count:
        shuffled=list(ids);rng.shuffle(shuffled);out.extend(shuffled)
    return out[:count]


def phase(root,entities_sha,entities,path,phase_name,ids,count,seed,policy,duration,primary,maximum,block='calibration',drain=30,offsets=None,prefix=None):
    target=relative(root,path);target.mkdir(parents=True,exist_ok=False)
    ordered=sequence(ids,seed,count);schedule=target/'schedule.jsonl';prefix=prefix or 'sel4-iv25-'+path.replace('/','-')
    with schedule.open('xb') as stream:
        for index,key in enumerate(ordered):
            offset=0 if offsets is None else offsets[index]
            stream.write(encoded({'index':index,'request_id':f'{prefix}-{index:06d}','entity_id':key,'offset_ns':offset,'payload_sha256':entities[key]['payload_sha256']})+b'\n')
    workload={entities[key]['workload_id'] for key in ids};require(len(workload)==1,'Mixed workload manifest')
    m={'schema_version':1,'workload_id':next(iter(workload)),'phase':phase_name,'load_id':phase_name,'block':block,
       'arrival_policy':policy,'duration_s':duration,'primary_start_s':primary[0],'primary_end_s':primary[1],
       'max_inflight':maximum,'recommended_drain_s':drain,'entities_file':'entities.jsonl','entities_sha256':entities_sha,
       'schedule_file':schedule.relative_to(root).as_posix(),'schedule_sha256':sha(schedule.read_bytes()),'slo':SLO}
    write(target/'manifest.json',m);return {'manifest':(target/'manifest.json').relative_to(root).as_posix(),'manifest_sha256':sha((target/'manifest.json').read_bytes()),'schedule_sha256':m['schedule_sha256'],'request_count':count}


def client_check(root,records):
    spec=importlib.util.spec_from_file_location('iv_transfer_client_check',Path(__file__).with_name('client_v2.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    results=[]
    for row in records:
        m,requests,payloads,identity=module.prepare_inputs(root,root/row['manifest'])
        require(len(requests)==row['request_count'],'Client did not accept entire bank')
        results.append({'manifest':row['manifest'],'request_count':len(requests),'unique_payloads':len(payloads),'source_sha256':identity})
    return results


def build(source,anchors,output):
    source,anchors=checked(source),checked(anchors)
    verify_inventory(source,PINS['source_manifest']);require(sha((source/'entities.jsonl').read_bytes())==PINS['source_entities'],'Wrong original E3 source cohort')
    manifest_raw=(anchors/'manifest.json').read_bytes();require(sha(manifest_raw)==PINS['anchor_manifest'],'Wrong anchor byte witness')
    am=json.loads(manifest_raw);require(am['policy']==POLICY,'Anchor processor policy differs')
    for key,file in [('wire','wire_v2.py'),('client','client_v2.py'),('anchor_recipe','anchor_recipe.py')]:
        require(sha(Path(__file__).with_name(file).read_bytes())==PINS[key],'Copied dependency source differs')
    output=fresh(output,source,anchors);(output/'images/anchors').mkdir(parents=True);(output/'images/MMMU').mkdir(parents=True)
    rows=[];anchor_rows={}
    for a in am['anchors']:
        raw=relative(anchors,a['image_path']).read_bytes();require(sha(raw)==a['image_sha256'],'Anchor image changed')
        T=a['cpu_expected_tile_count'];require(T in CAL+HELD,'Unexpected anchor')
        name=f'images/anchors/T{T}.jpg';(output/name).write_bytes(raw)
        split='calibration' if T in CAL else ('heldout_interpolation' if T==6 else 'heldout_support_extrapolation')
        key=f'iv-{"cal" if T in CAL else "held"}-T{T:02d}'
        row=make_entity(key,'iv_calibration_o8',name,raw,'Describe this image briefly.',8,split,anchor_T=T,anchor_source_sha256=a['image_sha256'])
        require(row['expected_tile_count']==T,'Anchor geometry differs');rows.append(row);anchor_rows[T]=row
    require(set(anchor_rows)==set(CAL+HELD),'Missing anchor')
    original=[json.loads(line) for line in (source/'entities.jsonl').read_bytes().splitlines()]
    real={int(x['entity_id'].rsplit('-',1)[1]):x for x in original if x['entity_id'].startswith('e3-Cold-o64-')}
    require(set(real)==set(range(720)),'Original 720 ordered occurrences missing')
    for index in range(720):
        old=real[index];raw=relative(source,old['image_relative_path']).read_bytes();require(sha(raw)==old['image_sha256'],'Original MMMU image changed')
        require(old['source_split']==('PD_calibration' if index<16 else 'heldout'),'Original16/704 split differs')
        name=f'images/MMMU/{index:04d}.jpg';(output/name).write_bytes(raw)
        row=make_entity(f'iv-Cold-o64-{index:04d}','ColdMMMU_o64',name,raw,old['prompt'],64,old['source_split'],
             source_entity_id=old['source_entity_id'],source_occurrence=index,source_image_sha256=old['image_sha256'],
             source_e3_entity_id=old['entity_id'],source_e3_payload_sha256=old['payload_sha256'])
        rows.append(row)
    require(len({r['entity_id'] for r in rows})==727,'Entity count or identity collision')
    with (output/'entities.jsonl').open('xb') as stream:
        for row in rows:stream.write(encoded(row)+b'\n')
    entities={r['entity_id']:r for r in rows};esha=sha((output/'entities.jsonl').read_bytes());records=[];cal_index=[]
    for T in CAL+HELD:
        split='calibration' if T in CAL else 'heldout';key=anchor_rows[T]['entity_id'];paths={}
        for pi,(name,count,policy,duration,primary,maximum) in enumerate([
             ('warm',12,'serial',120,(0,120),1),('serial',24,'serial',240,(0,240),1),
             ('backlog',RESERVED,'closed_loop',45,(15,45),64)]):
            record=phase(output,esha,entities,f'{split}/T{T}/{name}',name,[key],count,613250100+100*T+pi,policy,duration,primary,maximum,block=split)
            records.append(record);paths[name]=record
        cal_index.append({'B':'B1','anchor_T':T,'anchor_V':256*T,'split':split,'entity_id':key,'phases':paths})
    seed_ids=[f'iv-Cold-o64-{i:04d}' for i in range(16)]
    seed=phase(output,esha,entities,'pd_calibration/o64/seeds','PD_seed',seed_ids,16,613250864,'serial',240,(0,240),1,block='PD_calibration')
    records.append(seed)
    require(len({entities[k]['image_sha256'] for k in seed_ids}&{r['image_sha256'] for r in rows if r['source_split']=='heldout'})==0,'PD/heldout image SHA overlap')
    write(output/'input-plan.json',{'schema_version':1,'model':MODEL,'revision':REVISION,'policy':POLICY,
          'calibration_T':CAL,'heldout_T':HELD,'calibration_index':cal_index,'PD_seed_manifest':seed['manifest'],
          'counts':{'entities':727,'synthetic':7,'MMMU_occurrences':720,'PD_seed_occurrences':16,'heldout_occurrences':704},
          'backlog_reserved_slots':RESERVED,'all_output_lengths':[8,64],'native_observations':None,'GPU_calls':0,'scientific_verdict':'INCONCLUSIVE'})
    held=[r for r in rows if r['source_split']=='heldout'];seeds=[entities[k] for k in seed_ids]
    write(output/'train-heldout-split.json',{'schema_version':1,'PD_calibration_source_ids':[r['source_entity_id'] for r in seeds],
          'heldout_source_ids':[r['source_entity_id'] for r in held],'PD_occurrences':16,'heldout_occurrences':704,
          'heldout_unique_image_SHA':len({r['image_sha256'] for r in held}),'source_ID_overlap':False,'image_SHA_overlap':False,
          'weight_policy':'704 ordered source occurrences retain equal catalogue weights, including duplicate image bytes. No deduplication or heldout-driven selection.',
          'scope':'Previously exposed source cohort, not a new blind dataset. No native V or quality assertion.'})
    checked_rows=client_check(output,records);write(output/'client-compatibility.json',{'schema_version':1,'GPU_calls':0,'manifests':checked_rows})
    write(output/'provenance.json',{'schema_version':1,'source_pins':PINS,'processor_policy':POLICY,'model':MODEL,'revision':REVISION,
          'software':{'python':sys.version.split()[0],'pillow':PILLOW_VERSION},
          'image_policy':'Anchor and720 MMMU source bytes copied exactly. No re-encoding, resize, prompt mutation or thinking flags.',
          'source_labels':{'MMMU':'E3-capacity-v2/e3/prepared','anchors':'non-Qwen-preparation/anchors/prepared'},
          'limitations':['CPU expected T and V only; native qualification remains mandatory.','One original image/request; T tiles never used as request denominator.','Stage0 may already have exposed synthetic witnesses; this is not blind quality evaluation.']})
    write(output/'prepared-manifest.json',{'schema_version':1,'kind':'InternVL25_static_prepared_inventory','files':inventory(output)})
    verify_inventory(output);return rows


def traffic_log(prepared,output):
    prepared,output=checked(prepared),checked(output);verify_inventory(prepared)
    require(not os.path.lexists(output),'Traffic log must be fresh');require(not Path(output).resolve().is_relative_to(prepared.resolve()),'Traffic log must be separate from prepared inventory')
    rows=[json.loads(x) for x in (prepared/'entities.jsonl').read_bytes().splitlines()]
    features={r['entity_id']:{'visual_tokens':r['cpu_expected_visual_tokens'],'expected_tile_count':r['expected_tile_count'],
              'image_sha256':r['image_sha256'],'payload_sha256':r['payload_sha256'],'error':None} for r in rows}
    held=[r['cpu_expected_visual_tokens'] for r in rows if r['source_split']=='heldout']
    write(output,{'schema_version':1,'kind':'CPU_processor_traffic_feature_log','actual_native_V_populated':False,'GPU_calls':0,
          'model':MODEL,'revision':REVISION,'processor_policy':POLICY,'prepared_manifest_sha256':sha((prepared/'prepared-manifest.json').read_bytes()),
          'entities_sha256':sha((prepared/'entities.jsonl').read_bytes()),'entities':features,'heldout_occurrence_count':704,
          'heldout_equal_occurrence_moments':{'mean_V':sum(held)/len(held),'mean_V_squared':sum(x*x for x in held)/len(held)},
          'annotation_source_sha256':PINS['anchor_recipe'],'scope':'CPU geometry expectation256*T. Native request-bound V must be checked before fitting or service claims.'})


def poisson_offsets(rate,seed):
    require(type(rate) in (float,int) and math.isfinite(rate) and rate>0,'Invalid positive rate')
    rng=random.Random(seed);at=0.;out=[]
    while True:
        at+=rng.expovariate(rate)
        if at>=120:break
        offset=round(at*10**9)
        if offset<120*10**9:out.append(offset)
    require(out,'Empty Poisson schedule');return out


def forecast_rate(f):
    require(isinstance(f,dict) and isinstance(f.get('outputs'),list),'Explicit frozen outputs required')
    hits=[r for r in f['outputs'] if r.get('output_tokens')==64]
    require(len(hits)==1 and type(hits[0].get('base_rate')) in (int,float) and math.isfinite(hits[0]['base_rate']) and hits[0]['base_rate']>0,'Exactly one positive o64 base rate')
    return hits[0]['base_rate']


def materialize(static,forecast,output):
    static,forecast=checked(static),checked(forecast);verify_inventory(static);fraw=forecast.read_bytes();f=json.loads(fraw)
    static_pin=sha((static/'prepared-manifest.json').read_bytes());require(f.get('static_prepared_manifest_sha256')==static_pin,'Forecast/static input identity differs')
    rate=forecast_rate(f);output=fresh(output,static,forecast)
    for p in sorted(static.rglob('*')):
        if p.is_file():
            dest=relative(output,p.relative_to(static).as_posix());dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
    rows=[json.loads(x) for x in (output/'entities.jsonl').read_bytes().splitlines()];entities={r['entity_id']:r for r in rows}
    held=[r['entity_id'] for r in rows if r['source_split']=='heldout' and r['generation']['max_tokens']==64]
    require(len(held)==704,'Heldout target must be all704 original occurrences');esha=sha((output/'entities.jsonl').read_bytes());records=[];cells=[]
    for ri,(order,layouts) in enumerate(ORDERS.items()):
        for layout in layouts:
            for li,(load,factor) in enumerate([('low',.85),('high',1.15)] if order=='R1' else [('high',1.15),('low',.85)]):
                seed=613251000+ri*100+({'low':0,'high':1}[load]);offsets=poisson_offsets(rate*factor,seed)
                path=f'v1/{order}/{layout}/o64-{load}';record=phase(output,esha,entities,path,load,held,len(offsets),613252000+ri,
                    'absolute_open_loop',120,(30,120),len(offsets),block=order,drain=420,offsets=offsets,prefix=f'sel4-iv25-{order}-o64-{load}')
                manifest=output/record['manifest'];d=json.loads(manifest.read_bytes())
                d.update(output_tokens=64,base_rate=rate,rate_factor=factor,offered_rate_rps=rate*factor,forecast_sha256=sha(fraw),
                         static_prepared_manifest_sha256=static_pin,execution_ready=True)
                write(manifest,d);record['manifest_sha256']=sha(manifest.read_bytes());record.update(arrival_seed=seed,rate_factor=factor);records.append(record)
                dep=f'IV25/heldout/{order}/{layout}'
                cells.append({'order':order,'layout':layout,'output_tokens':64,'mode':load,'load_id':load,
                     'deployment_relative':dep,'run_relative':dep+f'/o64-{load}/service','input_root_relative':'runtime_inputs',
                     'manifest_relative':record['manifest'],'expected_max_inflight':len(offsets)})
    write(output/'evaluation-plan.json',{'schema_version':1,'orders':list(ORDERS),'layouts':LAYOUTS,'outputs':[64],'duration_s':120,
          'primary_seconds':[30,120],'combined_drain_s':420,'SLO':SLO,'cells':cells,'forecast_sha256':sha(fraw),
          'static_prepared_manifest_sha256':static_pin,'rate_factors':{'low':.85,'high':1.15},'scientific_verdict':'INCONCLUSIVE'})
    checked_rows=client_check(output,records)
    write(output/'materialization.json',{'schema_version':1,'kind':'InternVL25_frozen_forecast_open_arrivals','forecast_sha256':sha(fraw),
          'static_prepared_manifest_sha256':static_pin,'manifests':records,'client_compatibility':checked_rows,
          'common_randomness':'Identical entire schedule/image/generation/IDs across layouts within round/load; two rounds use distinct fixed seeds.',
          'max_inflight_policy':'Entire realized frozen schedule size, never global128.'})
    write(output/'runtime-inputs-manifest.json',{'schema_version':1,'forecast_sha256':sha(fraw),'static_prepared_manifest_sha256':static_pin,
          'files':inventory(output,'runtime-inputs-manifest.json')})
    require(sha(forecast.read_bytes())==sha(fraw),'Forecast changed');verify_inventory(static)
    return cells


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    b=sub.add_parser('build')
    for name in ('source','anchors','output'):b.add_argument('--'+name,type=Path,required=True)
    b.add_argument('--traffic-log',type=Path,required=True)
    m=sub.add_parser('materialize')
    for name in ('static','forecast','output'):m.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args(argv)
    if args.command=='build':
        rows=build(args.source,args.anchors,args.output);traffic_log(args.output,args.traffic_log);print(json.dumps({'entities':len(rows),'GPU_calls':0}))
    else:print(json.dumps({'service_cells':len(materialize(args.static,args.forecast,args.output)),'GPU_calls':0}))


if __name__=='__main__':main()
