"""Explicit constants for this separate, conditional transfer campaign."""
import json
from pathlib import PurePosixPath

MODEL='OpenGVLab/InternVL2_5-8B'
REV='e9e4c0dc1db56bfab10458671519b7fa3dd29463'
SIF='9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0'

def require(ok,message):
    if not ok:raise ValueError(message)
def label(s):
    require(isinstance(s,str) and s and '\\' not in s and ':' not in s,'Unsafe source path')
    p=PurePosixPath(s);require(not p.is_absolute() and all(x not in ('..','.') for x in p.parts),'Unsafe source path');return p
def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def validate_settings(s):
    expected={'model':MODEL,'revision':REV,'kv_bytes':None,'chunk_tokens':4096,'max_model_len':8192,'mm_processor_kwargs':{},'pd_gpu_memory_utilization':.85}
    require(all(k in s and s[k]==v for k,v in expected.items()),'Unqualified InternVL model/native processor/context/KV settings')
    return expected
