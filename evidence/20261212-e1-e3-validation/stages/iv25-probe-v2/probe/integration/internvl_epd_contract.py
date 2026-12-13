"""Isolated, image-only InternVL integration proposal. No I/O on import.

Metadata-derived sizes are not independently observed native token counts.
The caller must separately qualify real tensor packing, cache files and roles.
"""
import copy
import hashlib
import json

STATE = 'STATIC_ADAPTER_PROPOSAL_NOT_GPU_QUALIFIED'
VALID_TILES = (1, *range(3, 14))
MODELS = {
    'OpenGVLab/InternVL2_5-8B': ('e9e4c0dc1db56bfab10458671519b7fa3dd29463', 4096, 'InternLM2ForCausalLM'),
    'OpenGVLab/InternVL3-8B': ('853e3a797a661694b1b8ece0cb72dc2b23e3dac9', 3584, 'Qwen2ForCausalLM'),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def sha256_hex(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def tile_count(metadata):
    require(isinstance(metadata, dict) and set(metadata) == {'image_num_patches'}, 'exact_tile_metadata_required')
    values = metadata['image_num_patches']
    require(isinstance(values, list) and len(values) == 1, 'one_original_image_required')
    if isinstance(values[0], list):
        values = values[0]
    require(len(values) == 1 and type(values[0]) is int and values[0] in VALID_TILES, 'invalid_or_unreachable_tile_count')
    return values[0]


def validate_model_config(config, model_id, revision):
    require(model_id in MODELS and revision == MODELS[model_id][0], 'unqualified_model_revision')
    require(isinstance(config, dict), 'HF_config_object_required')
    hidden, architecture = MODELS[model_id][1:]
    require(config.get('architectures') == ['InternVLChatModel'], 'wrong_native_model_architecture')
    vision, text = config.get('vision_config', {}), config.get('llm_config', {})
    require(type(vision.get('patch_size')) is int and vision['patch_size'] == 14
            and type(vision.get('image_size')) is int and vision['image_size'] == 448
            and type(config.get('force_image_size')) is int and config['force_image_size'] == 448
            and type(config.get('downsample_ratio')) in (int, float) and config['downsample_ratio'] == 0.5,
            'literal_patch14_downsample_half_and_image448_required')
    require(type(config.get('min_dynamic_patch')) is int and config['min_dynamic_patch'] == 1
            and type(config.get('max_dynamic_patch')) is int and config['max_dynamic_patch'] == 12
            and config.get('dynamic_image_size') is True and config.get('use_thumbnail') is True,
            'pinned_native_tile_policy_required')
    require(text.get('architectures') == [architecture] and type(text.get('hidden_size')) is int
            and text['hidden_size'] == hidden, 'wrong_text_backbone_or_hidden_size')
    return {'model_id': model_id, 'revision': revision, 'hidden_size': hidden,
            'metadata_tokens_per_tile': 256, 'state': STATE}


def media_items(body):
    require(isinstance(body, dict) and isinstance(body.get('messages'), list), 'chat_messages_required')
    items = []
    for message in body['messages']:
        require(isinstance(message, dict), 'invalid_message')
        content = message.get('content')
        if isinstance(content, str):
            continue
        require(isinstance(content, list), 'invalid_message_content')
        for item in content:
            require(isinstance(item, dict) and isinstance(item.get('type'), str), 'invalid_content_item')
            if item['type'] != 'text':
                items.append(item)
    return items


def strict_rewrite(body, item_metadata, unchecked_rewrite):
    """Real proxy boundary: metadata completeness, without inventing live V.

    This checks a declaration, not independent physical-forward evidence. It
    always raises before the native proxy's missing-metadata/raw-image fallback.
    """
    original = media_items(body)
    require(len(original) == 1 and original[0]['type'] == 'image_url', 'one_raw_image_only')
    require(isinstance(item_metadata, dict) and set(item_metadata) == {0}
            and type(next(iter(item_metadata))) is int, 'exact_source_item_index_required')
    features = item_metadata[0]
    require(isinstance(features, list) and len(features) == 1 and isinstance(features[0], dict), 'one_encoder_feature_required')
    feature = features[0]
    require(feature.get('modality') == 'image' and isinstance(feature.get('mm_hash'), str)
            and bool(feature['mm_hash']), 'encoder_image_hash_required')
    tiles = tile_count(feature.get('metadata'))
    result = unchecked_rewrite(copy.deepcopy(body), copy.deepcopy(item_metadata))
    rewritten = media_items(result)
    require(len(rewritten) == 1 and rewritten[0]['type'] == 'image_embeds', 'raw_media_fallback_forbidden')
    require(tile_count(rewritten[0].get('image_embeds')) == tiles, 'PD_tile_placeholder_changed')
    if original[0].get('uuid'):
        require(rewritten[0].get('uuid') == original[0]['uuid'], 'request_scoped_cache_UUID_changed')
    return result


def normalize_observed_forward(*, forward_id, members, tile_counts, pixel_values_flat_rows,
                               output_shapes, placeholder_tokens, hidden_size):
    """CPU contract for a future actual-tensor observer; never installs a hook."""
    require(isinstance(forward_id, str) and bool(forward_id), 'unique_native_forward_id_required')
    require(type(hidden_size) is int and hidden_size in (4096, 3584), 'unsupported_hidden_size')
    require(isinstance(members, list) and bool(members), 'logical_members_required')
    require(all(isinstance(v, list) and len(v) == len(members) for v in (tile_counts, output_shapes, placeholder_tokens)), 'observations_must_cover_every_logical_image')
    identities = set()
    result = []
    for member, count, shape, tokens in zip(members, tile_counts, output_shapes, placeholder_tokens):
        require(isinstance(member, dict) and set(member) == {'request_id', 'image_index', 'mm_hash'}, 'exact_logical_member_fields_required')
        require(isinstance(member['request_id'], str) and bool(member['request_id'])
                and type(member['image_index']) is int and member['image_index'] == 0
                and isinstance(member['mm_hash'], str) and bool(member['mm_hash']), 'one_image_request_identity_required')
        key = (member['request_id'], member['image_index'])
        require(key not in identities, 'duplicate_logical_image')
        identities.add(key)
        require(type(count) is int and count in VALID_TILES, 'invalid_observed_native_tile_count')
        require(isinstance(shape, list) and all(type(n) is int for n in shape)
                and shape == [count * 256, hidden_size]
                and type(tokens) is int and tokens == shape[0], 'actual_embedding_and_placeholder_disagree')
        result.append({**member, 'image_num_patches': count, 'embedding_shape': shape,
                       'native_placeholder_tokens': tokens})
    require(type(pixel_values_flat_rows) is int and pixel_values_flat_rows == sum(tile_counts), 'actual_packed_tile_rows_disagree')
    return {'forward_id': forward_id, 'members': result, 'logical_image_count': len(members),
            'pixel_values_flat_rows': pixel_values_flat_rows, 'demand_denominator_images': len(members),
            'state': STATE, 'scope': 'Observed-values consistency only; provenance and hook coverage are separate.'}


def bind_exported_seed(seed, source_events, *, model_id, revision):
    """Add InternVL checks to an existing source/file-qualified exported seed.

    The three supplied records must be the unique producer occurrences selected
    by the upstream exporter, which independently rehashes run/events and files.
    This function does not replace that upstream file/source qualification.
    """
    require(isinstance(seed, dict) and isinstance(source_events, dict)
            and set(source_events) == {'metadata', 'actual_tokens', 'cache_save'}, 'exact_three_producer_records_required')
    require(model_id in MODELS and revision == MODELS[model_id][0], 'seed_selected_model_revision_not_pinned')
    hidden_size = MODELS[model_id][1]
    require(seed.get('body_template', {}).get('model') == model_id, 'seed_body_model_differs_from_qualified_settings')
    request_id, mm_hash = seed.get('source_request_id'), seed.get('source_mm_hash')
    require(isinstance(request_id, str) and bool(request_id) and isinstance(mm_hash, str) and bool(mm_hash), 'seed_source_identity_required')
    for label, event in source_events.items():
        expected_event = {'metadata': 'encoder_metadata', 'actual_tokens': 'actual_tokens', 'cache_save': 'cache_save'}[label]
        require(isinstance(event, dict) and event.get('event') == expected_event
                and event.get('role') == 'encoder' and event.get('request_id') == request_id, 'wrong_producer_role_request_or_event')
        require(seed.get('source_event_sha256', {}).get(label) == digest(event), 'producer_event_fingerprint_changed')
    params = source_events['metadata'].get('ec_transfer_params')
    require(isinstance(params, dict) and set(params) == {mm_hash}, 'opaque_producer_hash_mismatch')
    reported = params[mm_hash]
    require(isinstance(reported, dict) and reported.get('modality') == 'image'
            and reported.get('item_indices') == [0], 'producer_original_image_index_required')
    count = tile_count(reported.get('metadata'))
    tokens = source_events['actual_tokens'].get('visual_tokens')
    require(type(tokens) is int and tokens == count * 256 and seed.get('actual_visual_tokens') == tokens
            and source_events['cache_save'].get('mm_hash') == mm_hash, 'producer_tokens_or_cache_lineage_disagree')
    require(type(hidden_size) is int and hidden_size in (4096, 3584)
            and seed.get('embedding_header', {}).get('shape') == [tokens, hidden_size]
            and sha256_hex(seed.get('source_embedding_sha256')), 'verified_embedding_header_identity_required')
    validate_pd_body(seed.get('body_template'), reported['metadata'])
    return {'source_request_id': request_id, 'source_mm_hash': mm_hash, 'logical_images': 1,
            'model_id': model_id, 'revision': revision, 'expected_hidden_size': hidden_size,
            'image_num_patches': count, 'actual_visual_tokens': tokens, 'metadata_derived_tokens': count * 256,
            'seed_record_sha256': digest(seed), 'source_event_sha256': copy.deepcopy(seed['source_event_sha256']),
            'state': STATE, 'upstream_file_source_qualification_required': True}


def validate_pd_body(body, metadata):
    count = tile_count(metadata)
    items = media_items(body)
    require(len(items) == 1 and items[0]['type'] == 'image_embeds'
            and tile_count(items[0].get('image_embeds')) == count, 'clone_or_PD_body_changed_tile_placeholder')
    require(isinstance(items[0].get('uuid'), str) and bool(items[0]['uuid']), 'request_scoped_PD_UUID_required')
    return {'logical_images': 1, 'image_num_patches': count, 'metadata_derived_tokens': count * 256}
