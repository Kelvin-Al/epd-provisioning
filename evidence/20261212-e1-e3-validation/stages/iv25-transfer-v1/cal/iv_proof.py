"""Bind observed InternVL tile packing to one real request, API metadata, cache and PD placeholders."""
from collections import Counter,defaultdict
def require(ok,detail):
    if not ok:raise ValueError(detail)
def exactly_one(rows,tag):
    require(len(rows)==1,tag)
    return rows[0]
def prove(light,offered,completed,expected_v,ready_ns,native_sha):
    require(type(ready_ns) is int and type(native_sha) is str and len(native_sha)==64,'runtime epoch or source missing')
    by_fid=defaultdict(list);shapes=defaultdict(list);events=defaultdict(list);actual=defaultdict(list)
    seen=set();tiles=Counter();dims=Counter();rows_total=0;dummy=0;encoder_dummy=0
    for z in light:
        ev=z['event'];role=z['role']
        if role=='encoder' and ev=='internvl_unattributed_vision':
            require(type(z.get('time_ns')) is int and z['time_ns']<ready_ns,'unattributed E vision after startup')
            encoder_dummy+=1
        if role=='pd' and ev in ('physical_forward','internvl_unattributed_vision','internvl_tensor_observed','internvl_vision_started'):
            require(type(z.get('time_ns')) is int and z['time_ns']<ready_ns and not z.get('members') and not z.get('request_ids'),'PD vision in service or unknown phase')
            dummy+=1
        k=(z['instance'],z['pid'],z.get('forward_id'))
        if role=='encoder' and ev=='internvl_tensor_observed':by_fid[k].append(z)
        if ev=='internvl_cache_shape':shapes[(role,z['operation'],z['mm_hash'])].append(z)
        if z.get('request_id') in offered:events[(role,ev,z['request_id'])].append(z)
        if role=='encoder' and ev=='physical_forward':
            for member in z.get('members') or []:
                rid=member.get('request_id')
                if rid in offered:actual[rid].append((z,k,member))
    require(bool(completed) and set(completed)<=set(actual),'some completed requests lack an E forward')
    for rid,records in actual.items():
        z,k,m=exactly_one(records,'expected one physical call per logical image')
        require(z.get('items')==1 and len(z['members'])==1 and z.get('status')=='completed' and m['image_index']==0,'physical membership')
        obs=exactly_one(by_fid[k],'missing or repeated packed tensor record')
        require(obs['native_model_source_sha256']==native_sha and obs['logical_image_count']==1 and obs.get('batch_id')==z.get('batch_id')
                and z['start_ns']<=obs['time_ns']<=z['end_ns'],'native source or time mismatch')
        t=obs['pixel_values_rows'];mm=m['mm_hash']
        require(type(t) is int and t in (1,*range(3,14)) and obs['actual_tile_counts']==[t] and obs['raw_embedding_shape']==[t,256,4096],'native packing')
        v=256*t
        require(mm and mm not in seen and expected_v[rid]==m['actual_visual_tokens']==v,'cold source or count mismatch')
        seen.add(mm)
        norm=exactly_one(obs['normalized']['members'],'normalized members')
        require(norm['request_id']==rid and norm['image_index']==0 and norm['mm_hash']==mm and norm['image_num_patches']==t and
                norm['native_placeholder_tokens']==v and norm['embedding_shape']==[v,4096] and obs['normalized']['pixel_values_flat_rows']==t,'per-request tensor binding')
        def one(role,kind):
            return exactly_one(events[(role,kind,rid)],'missing or repeated '+kind)
        require(one('encoder','actual_tokens')['visual_tokens']==v,'frontend V')
        if rid in completed:
            meta=one('encoder','encoder_metadata')['ec_transfer_params']
            require(set(meta)=={mm} and meta[mm]['metadata']=={'image_num_patches':[t]},'producer tile metadata')
            received=one('pd','internvl_PD_received_metadata')
            require(received['metadata_tile_count']==t and received['metadata_V']==v and received['media_types']==['image_embeds'],'PD raw fallback or V mismatch')
            require(one('pd','pd_prompt_metadata')['visual_tokens']==v,'PD placeholder V')
            alloc=one('pd','cache_allocation')
            require(alloc['mm_hash']==mm and alloc['num_encoder_token']==v,'PD cache allocation')
            for role,operation in [('encoder','cache_save'),('pd','cache_load')]:
                zshape=exactly_one(shapes[(role,operation,mm)],'missing or repeated '+operation)
                require(zshape['tensor_shape']==[v,4096] and zshape['dtype']=='BF16','bad transferred shape')
        tiles[str(t)]+=1;dims[str(v)+'x4096']+=1;rows_total+=t
    return dict(qualified=True,logical_image_count=len(actual),actual_tile_count_histogram=dict(tiles),
                actual_embedding_shape_histogram=dict(dims),pixel_values_flat_rows_sum=rows_total,
                completed_with_metadata_and_cache_proof=len(completed),PD_dummy_events_before_ready=dummy,
                E_unattributed_dummy_events_before_ready=encoder_dummy)

