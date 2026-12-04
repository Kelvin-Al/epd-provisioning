"""Read-only final capture provenance; frozen scientific validators unchanged.

No archived source is executed. Prior text checks are reused only with bound
source hashes; newly completed pairs receive descriptive text comparisons.
"""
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


def main():
    base = Path.cwd()
    public = base / "publication/evidence/20261204-icml"
    capture = public / "results/serving-p1-complete"
    output = base / "serving_audit/p1_final"
    archive_path = base / "private/serving-p1-complete.tar.gz"
    expected = "a940f16995629994bb53cbbdf4485db8c88a04a3431caa2d62231b6fd445934b"
    archive_sha = sha(archive_path.read_bytes())
    provenance = read(capture / "capture-provenance.json")
    assert archive_sha == expected == provenance["source_archive_sha256"]
    reuse = read(output / "reuse-provenance.json")
    reused_names = set(reuse["source_paths"])
    parser_path = public / "validator/audit_evidence.py"
    spec = importlib.util.spec_from_file_location("frozen_metrics", parser_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    files, metrics, proxies = [], [], []
    expected_identity = {
        "wrapper_sha256": "16aafc8c06a1243168688d1187702e74cf02b92bf5b689af1be84f8ce8fdc059",
        "adapted_source_sha256": "27b75c6fdfc74c00cfa6470ac2feac15f68063ccce07584c0d0507fcfe16e334",
        "source_sha256": "11f40a7e16651ae623b50007c3cf593879d99f4e80cf129575e1449c388185e2",
    }
    with tarfile.open(archive_path) as archive:
        members = {m.name.removeprefix("./"): m for m in archive if m.isfile()}
        assert len(members) == len(provenance["files"]) == 199
        for row in provenance["files"]:
            name = row["path"]
            logical = PurePosixPath(name)
            assert not logical.is_absolute() and ".." not in logical.parts
            raw = archive.extractfile(members[name]).read()
            published = capture.joinpath(*logical.parts).read_bytes()
            assert sha(raw) == row["original_sha256"] and len(raw) == row["original_bytes"]
            assert sha(published) == row["published_sha256"] and len(published) == row["published_bytes"]
            files.append({"path": name, "original_sha256": sha(raw),
                          "published_sha256": sha(published), "byte_identical": raw == published,
                          "redaction_labels": row["redaction_labels"], "prior_arm_source_unchanged": name in reused_names})
            if name in reused_names:
                continue
            if name.endswith("/metrics.jsonl"):
                before = [json.loads(line) for line in raw.decode().splitlines()]
                after = [json.loads(line) for line in published.decode().splitlines()]
                assert len(before) == len(after)
                changes, values, selected = Counter(), 0, 0
                for left_row, right_row in zip(before, after):
                    assert {k: v for k, v in left_row.items() if k != "metrics"} == {k: v for k, v in right_row.items() if k != "metrics"}
                    assert len(left_row.get("metrics", [])) == len(right_row.get("metrics", []))
                    for left, right in zip(left_row.get("metrics", []), right_row.get("metrics", [])):
                        a, b = module.METRIC.fullmatch(left), module.METRIC.fullmatch(right)
                        assert a and b
                        an, al, av = a.groups()
                        bn, bl, bv = b.groups()
                        assert an == bn and av == bv
                        al, bl = dict(module.LABEL.findall(al or "")), dict(module.LABEL.findall(bl or ""))
                        assert al.keys() == bl.keys()
                        changes.update(k for k in al if al[k] != bl[k])
                        values += 1
                        selected += module.parse_metric(left) is not None
                assert not (set(changes) - {"model_name"})
                metrics.append({"arm": str(logical.parent), "rows": len(before),
                                "metric_value_tokens": values, "frozen_audit_selected_values": selected,
                                "changed_label_value_names": dict(changes),
                                "all_numeric_tokens_timestamps_ports_label_keys_identical": True})
            if name.endswith("/cold-proxy.py"):
                identity = read(capture.joinpath(*logical.parent.parts) / "runner-status.json")["proxy_identity"]
                assert sha(raw) == expected_identity["wrapper_sha256"]
                assert all(identity[k] == v for k, v in expected_identity.items())
                proxies.append({"arm": str(logical.parent), "identity": expected_identity,
                                "identical_previously_AST_verified_wrapper": True})
    prior_paths = [base / f"serving_audit/progress0{i}/provenance-and-text-audit.json" for i in (2, 3, 4)]
    prior = [read(p) for p in prior_paths]
    text = {
        "4120401": prior[0]["descriptive_text_identity"],
        **prior[1]["new_descriptive_text_identity"],
        "4120404": prior[2]["new_pair4_descriptive_text_identity"],
    }
    usage = []
    for pair in (5, 6):
        seed = 4120400 + pair
        manifest = public / f"prepared/serving/seed-{seed}/manifest.json"
        schedule = [json.loads(line) for line in (manifest.parent / read(manifest)["requests_file"]).read_text().splitlines()]
        journals = []
        for encoders in (1, 2):
            path = capture / f"results/p1-pair-{pair}-seed-{seed}-{encoders}e/client/events.jsonl"
            terminals = [row for line in path.read_text().splitlines() if (row := json.loads(line)).get("event") in ("result", "not_dispatched")]
            indexed = {row["request_id"]: row for row in terminals}
            assert len(indexed) == len(terminals)
            journals.append(indexed)
            if pair == 6 or encoders == 2:
                inputs = [r["input_tokens"] for r in terminals if type(r.get("input_tokens")) is int]
                outputs = [r["output_tokens"] for r in terminals if type(r.get("output_tokens")) is int]
                usage.append({"seed": seed, "encoders": encoders, "terminal_count": len(terminals),
                              "status_counts": dict(Counter(r.get("status") for r in terminals)),
                              "known_input_usage": len(inputs), "known_output_usage": len(outputs),
                              "input_min": min(inputs) if inputs else None, "input_max": max(inputs) if inputs else None,
                              "input_mean": fmean(inputs) if inputs else None, "input_median": median(inputs) if inputs else None,
                              "output_counts": dict(Counter(outputs))})
        identity = {}
        for name, cohort in (("all_planned_arrivals", schedule), ("primary_planned_arrivals", [r for r in schedule if r["in_primary"]])):
            ids = [r["request_id"] for r in cohort]
            shared = [key for key in ids if all(key in journal for journal in journals)]
            success = [key for key in shared if all(journal[key].get("status") == "success" for journal in journals)]
            hashed = [key for key in success if all(isinstance(j[key].get("text_sha256"), str) and len(j[key]["text_sha256"]) == 64 for j in journals)]
            equal = sum(journals[0][key]["text_sha256"] == journals[1][key]["text_sha256"] for key in hashed)
            identity[name] = {"planned": len(ids), "joint_terminals": len(shared), "joint_successes": len(success),
                              "joint_with_text_hashes": len(hashed), "equal_text_hashes": equal,
                              "unequal_text_hashes": len(hashed) - equal,
                              "exact_text_agreement_fraction": equal / len(hashed) if hashed else None,
                              "missing_or_nonjoint_success": len(ids) - len(success)}
        text[str(seed)] = identity
    status = read(capture / "results/status.json")
    primary = [row for row in status["attempts"] if row["label"].startswith("p1-pair-")]
    assert len(primary) == len({row["label"] for row in primary}) == 12
    result = {"schema_version": 1, "source_archive_sha256": archive_sha,
              "scope": "All 199 archive/public hash pairs checked; 130 prior arm files unchanged. Frozen audit reports reused for nine arms and four pairs; new numerical/proxy checks only for three new arms. No gate/source/selection change.",
              "published_file_verifications": files, "new_metrics_invariance": metrics,
              "new_proxy_source_identity": proxies, "new_actual_usage": usage,
              "descriptive_text_identity": text,
              "reused_text_reports": [{"path": p.relative_to(base).as_posix(), "sha256": sha(p.read_bytes())} for p in prior_paths],
              "controller_terminal_record": {"phase": status["phase"], "stopped": status["stopped"],
                  "finished_utc": status["finished_utc"], "unique_primary_actual_attempts": len(primary),
                  "primary_exit_codes": dict(Counter(str(r.get("exit_code")) for r in primary))},
              "text_limit": "Descriptive exact equality only; token-count equality does not establish semantic correctness or quality preservation, and disagreement does not identify which answer is better."}
    (output / "provenance-and-text-audit.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"verified_hash_pairs": len(files), "new_metric_streams": len(metrics),
                      "new_proxy_wrappers": len(proxies), "new_text_identity": {k: text[k] for k in ("4120405", "4120406")},
                      "new_usage": usage, "controller_terminal_record": result["controller_terminal_record"]}))


if __name__ == "__main__":
    main()
