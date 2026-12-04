"""Read-only publication provenance and descriptive output-identity checks.

P2 final adapter: first-pair checks reused by hashes; new second pair audited.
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
            if name.startswith("results-followup/p2-pair-1-seed-7120401-"):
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
    requests = [json.loads(line) for line in (manifest.parent / read(manifest)["requests_file"]).read_text().splitlines()]
    journals = []
    usage = []
    for encoder in (1, 2):
        events = capture / f"results-followup/p2-pair-2-seed-7120402-{encoder}e/client/events.jsonl"
        terminals = [json.loads(line) for line in events.read_text().splitlines()
            if json.loads(line).get("event") in ("result", "not_dispatched")]
        indexed = {row["request_id"]: row for row in terminals}
        assert len(indexed) == len(terminals)
        journals.append(indexed)
        inputs = [row["input_tokens"] for row in terminals if type(row.get("input_tokens")) is int]
        outputs = [row["output_tokens"] for row in terminals if type(row.get("output_tokens")) is int]
        usage.append({"encoders": encoder, "terminals": len(terminals), "known_input_usage": len(inputs),
            "input_min": min(inputs), "input_max": max(inputs), "input_mean": fmean(inputs),
            "input_median": median(inputs), "output_counts": dict(Counter(outputs))})
    identity = {}
    for scope, cohort in (("all_planned_arrivals", requests), ("primary_planned_arrivals", [row for row in requests if row["in_primary"]])):
        ids = [row["request_id"] for row in cohort]
        shared = [key for key in ids if key in journals[0] and key in journals[1]]
        success = [key for key in shared if all(journal[key].get("status") == "success" for journal in journals)]
        hashed = [key for key in success if all(isinstance(journal[key].get("text_sha256"), str) and len(journal[key]["text_sha256"]) == 64 for journal in journals)]
        equal = sum(journals[0][key]["text_sha256"] == journals[1][key]["text_sha256"] for key in hashed)
        identity[scope] = {"planned_requests": len(ids), "joint_terminals": len(shared), "joint_successes": len(success),
            "joint_successes_with_text_hashes": len(hashed), "equal_text_sha256": equal,
            "unequal_text_sha256": len(hashed) - equal, "agreement_fraction_on_hashed_joint_successes": equal / len(hashed) if hashed else None,
            "missing_or_nonjoint_success_requests": len(ids) - len(success)}
    return {"schema_version": 1, "source_archive_sha256": archive_sha,
        "scope": "Publication provenance and descriptive text identity only; no scientific victory/quality gate, no modified frozen validator.",
        "published_file_verifications": files, "raw_public_metrics": metric_checks,
        "proxy_source_recovery_without_execution": proxy_checks, "actual_usage": usage,
        "descriptive_text_identity": {"7120401": read(Path("serving_audit/p2_progress01/provenance-and-text-audit.json"))["descriptive_text_identity"], "7120402": identity},
        "prior_first_pair_provenance_sha256": sha(Path("serving_audit/p2_progress01/provenance-and-text-audit.json").read_bytes()),
        "actual_usage_seed": 7120402,
        "text_identity_limit": "Exact text disagreement is observed despite identical payloads and token counts. Equality is not semantic correctness, and disagreement does not identify which answer is better; quality preservation is unverified."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "archive", "validator", "manifest", "proxy-plan", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    expected = read(args.proxy_plan)["source_identity"]["proxy_sha256"]
    result = verify(args.capture, args.archive, args.validator, args.manifest, expected)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"published_files": len(result["published_file_verifications"]),
        "metric_streams": len(result["raw_public_metrics"]), "proxy_wrappers": len(result["proxy_source_recovery_without_execution"]),
        "text_identity": result["descriptive_text_identity"]}))


if __name__ == "__main__":
    main()
