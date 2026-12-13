"""Main runtime: only tensor host metadata, no tensor transfer or file hash per request."""

_iv_original_load = _load
@lru_cache
def _load(pid,path,expected,trace_dir):
    config=_iv_original_load(pid,path,expected,trace_dir)
    import sys
    runtime_root=Path(os.environ['IV_TRANSFER_RUNTIME_VLLM']).resolve()
    selected=('vllm.model_executor.models.internvl','vllm.epd_selection','vllm.distributed.ec_transfer.ec_connector.example_connector','vllm.entrypoints.openai.chat_completion.serving')
    modules=[];custom=[]
    for name,module in list(sys.modules.items()):
        file=getattr(module,'__file__',None)
        if not file or not str(file).endswith('.py') or not Path(file).is_file():continue
        if name in selected:
            modules.append({'module':name,'sha256':hashlib.sha256(Path(file).read_bytes()).hexdigest(),'in_task_runtime':Path(file).resolve().is_relative_to(runtime_root)})
        elif name.startswith('transformers_modules.'):
            custom.append({'module':name,'sha256':hashlib.sha256(Path(file).read_bytes()).hexdigest(),'in_owned_modules_cache':Path(file).resolve().is_relative_to(Path(os.environ['HF_MODULES_CACHE']).resolve())})
    _write(config,'internvl_module_resolution',modules=modules,custom_sources=custom,
           scope='Once per process; source hashes are not recomputed per request')
    return config

@lru_cache
def _iv_native_source_sha():
    import sys
    file=getattr(sys.modules.get('vllm.model_executor.models.internvl'),'__file__',None)
    return hashlib.sha256(Path(file).read_bytes()).hexdigest() if file else None

_iv_scheduler_seen=set()
def internvl_resolved_scheduler(worker):
    config=state()
    if config is None or os.getpid() in _iv_scheduler_seen:return
    value=getattr(getattr(worker,'scheduler_config',None),'max_num_seqs',None)
    expected=1 if config['role']=='encoder' else 128
    if type(value) is not int or value!=expected:fail('InternVL_actual_scheduler_max_num_seqs')
    emit('internvl_scheduler_config',resolved_max_num_seqs=value,
         source='Actual GPUWorker.scheduler_config.max_num_seqs; once per worker PID')
    _iv_scheduler_seen.add(os.getpid())

def internvl_PD_request(request,key):
    from internvl_epd_contract import media_items,tile_count
    body=request.model_dump(mode='json') if hasattr(request,'model_dump') else request
    media=media_items(body)
    if len(media)!=1 or media[0].get('type')!='image_embeds':fail('InternVL_PD_received_raw_media',request_id=key)
    t=tile_count(media[0].get('image_embeds'))
    emit('internvl_PD_received_metadata',request_id=key,media_types=['image_embeds'],metadata_tile_count=t,metadata_V=256*t,
         scope='Actual API metadata declaration; actual native placeholder/tensor observations are separate')

def internvl_vision_started(pixel_values):
    config=state()
    if config is None:return
    if config['role']=='pd':
        status_file=Path(config['deployment_root'])/'status.json'
        if status_file.is_file() and json.loads(status_file.read_bytes()).get('execution')=='ready':
            fail('InternVL_PD_vision_after_actual_ready')
    emit('internvl_vision_started',pixel_values_rows=int(pixel_values.shape[0]),**forward_identity())

def internvl_tensor_observed(pixel_values,counts,outputs):
    config=state()
    if config is None:return
    identity=forward_identity();members=identity.get('members') or []
    if not members:
        emit('internvl_unattributed_vision',tile_rows=int(pixel_values.shape[0]),output_shape=list(outputs.shape));return
    if config['role']!='encoder' or len(members)!=1 or len(counts)!=1:fail('InternVL_B1_one_original_image_required')
    # All values below are Tensor.shape host metadata. Do not read a GPU scalar.
    t=int(pixel_values.shape[0]);shape=list(map(int,outputs.shape))
    if shape!=[t,256,4096]:fail('InternVL_actual_tile_embedding_shape')
    from internvl_epd_contract import normalize_observed_forward
    normalized=normalize_observed_forward(forward_id=identity['forward_id'],members=[{k:m[k] for k in ('request_id','image_index','mm_hash')} for m in members],
        tile_counts=[t],pixel_values_flat_rows=t,output_shapes=[[t*256,4096]],placeholder_tokens=[members[0]['actual_visual_tokens']],hidden_size=4096)
    emit('internvl_tensor_observed',**identity,actual_tile_counts=[t],pixel_values_rows=t,raw_embedding_shape=shape,logical_image_count=1,
         normalized=normalized,native_model_source_sha256=_iv_native_source_sha(),
         scope='Actual input/projected tensor shapes and native placeholder metadata; no Tensor.cpu/item/tolist or embedding byte copies')

def internvl_cache_shape(operation,mm_hash,tensor):
    config=state()
    if config is None:return
    shape=list(map(int,tensor.shape));dtype=str(tensor.dtype)
    if len(shape)!=2 or shape[1]!=4096 or shape[0]<=0 or dtype!='torch.bfloat16':fail('InternVL_actual_EC_tensor_shape_dtype')
    batch=_batch.get();members=[]
    if batch is not None:members=[m for m in batch['features'].values() if m['mm_hash']==mm_hash]
    fields={'operation':operation,'mm_hash':mm_hash,'tensor_shape':shape,'dtype':'BF16','members':members,
            'shape_source':'Actual EC tensor metadata, not file header or requested geometry','device_type':str(tensor.device.type)}
    if len(members)==1:fields['request_id']=members[0]['request_id']
    emit('internvl_cache_shape',**fields)
