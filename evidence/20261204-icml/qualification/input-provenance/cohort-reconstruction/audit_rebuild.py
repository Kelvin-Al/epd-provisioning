"""Audit reconstruction identities only; never downloads data or modifies inputs."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-workload", type=Path)
    parser.add_argument("--cohort", type=Path)
    parser.add_argument("--image-root", type=Path,
                        help="Working directory containing the cohort/ output; optional image-byte audit")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refuse to overwrite a previous audit")
    provenance = read(ROOT/"provenance.json")
    selection = read(ROOT/"ordered-selection.json")["rows"]
    checks = {}
    for name, expected in provenance["bundled_reference_sha256"].items():
        checks["reference:"+name] = sha(ROOT/name) == expected
    checks.update(source_manifest_exact=None, source_selection_order_matches=None,
                  cohort_bytes_exact=None, cohort_rows_match=None, image_concat_exact=None)
    observed = {}
    if args.source_workload:
        source = read(args.source_workload)
        observed["source_manifest_sha256"] = sha(args.source_workload)
        checks["source_manifest_exact"] = observed["source_manifest_sha256"] == provenance["expected_artifacts"]["source_workload_sha256"]
        eligible = [row for row in source.get("requests", []) if len(row.get("images", [])) == 1][:720]
        identities = [hashlib.sha256(row["text"].encode("utf-8")).hexdigest() for row in eligible]
        checks["source_selection_order_matches"] = identities == [row["prompt_sha256"] for row in selection]
        observed["source_metadata"] = {key: source.get(key) for key in
            ["dataset", "revision", "split", "subsets", "seed", "shuffle_buffer", "max_images", "max_pixels"]}
    if args.cohort:
        rows = [json.loads(line) for line in args.cohort.read_bytes().splitlines()]
        observed["cohort_sha256"] = sha(args.cohort)
        observed["cohort_rows"] = len(rows)
        checks["cohort_bytes_exact"] = observed["cohort_sha256"] == provenance["expected_artifacts"]["cohort_requests_sha256"]
        checks["cohort_rows_match"] = len(rows) == len(selection) and all(
            row.get("image_files") == [identity["image_file"]]
            and hashlib.sha256(row["prompt"].encode("utf-8")).hexdigest() == identity["prompt_sha256"]
            for row, identity in zip(rows, selection))
        if args.image_root:
            digest = hashlib.sha256()
            base = args.image_root.resolve(strict=True)
            files = 0
            for row in rows:
                for name in row["image_files"]:
                    path = (base/name).resolve(strict=True)
                    if not path.is_relative_to(base):
                        raise ValueError("Image reference escaped the declared reconstruction root")
                    with path.open("rb") as stream:
                        for block in iter(lambda: stream.read(1024*1024), b""):
                            digest.update(block)
                    files += 1
            observed["source_JPEG_files"] = files
            observed["image_bytes_concatenated_sha256"] = digest.hexdigest()
            checks["image_concat_exact"] = files == 720 and digest.hexdigest() == provenance["expected_artifacts"]["cohort_stored_JPEG_concat_sha256"]
    supplied = [value for value in checks.values() if value is not None]
    report = {"audit_kind": "cohort_reconstruction_identity", "checks": checks, "observed": observed,
              "no_supplied_identity_mismatch": all(supplied),
              "complete_artifact_reconstruction_verified": all(checks[key] is True for key in
                  ["source_manifest_exact", "source_selection_order_matches", "cohort_bytes_exact", "cohort_rows_match", "image_concat_exact"]),
              "campaign_verdict": "INCONCLUSIVE",
              "limits": ["Unprovided source/image inputs remain unverified; no downloads or image encoding occur in this audit.",
                         "Persisted cohort JPEG bytes are not the unrecorded historical HTTP wire payload.",
                         "This script does not fit, score, select serving results, or change any original artifact."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"no_supplied_identity_mismatch": report["no_supplied_identity_mismatch"],
                      "complete_artifact_reconstruction_verified": report["complete_artifact_reconstruction_verified"]}))
    return 0 if report["no_supplied_identity_mismatch"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
