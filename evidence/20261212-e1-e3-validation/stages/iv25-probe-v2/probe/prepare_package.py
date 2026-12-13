"""Build this isolated stage0's guarded sources and copy three frozen images.

CPU/local only: does not import torch, vLLM, model custom code or use a network.
"""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
MODEL = 'OpenGVLab/InternVL2_5-8B'
REV = 'e9e4c0dc1db56bfab10458671519b7fa3dd29463'
E3_FREEZE = 'adc276c6ddc27f2afb0001b8ce3884c4b31008e193ec0844285f68f136ac2fb7'
NATIVE_SHA = '32aca0116ece9f898fbaec139872b5ea469e8099f7d6d215f6ac7d269ad63631'
PROXY_SHA = '11f40a7e16651ae623b50007c3cf593879d99f4e80cf129575e1449c388185e2'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    value=value if isinstance(value,bytes) else value.encode()
    if path.exists():
        require(not path.is_symlink() and path.read_bytes()==value,'Refuse changed prepared source: '+path.name)
        return
    with path.open('xb') as f:
        f.write(value)


def copy(source, target):
    require(source.is_file() and not source.is_symlink(), 'Regular immutable source required')
    write(target, source.read_bytes())


def replace(text, before, after):
    require(text.count(before) == 1, 'Guarded derivation context differs: ' + repr(before))
    return text.replace(before, after, 1)


