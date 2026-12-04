"""Metadata-selected native-PNG/decoder-JPEG workloads; local CPU only.

Fixed before any new GPU/performance observation. V1 artifacts stay untouched.
"""
import argparse
from collections import Counter
import importlib.metadata
import io
import json
from pathlib import Path

from PIL import Image, features
import pyarrow.parquet as pq

from prepare import REVISION, NORMALIZER_SHA, encoded, inventory, load, module, profile_schedules, sha, write, jsonl

VERSION = "selection-image-inputs-2.0.0"
WORKLOADS = (("frontend_png_o8", 8), ("decoder_jpeg_o64", 64))
PIXEL_CAP = 1254400


def stratified_split(rows, workload):
    """16 adjacent pixel-rank triples; each contributes1cal/2heldout by SHA."""
    ordered = sorted(rows, key=lambda r: (-r["pixels"], r["raw_sha"]))
    if len(ordered) != 48:
        raise ValueError("exactly48 source images per workload required")
    groups = {"calibration": [], "heldout": []}
    for start in range(0, 48, 3):
        triple = ordered[start:start + 3]
        triple.sort(key=lambda r: sha(("selection4-v2-split:" + workload + ":" + r["raw_sha"]).encode()))
        groups["calibration"].append(triple[0])
        groups["heldout"].extend(triple[1:])
    return groups


