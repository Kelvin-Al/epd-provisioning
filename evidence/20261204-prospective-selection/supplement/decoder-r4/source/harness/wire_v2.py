"""Declared-MIME exact-image request recipe; v1 JPEG source is preserved."""
import base64
import hashlib
import json

VERSION='selection-wire-2.0.0'
MIME_TYPES=('image/png','image/jpeg')


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def sha(value):return hashlib.sha256(value).hexdigest()


def payload_bytes(entity,image_bytes):
    generation=entity['generation'];mime=entity['image_mime_type']
    if 'messages' in generation or generation.get('stream') is not True:raise ValueError('invalid generation contract')
    if mime not in MIME_TYPES:raise ValueError('unsupported declared image MIME')
    if mime=='image/png' and not image_bytes.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('declared PNG signature differs')
    if mime=='image/jpeg' and not image_bytes.startswith(b'\xff\xd8\xff'):raise ValueError('declared JPEG signature differs')
    if sha(image_bytes)!=entity['image_sha256']:raise ValueError('declared image SHA differs')
    return encoded({**generation,'messages':[{'role':'user','content':[
        {'type':'text','text':entity['prompt']},
        {'type':'image_url','image_url':{'url':'data:'+mime+';base64,'+base64.b64encode(image_bytes).decode('ascii')}}]}]})
