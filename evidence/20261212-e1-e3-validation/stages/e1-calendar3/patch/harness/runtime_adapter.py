"""Guarded selection-only overlay built from immutable actual source captures."""
import argparse
import hashlib
import json
import os
from pathlib import Path

SIF_SHA256 = "9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unsupported qualified source context: " + repr(old))
    return text.replace(old, new, 1)


def verify_captures(capture):
    overlay = json.loads((capture / "source-overlay-manifest.json").read_bytes())
    base = json.loads((capture / "source-base-manifest.json").read_bytes())
    if not base.get("whole_sif_matches_prior") or base.get("whole_sif_sha256") != SIF_SHA256:
        raise ValueError("Source capture not bound to the qualified SIF")
    verified = []
    for directory, rows in (("runtime-overlay", overlay["files"]), ("container-base", base["files"])):
        for row in rows:
            if "sha256" not in row or directory == "runtime-overlay" and row.get("kind") != "overlay_file":
                continue
            path = capture / directory / row["path"]
            if sha(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
                raise ValueError("Immutable source capture changed: " + row["path"])
            verified.append({"path": row["path"], "sha256": row["sha256"], "origin": directory})
    extra = json.loads((capture / "source-extra-manifest.json").read_bytes())
    if extra.get("whole_SIF_sha256") != SIF_SHA256:
        raise ValueError("Additional source capture SIF mismatch")
    for row in extra["files"]:
        if row.get("status") != "captured":
            continue
        path = capture / "container-base" / row["path"]
        if sha(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
            raise ValueError("Additional actual source changed")
        verified.append({"path": row["path"], "sha256": row["sha256"], "origin": "container-base"})
    return verified


def patches(capture, hook):
    capture = Path(capture)
    verified = verify_captures(capture)
    output = {}
    name = "entrypoints/openai/chat_completion/serving.py"
    text = (capture / "runtime-overlay" / name).read_text()
    text = replace_once(text, "from vllm import epd_profiling\n", "from vllm import epd_profiling\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "    async def create_chat_completion(\n", "    @selection.api_scope\n    async def create_chat_completion(\n")
    text = replace_once(text, "        lora_request = self._maybe_get_adapters(request, supports_default_mm_loras=True)\n",
                        "        lora_request = self._maybe_get_adapters(request, supports_default_mm_loras=True)\n        await selection.frontend_hook(request_id, len(engine_inputs), engine_inputs, lora_request)\n")
    text = replace_once(text, "            if epd_profiling.enabled():\n                placeholders = cast(\n",
                        "            if epd_profiling.enabled() or selection.light_enabled():\n                placeholders = cast(\n")
    text = replace_once(text, "                        visual_tokens=sum(\n", "                        request_id=request_id,\n                        visual_tokens=sum(\n")
    text = replace_once(text, '                            item.get_num_embeds() for item in placeholders["image"]\n',
                        '                            selection.placeholder_tokens(item) for item in placeholders["image"]\n')
    output[name] = text
    name = "v1/worker/mm_encoder_model_runner.py"
    text = (capture / "runtime-overlay" / name).read_text()
    text = replace_once(text, "from vllm.epd_profiling import profile_encoder_batch\n",
                        "from vllm.epd_profiling import profile_encoder_batch\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "    @profile_encoder_batch\n", "    @selection.worker_scope\n    @profile_encoder_batch\n")
    output[name] = text
    name = "epd_profiling.py"
    text = (capture / "runtime-overlay" / name).read_text()
    text = replace_once(text, "from typing import Any\n", "from typing import Any\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "def emit(stage: str, start_ns: int, end_ns: int, **fields: Any) -> None:\n",
                        "def emit(stage: str, start_ns: int, end_ns: int, **fields: Any) -> None:\n    selection.native_event(stage, start_ns, end_ns, **fields)\n")
    text = replace_once(text, "def audit(stage, **fields):\n",
                        "def audit(stage, **fields):\n    selection.cache_decision(stage, **fields)\n")
    text = replace_once(text, '    if events is None:\n        yield\n        audit("visual_forward", items=num_items)\n        return\n',
                        '    if events is None:\n        with selection.physical_forward(num_items):\n            yield\n        audit("visual_forward", items=num_items)\n        return\n')
    text = replace_once(text, "    before.record()\n    yield\n    after.record()\n",
                        "    before.record()\n    with selection.physical_forward(num_items):\n        yield\n    after.record()\n")
    text = replace_once(text, "    events.append((before, after, num_items))\n",
                        '    events.append((before, after, num_items, selection.forward_identity()))\n    audit("visual_forward", items=num_items, **selection.forward_identity())\n')
    text = replace_once(text, '        complete = all(after.query() for _, after, _ in events)\n',
                        '        complete = all(after.query() for _, after, _, _ in events)\n')
    text = replace_once(text, '                {"items": items, "gpu_ms": before.elapsed_time(after)}\n                for before, after, items in events\n',
                        '                {"items": items, "gpu_ms": before.elapsed_time(after), **identity}\n                for before, after, items, identity in events\n')
    text = replace_once(text, '        emit("worker", start, end, gpu_ms=gpu_ms, gpu_forwards=forwards)\n',
                        '        emit("worker", start, end, gpu_ms=gpu_ms, gpu_forwards=forwards,\n             request_ids=list(scheduler_output.scheduled_encoder_inputs), **selection.batch_identity())\n')
    output[name] = text
    name = "v1/worker/gpu/mm/encoder_runner.py"
    text = (capture / "runtime-overlay" / name).read_text()
    text = replace_once(text, "from vllm.epd_profiling import gpu_forward\n",
                        "from vllm.epd_profiling import gpu_forward\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "                mm_feature = mm_features[mm_input_id]\n",
                        "                mm_feature = mm_features[mm_input_id]\n                selection.encoder_feature(req_id, mm_input_id, mm_feature.identifier,\n                                          mm_feature.modality, selection.placeholder_tokens(mm_feature.mm_position))\n")
    text = replace_once(text, "                mm_hashes.append(mm_feature.identifier)\n",
                        "                selection.encoder_item_prepared(req_id, mm_input_id)\n                mm_hashes.append(mm_feature.identifier)\n")
    text = replace_once(text, "        encoder_outputs: list[torch.Tensor] = []\n",
                        "        selection.encoder_groups_begin(mm_kwargs, order)\n        encoder_outputs: list[torch.Tensor] = []\n")
    text = replace_once(text, "            with gpu_forward(num_items):\n",
                        "            with selection.forward_members(num_items, modality), gpu_forward(num_items):\n")
    text = replace_once(text, "        return [encoder_outputs[i] for i in np.argsort(order)]\n",
                        "        selection.encoder_groups_complete()\n        return [encoder_outputs[i] for i in np.argsort(order)]\n")
    output[name] = text
    name = "multimodal/media/connector.py"
    text = (capture / "container-base" / name).read_text()
    text = replace_once(text, "from concurrent.futures import ThreadPoolExecutor\n",
                        "from concurrent.futures import ThreadPoolExecutor\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "            future = loop.run_in_executor(\n                global_thread_pool, self._load_data_url, url, media_io\n            )\n",
                        "            future = selection.submit_media(\n                loop, global_thread_pool, self._load_data_url, url, media_io\n            )\n")
    output[name] = text
    name = "renderers/base.py"
    text = (capture / "runtime-overlay" / name).read_text()
    text = replace_once(text, "from vllm.epd_profiling import profile as epd_profile\n",
                        "from vllm.epd_profiling import profile as epd_profile\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "        self._mm_executor = ThreadPoolExecutor(max_workers=1)\n",
                        "        self._mm_executor = selection.tracked_executor(max_workers=1)\n")
    output[name] = text
    name = "v1/worker/gpu_worker.py"
    text = (capture / "container-base" / name).read_text()
    text = replace_once(text, "import torch\n", "import torch\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "    def execute_model(\n", "    @selection.native_worker_scope\n    def execute_model(\n")
    output[name] = text
    name = "distributed/ec_transfer/ec_connector/example_connector.py"
    text = (capture / "runtime-overlay" / name).read_text()
    text = replace_once(text, "import os\n", "import os\nfrom vllm import epd_selection as selection\n")
    text = replace_once(text, "            if mm_data.mm_hash in encoder_cache:\n                continue\n",
                        '            if mm_data.mm_hash in encoder_cache:\n                selection.cache_event("cache_resident", mm_data.mm_hash)\n                continue\n')
    text = replace_once(text, '            encoder_cache[mm_data.mm_hash] = ec_cache\n',
                        '            encoder_cache[mm_data.mm_hash] = ec_cache\n            selection.cache_event("cache_load", mm_data.mm_hash, filename)\n')
    text = replace_once(text, '            safetensors.torch.save_file(tensors, filename)\n',
                        '            safetensors.torch.save_file(tensors, filename)\n        selection.cache_event("cache_save", mm_hash, filename)\n')
    text = replace_once(text, '        num_encoder_token = request.get_num_encoder_embeds(index)\n',
                        '        num_encoder_token = request.get_num_encoder_embeds(index)\n        selection.cache_event("cache_allocation", mm_hash, request_id=selection.canonical(request.request_id), num_encoder_token=num_encoder_token)\n')
    text = replace_once(text, '        return os.path.exists(filename)\n',
                        '        selection.ensure_pd_clone(mm_hash, filename)\n        found = os.path.exists(filename)\n        selection.cache_event("cache_query", mm_hash, found=found)\n        return found\n')
    output[name] = text
    output["epd_selection.py"] = Path(hook).read_text()
    for name, source in output.items():
        compile(source, name, "exec")
    return output, verified


def verify_base(package, manifest):
    package = Path(package)
    expected = {row["path"]: row for row in json.loads(Path(manifest).read_bytes())["files"]}
    observed = {}
    for path in package.rglob("*"):
        if "__pycache__" in path.parts or path.suffix == ".pyc" or path.is_dir():
            continue
        name = path.relative_to(package).as_posix()
        if path.is_symlink():
            observed[name] = {"kind": "container_symlink", "link_target_sha256": hashlib.sha256(os.readlink(path).encode()).hexdigest()}
        else:
            observed[name] = {"kind": "overlay_file", "sha256": sha(path), "bytes": path.stat().st_size}
    reduced = {name: {key: value for key, value in row.items() if key != "path"} for name, row in expected.items()}
    if observed != reduced:
        raise ValueError("Actual base package leaf identity differs from qualified native runtime")
    return len(observed)


def install(capture, base_package, output, hook=None):
    capture, base_package, output = map(lambda path: Path(path).resolve(), (capture, base_package, output))
    hook = Path(hook) if hook else Path(__file__).with_name("runtime_hook.py")
    if output.exists() or output.is_relative_to(base_package) or base_package.is_relative_to(output):
        raise ValueError("Require a new independent runtime package")
    count = verify_base(base_package, capture / "serving-overlay-manifest.json")
    sources, verified = patches(capture, hook)
    for row in verified:
        actual = base_package / row["path"]
        if sha(actual) != row["sha256"]:
            raise ValueError("Actual qualified source differs from captured bytes")
    output.mkdir(parents=True)
    for path in base_package.rglob("*"):
        relative = path.relative_to(base_package)
        if "__pycache__" in relative.parts or path.suffix == ".pyc":
            continue
        target = output / relative
        if path.is_dir():
            if path.is_symlink():
                raise ValueError("Unqualified source directory symlink")
            target.mkdir(exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(path, target)
    files = []
    for name, source in sources.items():
        target = output / name
        if not target.parent.resolve().is_relative_to(output):
            raise ValueError("Patched output escaped runtime root")
        if target.exists() or target.is_symlink():
            target.unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.encode())
        files.append({"path": "vllm/" + name, "sha256": sha(target), "bytes": target.stat().st_size})
    manifest = {"schema_version": 1, "sif_sha256": SIF_SHA256, "base_leaf_count": count, "verified_sources": verified,
                "runtime_hook_sha256": sha(hook), "files": files, "scope": "Batch-aware exact physical membership; unchanged native grouping/model calls; heavy native timing is configured per process at launch."}
    (output.parent / "selection-patch-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "base-package", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = install(args.capture, args.base_package, args.output)
    print(json.dumps({"base_leaves_verified": result["base_leaf_count"], "patched_files": len(result["files"])}))