def downsample_shape(width, height):
    wu = min(width // 28, max(1, round((1600 * width / height) ** .5)))
    hu = min(height // 28, max(1, 1600 // wu))
    return wu * 28, hu * 28


def build(args):
    if args.output.exists():
        raise ValueError("fresh v2 output required; never overwrite v1")
    normalizer_path = Path(__file__).parent / "vendor/cluster_data.py"
    if sha(normalizer_path.read_bytes()) != NORMALIZER_SHA:
        raise ValueError("pinned normalizer differs")
    normalize = module(normalizer_path, "v2_mmmu_normalizer").normalize
    wire = module(args.wire_source, "v2_wire_recipe")
    old = load(args.old_rows)
    if old["revision"] != REVISION:
        raise ValueError("exclusion revision differs")
    old_ids = {r["public_row_id"] for r in old["rows"]}
    old_shas = {r["raw_public_image_sha256"] for r in old["rows"]}
    files = [r for r in load(args.catalog) if r["type"] == "file" and "/validation-" in r["path"]]
    if len(files) != 30:
        raise ValueError("30 verified local validation parquets required")
    candidates = []
    for entry in sorted(files, key=lambda r: r["path"]):
        subset = entry["path"].split("/")[0]
        path = args.parquet_cache / (subset + ".parquet")
        if path.stat().st_size != entry["size"] or sha(path.read_bytes()) != entry["lfs"]["oid"]:
            raise ValueError("local immutable parquet differs; no download fallback")
        for row in pq.read_table(path, columns=["id", "question", "options", *[f"image_{i}" for i in range(1, 8)]]).to_pylist():
            if row["id"] in old_ids:
                continue
            result = normalize("mmmu", row)
            if result is None or len(result[1]) != 1:
                continue
            prompt, images = result
            raw = images[0]["bytes"]
            digest = sha(raw)
            if digest in old_shas:
                continue
            with Image.open(io.BytesIO(raw)) as image:
                width, height = image.size
                fmt = image.format
            if min(width, height) < 1 or max(width / height, height / width) > 10 or len(prompt) > 6000:
                continue
            column = next(f"image_{i}" for i in range(1, 8) if row.get(f"image_{i}") is images[0])
            candidates.append({"subset": subset, "row_id": row["id"], "image_column": column, "raw": raw, "raw_sha": digest,
                               "prompt": prompt, "width": width, "height": height, "pixels": width * height, "format": fmt})
    candidates.sort(key=lambda r: (r["raw_sha"], r["subset"], r["row_id"], r["image_column"]))
    unique = {r["raw_sha"]: r for r in reversed(candidates)}
    all_sources = list(unique.values())
    if len(all_sources) != 139:
        raise ValueError("expected the metadata-reviewed139 unused unique sources")
    frontend = sorted(all_sources, key=lambda r: (-r["pixels"], r["raw_sha"]))[:48]
    front_shas = {r["raw_sha"] for r in frontend}
    decoder = sorted((r for r in all_sources if r["raw_sha"] not in front_shas), key=lambda r: r["raw_sha"])[:48]
    args.output.mkdir(parents=True)
    public = []
    workloads = []
    selected_source_ids = set()
    selected_source_sha = set()
    for (wid, output_tokens), selected in zip(WORKLOADS, (frontend, decoder)):
        records = {}
        subset_counts = Counter(r["subset"] for r in selected)
        for split, rows in stratified_split(selected, wid).items():
            entities = []
            for index, row in enumerate(rows):
                if row["row_id"] in selected_source_ids or row["raw_sha"] in selected_source_sha:
                    raise ValueError("source overlap across frozen groups")
                selected_source_ids.add(row["row_id"])
                selected_source_sha.add(row["raw_sha"])
                with Image.open(io.BytesIO(row["raw"])) as image:
                    image = image.convert("RGB")
                    if wid == "frontend_png_o8":
                        if row["format"] != "PNG":
                            raise ValueError("reviewed native PNG source format changed")
                        data = row["raw"]
                        mime, extension = "image/png", "png"
                        downsampled = False
                    else:
                        downsampled = image.width * image.height > PIXEL_CAP
                        if downsampled:
                            size = downsample_shape(*image.size)
                            if size[0] > image.width or size[1] > image.height or size[0] * size[1] > PIXEL_CAP:
                                raise ValueError("decoder resize may not upscale")
                            image = image.resize(size, Image.Resampling.LANCZOS)
                        stream = io.BytesIO()
                        image.save(stream, format="JPEG", quality=93, subsampling=2, optimize=False, progressive=False)
                        data = stream.getvalue()
                        mime, extension = "image/jpeg", "jpg"
                    preencode_rgb = sha(image.tobytes())
                with Image.open(io.BytesIO(data)) as persisted:
                    width, height = persisted.size
                    rgb = sha(persisted.convert("RGB").tobytes())
                eid = f"{wid}-{split}-{index:03d}"
                relative = f"images/{wid}/{split}/{index:03d}.{extension}"
                path = args.output / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as f:
                    f.write(data)
                generation = {"model": "Qwen/Qwen2.5-VL-3B-Instruct", "max_tokens": output_tokens, "ignore_eos": True,
                              "temperature": 0, "seed": 121204, "stream": True, "stream_options": {"include_usage": True}}
                source = {"dataset": "MMMU/MMMU", "revision": REVISION, "split": "validation", "subset": row["subset"],
                          "row_id": row["row_id"], "image_column": row["image_column"], "raw_image_sha256": row["raw_sha"],
                          "original_size": [row["width"], row["height"]], "original_format": row["format"], "original_pixels": row["pixels"]}
                entity = {"schema_version": 2, "entity_id": eid, "workload_id": wid, "split": split, "source": source,
                          "prompt": row["prompt"], "prompt_sha256": sha(row["prompt"].encode()), "image_relative_path": relative,
                          "image_mime_type": mime, "image_sha256": sha(data), "rgb_sha256": rgb, "preencode_rgb_sha256": preencode_rgb,
                          "width": width, "height": height, "encoded_pixels": width * height, "offline_downsampled": downsampled,
                          "requested_visual_tokens": 1600, "visual_token_policy": "runtime cap, not requested fixed actualV",
                          "runtime_min_pixels": 784, "runtime_max_pixels": PIXEL_CAP, "actual_visual_tokens": None, "generation": generation}
                entity["payload_sha256"] = sha(wire.payload_bytes(entity, data))
                entities.append(entity)
                public.append({k: v for k, v in entity.items() if k != "prompt"})
            relative = f"entities/{wid}/{split}.jsonl"
            jsonl(args.output / relative, entities)
            records[split] = {"entities_file": relative, "entities_sha256": sha((args.output / relative).read_bytes()), "count": len(entities),
                              "original_pixel_range": [min(e["source"]["original_pixels"] for e in entities), max(e["source"]["original_pixels"] for e in entities)],
                              "encoded_bytes_total": sum((args.output / e["image_relative_path"]).stat().st_size for e in entities)}
        workloads.append({"workload_id": wid, "runtime_visual_token_cap": 1600, "output_tokens": output_tokens, "groups": records,
                          "selected_subject_counts": dict(subset_counts), "source_pixel_range": [min(r["pixels"] for r in selected), max(r["pixels"] for r in selected)]})
    jsonl(args.output / "public-image-identities.jsonl", public)
    plan = {"schema_version": 2, "input_version": VERSION, "workloads": workloads, "phase": "INPUTS_BEFORE_ANY_NEW_GPU_OR_PERFORMANCE_DATA",
            "dataset": "MMMU/MMMU", "dataset_revision": REVISION, "eligible_unused_unique_sources": len(all_sources),
            "selection": {"frontend": "top48 original pixels descending, original source SHA ascending tie", "decoder": "first48 remaining91 by original source SHA ascending",
                          "split": "each selected group pixel-sorted into16 adjacent triples; one cal/two heldout chosen by SHA256('selection4-v2-split:'+workload+':'+sourceSHA)"},
            "source_exclusion": {"old_row_manifest_sha256": sha(args.old_rows.read_bytes()), "old_row_count": len(old_ids), "old_original_image_sha_count": len(old_shas),
                                 "overlap_old_row_ID": 0, "overlap_old_original_image_SHA": 0, "overlap_between_all4groups": 0},
            "source_sha256": {"builder": sha(Path(__file__).read_bytes()), "normalizer": NORMALIZER_SHA, "catalog": sha(args.catalog.read_bytes()), "wire_v2": sha(args.wire_source.read_bytes())},
            "encoding_policies": {"frontend_png_o8": "Original public PNG bytes, dimensions and MIME unchanged; runtime handles decode/resize",
                                  "decoder_jpeg_o64": "RGB JPEG93/subsample2/nonprogressive; LANCZOS28grid only if sourcearea>1254400; never offline upscale"},
            "runtime_processor_policy": {"min_pixels": 784, "max_pixels": PIXEL_CAP},
            "actual_visual_token_policy": "ActualV null until native observation; cap1600 is not a fixedV claim; source pixel geometry never substitutes for observed model tokens",
            "environment": {"Pillow": importlib.metadata.version("Pillow"), "pyarrow": importlib.metadata.version("pyarrow"), "JPEG_library": features.version("jpg")},
            "scope": ["Metadata pressure-selected real-image workloads, not original dataset subject/resolution distribution", "Subject mix, output length and input processing differ across workloads; cross-workload contrasts are not isolated pixel-count causal effects", "Native large PNG wire can bottleneck H/JSON/network/client or shared CPU; no guarantee of media-pool benefit or full/X separation", "No performance measurements or validation outcomes used to choose sources/codec; no later outcome-dependent replacement", "No answer-quality inference"]}
    write(args.output / "input-plan.json", plan)
    write(args.output / "input-manifest.json", {"schema_version": 2, "kind": "static_real_image_inputs_v2", "files": inventory(args.output)})
    print(json.dumps({"entities": 96, "static_manifest_sha256": sha((args.output / "input-manifest.json").read_bytes()), "workloads": [w["workload_id"] for w in workloads]}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    for name in ("parquet-cache", "catalog", "old-rows", "wire-source", "output"):
        b.add_argument("--" + name, type=Path, required=True)
    b.set_defaults(function=build)
    pr = sub.add_parser("profiles")
    pr.add_argument("--prepared", type=Path, required=True)
    pr.set_defaults(function=profile_schedules)
    args = p.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
