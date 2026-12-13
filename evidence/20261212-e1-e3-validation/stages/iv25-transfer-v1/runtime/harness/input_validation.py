"""Wire/manifest qualification only; requested T/V never becomes actual proof."""
import hashlib
import json
from pathlib import Path
import client_v2
from iv_contracts import MODEL,require
from internvl_epd_contract import media_items,VALID_TILES

def validate_manifest(inputs,manifest_path,allowed_outputs=(8,64)):
    manifest,requests,payloads,identities=client_v2.prepare_inputs(inputs,manifest_path)
    require(manifest.get('max_inflight',1)>0,'Invalid inflight contract')
    for key,raw in payloads.items():
        body=json.loads(raw)
        require(body.get('model')==MODEL and body.get('max_tokens') in allowed_outputs and body.get('ignore_eos') is True and body.get('stream') is True and body.get('stream_options',{}).get('include_usage') is True,'Wrong model/fixed generation wire')
        require(not body.get('mm_processor_kwargs') and 'chat_template_kwargs' not in body,'Do not carry a Qwen processor/thinking override into InternVL')
        images=media_items(body)
        require(len(images)==1 and images[0]['type']=='image_url' and isinstance(images[0].get('image_url'),dict) and set(images[0]['image_url'])=={'url'},'Exactly one URL-only source image required')
        require(images[0]['image_url']['url'].startswith(('data:image/jpeg;base64,','data:image/png;base64,')),'Only frozen inline image bytes supported')
    for row in requests:
        expected=row.get('requested_visual_tokens')
        require(expected is None or type(expected) is int and expected%256==0 and expected//256 in VALID_TILES,'Invalid expected-only IV tile/token metadata')
    return {'audit_verdict':'PASS','scope':'Frozen wire/identity/shape-policy input contract only; native actualT/V remain unqualified','request_count':len(requests),'payload_entity_count':len(payloads),'source_sha256':identities,'expected_is_actual':False}
