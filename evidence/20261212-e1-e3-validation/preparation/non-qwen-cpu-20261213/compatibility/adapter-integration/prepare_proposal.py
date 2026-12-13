"""Prepare fresh review artifacts/diffs only; never install or launch a model."""
import argparse
import ast
import difflib
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import textwrap

HERE = Path(__file__).resolve().parent
PINS = {
    'native_internvl': '32aca0116ece9f898fbaec139872b5ea469e8099f7d6d215f6ac7d269ad63631',
    'proxy': '11f40a7e16651ae623b50007c3cf593879d99f4e80cf129575e1449c388185e2',
    'single_pd_helper': 'c15155b2b73159642c1d353c99934826ada4fc87eb284ceda707abc7a6c18e0b',
    'isolated_generator': '14f4ffffdc196e1ae0d248ae62d49704c7dd58141b6404c19eadd4e0ab767ad3',
}
CONFIG_PINS = {
    'OpenGVLab/InternVL2_5-8B': '923cb73535303a6c439c3c139dc12f1b7bddd6643dee8ddf63d0d56368d5e8d5',
    'OpenGVLab/InternVL3-8B': 'cd0c54d0aa85fcd979cd2af524c0c08e26cdca278f05e96b635f298e34afae39',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def no_alias(path):
    path = Path(path).absolute()
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('source_or_output_alias_forbidden')
    return path


def checked_read(path, expected):
    path = no_alias(path)
    if not path.is_file():
        raise ValueError('regular_source_required')
    raw = path.read_bytes()
    if sha(raw) != expected:
        raise ValueError('source_SHA_mismatch')
    return raw


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('qualified_unique_source_context_changed')
    return text.replace(before, after, 1)


def native_patch(raw, isolated_generator):
    text = isolated_generator.patched(raw).decode()
    before = '        processor = self.get_hf_processor()\n        image_processor = processor.image_processor\n        if ('
    after = ('        processor = self.get_hf_processor()\n'
             '        image_processor = processor.image_processor\n'
             '        config = self.get_hf_config()\n'
             '        if (type(config.vision_config.patch_size) is not int\n'
             '                or config.vision_config.patch_size != 14\n'
             '                or type(config.downsample_ratio) not in (int, float)\n'
             '                or config.downsample_ratio != 0.5):\n'
             '            raise ValueError("Pinned literal patch14/downsample0.5 required")\n'
             '        if (')
    text = replace_once(text, before, after)
    ast.parse(text)
    return text.encode()


def proxy_patch(raw):
    if sha(raw) != PINS['proxy']:
        raise ValueError('source_SHA_mismatch')
    newline = '\r\n' if raw.count(b'\r\n') == raw.count(b'\n') else '\n'
    text = raw.decode().replace('\r\n', '\n')
    tree = ast.parse(text)
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'rewrite_for_decode')
    original = ast.get_source_segment(text, function)
    nested = original.replace('def rewrite_for_decode(', 'def _native_rewrite_for_decode(', 1)
    wrapper = ('def rewrite_for_decode(req_data: dict, item_meta: dict[int, list[dict]]) -> dict:\n'
               '    from internvl_epd_contract import strict_rewrite\n'
               + textwrap.indent(nested, '    ') + '\n'
               '    return strict_rewrite(req_data, item_meta, _native_rewrite_for_decode)')
    text = replace_once(text, original, wrapper)
    text = replace_once(text,
        '    prepared = req_data if NO_REWRITE else rewrite_for_decode(req_data, item_meta)\n',
        '    if NO_REWRITE:\n'
        '        raise ValueError("InternVL proposal forbids raw-media NO_REWRITE bypass")\n'
        '    prepared = rewrite_for_decode(req_data, item_meta)\n')
    ast.parse(text)
    return text.replace('\n', newline).encode()


def seed_patch(raw):
    if sha(raw) != PINS['single_pd_helper']:
        raise ValueError('source_SHA_mismatch')
    text = raw.decode()
    marker = "    result = {'schema_version': 1, 'version': VERSION, 'kind': 'single_PD_verified_embedding_seeds',\n"
    text = replace_once(text, marker,
        '        from internvl_epd_contract import bind_exported_seed\n'
        "        seeds[entity_id]['internvl_metadata_binding'] = bind_exported_seed(\n"
        "            seeds[entity_id], {'metadata': metadata[0], 'actual_tokens': tokens[0], 'cache_save': source},\n"
        "            model_id=config['settings']['model'], revision=config['settings']['revision'])\n" + marker)
    ast.parse(text)
    return text.encode()


