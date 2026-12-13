"""Independent observed-image physical batch arithmetic, stdlib only.

No scheduler-cap inference, no image/tile confusion, no CPU-busy inference.
"""
import collections
import math


def union_ns(spans):
    end=None;total=0
    for start,stop in sorted(spans):
        if type(start) is not int or type(stop) is not int or stop<start:
            raise ValueError('Integer nonnegative interval required')
        if end is None or start>end:
            total+=stop-start
        elif stop>end:
            total+=stop-end
        end=max(end,stop) if end is not None else stop
    return total


def member_key(member):
    return (member.get('request_id'),member.get('image_index'),member.get('mm_hash'),member.get('actual_visual_tokens'))


def analyze_batches(light,native_workers,*,offered_ids,strict_success_ids,start_ns,cutoff_ns,primary_start_ns,primary_end_ns,capture_end_ns,maximum):
    offered_ids=set(offered_ids);strict_success_ids=set(strict_success_ids)
    issues=collections.Counter();calls={};workers={};gpu={};failed=0;raw_selected=0;PD_calls=0
    def interval(row):
        a,b=row.get('start_ns'),row.get('end_ns')
        return (a,b) if type(a) is int and type(b) is int and start_ns<=a<=b<=capture_end_ns else None
    for row in light:
        if row.get('event')=='physical_forward':
            members=row.get('members',[])
            if not isinstance(members,list):
                issues['nonlist_physical_members']+=1;continue
            ids=[member.get('request_id') for member in members if isinstance(member,dict)]
            selected=bool(set(ids)&offered_ids)
            if row.get('role')=='pd':
                if selected or (type(row.get('time_ns')) is int and start_ns<=row['time_ns']<=capture_end_ns and row.get('items',0)>0):
                    PD_calls+=1
                continue
            if row.get('role')!='encoder':continue
            if not selected:
                if type(row.get('time_ns')) is int and start_ns<=row['time_ns']<=capture_end_ns and row.get('items',0)>0:
                    issues['unbound_encoder_forward_during_phase']+=1
                continue
            raw_selected+=1
            if not set(ids)<=offered_ids:
                issues['cross_phase_physical_members']+=1;continue
            fid=row.get('forward_id');resource=row.get('resource_id');key=(resource,fid)
            if not isinstance(fid,str) or not fid or not isinstance(resource,str) or row.get('call_id')!=fid:
                issues['missing_exact_call_resource_identity']+=1;continue
            if key in calls:
                issues['duplicate_physical_call_id']+=1;continue
            if (type(row.get('items')) is not int or row['items']!=len(members) or not 0<len(members)<=maximum
                or len(ids)!=len(set(ids)) or len(ids)!=len(members)):
                issues['items_members_or_cap_disagree']+=1;continue
            if interval(row) is None:
                issues['invalid_physical_interval']+=1;continue
            good_members=all(isinstance(m,dict) and type(m.get('image_index')) is int and m['image_index']==0
                and m.get('modality')=='image' and isinstance(m.get('mm_hash'),str) and m['mm_hash']
                and type(m.get('actual_visual_tokens')) is int and m['actual_visual_tokens']>0 for m in members)
            if not good_members:
                issues['invalid_original_image_V_hash_membership']+=1;continue
            calls[key]=row
            if row.get('status')!='completed':failed+=1
        elif row.get('event') in ('worker_span','worker_complete') and row.get('role')=='encoder':
            ids=row.get('request_ids',[])
            if not isinstance(ids,list) or not set(ids)&offered_ids:continue
            if not set(ids)<=offered_ids:
                issues['cross_phase_worker_members']+=1;continue
            key=(row.get('resource_id'),row.get('batch_id'))
            if not all(isinstance(x,str) and x for x in key) or len(ids)!=len(set(ids)):
                issues['worker_identity_or_membership_invalid']+=1;continue
            if key in workers:issues['duplicate_worker_batch_id']+=1;continue
            if interval(row) is None:issues['missing_worker_owned_interval']+=1;continue
            if row.get('status')!='completed':issues['worker_span_failed']+=1
            workers[key]=row
    successful={key:row for key,row in calls.items() if row.get('status')=='completed'}
    call_by_fid={row['forward_id']:row for row in successful.values()}
    for record in native_workers:
        for g in record.get('gpu_forwards') or []:
            fid=g.get('forward_id')
            if fid not in call_by_fid:
                if any(m.get('request_id') in offered_ids for m in g.get('members',[])):
                    issues['native_forward_without_completed_physical_record']+=1
                continue
            if fid in gpu:issues['duplicate_native_forward_elapsed']+=1;continue
            expected=call_by_fid[fid]
            if (g.get('call_id')!=fid or g.get('items')!=expected['items']
                or [member_key(x) for x in g.get('members',[])] != [member_key(x) for x in expected['members']]
                or type(g.get('gpu_ms')) not in (int,float) or not math.isfinite(g['gpu_ms']) or g['gpu_ms']<0):
                issues['native_physical_membership_or_elapsed_disagree']+=1;continue
            gpu[fid]=g['gpu_ms']
    hist=collections.Counter();full=collections.Counter();primary=collections.Counter();images=[];resources=collections.defaultdict(list)
    for key,row in successful.items():
        size=len(row['members']);hist[size]+=1
        if start_ns<=row['start_ns']<=row['end_ns']<=cutoff_ns:full[size]+=1
        if primary_start_ns<=row['start_ns']<=row['end_ns']<=primary_end_ns:primary[size]+=1
        w=workers.get((row['resource_id'],row.get('batch_id')))
        if w is None or not (w['start_ns']<=row['start_ns']<=row['end_ns']<=w['end_ns']):
            issues['physical_call_missing_enclosing_worker']+=1
        elif not {m['request_id'] for m in row['members']}<=set(w['request_ids']):
            issues['physical_member_not_worker_owned']+=1
        images.extend((m['request_id'],m['image_index']) for m in row['members'])
    encoded=set(images)
    if len(encoded)!=len(images):issues['image_encoded_more_than_once']+=1
    if not strict_success_ids<={key[0] for key in encoded}:issues['strict_success_missing_completed_forward']+=1
    for row in workers.values():resources[row['resource_id']].append((row['start_ns'],row['end_ns']))
    x_ms=sum(union_ns(v) for v in resources.values())/1e6 if resources else None
    n=len(encoded);g_ms=sum(gpu.values()) if len(gpu)==len(successful) and successful else None
    if len(gpu)!=len(successful):issues['missing_native_GPU_elapsed_for_physical_calls']+=1
    hist_dict=lambda values:{str(k):v for k,v in sorted(values.items())}
    return {'source_capture_issues':dict(issues),'raw_selected_physical_records':raw_selected,
        'successful_forward_calls':len(successful),'failed_forward_calls':failed,'PD_vision_calls_observed':PD_calls,
        'logical_image_keys':n,'physical_item_sum':sum(len(r['members']) for r in successful.values()),
        'unique_images_exactly_once':len(encoded)==len(images),
        'full_prefix_call_size':hist_dict(hist),'full_window_contained_call_size':hist_dict(full),
        'primary_contained_call_size':hist_dict(primary),'actual_max_batch_size':max(hist,default=None),
        'primary_contained_calls':sum(primary.values()),'primary_contained_images':sum(k*v for k,v in primary.items()),
        'primary_contained_images_in_multirequest':sum(k*v for k,v in primary.items() if k>1),
        'B4_multirequest_demonstrated_in_primary':maximum==4 and any(k>1 for k in primary),
        'worker_X_owned_union_ms_by_resource':{key:union_ns(values)/1e6 for key,values in resources.items()},
        'worker_X_owned_union_ms_total':x_ms,'worker_X_ms_per_encoded_image':x_ms/n if n and x_ms is not None else None,
        'unique_native_forward_elapsed_count':len(gpu),'CUDA_elapsed_sum_ms_once':g_ms,
        'CUDA_elapsed_ms_per_encoded_image':g_ms/n if g_ms is not None and n else None,
        'X_minus_G_nonCUDA_residual_ms_per_encoded_image':(x_ms-g_ms)/n if g_ms is not None and n and x_ms is not None else None,
        'semantics':'N is original image count; never scheduler cap, tile count or batch-call count. G is CUDA-event elapsed, not absolute GPU busy. X-G is non-CUDA worker-owned residual, not CPU thread busy time.'}
