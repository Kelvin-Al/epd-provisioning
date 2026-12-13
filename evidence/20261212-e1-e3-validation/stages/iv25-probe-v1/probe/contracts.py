"""Inert, local stage0 constants and wire/source contracts."""
import base64
import hashlib
import json
import math
from pathlib import Path, PurePosixPath

MODEL='OpenGVLab/InternVL2_5-8B'
REV='e9e4c0dc1db56bfab10458671519b7fa3dd29463'
SIF='9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0'

def require(ok,message):
    if not ok:raise ValueError(message)

def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(raw):return hashlib.sha256(raw).hexdigest()

def label(value):
    p=PurePosixPath(value)
    require(isinstance(value,str) and value and not p.is_absolute() and '\\' not in value and ':' not in value and all(x not in ('','..','.') for x in p.parts),'Unsafe relative source label')
    return p

def body(image,output):
    require(output in (8,64),'Unsupported stage0 output')
    return {'model':MODEL,'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(image).decode()}},{'type':'text','text':'Describe this image briefly.'}]}],
            'temperature':0,'max_tokens':output,'ignore_eos':True,'stream':True,'stream_options':{'include_usage':True}}

def requests(package):
    records=json.loads((Path(package)/'inputs/manifest.json').read_bytes())['records'];out=[]
    for row in records:
        image=(Path(package)/label(row['image'])).read_bytes()
        require(digest(image)==row['image_sha256'],'Input image SHA differs')
        for output in (8,64):
            index=len(out);payload=encoded(body(image,output))
            out.append({'request_id':f"sel4-iv25-stage0-T{row['expected_T']:02d}-o{output:03d}-{index:06d}",
                        'expected_T':row['expected_T'],'expected_V':row['expected_V'],'output_tokens':output,
                        'payload_sha256':digest(payload),'payload_bytes':len(payload),'image_sha256':row['image_sha256'],'payload':payload})
    return out

def tensor_header(path):
    with Path(path).open('rb') as f:
        n=int.from_bytes(f.read(8),'little');require(0<n<=1048576,'Invalid safetensor header length')
        return json.loads(f.read(n))