def unified(before, after, relative):
    return ''.join(difflib.unified_diff(before.decode().splitlines(True), after.decode().splitlines(True),
                    fromfile='a/' + relative, tofile='b/' + relative)).encode()


def prepare(*, native_source, proxy_source, seed_source, model_config, model_id, revision, output):
    contract = load('integration_contract', HERE / 'internvl_epd_contract.py')
    if model_id not in CONFIG_PINS:
        raise ValueError('unsupported_model')
    paths = {'native_internvl': Path(native_source), 'proxy': Path(proxy_source), 'single_pd_helper': Path(seed_source)}
    paths['isolated_generator'] = HERE.parent / 'adapter-proposal/generate_adapter.py'
    raw = {label: checked_read(path, PINS[label]) for label, path in paths.items()}
    config_raw = checked_read(model_config, CONFIG_PINS[model_id])
    policy = contract.validate_model_config(json.loads(config_raw), model_id, revision)
    generator = load('reviewed_isolated_generator', paths['isolated_generator'])
    after = {'native_internvl': native_patch(raw['native_internvl'], generator),
             'proxy': proxy_patch(raw['proxy']), 'single_pd_helper': seed_patch(raw['single_pd_helper'])}
    target = {'native_internvl': 'vllm/model_executor/models/internvl.py',
              'proxy': 'source/proxy/disagg_epd_proxy.py', 'single_pd_helper': 'e3/single_pd_profile.py'}
    artifacts = {label + '.patch': unified(raw[label], data, target[label]) for label, data in after.items()}
    artifacts['internvl_epd_contract.py'] = (HERE / 'internvl_epd_contract.py').read_bytes()
    output = no_alias(output)
    inputs = [HERE / 'prepare_proposal.py', HERE / 'internvl_epd_contract.py',
              HERE.parent / 'adapter-proposal', *paths.values(), Path(model_config)]
    if output.exists() or output.is_symlink():
        raise ValueError('fresh_output_required')
    for source in inputs:
        source = no_alias(source).resolve()
        resolved = output.resolve()
        if resolved == source or resolved.is_relative_to(source) or source.is_relative_to(resolved):
            raise ValueError('output_and_readonly_inputs_must_be_disjoint')
    report = {'schema_version': 1, 'kind': 'InternVL_CPU_integration_patch_preflight', 'state': contract.STATE,
        'source_CPU_preflight': 'PASS', 'runtime_scientific_verdict': 'INCONCLUSIVE', 'installed': False,
        'launch_argv': None, 'policy': policy, 'source_sha256': {**PINS, 'HF_config': sha(config_raw)},
        'patched_target_sha256': {target[key]: sha(value) for key, value in after.items()},
        'artifact_sha256': {key: sha(value) for key, value in artifacts.items()},
        'runtime_requirements': ['Exact complete weights and tokenizer/custom-code qualification',
            'New source-reviewed Pool native-default policy and owned writable module cache',
            'Install/review dependency and three guarded diffs into a NEW overlay only',
            'Actual image tensor conversion, producer/PD selected-placeholder count equality',
            'Actual forward tile/member observer and no-PD-vision/cache/source audit',
            'Separate user authorization and premeasurement source/input/validator freeze'],
        'not_claimed': ['GPU readiness', 'real embedding/cache correctness', 'measured actual V from metadata alone']}
    artifacts['preflight.json'] = json.dumps(report, sort_keys=True, indent=2, allow_nan=False).encode() + b'\n'
    no_alias(output.parent)
    output.mkdir(parents=True, exist_ok=False)
    for label, data in artifacts.items():
        no_alias(output / label)
        with (output / label).open('xb') as stream:
            stream.write(data)
    return report


def main():
    parser = argparse.ArgumentParser(__doc__)
    for name in ('native-source', 'proxy-source', 'seed-source', 'model-config', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--revision', required=True)
    args = vars(parser.parse_args())
    report = prepare(**args)
    print(json.dumps({'state': report['state'], 'source_CPU_preflight': report['source_CPU_preflight'],
                      'runtime_scientific_verdict': 'INCONCLUSIVE', 'installed': False}))


if __name__ == '__main__':
    main()
