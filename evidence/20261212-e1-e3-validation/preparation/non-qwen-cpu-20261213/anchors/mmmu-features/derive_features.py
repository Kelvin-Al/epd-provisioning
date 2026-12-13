"""Source-bound, offline InternVL geometry features for an existing entity bank.

Retain every real entity occurrence and separately summarize by immutable source
ID. Never deduplicate image hashes or treat old source payloads as new model wire.
"""
import argparse
import collections
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import stat

from PIL import Image, __version__ as PILLOW_VERSION


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400),
            "Only unaliased regular source files are accepted")
    return info


def relative(root, text):
    require(type(text) is str and text and "\\" not in text and ":" not in text,
            "Unsafe relative source path")
    parsed = PurePosixPath(text)
    require(not parsed.is_absolute() and all(p not in ("", ".", "..") for p in text.split("/")),
            "Unsafe relative source path")
    cursor = root
    for part in parsed.parts:
        cursor = cursor / part
        info = cursor.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400),
                "Aliased source component")
    require(cursor.resolve().is_relative_to(root.resolve()), "Source path escaped root")
    regular(cursor)
    return cursor


def hash_file(path):
    regular(path)
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


class BoundInputs:
    def __init__(self, root, expected_manifest):
        self.root = Path(root)
        require(self.root.is_dir() and not self.root.is_symlink(), "Invalid source root")
        require(not (getattr(self.root.lstat(), "st_file_attributes", 0) & 0x400), "Aliased source root")
        raw = relative(self.root, "prepared-manifest.json").read_bytes()
        require(sha(raw) == expected_manifest, "Prepared inventory SHA differs")
        inventory = json.loads(raw)
        self.rows, self.consumed = {}, {}
        for row in inventory["files"]:
            name = row["path"]
            require(name.casefold() not in self.rows, "Duplicate source inventory path")
            require(type(row["bytes"]) is int and row["bytes"] >= 0 and
                    re.fullmatch("[0-9a-f]{64}", row["sha256"]), "Malformed source inventory row")
            # Resolve/read only consumed leaves, but reject all lexical aliases now.
            require(type(name) is str and name and "\\" not in name and ":" not in name and
                    not PurePosixPath(name).is_absolute() and
                    all(p not in ("", ".", "..") for p in name.split("/")), "Unsafe inventory path")
            self.rows[name.casefold()] = row
        self.manifest_sha256 = expected_manifest

    def read(self, name):
        require(name.casefold() in self.rows and self.rows[name.casefold()]["path"] == name,
                "Consumed source file absent from exact inventory")
        path = relative(self.root, name)
        raw = path.read_bytes()
        row = self.rows[name.casefold()]
        require(len(raw) == row["bytes"] and sha(raw) == row["sha256"], "Consumed source bytes differ")
        self.consumed[name] = {"bytes": len(raw), "sha256": sha(raw)}
        return raw

    def recheck(self):
        require(sha(relative(self.root, "prepared-manifest.json").read_bytes()) == self.manifest_sha256,
                "Source inventory changed during extraction")
        for name, old in self.consumed.items():
            digest, size = hash_file(relative(self.root, name))
            require(digest == old["sha256"] and size == old["bytes"], "Consumed source changed during extraction")


