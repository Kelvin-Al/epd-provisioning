"""Exact immutable URL-only request recipe for prepared selection inputs.

Image bytes are read by callers and never decoded/re-encoded by this module.
"""
import base64
import hashlib
import json

VERSION='selection-wire-1.0.0'


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def sha(value):return hashlib.sha256(value).hexdigest()


def payload_bytes(entity,jpeg_bytes):
    generation=entity['generation']
    if 'messages' in generation or generation.get('stream') is not True:raise ValueError('invalid generation contract')
    return encoded({**generation,'messages':[{'role':'user','content':[
        {'type':'text','text':entity['prompt']},
        {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(jpeg_bytes).decode('ascii')}}]}]})
