# Copyright 2024 The Qwen team, Alibaba Group and the HuggingFace Inc. team.
# Licensed under the Apache License, Version 2.0.
# https://www.apache.org/licenses/LICENSE-2.0
# smart_resize is copied verbatim from the pinned SIF Transformers module;
# source/module identities are retained in the caller's source record.
"""CPU image-header traffic features; no runtime-native V is fabricated."""
import argparse
import hashlib
import inspect
import json
import math
from pathlib import Path
from PIL import Image

def smart_resize(
    height: int, width: int, factor: int = 28, min_pixels: int = 56 * 56, max_pixels: int = 14 * 14 * 4 * 1280
):
    """Rescales the image so that the following conditions are met:

    1. Both dimensions (height and width) are divisible by 'factor'.

    2. The total number of pixels is within the range ['min_pixels', 'max_pixels'].

    3. The aspect ratio of the image is maintained as closely as possible.

    """
    if max(height, width) / min(height, width) > 200:
        raise ValueError(
            f"absolute aspect ratio must be smaller than 200, got {max(height, width) / min(height, width)}"
        )
    h_bar = round(height / factor) * factor
    w_bar = round(width / factor) * factor
    if h_bar * w_bar > max_pixels:
        beta = math.sqrt((height * width) / max_pixels)
        h_bar = max(factor, math.floor(height / beta / factor) * factor)
        w_bar = max(factor, math.floor(width / beta / factor) * factor)
    elif h_bar * w_bar < min_pixels:
        beta = math.sqrt(min_pixels / (height * width))
        h_bar = math.ceil(height * beta / factor) * factor
        w_bar = math.ceil(width * beta / factor) * factor
    return h_bar, w_bar


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def annotate(inputs, policy, resize_source):
    inputs=Path(inputs).resolve()
    original=json.loads(Path(resize_source).read_bytes())['found']
    if sha(inspect.getsource(smart_resize).rstrip('\n').encode())!=original['function_sha256']:
        raise ValueError('Copied processor function differs from the recorded SIF source')
    inventory_path=inputs/'prepared-manifest.json';inventory=json.loads(inventory_path.read_bytes())
    for row in inventory['files']:
        p=inputs/row['path']
        if not p.resolve().is_relative_to(inputs) or p.is_symlink():raise ValueError('Unsafe frozen input leaf')
        raw=p.read_bytes()
        if len(raw)!=row['bytes'] or sha(raw)!=row['sha256']:raise ValueError('Frozen input leaf differs')
    patch,merge=policy['patch_size'],policy['merge_size'];factor=patch*merge
    if any(type(v) is not int or v<=0 for v in [patch,merge,policy['min_pixels'],policy['max_pixels']]):
        raise ValueError('Invalid processor policy')
    entities={};headers={}
    entities_raw=(inputs/'entities.jsonl').read_bytes()
    for line in entities_raw.splitlines():
        e=json.loads(line);label=e['image_relative_path'];p=inputs/label
        if not p.resolve().is_relative_to(inputs) or p.is_symlink():raise ValueError('Unsafe image path')
        if label not in headers:
            raw=p.read_bytes()
            if sha(raw)!=e['image_sha256']:raise ValueError('Image identity differs')
            with Image.open(p) as image:width,height=image.size
            if width<=0 or height<=0:raise ValueError('Invalid image header')
            try:
                h,w=smart_resize(height,width,factor,policy['min_pixels'],policy['max_pixels'])
                if h%factor or w%factor or h<=0 or w<=0:raise ValueError('Processor grid is invalid')
                headers[label]={'height':height,'width':width,'resized_height':h,'resized_width':w,
                                'visual_tokens':(h//factor)*(w//factor),'image_sha256':e['image_sha256'],'error':None}
            except ValueError:
                headers[label]={'height':height,'width':width,'resized_height':None,'resized_width':None,
                                'visual_tokens':None,'image_sha256':e['image_sha256'],'error':'processor_geometry_rejected'}
        row=headers[label]
        if (row['image_sha256']!=e['image_sha256']
                or e.get('height') is not None and row['height']!=e['height']
                or e.get('width') is not None and row['width']!=e['width']):
            raise ValueError('Entity image header/identity differs')
        if e['entity_id'] in entities:raise ValueError('Duplicate entity')
        entities[e['entity_id']]={**row,'payload_sha256':e['payload_sha256']}
    return {'schema_version':1,'kind':'CPU_processor_traffic_feature_log','processor_policy':policy,
            'prepared_manifest_sha256':sha(inventory_path.read_bytes()),'entities_sha256':sha(entities_raw),
            'resize_source_file_sha256':sha(Path(resize_source).read_bytes()),
            'SIF_processor_module_sha256':original['module_sha256'],'copied_function_sha256':original['function_sha256'],
            'annotator_source_sha256':sha(Path(__file__).read_bytes()),'entities':entities,
            'actual_native_V_populated':False,'GPU_calls':0,
            'scope':'CPU source-derived expected post-resize visual lengths for one-image traffic logs; native values remain separate and must match before qualified interpretation.'}


def main():
    p=argparse.ArgumentParser(__doc__)
    for name in ['inputs','policy','resize-source','output']:p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args()
    if a.output.exists() or a.output.resolve().is_relative_to(a.inputs.resolve()):raise ValueError('Fresh output outside frozen inputs required')
    result=annotate(a.inputs,json.loads(a.policy.read_bytes()),a.resize_source)
    a.output.write_bytes((json.dumps(result,indent=2,allow_nan=False)+'\n').encode())
    values=[row['visual_tokens'] for row in result['entities'].values() if row['visual_tokens'] is not None]
    print(json.dumps({'entities':len(result['entities']),'CPU_expected_V_range':[min(values),max(values)] if values else None,
                      'unknown':len(result['entities'])-len(values),'GPU_calls':0,'output_sha256':sha(a.output.read_bytes())}))


if __name__=='__main__':main()

