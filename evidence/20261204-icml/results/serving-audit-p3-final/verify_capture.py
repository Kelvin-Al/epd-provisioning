"""Read-only P3 single-arm publication provenance checks.

This supplements, and never changes, the frozen scientific/consistency audits.
It reads raw archive members without extracting or executing them.
"""
import argparse
import ast
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
from statistics import fmean, median
import sys
import tarfile

sys.dont_write_bytecode = True


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(capture, archive_path, validator, manifest, expected_proxy):
    provenance = read(capture / "capture-provenance.json")
    archive_sha = sha(archive_path.read_bytes())
    assert archive_sha == provenance["source_archive_sha256"]
    spec = importlib.util.spec_from_file_location("frozen_metric_parser", validator / "audit_evidence.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    files, metric_checks, proxy_checks = [], [], []
    with tarfile.open(archive_path) as archive:
        members = {member.name.removeprefix("./"): member for member in archive if member.isfile()}
        for row in provenance["files"]:
            name = row["path"]
            logical = PurePosixPath(name)
            assert not logical.is_absolute() and ".." not in logical.parts
            raw = archive.extractfile(members[name]).read()
            public = capture.joinpath(*logical.parts).read_bytes()
            assert sha(raw) == row["original_sha256"] and sha(public) == row["published_sha256"]
            assert len(raw) == row["original_bytes"] and len(public) == row["published_bytes"]
            files.append({"path": name, "original_sha256": sha(raw), "published_sha256": sha(public),
                "byte_identical": raw == public, "redaction_labels": row["redaction_labels"]})
            if name.startswith("results-followup/"):
                continue
            if name.endswith("/metrics.jsonl"):
                original = [json.loads(line) for line in raw.decode().splitlines()]
                published = [json.loads(line) for line in public.decode().splitlines()]
                assert len(original) == len(published)
                changed_labels, values, selected = Counter(), 0, 0
                for before, after in zip(original, published):
                    assert {k: v for k, v in before.items() if k != "metrics"} == {k: v for k, v in after.items() if k != "metrics"}
                    assert len(before.get("metrics", [])) == len(after.get("metrics", []))
                    for first, second in zip(before.get("metrics", []), after.get("metrics", [])):
                        left, right = module.METRIC.fullmatch(first), module.METRIC.fullmatch(second)
                        assert left and right
                        ln, ll, lv = left.groups()
                        rn, rl, rv = right.groups()
                        assert ln == rn and lv == rv
                        ll, rl = dict(module.LABEL.findall(ll or "")), dict(module.LABEL.findall(rl or ""))
                        assert ll.keys() == rl.keys()
                        changed_labels.update(key for key in ll if ll[key] != rl[key])
                        values += 1
                        selected += module.parse_metric(first) is not None
                metric_checks.append({"arm": str(logical.parent), "rows": len(original), "metric_value_tokens": values,
                    "frozen_audit_selected_values": selected, "changed_label_value_names": dict(changed_labels),
                    "all_numeric_tokens_timestamps_ports_label_keys_identical": True})
            if name.endswith("/cold-proxy.py"):
                calls = [node for node in ast.walk(ast.parse(raw.decode())) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name) and node.func.id == "compile" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)]
                assert len(calls) == 1
                adapted = calls[0].args[0].value
                patch = '    for _idx, _item in enumerate(mm_items):\n        _item["uuid"] = hashlib.sha256(f"prospective:{req_id}:{_idx}".encode()).hexdigest()\n'
                assert adapted.count(patch) == 1
                original_lf = adapted.replace(patch, "", 1)
                variants = {"LF": original_lf.encode(), "CRLF": original_lf.replace("\n", "\r\n").encode()}
                matches = [key for key, data in variants.items() if sha(data) == expected_proxy]
                assert len(matches) == 1
                status = read(capture.joinpath(*logical.parent.parts) / "runner-status.json")
                assert sha(raw) == status["proxy_identity"]["wrapper_sha256"]
                assert sha(adapted.encode()) == status["proxy_identity"]["adapted_source_sha256"]
                assert status["proxy_identity"]["source_sha256"] == expected_proxy
                proxy_checks.append({"arm": str(logical.parent), "wrapper_sha256": sha(raw),
                    "adapted_source_sha256": sha(adapted.encode()), "original_source_sha256": expected_proxy,
                    "original_raw_line_endings": matches[0], "all_declared_layers_reconciled": True})
    return {"schema_version": 1, "source_archive_sha256": archive_sha,
        "scope": "All archived original/public hashes and sizes checked. Only the new P3 metrics/proxy analyzed; unchanged P2 checked by source hashes. Single arm: no paired text comparison or sign test, no scientific victory gate.",
        "published_file_verifications": files, "new_P3_metrics_invariance": metric_checks,
        "new_P3_proxy_source_recovery_without_execution": proxy_checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "archive", "validator", "proxy-plan", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    expected = read(args.proxy_plan)["source_identity"]["proxy_sha256"]
    result = verify(args.capture, args.archive, args.validator, None, expected)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"verified_raw_public_files": len(result["published_file_verifications"]),
        "new_P3_metric_streams": len(result["new_P3_metrics_invariance"]),
        "new_P3_proxy_wrappers": len(result["new_P3_proxy_source_recovery_without_execution"])}))


if __name__ == "__main__":
    main()