def apply_diff(text, patch):
    """Strict source-coordinate unified diff; no fuzzy matching or shell patch."""
    import re
    source = text.splitlines(keepends=True)
    lines = patch.splitlines(keepends=True)
    out, cursor, i = [], 0, 0
    while i < len(lines):
        if not lines[i].startswith('@@ '):
            require(lines[i].startswith(('--- ', '+++ ')), 'Unknown patch header')
            i += 1
            continue
        m = re.fullmatch(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n?', lines[i])
        require(m is not None, 'Malformed patch hunk')
        start = int(m[1])-1
        require(start >= cursor, 'Overlapping patch hunks')
        out.extend(source[cursor:start]); cursor = start; i += 1
        old_count = new_count = 0
        while i < len(lines) and not lines[i].startswith('@@ '):
            line = lines[i]
            require(line[:1] in (' ', '+', '-'), 'Unsupported patch line')
            kind, content = line[0], line[1:]
            if kind in (' ', '-'):
                require(cursor < len(source) and source[cursor] == content, 'Patch source mismatch')
                cursor += 1; old_count += 1
            if kind in (' ', '+'):
                out.append(content); new_count += 1
            i += 1
        require(old_count == int(m[2] or 1) and new_count == int(m[4] or 1), 'Patch hunk count differs')
    out.extend(source[cursor:])
    return ''.join(out)


def prepare(args):
    e3 = args.e3_code.resolve()
    freeze = json.loads((e3/'freeze.json').read_bytes())
    require(sha(e3/'freeze.json') == E3_FREEZE, 'Wrong frozen E3 source')
    entries = {r['path']: r for r in freeze['files']}
    for name in ('pool.py','runtime_adapter.py','runtime_hook.py','ownership.py','exec_affinity.py','cache_cleanup.py','proxy_observer.py'):
        rel = 'patch/harness/' + name
        require(sha(e3/rel) == entries[rel]['sha256'], 'Old frozen harness changed')
        copy(e3/rel, HERE/'vendor'/name)
    for p in sorted(args.capture_source.rglob('*')):
        if p.is_file():
            require(not p.is_symlink() and '__pycache__' not in p.parts, 'Alias/cache in capture source')
            copy(p, HERE/'source/capture'/p.relative_to(args.capture_source))
    # This imports only the inert stdlib adapter, never any model/runtime module.
    spec = importlib.util.spec_from_file_location('stage0_copied_adapter', HERE/'vendor/runtime_adapter.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.verify_captures(HERE/'source/capture')
    integration = args.integration
    expected_contract = '9e1e08ef2e3e02a5c7e1e26a7d245decdafe831c915386242453e3c1e2a11e46'
    require(sha(integration/'internvl_epd_contract.py') == expected_contract, 'Use reviewed integration v0.1.1')
    generated = integration/'generated-v2-2_5'
    preflight = json.loads((generated/'preflight.json').read_bytes())
    for name, identity in preflight['artifact_sha256'].items():
        require(sha(generated/name) == identity, 'Integration artifact changed')
        copy(generated/name, HERE/'integration'/name)
    copy(generated/'preflight.json', HERE/'integration/preflight.json')
    copy(integration/'internvl_epd_contract.py', HERE/'harness/internvl_epd_contract.py')
    native = args.native_source.read_bytes().decode('utf-8')
    proxy = args.proxy_source.read_bytes().decode('utf-8')
    require(sha(args.native_source) == NATIVE_SHA and sha(args.proxy_source) == PROXY_SHA, 'Wrong native/proxy source')
    native = apply_diff(native, (generated/'native_internvl.patch').read_bytes().decode())
    proxy = apply_diff(proxy, (generated/'proxy.patch').read_bytes().decode())
    require(hashlib.sha256(native.encode()).hexdigest() == preflight['patched_target_sha256']['vllm/model_executor/models/internvl.py'], 'Native target differs')
    require(hashlib.sha256(proxy.encode()).hexdigest() == preflight['patched_target_sha256']['source/proxy/disagg_epd_proxy.py'], 'Strict proxy target differs')
    native = replace(native, 'import torch\n', 'import torch\nfrom vllm import epd_selection as selection\n')
    native = replace(native, '        image_embeds = self.extract_feature(image_input["pixel_values_flat"])\n',
        '        selection.internvl_vision_started(image_input["pixel_values_flat"])\n'
        '        image_embeds = self.extract_feature(image_input["pixel_values_flat"])\n'
        '        selection.internvl_tensor_observed(image_input["pixel_values_flat"], image_input["num_patches"], image_embeds)\n')
    compile(native, 'stage0-native-internvl', 'exec')
    write(HERE/'harness/native_internvl_stage0.py', native)
    write(HERE/'source/proxy/disagg_epd_proxy.py', proxy)
    hook = replace((HERE/'vendor/runtime_hook.py').read_text(),
        '        key = canonical(raw_id)\n        gate = clone_gate(config)\n',
        '        key = canonical(raw_id)\n        if config["role"] == "pd" and scientific(raw_id):\n            internvl_PD_request(request, key)\n        gate = clone_gate(config)\n')
    hook += '\n\n' + (HERE/'hook_extension.py').read_text()
    compile(hook, 'stage0-runtime-hook', 'exec'); write(HERE/'harness/runtime_hook.py', hook)
    for name in ('runtime_adapter.py','ownership.py','exec_affinity.py','cache_cleanup.py','proxy_observer.py'):
        copy(HERE/'vendor'/name,HERE/'harness'/name)
    pool = (HERE/'vendor/pool.py').read_text()
    pool = replace(pool, 'CONFIGS = {"e1m1": (1, 3, 1), "e1m4": (1, 3, 4), "e2m1": (2, 2, 1), "e2m4": (2, 2, 4), "e3m4": (3, 1, 4)}', 'CONFIGS = {"iv1e1pd": (1, 1, 4)}')
    pool = replace(pool, "config_id not in ('e1m4', 'e2m4', 'e3m4')", "config_id not in ('iv1e1pd',)")
    pool = replace(pool, 'len(allowed) != 32', 'len(allowed) != 16')
    pool = replace(pool, "model_default_mm = model == 'Qwen/Qwen3.5-9B' and mm == {}", "model_default_mm = model == 'OpenGVLab/InternVL2_5-8B' and revision == '"+REV+"' and mm == {}")
    pool = replace(pool, 'len(visible) != 4', 'len(visible) != 2')
    pool = replace(pool, 'for index in range(4):', 'for index in range(2):')
    pool = replace(pool, 'len(snapshot) == 4', 'len(snapshot) == 2')
    pool = replace(pool, '"--mm-processor-kwargs", json.dumps(self.settings["mm_processor_kwargs"])]',
        '"--mm-processor-kwargs", json.dumps(self.settings["mm_processor_kwargs"]), "--trust-remote-code", "--dtype", "bfloat16", "--served-model-name", self.settings["model"]]')
    pool = replace(pool, '"vllm", "serve", self.settings["model"]', 'sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", os.environ["IV_STAGE0_MODEL_DIR"]')
    # Source flags remain original eager/noasync/chunk/KV policy. Only this fresh
    # stage0 has a two-role layout; no original pool is edited.
    pool = pool.replace('four-GPU','two-GPU').replace('four explicitly allocated','two explicitly allocated').replace('allocated32','allocated16').replace('frozen30','frozen14')
    compile(pool, 'stage0-pool', 'exec'); write(HERE/'harness/pool.py', pool)
    anchors = json.loads((args.anchors/'manifest.json').read_bytes())
    chosen = {r['cpu_expected_tile_count']: r for r in anchors['anchors'] if r['anchor_id'] in ('cal-T01','held-T06','held-T13')}
    require(set(chosen) == {1,6,13}, 'Three frozen tile witnesses required')
    records=[]
    for t,row in sorted(chosen.items()):
        image=args.anchors/row['image_path']
        require(sha(image) == row['image_sha256'], 'Frozen image mismatch')
        target='inputs/images/T'+str(t)+'.jpg'; copy(image,HERE/target)
        records.append({'expected_T':t,'expected_V':256*t,'image':target,'image_sha256':sha(image),'bytes':image.stat().st_size,'width':row['width'],'height':row['height'],'actual_T':None,'actual_V':None})
    write(HERE/'inputs/manifest.json',json.dumps({'schema_version':1,'kind':'stage0_frozen_tile_witnesses','model':MODEL,'revision':REV,'records':records},indent=2)+'\n')
    provenance={'schema_version':1,'kind':'isolated_stage0_guarded_derivation','old_E3_freeze_sha256':E3_FREEZE,'native_parent_sha256':NATIVE_SHA,'proxy_parent_sha256':PROXY_SHA,'integration_contract_sha256':expected_contract,'generated_native_sha256':sha(HERE/'harness/native_internvl_stage0.py'),'generated_hook_sha256':sha(HERE/'harness/runtime_hook.py'),'generated_pool_sha256':sha(HERE/'harness/pool.py'),'scientific_verdict':'INCONCLUSIVE','scope':'Source/CPU preparation only; installed runtime/weights/tokenizer/cache and tile observations remain unqualified.'}
    write(HERE/'derivation.json',json.dumps(provenance,indent=2)+'\n')
    print(json.dumps(provenance))


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for name in ('e3-code','capture-source','integration','native-source','proxy-source','anchors'):
        p.add_argument('--'+name,type=Path,required=True)
    prepare(p.parse_args())
