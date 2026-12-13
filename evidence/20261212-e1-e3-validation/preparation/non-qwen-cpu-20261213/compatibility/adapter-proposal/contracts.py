"""CPU-only InternVL metadata proposal; not installed or GPU-qualified."""
import copy
import hashlib
import json

STATE='STATIC_ADAPTER_PROPOSAL_NOT_GPU_QUALIFIED'
VALID_TILES=(1,*range(3,14))
TOKENS_PER_TILE=256


def require(condition,reason):
    if not condition:raise ValueError(reason)


def declared_tile_count(metadata):
    require(isinstance(metadata,dict) and set(metadata)=={'image_num_patches'},
            'exact_InternVL_placeholder_metadata_required')
    value=metadata['image_num_patches']
    require(isinstance(value,list) and len(value)==1,'one_logical_image_metadata_required')
    if isinstance(value[0],list):
        require(len(value[0])==1,'one_scalar_tile_count_required')
        value=value[0]
    count=value[0]
    require(type(count) is int and count in VALID_TILES,'unreachable_or_invalid_default_tile_count')
    return count


def strict_proxy_rewrite(request,item_metadata,rewrite,*,actual_visual_tokens):
    """Fail before the original proxy's raw-media fallback can be taken.

    The supplied rewrite is the exact separately source-bound proxy function.
    This narrow proposal supports one original image per scientific request.
    """
    images=[x for msg in request.get('messages',[]) for x in msg.get('content',[])
            if isinstance(x,dict) and x.get('type')=='image_url']
    require(len(images)==1 and set(item_metadata)=={0},'one_original_image_required')
    features=item_metadata[0]
    require(isinstance(features,list) and len(features)==1,'one_encoded_image_feature_required')
    feature=features[0]
    require(feature.get('modality')=='image' and isinstance(feature.get('mm_hash'),str)
            and feature['mm_hash'],'encoded_feature_identity_required')
    tiles=declared_tile_count(feature.get('metadata'))
    require(type(actual_visual_tokens) is int and actual_visual_tokens==tiles*TOKENS_PER_TILE,
            'producer_native_tokens_disagree_with_tile_metadata')
    result=rewrite(request,item_metadata)
    body_items=[x for msg in result.get('messages',[]) for x in msg.get('content',[]) if isinstance(x,dict)]
    require(not any(x.get('type')=='image_url' for x in body_items),'raw_image_fallback_forbidden')
    embeds=[x for x in body_items if x.get('type')=='image_embeds']
    require(len(embeds)==1 and declared_tile_count(embeds[0].get('image_embeds'))==tiles,
            'rewritten_placeholder_metadata_changed')
    return result


def seed_binding(metadata,*,actual_visual_tokens,embedding_shape,embedding_sha256,
                 expected_hidden_size,request_id,source_event_sha256):
    """An opaque seed identity contract, no tensor or cache-file fabrication."""
    tiles=declared_tile_count(metadata)
    require(expected_hidden_size in (4096,3584) and type(expected_hidden_size) is int,
            'unsupported_pinned_InternVL_hidden_size')
    require(type(actual_visual_tokens) is int and actual_visual_tokens==tiles*TOKENS_PER_TILE
            and embedding_shape==[actual_visual_tokens,expected_hidden_size],
            'actual_embedding_header_and_placeholder_disagree')
    for digest in (embedding_sha256,source_event_sha256):
        require(isinstance(digest,str) and len(digest)==64 and all(c in '0123456789abcdef' for c in digest),
                'exact_source_and_embedding_SHA_required')
    require(isinstance(request_id,str) and bool(request_id),'producer_request_identity_required')
    record={'request_id':request_id,'logical_images':1,'vision_tiles':tiles,
        'actual_visual_tokens':actual_visual_tokens,'embedding_shape':embedding_shape,
        'embedding_sha256':embedding_sha256,'producer_metadata':copy.deepcopy(metadata),
        'source_event_sha256':source_event_sha256,'state':STATE}
    record['binding_sha256']=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return record
