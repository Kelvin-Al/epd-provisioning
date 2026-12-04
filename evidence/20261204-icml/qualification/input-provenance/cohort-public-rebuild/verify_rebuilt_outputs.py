"""Check fresh reconstructed files against frozen identities, independently of the builder."""
import argparse,hashlib,io,json
from pathlib import Path
from PIL import Image
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--bundle',type=Path,required=True)
parser.add_argument('--rebuild-output',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if args.output.exists(): raise FileExistsError(args.output)
def sha(data): return hashlib.sha256(data).hexdigest()
report_path=args.rebuild_output/'rebuild-result.json'
report=json.loads(report_path.read_bytes())
identities=json.loads((args.bundle/'ordered-public-row-identities.json').read_bytes())['rows']
entities=[json.loads(x) for x in (args.bundle/'expected-image-identities.jsonl').read_text(encoding='utf-8').splitlines()]
assert len(report['rows'])==len(identities)==len(entities)==720
concat=hashlib.sha256()
for i,(row,identity,entity) in enumerate(zip(report['rows'],identities,entities)):
    assert row['index']==identity['index']==i
    assert row['identity_resolution']=='published_ordered_public_row_identity'
    for key in ('public_subset','public_row_id','image_column','prompt_sha256'):
        assert row[key]==identity[key]
    data=(args.rebuild_output/f'rebuilt-cohort/images/{i:04d}.jpg').read_bytes()
    assert sha(data)==entity['images'][0]['source_sha256']==row['persisted_jpeg_sha256']
    concat.update(data)
    wire=io.BytesIO()
    with Image.open(io.BytesIO(data)) as image: image.convert('RGB').save(wire,format='JPEG')
    assert sha(wire.getvalue())==entity['images'][0]['sha256']==row['reencoded_wire_image_sha256']
request_bytes=(args.rebuild_output/'rebuilt-cohort/requests.jsonl').read_bytes()
request_sha=sha(request_bytes)
assert request_sha=='91c1a17aaee82b32a5b06ee6d6afd025d0171a66261a7787f3fce4e2632817e6'
assert concat.hexdigest()=='f0ea553e03d8e533fda33187c7417b9b79436437ce8166fdaa8d58871a5b701a'
assert len(request_bytes.splitlines())==720
inputs={name:sha((args.bundle/name).read_bytes()) for name in (
    'rebuild_public_v2.py','ordered-public-row-identities.json','ordered-selection.json',
    'expected-image-identities.jsonl','hf-catalog.json','cluster_data.py')}
result={'check':'root_fresh_row_identity_replay_and_independent_file_verification',
        'reviewer_relation':'Root did not author the builder or row-identity recovery. The builder was rerun in a fresh directory from verified public parquet files; this separate verifier rereads generated files and independently re-encodes all wire images.',
        'builder_report_sha256':sha(report_path.read_bytes()),'input_sha256':inputs,
        'verifier_sha256':sha(Path(__file__).read_bytes()),
        'public_rows_scanned':report['scanned_public_rows'],'ordered_slots_verified':720,
        'row_id_only_selection_in_all_slots':True,'persisted_file_hashes_verified':720,
        'wire_images_independently_reencoded_and_verified':720,
        'requests_sha256':request_sha,'persisted_jpeg_concat_sha256':concat.hexdigest(),
        'all_verification_checks_passed':True,'gpu_used':False,'ssh_used':False,
        'limits':['Verifies the newly published fixed-row reconstruction route, not the missing historical upstream sampling manifest.',
                  'The old HTTP payloads remain unverified. New wire-image identity is distinct from semantic answer quality or performance superiority.',
                  'Images and question text remain private local outputs; only recipes, row identities and hashes are published.']}
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_bytes((json.dumps(result,indent=2)+'\n').encode())
print(json.dumps({k:result[k] for k in ('ordered_slots_verified','persisted_file_hashes_verified','wire_images_independently_reencoded_and_verified','all_verification_checks_passed')}))
