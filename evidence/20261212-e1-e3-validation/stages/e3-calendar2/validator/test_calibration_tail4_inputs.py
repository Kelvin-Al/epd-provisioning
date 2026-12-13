"""Author CPU checks for pre-GPU calibration reserve; no outcomes or runtime."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
OLD={'e2':('prepared','fdc40ee115ee0bc48db05e01ff8e6798e06396366de96f7435d1d9a1b7947775'),
     'e3':('prepared-v2','b71dcf3c91aed303a27322ffb975a8244ab9ee913b0d64f0ba683baabc26e551')}
NEW={'e2':'prepared-tail4','e3':'prepared-v3-tail4'}
SOURCE={'e2':'e24b4b6934f8da2f15cb0fe14496df45dc707110f702026b2b342733e5619d72',
        'e3':'e30a10cf452cd6f442c487be60540506fab4fbd81e2538260b2760584537f3b1'}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def require(value,reason):
    if not value:raise ValueError(reason)


def inspect_delta(stage):
    before=ROOT/stage/OLD[stage][0];after=ROOT/stage/NEW[stage]
    require(sha(before/'prepared-manifest.json')==OLD[stage][1],'old input manifest changed')
    inventories=[]
    for root in (before,after):
        document=read(root/'prepared-manifest.json');seen={}
        for row in document['files']:
            file=root/row['path']
            require(row['path'] not in seen and file.resolve().is_relative_to(root.resolve()) and not file.is_symlink(),'unsafe input identity')
            require(file.stat().st_size==row['bytes'] and sha(file)==row['sha256'],'input leaf changed')
            seen[row['path']]=row
        actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p.name!='prepared-manifest.json'}
        require(actual==set(seen),'input leaf set differs')
        inventories.append(seen)
    old,new=inventories;require(set(old)==set(new),'new or removed leaf')
    changed=[name for name in old if old[name]['sha256']!=new[name]['sha256']]
    backlog={name for name in old if name.startswith('calibration/shared/') and '/backlog/' in name}
    require(len(backlog)==10,'five backlog manifest/schedule pairs expected')
    require(set(changed)==backlog|{'client-compatibility.json','provenance.json'},'unexpected modified common leaf')
    prefixes=[]
    for name in sorted(backlog):
        if name.endswith('manifest.json'):
            a,b=read(before/name),read(after/name)
            require({k:v for k,v in a.items() if k!='schedule_sha256'}=={k:v for k,v in b.items() if k!='schedule_sha256'},'non-reserve manifest contract drift')
            require((b['duration_s'],b['primary_start_s'],b['primary_end_s'])==(40,5,35),'clock drift')
            old_schedule=before/a['schedule_file'];new_schedule=after/b['schedule_file']
            original=old_schedule.read_bytes();extended=new_schedule.read_bytes()
            require(len(original.splitlines())==16384 and len(extended.splitlines())==65536,'reserve count differs')
            require(extended.startswith(original),'old request prefix changed')
            require(sha(old_schedule)==a['schedule_sha256'] and sha(new_schedule)==b['schedule_sha256'],'manifest schedule binding')
            prefixes.append({'manifest':name,'old_schedule_sha256':sha(old_schedule),'new_schedule_sha256':sha(new_schedule),
                             'old_prefix_bytes':len(original),'old_prefix_sha256':hashlib.sha256(extended[:len(original)]).hexdigest(),
                             'old_records':16384,'new_records':65536,'old_prefix_byte_equal':True,
                             'clock_s':[40,5,35],'max_inflight':b['max_inflight']})
    images=[name for name in old if name.endswith('.jpg')]
    require(all(old[name]['sha256']==new[name]['sha256'] for name in images),'wire images changed')
    require(sha(before/'entities.jsonl')==sha(after/'entities.jsonl'),'entity or request body policy changed')
    require(sha(before/'train-heldout-split.json')==sha(after/'train-heldout-split.json'),'split changed')
    return {'old_manifest_sha256':sha(before/'prepared-manifest.json'),'new_manifest_sha256':sha(after/'prepared-manifest.json'),
            'common_leaves':len(old),'unchanged_common_leaves':len(old)-len(changed),'changed_common_leaves':changed,
            'image_files':len(images),'image_and_entity_bytes_unchanged':True,'prefix_checks':prefixes}


class Tail4Tests(unittest.TestCase):
    def test_original_sources_and_history_preserved(self):
        for stage in OLD:
            self.assertEqual(sha(ROOT/stage/'prepare_inputs.py'),SOURCE[stage])
            self.assertEqual(sha(ROOT/stage/'history/prepare_inputs-before-cal-tail4.py'),SOURCE[stage])
    def test_E2_common_leaves_only_cal_reserve_and_metadata_change(self):
        result=inspect_delta('e2');self.assertEqual(result['common_leaves'],775)
        before=ROOT/'e2/prepared';after=ROOT/'e2/prepared-tail4'
        for workload in ('mixed_resolution_o8','cold_mmmu_o64'):
            path=f'validation/shared/{workload}/service/manifest.json'
            a,b=read(before/path),read(after/path)
            self.assertEqual(a,b)
            self.assertEqual(len((after/b['schedule_file']).read_bytes().splitlines()),16384)
    def test_E3_common_leaves_only_cal_reserve_and_metadata_change(self):
        result=inspect_delta('e3');self.assertEqual(result['common_leaves'],772)
        before=ROOT/'e3/prepared-v2';after=ROOT/'e3/prepared-v3-tail4'
        for tokens in (64,192):
            for load in ('low','high'):
                relative=f'heldout/templates/o{tokens}/{load}/manifest.template.json'
                self.assertEqual((before/relative).read_bytes(),(after/relative).read_bytes())
                self.assertEqual(read(after/relative)['max_inflight'],128)
        functions=lambda path:{n.name:ast.dump(n,include_attributes=False) for n in ast.parse(path.read_bytes()).body if isinstance(n,ast.FunctionDef)}
        old,new=functions(ROOT/'e3/prepare_inputs.py'),functions(ROOT/'e3/prepare_inputs_tail4.py')
        for name in ('materialize_inputs','poisson_offsets','forecast_contract'):
            self.assertEqual(old[name],new[name])
    def test_actual_frozen_client_accepts_each_new_65536_calibration_manifest(self):
        sys.path.insert(0,str(ROOT/'patch/harness'))
        spec=importlib.util.spec_from_file_location('tail4_actual_client',ROOT/'patch/harness/client_v2.py')
        client=importlib.util.module_from_spec(spec);spec.loader.exec_module(client)
        for stage,new in NEW.items():
            base=ROOT/stage/new;plan=read(base/'input-plan.json')
            for row in plan['calibration']:
                path=base/row['phases']['backlog']
                manifest,requests,payloads,identities=client.prepare_inputs(base,path)
                self.assertEqual(len(requests),65536)
                self.assertEqual(identities['manifest'],sha(path))
                self.assertEqual((manifest['duration_s'],manifest['primary_start_s'],manifest['primary_end_s']),(40,5,35))
                self.assertEqual(len(payloads),1)


if __name__=='__main__':unittest.main()
