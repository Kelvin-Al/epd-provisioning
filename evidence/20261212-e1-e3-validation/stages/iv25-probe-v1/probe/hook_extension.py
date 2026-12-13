"""Appended only to this new stage0 observer. Correctness instrumentation.

CPU conversions/file hashes deliberately add work; no performance claim.
"""

_stage0_original_load = _load
@lru_cache
def _load(pid,path,expected,trace_dir):
    config=_stage0_original_load(pid,path,expected,trace_dir)
    import sys
    runtime=Path(config['deployment_root']).parent/'runtime/vllm'
    names=('vllm.model_executor.models.internvl','vllm.epd_selection',
           'vllm.entrypoints.openai.chat_completion.serving',
           'vllm.distributed.ec_transfer.ec_connector.example_connector')
    modules=[];custom=[]
    for name,module in list(sys.modules.items()):
        file=getattr(module,'__file__',None)
        if not file or not str(file).endswith('.py') or not Path(file).is_file():continue
        if name in names:
            modules.append({'module':name,'sha256':hashlib.sha256(Path(file).read_bytes()).hexdigest(),
                            'in_task_runtime':Path(file).resolve().is_relative_to(runtime.resolve())})
        elif name.startswith('transformers_modules.'):
            owned=Path(os.environ['HF_MODULES_CACHE']).resolve()
            custom.append({'module':name,'sha256':hashlib.sha256(Path(file).read_bytes()).hexdigest(),
                           'in_owned_modules_cache':Path(file).resolve().is_relative_to(owned)})
    _write(config,'internvl_module_resolution',modules=modules,custom_sources=custom)
    return config


def internvl_PD_request(request,key):
    from internvl_epd_contract import media_items,tile_count
    body=request.model_dump(mode='json') if hasattr(request,'model_dump') else request
    media=media_items(body)
    if len(media)!=1 or media[0].get('type')!='image_embeds':
        fail('InternVL_PD_received_raw_media',request_id=key)
    tiles=tile_count(media[0].get('image_embeds'))
    emit('internvl_PD_received_metadata',request_id=key,media_types=['image_embeds'],
         metadata_tile_count=tiles,metadata_V=256*tiles,
         scope='Actual PD API request metadata declaration; native placeholder and cache tensor audited independently')

def internvl_vision_started(pixel_values):
    config = state()
    if config is None:
        return
    emit('internvl_vision_started', pixel_values_rows=int(pixel_values.shape[0]), **forward_identity())


def internvl_tensor_observed(pixel_values, counts, outputs):
    config = state()
    if config is None:
        return
    identity = forward_identity()
    members = identity.get('members') or []
    if not members:
        emit('internvl_unattributed_vision', tile_rows=int(pixel_values.shape[0]), output_shape=list(outputs.shape))
        return
    if config['role'] != 'encoder':
        fail('InternVL_scientific_PD_vision_forbidden')
    values = counts.detach().cpu().tolist() if hasattr(counts,'detach') else list(counts)
    values = [int(v) for v in values]
    shape = list(map(int,outputs.shape))
    if len(shape)!=3 or shape[0]!=sum(values) or shape[1:]!=[256,4096]:
        fail('InternVL_actual_tile_embedding_shape')
    from internvl_epd_contract import normalize_observed_forward
    normalized=normalize_observed_forward(forward_id=identity['forward_id'],
        members=[{k:m[k] for k in ('request_id','image_index','mm_hash')} for m in members],
        tile_counts=values,pixel_values_flat_rows=int(pixel_values.shape[0]),
        output_shapes=[[v*shape[1],shape[2]] for v in values],
        placeholder_tokens=[m['actual_visual_tokens'] for m in members],hidden_size=4096)
    import sys
    module=sys.modules.get('vllm.model_executor.models.internvl')
    source=getattr(module,'__file__',None)
    emit('internvl_tensor_observed', **identity, actual_tile_counts=values,
         pixel_values_rows=int(pixel_values.shape[0]), raw_embedding_shape=shape,
         logical_image_count=len(members), normalized=normalized,
         native_model_source_sha256=hashlib.sha256(Path(source).read_bytes()).hexdigest() if source else None,
         observer_scope='Actual tensor shapes and native placeholder metadata; deliberate correctness instrumentation, not observer-off performance')


_stage0_original_cache_event = cache_event
def cache_event(event, mm_hash, filename=None, **extra):
    _stage0_original_cache_event(event,mm_hash,filename,**extra)
    if filename and event in ('cache_save','cache_load'):
        path=Path(filename)
        with path.open('rb') as stream:
            length=int.from_bytes(stream.read(8),'little')
            if not 0<length<=1048576:
                fail('InternVL_cache_header_length')
            header=json.loads(stream.read(length))
        fields={k:{'dtype':v.get('dtype'),'shape':v.get('shape')} for k,v in header.items() if k!='__metadata__'}
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(8388608),b''):digest.update(block)
        emit('internvl_cache_tensor',operation=event,mm_hash=mm_hash,fields=fields,
             file_sha256=digest.hexdigest(),file_bytes=path.stat().st_size,
             cache_file=path.resolve().relative_to(Path(state()['cache_dir']).resolve()).as_posix())
