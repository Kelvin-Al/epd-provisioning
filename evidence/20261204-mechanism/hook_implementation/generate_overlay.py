"""Generate guarded task-only source overrides; never modify source inputs."""
import argparse
import hashlib
import json
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unsupported source context: "+repr(old))
    return text.replace(old, new, 1)


def generate(overlay, base, overlay_manifest, base_manifest, output):
    if output.exists():
        raise ValueError("Refuse existing overlay output")
    if any(output.resolve().is_relative_to(source.resolve()) for source in (overlay, base)):
        raise ValueError("Output must be separate from readonly source captures")
    om = json.loads(overlay_manifest.read_bytes())
    bm = json.loads(base_manifest.read_bytes())
    if not bm.get("whole_sif_matches_prior") or bm.get("whole_sif_sha256") != "9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0":
        raise ValueError("Base capture is not bound to the qualified whole SIF")
    identities = []
    for row in om["files"]:
        if row["kind"] != "overlay_file":
            continue
        path = overlay / row["path"]
        raw = path.read_bytes()
        if sha(raw) != row["sha256"] or len(raw) != row["bytes"]:
            raise ValueError("Captured override source identity mismatch: "+row["path"])
        identities.append({"kind": "original_overlay", "path": row["path"], "sha256": sha(raw)})
    for row in bm["files"]:
        if "sha256" not in row:
            identities.append({"kind": "base_capture_disposition_only", **row})
            continue
        path = base / row["path"]
        raw = path.read_bytes()
        if sha(raw) != row["sha256"] or len(raw) != row["bytes"]:
            raise ValueError("Captured SIF base identity mismatch: "+row["path"])
        identities.append({"kind": "sif_base", "path": row["path"], "sha256": sha(raw)})
    paths = {}
    name = "entrypoints/openai/chat_completion/serving.py"
    text = (overlay/name).read_text(encoding="utf-8")
    anchor = "from vllm import epd_profiling\n"
    text = replace_once(text, anchor, anchor+"from vllm import epd_mechanism as mechanism\n")
    text = replace_once(text, "    async def create_chat_completion(\n", "    @mechanism.api_scope\n    async def create_chat_completion(\n")
    anchor = "        request_metadata = RequestResponseMetadata(request_id=request_id)\n"
    text = replace_once(text, anchor, "        await mechanism.frontend_hook(request_id, len(engine_inputs))\n\n"+anchor)
    text = replace_once(text, "                        visual_tokens=sum(\n", "                        request_id=request_id,\n                        visual_tokens=sum(\n")
    paths[name] = text
    name = "v1/worker/mm_encoder_model_runner.py"
    text = (overlay/name).read_text(encoding="utf-8")
    anchor = "from vllm.epd_profiling import profile_encoder_batch\n"
    text = replace_once(text, anchor, anchor+"from vllm import epd_mechanism as mechanism\n")
    text = replace_once(text, "    @profile_encoder_batch\n", "    @profile_encoder_batch\n    @mechanism.worker_scope\n")
    paths[name] = text
    name = "epd_profiling.py"
    text = (overlay/name).read_text(encoding="utf-8")
    text = replace_once(text, "from typing import Any\n", "from typing import Any\nfrom vllm import epd_mechanism as mechanism\n")
    anchor = '    if events is None:\n        yield\n        audit("visual_forward", items=num_items)\n        return\n'
    text = replace_once(text, anchor, '    if events is None:\n        with mechanism.physical_forward(num_items):\n            yield\n        audit("visual_forward", items=num_items)\n        return\n')
    text = replace_once(text, "    before.record()\n    yield\n    after.record()\n", "    before.record()\n    with mechanism.physical_forward(num_items):\n        yield\n    after.record()\n")
    anchor = "    events.append((before, after, num_items))\n"
    text = replace_once(text, anchor, anchor+'    audit("visual_forward", items=num_items)\n')
    text = replace_once(text, '        emit("worker", start, end, gpu_ms=gpu_ms, gpu_forwards=forwards)\n',
        '        emit("worker", start, end, gpu_ms=gpu_ms, gpu_forwards=forwards,\n             request_ids=list(scheduler_output.scheduled_encoder_inputs))\n')
    paths[name] = text
    name = "multimodal/media/connector.py"
    text = (base/name).read_text(encoding="utf-8")
    anchor = "from concurrent.futures import ThreadPoolExecutor\n"
    text = replace_once(text, anchor, anchor+"from vllm import epd_mechanism as mechanism\n")
    text = replace_once(text, "            future = loop.run_in_executor(\n                global_thread_pool, self._load_data_url, url, media_io\n            )\n",
        "            future = mechanism.submit_media(\n                loop, global_thread_pool, self._load_data_url, url, media_io\n            )\n")
    paths[name] = text
    paths["epd_mechanism.py"] = Path(__file__).with_name("runtime_hook.py").read_text(encoding="utf-8")
    for name, text in paths.items():
        compile(text, name, "exec")
    output.mkdir(parents=True)
    generated = []
    for name, text in paths.items():
        target = output/"vllm"/name
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = text.encode()
        target.write_bytes(raw)
        generated.append({"path": "vllm/"+name, "sha256": sha(raw), "bytes": len(raw)})
    report = {"schema_version": 1, "runtime_not_executed": True,
        "source_overlay_manifest_sha256": sha(overlay_manifest.read_bytes()),
        "source_base_manifest_sha256": sha(base_manifest.read_bytes()),
        "verified_sources": identities, "files": generated,
        "natural_knob": "VLLM_MEDIA_LOADING_THREAD_COUNT=1 or 4 before process startup",
        "ownership": "P runs in the native media pool; X runs inside native worker profiling after original execute_model returns and before decorated call returns."}
    (output/"patch-manifest.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("overlay-source", "base-source", "overlay-manifest", "base-manifest", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(generate(args.overlay_source, args.base_source, args.overlay_manifest, args.base_manifest, args.output), indent=2))


if __name__ == "__main__":
    main()
