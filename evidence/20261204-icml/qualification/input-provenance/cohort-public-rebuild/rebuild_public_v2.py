"""Locally rebuild ordered MMMU image bytes from a public immutable release.

This deliberately uses published ordered prompt identities, not a claim to
recover the unavailable historical upstream sampling manifest. No SSH or GPU.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import math
from pathlib import Path
import platform
import time
import urllib.request

from PIL import Image, features
import pyarrow.parquet as pq

REVISION = "876ce5cb130f7f7e290ce4d9984357737d4db5cf"
ORIGINAL_JPEG_CONCAT = "f0ea553e03d8e533fda33187c7417b9b79436437ce8166fdaa8d58871a5b701a"
ORIGINAL_REQUESTS = "91c1a17aaee82b32a5b06ee6d6afd025d0171a66261a7787f3fce4e2632817e6"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_normalizer(source):
    spec = importlib.util.spec_from_file_location("pinned_cluster_data", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.normalize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--ordered-selection", type=Path, required=True)
    parser.add_argument("--entities", type=Path, required=True)
    parser.add_argument("--normalizer-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--budget-seconds", type=int, default=900)
    parser.add_argument("--download-cache", type=Path)
    parser.add_argument("--row-identities", type=Path)
    args = parser.parse_args()
    deadline = time.monotonic() + args.budget_seconds
    args.output.mkdir(parents=True, exist_ok=True)
    if (args.output / "rebuild-result.json").exists():
        raise ValueError("Refuse to overwrite rebuild report")
    downloads = args.download_cache or (args.output / "downloads")
    downloads.mkdir(exist_ok=True)
    images_out = args.output / "rebuilt-cohort/images"
    images_out.mkdir(parents=True, exist_ok=False)
    catalog = json.loads(args.catalog.read_bytes())
    files = [row for row in catalog if row["type"] == "file" and "/validation-" in row["path"]]
    if len(files) != 30 or sum(row["size"] for row in files) > 400_000_000:
        raise ValueError("Unexpected validation download scope")

    def check_budget():
        if time.monotonic() >= deadline:
            raise TimeoutError("Local reconstruction budget exhausted")

    def fetch(row):
        check_budget()
        subset = row["path"].split("/")[0]
        path = downloads / (subset + ".parquet")
        expected = row["lfs"]["oid"]
        if path.exists():
            data = path.read_bytes()
            if len(data) != row["size"] or sha(data) != expected:
                raise ValueError("Existing cache identity mismatch")
        else:
            url = f"https://huggingface.co/datasets/MMMU/MMMU/resolve/{REVISION}/{row['path']}"
            partial = path.with_suffix(".part")
            h = hashlib.sha256()
            count = 0
            with urllib.request.urlopen(url, timeout=45) as response, partial.open("xb") as stream:
                while chunk := response.read(1_048_576):
                    check_budget()
                    count += len(chunk)
                    if count > row["size"]:
                        raise ValueError("Download exceeds immutable catalog size")
                    h.update(chunk)
                    stream.write(chunk)
            if count != row["size"] or h.hexdigest() != expected:
                raise ValueError("Downloaded public parquet identity mismatch")
            partial.rename(path)
        return {"path": row["path"], "bytes": row["size"], "sha256": expected}

    downloaded = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for future in as_completed([pool.submit(fetch, row) for row in files]):
            downloaded.append(future.result())
            print(json.dumps({"downloaded_validation_files": len(downloaded)}), flush=True)

    selection = json.loads(args.ordered_selection.read_bytes())["rows"]
    entities = [json.loads(line) for line in args.entities.read_text(encoding="utf-8").splitlines()]
    if len(selection) != 720 or len(entities) != 720:
        raise ValueError("Expected original 720-row identity and entity manifests")
    wanted = {row["prompt_sha256"] for row in selection}
    normalize = load_normalizer(args.normalizer_source)
    candidates = {}
    scanned = 0
    columns = ["id", "question", "options", *[f"image_{i}" for i in range(1, 8)]]
    for entry in sorted(files, key=lambda row: row["path"]):
        check_budget()
        subset = entry["path"].split("/")[0]
        table = pq.read_table(downloads / (subset + ".parquet"), columns=columns)
        for row in table.to_pylist():
            scanned += 1
            normalized = normalize("mmmu", row)
            if normalized is None:
                continue
            prompt, images = normalized
            key = sha(prompt.encode("utf-8"))
            if key not in wanted or len(images) != 1:
                continue
            raw = images[0]["bytes"]
            if raw is None:
                raise ValueError("Matched public image has no embedded bytes")
            image_index = next(i for i in range(1, 8) if row.get(f"image_{i}") is images[0])
            candidates.setdefault(key, []).append({"subset": subset, "row_id": row["id"],
                "image_column": f"image_{image_index}", "raw_image_sha256": sha(raw),
                "raw": raw, "prompt": prompt})
        print(json.dumps({"scanned_subset": subset, "matched_unique_prompt_hashes": len(candidates)}), flush=True)

    missing = sorted(wanted-candidates.keys())
    ambiguous = sorted(key for key, rows in candidates.items()
                       if len({row["raw_image_sha256"] for row in rows}) > 1)
    if missing:
        report = {"complete": False, "scanned_rows": scanned,
                  "missing_prompt_sha256": missing, "ambiguous_distinct_image_prompt_sha256": ambiguous}
        (args.output / "rebuild-result.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
        print(json.dumps(report), flush=True)
        return

    chosen_identities = None
    if args.row_identities:
        chosen_identities = json.loads(args.row_identities.read_bytes())["rows"]
        if len(chosen_identities) != 720:
            raise ValueError("Expected 720 public ordered row identities")

    def prepare_jpeg(raw):
        with Image.open(io.BytesIO(raw)) as raw_image:
            image = raw_image.convert("RGB")
        original_size = image.size
        w, h = original_size
        natural = max(1, round(w/28))*max(1, round(h/28))
        was_resized = not 1600 <= natural <= 7744
        if was_resized:
            target = min(max(natural, 1600), 7744)
            narrow = max(1, round(math.sqrt(target*min(w, h)/max(w, h))))
            wide = round(target/narrow)
            wide = min(max(wide, math.ceil(1600/narrow)), 7744//narrow)
            dimensions = (wide, narrow) if w >= h else (narrow, wide)
            image = image.resize(tuple(side*28 for side in dimensions), Image.Resampling.LANCZOS)
        persisted = io.BytesIO()
        image.save(persisted, format="JPEG", quality=93)
        return image, persisted.getvalue(), original_size, was_resized

    concat = hashlib.sha256()
    request_lines = []
    row_results = []
    resized = 0
    for index, (identity, entity) in enumerate(zip(selection, entities)):
        check_budget()
        if identity["index"] != index or identity["prompt_sha256"] != entity["prompt_sha256"]:
            raise ValueError("Ordered identity and prepared manifest disagree")
        options = sorted(candidates[identity["prompt_sha256"]], key=lambda row: (row["subset"], row["row_id"]))
        if chosen_identities is not None:
            requested = chosen_identities[index]
            if requested["index"] != index or requested["prompt_sha256"] != identity["prompt_sha256"]:
                raise ValueError("Published row identity order mismatch")
            selected = [option for option in options if option["subset"] == requested["public_subset"]
                        and option["row_id"] == requested["public_row_id"]
                        and option["image_column"] == requested["image_column"]]
            if len(selected) != 1:
                raise ValueError("Published row identity does not identify one public image")
            chosen = selected[0]
            image, jpeg, original_size, was_resized = prepare_jpeg(chosen["raw"])
            resolution = "published_ordered_public_row_identity"
        else:
            # Resolve all candidate images against the same immutable persisted
            # image identity, never by taking the first prompt match.
            matching = []
            observed_candidates = []
            for option in options:
                prepared_image, prepared_jpeg, size, changed = prepare_jpeg(option["raw"])
                observed_candidates.append({"public_subset": option["subset"], "public_row_id": option["row_id"],
                                            "persisted_jpeg_sha256": sha(prepared_jpeg)})
                if sha(prepared_jpeg) == entity["images"][0]["source_sha256"]:
                    matching.append((option, prepared_image, prepared_jpeg, size, changed))
            if len(matching) != 1:
                report = {"complete": False, "unresolved_slot": index, "matching_candidate_count": len(matching),
                    "expected_persisted_jpeg_sha256": entity["images"][0]["source_sha256"],
                    "observed_candidate_identities": observed_candidates, "completed_rows": row_results,
                    "scope": "No candidate selected for this slot; original targets and samples unchanged."}
                (args.output / "rebuild-result.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
                print(json.dumps({key:value for key,value in report.items() if key != "completed_rows"}), flush=True)
                return
            chosen, image, jpeg, original_size, was_resized = matching[0]
            resolution = "unique_frozen_persisted_image_sha256_match"
        resized += int(was_resized)
        concat.update(jpeg)
        (images_out / f"{index:04d}.jpg").write_bytes(jpeg)
        wire = io.BytesIO()
        with Image.open(io.BytesIO(jpeg)) as persisted_image:
            persisted_image.convert("RGB").save(wire, format="JPEG")
        expected_image = entity["images"][0]
        row_results.append({"index": index, "entity_id": entity["entity_id"],
            "prompt_sha256": identity["prompt_sha256"], "public_subset": chosen["subset"],
            "public_row_id": chosen["row_id"], "image_column": chosen["image_column"],
            "prompt_candidate_count": len(options), "identity_resolution": resolution, "raw_public_image_sha256": chosen["raw_image_sha256"],
            "original_dimensions": list(original_size), "prepared_dimensions": list(image.size),
            "persisted_jpeg_sha256": sha(jpeg), "expected_persisted_jpeg_sha256": expected_image["source_sha256"],
            "persisted_jpeg_matches": sha(jpeg) == expected_image["source_sha256"],
            "reencoded_wire_image_sha256": sha(wire.getvalue()), "expected_wire_image_sha256": expected_image["sha256"],
            "wire_image_matches": sha(wire.getvalue()) == expected_image["sha256"]})
        request_lines.append(json.dumps({"prompt": chosen["prompt"], "image_files": [f"cohort/images/{index:04d}.jpg"]}, ensure_ascii=False))
        if (index+1) % 60 == 0:
            print(json.dumps({"rebuilt_rows": index+1}), flush=True)
    requests_data = ("\n".join(request_lines)+"\n").encode("utf-8")
    (args.output / "rebuilt-cohort/requests.jsonl").write_bytes(requests_data)
    report = {
        "scope": "New deterministic public row-identity reconstruction; not recovery of the missing historical source sampling manifest.",
        "dataset": "MMMU/MMMU", "revision": REVISION, "split": "validation",
        "license_reference": f"https://huggingface.co/datasets/MMMU/MMMU/blob/{REVISION}/README.md",
        "execution": {"platform": platform.system(), "python": platform.python_version(),
            "versions": {name: importlib.metadata.version(name) for name in ("Pillow", "pyarrow", "numpy")},
            "jpeg_library": features.version_codec("jpg"), "gpu_used": False, "ssh_used": False},
        "sources_sha256": {"catalog": sha(args.catalog.read_bytes()), "ordered_selection": sha(args.ordered_selection.read_bytes()),
            "prepared_entities": sha(args.entities.read_bytes()), "normalizer": sha(args.normalizer_source.read_bytes()),
            "rebuild_script": sha(Path(__file__).read_bytes())},
        "public_parquet_files": sorted(downloaded, key=lambda row: row["path"]),
        "scanned_public_rows": scanned, "target_rows": 720, "unique_target_prompt_sha256": len(wanted),
        "matched_rows": len(row_results), "resized_images": resized,
        "ambiguous_distinct_image_prompt_hash_count_before_resolution": len(ambiguous),
        "ordered_slot_prompt_duplicates": len(selection)-len(wanted),
        "requests_sha256": sha(requests_data), "requests_match": sha(requests_data) == ORIGINAL_REQUESTS,
        "persisted_jpeg_concat_sha256": concat.hexdigest(), "persisted_concat_matches": concat.hexdigest() == ORIGINAL_JPEG_CONCAT,
        "persisted_image_matches": sum(row["persisted_jpeg_matches"] for row in row_results),
        "wire_image_matches": sum(row["wire_image_matches"] for row in row_results),
        "all_persisted_and_wire_images_match": all(row["persisted_jpeg_matches"] and row["wire_image_matches"] for row in row_results),
        "limits": ["Duplicate prompt identities are resolved against the frozen persisted-image hash, or replayed from an explicit published ordered public row-identity manifest; no first-match selection.", "The historical upstream sampling manifest and preparation invocation remain unrecovered.",
            "Ordered prompt hashes are supplied as published identity inputs; this is not a validation of the old shuffle sequence.",
            "Wire checks identify the new prepared image bytes. Historical HTTP wire payloads were not preserved and are not validated.",
            "Downloaded images and reconstructed JPEGs are local private outputs; only recipe, public row identities and hashes are intended for publication."],
        "rows": row_results}
    (args.output / "rebuild-result.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in ("rows", "public_parquet_files")}), flush=True)


if __name__ == "__main__":
    main()
