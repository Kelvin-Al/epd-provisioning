"""Stage0 mechanical audit. No throughput/semantic-quality/campaign PASS."""
import hashlib
import json
from pathlib import Path
import re
from contracts import requests,require,digest,MODEL,REV,SIF

def rows(path):return [json.loads(x) for x in Path(path).read_bytes().splitlines() if x.strip()]
def doc(path):return json.loads(Path(path).read_bytes())

def audit(root,package):
    root,package=map(Path,(root,package));issues=[];sources={};cells=[]
    def read(path):
        raw=path.read_bytes();sources[path.relative_to(root).as_posix()]={'sha256':digest(raw),'bytes':len(raw)};return json.loads(raw)
    def lines(path):
        raw=path.read_bytes();sources[path.relative_to(root).as_posix()]={'sha256':digest(raw),'bytes':len(raw)};return [json.loads(x) for x in raw.splitlines() if x.strip()]
    try:
        q=read(root/'qualification.json');sq=read(root/'deployment/source-qualification.json');state=read(root/'deployment/status.json');config=read(root/'deployment/deployment-config.json');run=read(root/'client/run.json');events=lines(root/'client/events.jsonl')
        require(q['audit_verdict']=='PASS' and q['model']==MODEL and q['revision']==REV,'Fresh qualification missing')
        require(q['SIF_sha256']==SIF and q['GPU_count']==2 and q['GPU_class']=='H800' and q['qualified_model']['file_count']==21,'Wrong fresh source/hardware model qualification')
        require(q['expected_native_model_source_sha256']==digest((package/'harness/native_internvl_stage0.py').read_bytes()),'Expected native source not bound to this package')
        require(digest((root/'model-review.json').read_bytes())==q['model_review_sha256'] and digest((root/'model-manifest.json').read_bytes())==q['model_manifest_sha256'],'Copied model/review records differ from preflight')
        resolution=read(root/'module-resolution.json')
        require(resolution['all_verified'] is True and digest((root/'module-resolution.json').read_bytes())==q['module_resolution_sha256'],'Prelaunch module origins unverified')
        require(config['encoders']==1 and config['pd']==1 and config['encoder_max_seqs']==1,'Wrong actual layout')
        require(config['settings']['mm_processor_kwargs']=={} and config['settings']['max_model_len']==8192 and config['settings']['kv_bytes'] is None and config['settings']['pd_gpu_memory_utilization']==.85,'Native policy/KV command changed')
        require(sq['runtime_qualification_sha256']==digest((root/'qualification.json').read_bytes()),'Source qualification not bound to fresh record')
        require(sq['config_sha256']==digest((root/'deployment/deployment-config.json').read_bytes()),'Source qualification deployment config binding differs')
        require(sq['source_sha256']['client']==digest((package/'client.py').read_bytes()),'Client source identity differs')
        require(len(sq['cpu_policy']['allocated_logical_ids'])==16 and len(sq['cpu_policy']['client_logical_ids'])==2 and len(sq['cpu_policy']['server_logical_ids'])==14,'CPU partition differs')
        roles={(r['role'],r['instance']):r for r in sq['roles']};require(set(roles)=={('encoder',1),('pd',1)},'Two actual roles required')
        for key,role in roles.items():
            role_config=read(root/'deployment'/role['config_file'])
            require(digest((root/'deployment'/role['config_file']).read_bytes())==role['config_sha256'] and role_config['role']==key[0] and role_config['instance']==key[1],'Actual role config SHA/identity differs')
        require(all(state.get(k) is True for k in ('children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped')) and state.get('cleanup_deadline_reached') is False and state['execution']=='completed','Actual cleanup incomplete')
        require(state['started_mono_ns']<=run['started_mono_ns']<=run['finished_mono_ns']<=state['finished_mono_ns'],'Probe epoch outside deployment')
        drain=read(root/'deployment/drains/stage0.json');require(drain['complete'] is True and len(drain['observations'])>=2,'Actual backend drain missing')
        require(run['finished_mono_ns']<=drain['observations'][-1]['time_ns']<=state['finished_mono_ns'],'Drain clock outside actual closure')
        traces=[]
        for p in sorted((root/'deployment/traces').rglob('*.jsonl')):
            for row in lines(p):
                key=(row.get('role'),row.get('instance'));require(key in roles,'Unknown trace role')
                role=roles[key]
                require(row.get('schema')=='epd-selection-batching-v1' and row.get('deployment_id')=='deployment' and row.get('config_sha256')==role['config_sha256'] and row.get('pid') in role['observed_pids'],'Trace source/PID/config differs')
                require(row.get('mode')==('on' if key[0]=='encoder' else 'off'),'Observer role changed')
                traces.append(row)
        hooksha=digest((package/'harness/runtime_hook.py').read_bytes())
        for key in roles:
            ready=[r for r in traces if (r['role'],r['instance'])==key and r.get('event')=='runtime_ready']
            require(ready and all(r['hook_source_sha256']==hooksha and r['native_profile_enabled'] is (key[0]=='encoder') for r in ready),'Actual worker hook/native identity missing')
            resolutions=[r for r in traces if (r['role'],r['instance'])==key and r.get('event')=='internvl_module_resolution']
            native=[m for r in resolutions for m in r.get('modules',[]) if m['module']=='vllm.model_executor.models.internvl']
            require(native and all(m['sha256']==q['expected_native_model_source_sha256'] and m['in_task_runtime'] is True for m in native),'Actual native parser/model source not resolved in both roles')
        review=read(root/'model-review.json');reviewed={x['sha256'] for x in review['reviewed_files'] if x['file'].endswith('.py')}
        custom=[m for r in traces if r.get('event')=='internvl_module_resolution' for m in r.get('custom_sources',[])]
        require(custom and all(m['in_owned_modules_cache'] and (m['sha256'] in reviewed or m['sha256']==digest(b'')) for m in custom),'Actual remote-code/tokenizer module source is missing or unreviewed')
        require(not any(r.get('event')=='guard_failure' for r in traces),'Observed runtime guard failure')
        begin,end=run['started_mono_ns'],run['finished_mono_ns']
        require(run['source_sha256']['client']==digest((package/'client.py').read_bytes()) and run['source_sha256']['input_manifest']==digest((package/'inputs/manifest.json').read_bytes()) and run['events_sha256']==digest((root/'client/events.jsonl').read_bytes()),'Client run/source/journal hash binding differs')
        require(state['started_mono_ns']<=state['ready_mono_ns']<=begin,'Invalid ready epoch')
        require(not any(r['role']=='pd' and r.get('event') in ('physical_forward','internvl_vision_started','internvl_unattributed_vision','internvl_tensor_observed') and state['ready_mono_ns']<=r['time_ns']<=state['finished_mono_ns'] for r in traces),'PD vision observed after actual serving readiness')
        results={}
        for e in events:
            if e['event']=='result':require(e['request_id'] not in results,'Duplicate terminal');results[e['request_id']]=e
        expected=requests(package);require(set(results)=={r['request_id'] for r in expected},'Not all six fixed probes are terminal')
        hashes=[]
        for req in expected:
            rid=req['request_id'];checks={};cell={'request_id':rid,'expected_T':req['expected_T'],'expected_V':req['expected_V'],'output_tokens':req['output_tokens']}
            try:
                result=results[rid]
                dispatch=[e for e in events if e.get('event')=='dispatch' and e.get('request_id')==rid]
                require(len(dispatch)==1 and dispatch[0]['payload_sha256']==req['payload_sha256'] and dispatch[0]['start_ns']==result['start_ns'],'Actual dispatch identity missing or duplicated')
                require(result['status']=='success' and result.get('HTTP_status')==200 and result.get('DONE') is True and result['usage']['completion_tokens']==req['output_tokens'] and result['payload_sha256']==req['payload_sha256'],'Probe wire/fixed output/usage unsuccessful')
                selected=[r for r in traces if r.get('request_id')==rid]
                def one(event,role):
                    matches=[r for r in selected if r['event']==event and r['role']==role]
                    require(len(matches)==1,'Missing/duplicate '+role+':'+event);return matches[0]
                actual=one('actual_tokens','encoder');pd=one('pd_prompt_metadata','pd');received=one('internvl_PD_received_metadata','pd')
                require(actual['visual_tokens']==pd['visual_tokens']==req['expected_V'],'Native producer/consumer placeholder V differs')
                require(received['media_types']==['image_embeds'] and received['metadata_tile_count']==req['expected_T'],'PD received raw/mismatched media')
                call=[r for r in traces if r.get('event')=='physical_forward' and any(m.get('request_id')==rid for m in (r.get('members') or []))]
                require(len(call)==1 and call[0]['role']=='encoder' and call[0]['status']=='completed' and call[0]['items']==1 and len(call[0]['members'])==1,'Actual one-original-image forward membership missing')
                member=call[0]['members'][0];mm=member['mm_hash'];hashes.append(mm)
                observed=[r for r in traces if r.get('event')=='internvl_tensor_observed' and r.get('forward_id')==call[0]['forward_id']]
                require(len(observed)==1,'Actual tile tensor observation missing')
                obs=observed[0]
                require(result['start_ns']<=call[0]['start_ns']<=call[0]['end_ns']<=result['end_ns'] and result['start_ns']<=obs['time_ns']<=result['end_ns'],'Physical tile observation outside actual request epoch')
                require(obs['actual_tile_counts']==[req['expected_T']] and obs['pixel_values_rows']==req['expected_T'] and obs['raw_embedding_shape']==[req['expected_T'],256,4096] and obs['logical_image_count']==1 and obs['native_model_source_sha256']==q['expected_native_model_source_sha256'],'Actual tile packing/embedding/member dimensions differ')
                require(member['actual_visual_tokens']==req['expected_V'] and member['image_index']==0,'Tile count misclassified as request count')
                metadata=one('encoder_metadata','encoder')['ec_transfer_params'];require(isinstance(metadata,dict) and set(metadata)=={mm},'Actual metadata/hash lineage differs')
                from internvl_epd_contract import tile_count
                require(tile_count(metadata[mm]['metadata'])==req['expected_T'],'Actual producer tile declaration differs')
                save=[r for r in traces if r.get('event')=='internvl_cache_tensor' and r['role']=='encoder' and r.get('mm_hash')==mm and r['operation']=='cache_save']
                load=[r for r in traces if r.get('event')=='internvl_cache_tensor' and r['role']=='pd' and r.get('mm_hash')==mm and r['operation']=='cache_load']
                require(len(save)==len(load)==1,'Actual save/load missing or repeated')
                require(all(result['start_ns']<=r['time_ns']<=result['end_ns'] for r in save+load),'Cache evidence outside actual request epoch')
                require(save[0]['file_sha256']==load[0]['file_sha256'] and save[0]['file_bytes']==load[0]['file_bytes'],'Transferred embedding file bytes differ')
                require(save[0]['fields']==load[0]['fields']=={'ec_cache':{'dtype':'BF16','shape':[req['expected_V'],4096]}},'Actual cached BF16 shape differs')
                require(not any(r.get('event')=='cache_resident' and r.get('mm_hash')==mm for r in traces),'Unexpected resident cache')
                e_decisions=[r for r in selected if r['event']=='cache_decision' and r['role']=='encoder']
                require(e_decisions and e_decisions[0]['stage']=='ec_miss' and not any(r['stage'] in ('ec_hit','resident') for r in e_decisions),'Encoder request was not source-cold')
                allocation=one('cache_allocation','pd');require(allocation['mm_hash']==mm and allocation['num_encoder_token']==req['expected_V'],'Actual PD cache allocation V/hash differs')
                require(all(begin<=r['time_ns']<=end for r in selected),'Scientific trace outside this fresh probe epoch')
                checks.update(wire_fixed_usage=True,native_tile_V=True,one_original_image=True,strict_metadata_PD=True,actual_embedding_save_load=True,cold_E=True)
                cell.update(actual_T=req['expected_T'],actual_V=req['expected_V'],embedding_file_sha256=save[0]['file_sha256'],forward_id=call[0]['forward_id'],probe_verdict='PASS')
            except (KeyError,ValueError,TypeError) as error:
                cell.update(probe_verdict='INCONCLUSIVE',reason=str(error));issues.append(rid+':'+str(error))
            cell['checks']=checks;cells.append(cell)
        require(len(set(hashes))==6,'Independent request UUID/hash population not six')
        log=(root/'deployment/pd-1.log').read_bytes();sources['deployment/pd-1.log']={'sha256':digest(log),'bytes':len(log)}
        text=log.decode(errors='replace')
        memory=re.findall(r'Available KV cache memory:\s*([0-9.]+) GiB',text);tokens=re.findall(r'GPU KV cache size:\s*([0-9,]+) tokens',text)
        require(memory and tokens,'Actual resolved KV startup fields unknown')
        kv={'resolved_startup_budget_GiB':float(memory[-1]),'resolved_cache_tokens':int(tokens[-1].replace(',','')),'scope':'Startup budget/capacity, not observed peak usage'}
    except (OSError,ValueError,KeyError,TypeError) as error:
        issues.append(str(error));kv=None
    return {'schema_version':1,'kind':'InternVL2_5_stage0_mechanical_runtime_probe','probe_verdict':'PASS' if not issues and len(cells)==6 else 'INCONCLUSIVE','scientific_verdict':'INCONCLUSIVE','issues':issues,'requests':cells,'KV_startup':kv,'source_sha256':sources,'limits':['At most six serial requests, no throughput/capacity/SLO/answer-quality claim.','T means physical vision tiles within one original image; logical request denominator remains1.','Actual placeholder/tensor/cache shapes are observed separately from metadata-derived sizes.','Correctness instrumentation includes CPU tensor metadata conversion and whole embedding-file hashing; not observer-off performance.','No PD isolation throughput/seed replay or general non-Qwen runtime qualification beyond these fixed probes.']}
