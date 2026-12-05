"""Create pinned synthetic single-scale JPEGs and complete closed-loop slot inventories."""
import argparse
import hashlib
import json
from pathlib import Path


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as out:
        out.write(raw)


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--protocol', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        raise ValueError('Input generation requires a fresh directory')
    import numpy as np
    import PIL
    from PIL import Image
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'harness'))
    from wire_v2 import payload_bytes
    plan = json.loads(args.protocol.read_bytes())
    out = args.output
    generation = {'model': plan['model'], 'temperature': 0, 'seed': 0, 'max_tokens': 8,
                  'ignore_eos': True, 'stream': True, 'stream_options': {'include_usage': True}}
    entities = {}
    for group, seed in plan['image_seeds'].items():
        rng = np.random.default_rng(seed)
        rgb = rng.integers(0, 256, (1792, 1792, 3), dtype=np.uint8)
        path = out / 'images' / (group + '.jpg')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as image_file:
            Image.fromarray(rgb).save(image_file, format='JPEG')
        jpeg = path.read_bytes()
        entity = {'entity_id': group, 'workload_id': 'batching-V4096', 'image_relative_path': 'images/' + group + '.jpg',
                  'image_sha256': sha(jpeg), 'image_mime_type': 'image/jpeg', 'generation': generation,
                  'requested_visual_tokens': 4096, 'prompt': 'Describe the image briefly.',
                  'width': 1792, 'height': 1792, 'seed': seed,
                  'content_scope': 'One deterministic iid RGB JPEG per group, cycled with unique per-request EC UUIDs; single-scale mechanism test, not content-distribution generalization'}
        entity['payload_sha256'] = sha(payload_bytes(entity, jpeg))
        entities[group] = entity
    write(out / 'entities.jsonl', b''.join(encoded(e) + b'\n' for e in entities.values()))
    entity_sha = sha((out / 'entities.jsonl').read_bytes())
    manifests = []
    for dep in plan['deployment_order']:
        phases = ['warm', 'serial', 'backlog'] if dep['kind'] == 'calibration' else ['warm', 'service']
        for phase in phases:
            count = plan['warm_requests'] if phase == 'warm' else plan['serial_requests'] if phase == 'serial' else plan['reserved_profile_schedule_slots']
            duration = 60 if phase == 'warm' else 120 if phase == 'serial' else plan['calibration_seconds'] if phase == 'backlog' else plan['validation_seconds']
            primary = [0, duration] if phase in ('warm', 'serial') else plan['calibration_primary_seconds'] if phase == 'backlog' else plan['validation_primary_seconds']
            name = dep['id'] + '/' + phase
            label = name.replace('/', '-')
            schedule = name + '/schedule.jsonl'
            entity = entities[dep['image_group']]
            rows = [{'index': i, 'request_id': f'sel4-batch-{label}-{i:06d}', 'entity_id': entity['entity_id'],
                     'offset_ns': 0, 'payload_sha256': entity['payload_sha256']} for i in range(count)]
            write(out / schedule, b''.join(encoded(r) + b'\n' for r in rows))
            manifest = {'schema_version': 1, 'workload_id': 'batching-V4096', 'block': dep['id'], 'load_id': phase, 'phase': phase,
                        'entities_file': 'entities.jsonl', 'entities_sha256': entity_sha,
                        'schedule_file': schedule, 'schedule_sha256': sha((out / schedule).read_bytes()),
                        'arrival_policy': 'serial' if phase in ('warm', 'serial') else 'closed_loop',
                        'duration_s': duration, 'primary_start_s': primary[0], 'primary_end_s': primary[1],
                        'max_inflight': 1 if phase in ('warm', 'serial') else plan['closed_loop_lanes'],
                        'slo': {'ttft_ms': 2000, 'tpot_ms': 50, 'scope': 'descriptive only, not a frozen service victory gate'}}
            write(out / name / 'manifest.json', encoded(manifest) + b'\n')
            manifests.append(name + '/manifest.json')
    files = [{'path': p.relative_to(out).as_posix(), 'bytes': p.stat().st_size, 'sha256': sha(p.read_bytes())}
             for p in sorted(out.rglob('*')) if p.is_file()]
    write(out / 'inventory.json', encoded({'schema_version': 1, 'files': files, 'manifests': manifests,
                                          'generator_versions': {'numpy': np.__version__, 'Pillow': PIL.__version__}}) + b'\n')
    print(json.dumps({'prepared_images': len(entities), 'client_manifests': len(manifests), 'input_bytes': sum(f['bytes'] for f in files)}))


if __name__ == '__main__':
    main()
