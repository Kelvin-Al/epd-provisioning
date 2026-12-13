"""Root review of prepared bytes and math; no serving, transport or Git."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inventory(base, name):
    path = base / name
    manifest = json.loads(path.read_bytes())
    rows = manifest['files']
    assert len({r['path'] for r in rows}) == len(rows)
    for row in rows:
        target = base / row['path']
        assert target.resolve().is_relative_to(base.resolve())
        assert not target.is_symlink()
        raw = target.read_bytes()
        assert len(raw) == row['bytes'] and sha(raw) == row['sha256']
    return {'inventory_sha256': sha(path.read_bytes()), 'verified_leaves': len(rows)}


def main():
    anchors = ROOT / 'anchors'
    a = load_module('root_anchor_review', anchors / 'prepare_anchors.py')
    results = {'anchors': inventory(anchors, 'artifact-manifest.json'),
               'features': inventory(anchors / 'mmmu-features', 'artifact-manifest.json')}
    with tempfile.TemporaryDirectory() as temporary:
        output = Path(temporary) / 'anchors'
        a.build(output, anchors / 'source-snapshot.json')
        originals = {p.relative_to(anchors / 'prepared').as_posix(): p.read_bytes()
                     for p in (anchors / 'prepared').rglob('*') if p.is_file()}
        regenerated = {p.relative_to(output).as_posix(): p.read_bytes()
                       for p in output.rglob('*') if p.is_file()}
        assert originals == regenerated
        results['regeneration'] = {'exact_files': len(originals), 'images': 7}
    manifest = json.loads((anchors / 'prepared/manifest.json').read_bytes())
    assert [r['cpu_expected_tile_count'] for r in manifest['anchors'] if r['split'] == 'calibration'] == [1, 3, 5, 7, 10]
    assert sorted(r['cpu_expected_tile_count'] for r in manifest['anchors'] if r['split'] != 'calibration') == [6, 13]
    rows = [json.loads(line) for line in (anchors / 'mmmu-features/derived/source-ID-features.jsonl').read_text().splitlines()]
    assert len(rows) == 720 and len({r['source_entity_id'] for r in rows}) == 720
    pd = [r for r in rows if r['source_split'] == 'PD_calibration']
    held = [r for r in rows if r['source_split'] == 'heldout']
    assert len(pd) == 16 and len(held) == 704
    for key in ('source_entity_id', 'source_image_sha256', 'source_prompt_sha256'):
        assert not {r[key] for r in pd} & {r[key] for r in held}
    for row in rows:
        expected = a.describe(row['source_width'], row['source_height'])
        assert expected['cpu_expected_tile_count'] == row['cpu_expected_tile_count']
        assert row['cpu_expected_visual_tokens'] == 256 * row['cpu_expected_tile_count']
        assert all(row[k] is None for k in ('native_actual_T', 'native_actual_V', 'measured_media_lane_M_ms', 'new_family_payload_sha256', 'new_family_text_tokens'))
    results['feature_replay'] = {'source_entities': len(rows), 'PD': len(pd), 'heldout': len(held),
                                 'heldout_unique_images': len({r['source_image_sha256'] for r in held}),
                                 'heldout_extrapolation_entities': sum(r['cpu_expected_tile_count'] > 10 for r in held),
                                 'mean_heldout_T': sum(r['cpu_expected_tile_count'] for r in held) / len(held),
                                 'scope': 'Recomputed geometry and source partition; original 726-leaf catalogue not independently replayed here.'}
    plan = ROOT / 'protocol'
    snap = json.loads((plan / 'source-snapshot-v3.json').read_bytes())
    for name, record in snap['files'].items():
        raw = (plan / name).read_bytes()
        assert len(raw) == record['bytes'] and sha(raw) == record['sha256']
    p = load_module('root_plan_review', plan / 'plan_math.py')
    expected = p.enumerate_plan('recommended_one_output')
    actual = json.loads((plan / 'recommended-plan-v3.json').read_bytes())
    assert expected == actual and len(actual['waves']) == 12
    # Independent resource accounting from literal phase caps, not authors' sum.
    cap = sum(actual['budget']['literal_phase_caps_seconds'].values())
    assert cap == 6825 and (cap + 600) * 4 / 3600 == 8.25
    assert actual['budget']['rounded_main_requested_seconds'] * 4 / 3600 == 9
    assert 9 + 600 * 2 / 3600 <= 10
    results['protocol_v3'] = {'source_snapshot_sha256': sha((plan / 'source-snapshot-v3.json').read_bytes()),
                              'source_files_checked': len(snap['files']), 'waves': 12,
                              'literal_phase_cap_seconds': cap, 'main_GPU_h_with_contingency': 8.25,
                              'rounded_main_plus_stage0_GPU_h': 9 + 1 / 3,
                              'execution_authorized': False}
    results.update(schema_version=1, reviewer='Codex root; independent of slice authors',
                   scientific_verdict='INCONCLUSIVE', CPU_source_review='CLEAR',
                   limits=['No model/EPD runtime, tokenization, physical batches, KV or service validation.',
                           'No new GPU request, weight download, remote operation or Git operation.',
                           'Existing native metadata adapter integration remains a blocker.',
                           'Author CPU tests rerun separately: anchors11, features8, protocol11.'])
    destination = Path(__file__).with_name('cpu-preparation-review.json')
    with destination.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(results, stream, sort_keys=True, indent=2)
        stream.write('\n')
    print(json.dumps(results))


if __name__ == '__main__':
    main()