def load_oracle(path, expected_sha):
    path = Path(path)
    regular(path)
    require(sha(path.read_bytes()) == expected_sha, "Geometry oracle source SHA differs")
    spec = importlib.util.spec_from_file_location("pinned_offline_internvl_geometry", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def moments(rows):
    def numbers(field):
        values = [r[field] for r in rows]
        if not values:
            return {"count": 0, "mean": None, "second_moment": None, "min": None, "max": None}
        return {"count": len(values), "mean": math.fsum(values) / len(values),
                "second_moment": math.fsum(v * v for v in values) / len(values),
                "min": min(values), "max": max(values)}
    return {"count": len(rows),
            "T_histogram": dict(sorted(collections.Counter(r["cpu_expected_tile_count"] for r in rows).items())),
            "T": numbers("cpu_expected_tile_count"), "V_embedding_rows": numbers("cpu_expected_visual_tokens"),
            "source_pixel_area": numbers("source_pixel_area"),
            "source_JPEG_bytes": numbers("source_image_bytes"),
            "extrapolation_T_gt_10_count": sum(r["extrapolation_T_gt_10"] for r in rows),
            "actual_native_T": None, "actual_native_V": None,
            "measured_media_lane_M_ms": None,
            "weighting": "One equal weight per included row/source ID; no image-SHA deduplication"}


def partition_proof(features, split, expected_sources=720, expected_pd=16, expected_heldout=704):
    issues, sources = [], {}
    for row in features:
        sources.setdefault(row["source_entity_id"], []).append(row)
    canonical = []
    for sid, occurrences in sources.items():
        signatures = {(r["source_split"], r["source_image_sha256"], r["source_prompt_sha256"],
                       r["source_width"], r["source_height"]) for r in occurrences}
        outputs = [r["source_output_tokens"] for r in occurrences]
        if len(signatures) != 1 or collections.Counter(outputs) != collections.Counter([64, 192]):
            issues.append("Source ID has inconsistent identity or missing/duplicate source-output occurrence")
            continue
        row = {k: v for k, v in occurrences[0].items()
               if k not in {"source_entity_row_id", "source_entities_line_number", "source_output_tokens",
                            "SOURCE_payload_sha256", "SOURCE_payload_bytes", "source_generation_sha256"}}
        row["source_output_occurrences"] = [
            {"source_output_tokens": r["source_output_tokens"], "source_entity_row_id": r["source_entity_row_id"],
             "SOURCE_payload_sha256": r["SOURCE_payload_sha256"], "SOURCE_payload_bytes": r["SOURCE_payload_bytes"]}
            for r in occurrences]
        canonical.append(row)
    pd = [r for r in canonical if r["source_split"] == "PD_calibration"]
    heldout = [r for r in canonical if r["source_split"] == "heldout"]
    if len(sources) != expected_sources or len(canonical) != expected_sources:
        issues.append("Canonical source count differs from expected complete bank")
    if len(pd) != expected_pd or len(heldout) != expected_heldout or len(pd) + len(heldout) != len(canonical):
        issues.append("Source partition counts differ")
    pd_ids, heldout_ids = {r["source_entity_id"] for r in pd}, {r["source_entity_id"] for r in heldout}
    pd_hash, heldout_hash = {r["source_image_sha256"] for r in pd}, {r["source_image_sha256"] for r in heldout}
    prompt_overlap = {r["source_prompt_sha256"] for r in pd} & {r["source_prompt_sha256"] for r in heldout}
    if pd_ids & heldout_ids or pd_hash & heldout_hash or prompt_overlap:
        issues.append("Partition source/image/prompt identity overlaps")
    if split is None:
        issues.append("Frozen source partition file is unavailable")
    else:
        for label, rows in [("PD_calibration", pd), ("heldout", heldout)]:
            ids, hashes = split.get(label + "_source_ids"), split.get(label + "_JPEG_sha256")
            if type(ids) is not list or type(hashes) is not list or len(ids) != len(hashes):
                issues.append("Frozen partition identity lists are malformed")
                continue
            actual = collections.Counter((r["source_entity_id"], r["source_image_sha256"]) for r in rows)
            if collections.Counter(zip(ids, hashes)) != actual:
                issues.append("Frozen source-ID/image partition mapping differs")
    return canonical, {"verdict": "PASS" if not issues else "INCONCLUSIVE", "issues": sorted(set(issues)),
                       "source_count": len(sources), "canonical_consistent_count": len(canonical),
                       "PD_calibration_sources": len(pd), "heldout_sources": len(heldout),
                       "PD_calibration_unique_image_SHA": len(pd_hash),
                       "heldout_unique_image_SHA": len(heldout_hash),
                       "source_ID_overlap_count": len(pd_ids & heldout_ids),
                       "JPEG_SHA_overlap_count": len(pd_hash & heldout_hash),
                       "prompt_SHA_overlap_count": len(prompt_overlap),
                       "proof_scope": "Source-ID/image/prompt partition and source-output identity only; no model/runtime/execution proof"}


def derive(args):
    output = Path(args.output)
    require(not output.exists() and not output.is_symlink(), "Output must be fresh")
    require(not output.resolve().is_relative_to(Path(args.source_prepared).resolve()),
            "Output must not write inside the read-only source bank")
    require(re.fullmatch("[A-Za-z0-9_-]+", args.source_label), "Source alias must be public-safe")
    require(args.source_public_commit is None or re.fullmatch("[0-9a-f]{40}", args.source_public_commit),
            "Optional source commit must be a complete SHA")
    bound = BoundInputs(args.source_prepared, args.source_manifest_sha256)
    oracle = load_oracle(args.oracle, args.oracle_sha256)
    config_path = Path(args.config_snapshot)
    regular(config_path)
    config_raw = config_path.read_bytes()
    require(sha(config_raw) == args.config_sha256, "Configuration snapshot SHA differs")
    config = json.loads(config_raw)
    oracle.validate_policy(config["policy"])
    model_refs = [{"model_id": r["model_id"], "revision": r["revision"],
                   "config_raw_sha256": r["config_raw_sha256"]} for r in config["models"]]
    catalogue = bound.read("entities.jsonl")
    split = json.loads(bound.read("train-heldout-split.json")) if "train-heldout-split.json" in bound.rows else None
    images, features, excluded = {}, [], []
    seen_entities = set()
    for line_number, line in enumerate(catalogue.splitlines(), 1):
        entity = json.loads(line)
        if "source_entity_id" not in entity:
            excluded.append({"source_entities_line_number": line_number,
                             "entity_id": entity.get("entity_id"), "reason": "Not a real source-bank entity"})
            continue
        eid = entity["entity_id"]
        require(eid not in seen_entities, "Duplicate real entity row ID")
        seen_entities.add(eid)
        require(type(entity["prompt"]) is str and sha(entity["prompt"].encode()) == entity["prompt_sha256"],
                "Source prompt SHA differs")
        name = entity["image_relative_path"]
        if name not in images:
            raw = bound.read(name)
            require(entity["image_mime_type"] == "image/jpeg" and raw.startswith(b"\xff\xd8\xff"),
                    "Source is not declared wire JPEG")
            with Image.open(io.BytesIO(raw)) as image:
                require(image.format == "JPEG", "Source JPEG header differs")
                width, height = image.size
            images[name] = {"width": width, "height": height, "bytes": len(raw), "sha256": sha(raw)}
        image = images[name]
        require(image["sha256"] == entity["image_sha256"] and image["bytes"] == entity["image_bytes"],
                "Entity wire image identity differs")
        geometry = oracle.describe(image["width"], image["height"], config["policy"])
        features.append({"source_entity_row_id": eid, "source_entities_line_number": line_number,
                         "source_entity_id": entity["source_entity_id"],
                         "source_split": entity.get("source_split"),
                         "source_output_tokens": entity["generation"]["max_tokens"],
                         "source_image_relative_path": name, "source_image_sha256": image["sha256"],
                         "source_image_bytes": image["bytes"], "source_image_MIME": "image/jpeg",
                         "source_width": image["width"], "source_height": image["height"],
                         "source_pixel_area": image["width"] * image["height"],
                         "source_prompt_sha256": entity["prompt_sha256"],
                         "source_prompt_UTF8_bytes": len(entity["prompt"].encode()),
                         "SOURCE_payload_sha256": entity["payload_sha256"],
                         "SOURCE_payload_bytes": entity["payload_bytes"],
                         "source_generation_sha256": sha(json.dumps(entity["generation"], sort_keys=True,
                                                                    separators=(",", ":")).encode()),
                         **{k: v for k, v in geometry.items() if not k.startswith("actual_")},
                         "native_actual_T": None, "native_actual_V": None,
                         "new_family_chat_template": None, "new_family_text_tokens": None,
                         "new_family_payload_sha256": None, "measured_media_lane_M_ms": None,
                         "all_actual_execution": None,
                         "extrapolation_T_gt_10": geometry["cpu_expected_tile_count"] > 10})
    canonical, partition = partition_proof(features, split)
    # Bind the actual predeclared PD seed order and all source payload references.
    pd_sequences = []
    by_entity = {r["source_entity_row_id"]: r for r in features}
    for output_tokens in (64, 192):
        name = f"pd_calibration/o{output_tokens}/seeds/manifest.json"
        if name.casefold() not in bound.rows:
            partition["issues"].append("PD seed manifest missing")
            partition["verdict"] = "INCONCLUSIVE"
            continue
        raw = bound.read(name)
        doc = json.loads(raw)
        require(doc["entities_sha256"] == sha(catalogue), "PD seed catalogue differs")
        schedule_raw = bound.read(doc["schedule_file"])
        require(sha(schedule_raw) == doc["schedule_sha256"], "PD seed schedule SHA differs")
        sequence = []
        for position, line in enumerate(schedule_raw.splitlines()):
            item = json.loads(line)
            require(item["index"] == position and item["entity_id"] in by_entity, "Invalid PD seed order")
            row = by_entity[item["entity_id"]]
            require(row["source_output_tokens"] == output_tokens and row["source_split"] == "PD_calibration" and
                    row["SOURCE_payload_sha256"] == item["payload_sha256"], "PD seed source mapping differs")
            sequence.append({"index": position, "source_request_id": item["request_id"],
                             "source_entity_id": row["source_entity_id"],
                             "source_entity_row_id": item["entity_id"],
                             "SOURCE_payload_sha256": item["payload_sha256"]})
        if len(sequence) != 16 or len({r["source_entity_id"] for r in sequence}) != 16:
            partition["issues"].append("PD seed order does not cover exactly16 source IDs")
            partition["verdict"] = "INCONCLUSIVE"
        pd_sequences.append({"source_output_tokens": output_tokens,
                             "manifest_relative_path": name, "manifest_sha256": sha(raw),
                             "schedule_relative_path": doc["schedule_file"],
                             "schedule_sha256": sha(schedule_raw), "order": sequence})
    partition["issues"] = sorted(set(partition["issues"]))
    summary = {"schema_version": 1, "kind": "InternVL_CPU_MMMU_geometry_summary",
               "partition_proof": partition, "source_entity_occurrence_count": len(features),
               "source_ID_weighted_corpus": moments(canonical),
               "source_ID_weighted_partitions": {s: moments([r for r in canonical if r["source_split"] == s])
                                                  for s in ("PD_calibration", "heldout")},
               "source_output_occurrence_partitions": {
                   str(o): {s: moments([r for r in features if r["source_output_tokens"] == o and
                                      r["source_split"] == s]) for s in ("PD_calibration", "heldout")}
                   for o in (64, 192)},
               "all_occurrences": moments(features), "excluded_nonreal_catalogue_rows": excluded,
               "M_provenance": "Byte/pixel/MIME/dimensions only; measured media-lane demand is unknown, never inferred from geometry.",
               "source_output_scope": "64/192 tag old source occurrences. New protocol primary64 or optional128/256/384 are not materialized here.",
               "verdict": "INCONCLUSIVE", "scope": "Source-bound CPU geometry, no forecasts, new wire/template/text-token truth or actual execution"}
    bound.recheck()
    require(sha(config_path.read_bytes()) == args.config_sha256 and
            sha(Path(args.oracle).read_bytes()) == args.oracle_sha256, "Code/config changed during extraction")
    provenance = {"schema_version": 1, "source_alias": args.source_label,
                  "source_public_commit": args.source_public_commit,
                  "source_prepared_manifest_sha256": args.source_manifest_sha256,
                  "source_files_consumed": bound.consumed,
                  "geometry_oracle_sha256": args.oracle_sha256,
                  "config_snapshot_sha256": args.config_sha256, "model_configuration_references": model_refs,
                  "feature_generator_sha256": sha(Path(__file__).read_bytes()), "pillow": PILLOW_VERSION,
                  "reachable_T_support": [1, *range(3, 14)], "extrapolation_definition": "T>10",
                  "native_actual_T": None, "native_actual_V": None,
                  "source_scope": "Existing historically exposed source inputs only; not a new blind dataset. Old SOURCE payload hashes are not InternVL payload hashes."}
    output.mkdir(parents=True)
    for name, value in [("summary.json", summary), ("provenance.json", provenance),
                        ("source-PD-seed-order.json", pd_sequences)]:
        with (output / name).open("xb") as stream:
            stream.write((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())
    for name, values in [("entity-occurrences.jsonl", features), ("source-ID-features.jsonl", canonical)]:
        with (output / name).open("xb") as stream:
            for row in values:
                stream.write((json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode())
    files = [{"path": p.name, "sha256": sha(p.read_bytes()), "bytes": p.stat().st_size}
             for p in sorted(output.iterdir())]
    with (output / "artifact-manifest.json").open("xb") as stream:
        stream.write((json.dumps({"schema_version": 1, "files": files,
                                 "scope": "CPU geometry only; no scientific PASS"}, indent=2) + "\n").encode())
    return summary


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--source-prepared", type=Path, required=True)
    parser.add_argument("--source-manifest-sha256", required=True)
    parser.add_argument("--source-label", required=True)
    parser.add_argument("--source-public-commit")
    parser.add_argument("--oracle", type=Path, required=True)
    parser.add_argument("--oracle-sha256", required=True)
    parser.add_argument("--config-snapshot", type=Path, required=True)
    parser.add_argument("--config-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = derive(args)
    print(json.dumps({"partition_verdict": result["partition_proof"]["verdict"],
                      "entity_occurrences": result["source_entity_occurrence_count"],
                      "runtime_scientific_verdict": "INCONCLUSIVE"}))


if __name__ == "__main__":
    main()
