"""E1 fixed ABBA pair summaries. No native validation or request-level CI.

Index rows pin arithmetic reports and the caller's separately reviewed native
identity/source-qualification declaration. Unknown identities keep raw arm
observations, but suppress qualified paired contrasts. No private paths emitted.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

VERSION = "e1-pairs-0.1.0"
ORDER = ((1, 1, "on"), (2, 1, "off"), (3, 2, "off"), (4, 2, "on"))
WORKLOADS = ("N4", "cold_mmmu")
METRICS = {
    "SSE_rps": ("SSE", "primary_success_DONE_rps"),
    "E_API_rps": ("E_API", "primary_returned_rps"),
    "offer_TTFT_p50_ms": ("TTFT", "offer_to_first", "p50_ms"),
    "offer_TTFT_p90_ms": ("TTFT", "offer_to_first", "p90_ms"),
    "dispatch_TTFT_p50_ms": ("TTFT", "dispatch_to_first", "p50_ms"),
    "dispatch_TTFT_p90_ms": ("TTFT", "dispatch_to_first", "p90_ms"),
    "E_API_latency_p50_ms": ("E_API", "return_latency", "p50_ms"),
    "E_API_latency_p90_ms": ("E_API", "return_latency", "p90_ms"),
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def valid_sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def get(report, path):
    value = report
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value if number(value) else None


def contrast(on, off):
    return {"on_minus_off": on - off if number(on) and number(off) else None,
            "on_over_off": on / off if number(on) and number(off) and off != 0 else None,
            "ratio_denominator_zero": number(off) and off == 0}


def native_identity_verified(row):
    identity = row.get("native_only_identity", {})
    return (identity.get("source_qualification_verdict") == "PASS"
            and valid_sha(identity.get("source_qualification_sha256"))
            and identity.get("E_selection_mode") == "on" and identity.get("PD_selection_mode") == "off"
            and identity.get("E_native_profile_enabled") is (row["native_mode"] == "on")
            and identity.get("PD_native_profile_enabled") is False
            and identity.get("fresh_deployment") is True)


def summarize(index, reports):
    indexed = {}
    for row in index.get("arms", []):
        key = (row.get("ordinal"), row.get("workload_id"))
        if key in indexed or key[0] not in (1, 2, 3, 4) or key[1] not in WORKLOADS:
            raise ValueError("duplicate/unknown ABBA arm")
        ordinal, pair, mode = ORDER[key[0]-1]
        if row.get("pair") != pair or row.get("native_mode") != mode:
            raise ValueError("declared order is not frozen ABBA")
        indexed[key] = row
    arms, lookup = [], {}
    for ordinal, pair, mode in ORDER:
        for workload in WORKLOADS:
            row = indexed.get((ordinal, workload), {})
            report = reports.get((ordinal, workload))
            issues = []
            if report is None:
                issues.append("missing_report")
            else:
                if report.get("arithmetic_integrity") != "PASS":
                    issues.append("arithmetic_incomplete")
                if report.get("native_mode_declared") != mode:
                    issues.append("native_mode_mismatch")
                identity = report.get("run_identity", {})
                if identity.get("workload_id") != workload or identity.get("block") != f"pair{pair}" or identity.get("phase") != "service":
                    issues.append("run_identity_mismatch")
            if not native_identity_verified({**row, "native_mode": mode}):
                issues.append("native_only_or_source_qualification_unverified")
            item = {"ordinal": ordinal, "pair": pair, "workload_id": workload, "native_mode": mode,
                    "status": "OBSERVED_DESCRIPTIVE_COMPLETE" if not issues else ("NOT_RUN" if report is None and row.get("attempted") is False else "INCONCLUSIVE"),
                    "findings": issues, "report_sha256": row.get("report_sha256"),
                    "metrics": {name: get(report or {}, path) for name, path in METRICS.items()},
                    "counts": (report or {}).get("counts"), "TTFT_populations": (report or {}).get("TTFT"),
                    "native_E_ready": (report or {}).get("native_E_ready"),
                    "native_identity_provenance_sha256": row.get("native_only_identity", {}).get("source_qualification_sha256")}
            arms.append(item); lookup[(workload, pair, mode)] = (item, report)
    pairs = []
    for workload in WORKLOADS:
        for pair in (1, 2):
            (on, on_report), (off, off_report) = lookup[(workload, pair, "on")], lookup[(workload, pair, "off")]
            issues = [mode + ":" + issue for mode, item in (("on", on), ("off", off)) for issue in item["findings"]]
            for key in ("manifest", "entities", "schedule", "client", "wire"):
                a = (on_report or {}).get("client_input_sha256", {}).get(key)
                b = (off_report or {}).get("client_input_sha256", {}).get(key)
                if not valid_sha(a) or a != b:
                    issues.append("pair_input_or_client_mismatch:" + key)
            raw = {name: contrast(on["metrics"][name], off["metrics"][name]) for name in METRICS}
            pairs.append({"workload_id": workload, "pair": pair, "status": "DESCRIPTIVE_COMPLETE" if not issues else "INCONCLUSIVE",
                          "findings": issues, "contrasts": raw if not issues else {name: {"on_minus_off": None, "on_over_off": None, "ratio_denominator_zero": None} for name in METRICS},
                          "unqualified_raw_contrasts": raw if issues else None,
                          "native_ready_contrast": None, "unit": "One adjacent fresh-deployment pair; both workloads share deployment."})
    summaries = []
    for workload in WORKLOADS:
        for metric in METRICS:
            values = [pair["contrasts"][metric]["on_minus_off"] for pair in pairs if pair["workload_id"] == workload and pair["status"] == "DESCRIPTIVE_COMPLETE" and number(pair["contrasts"][metric]["on_minus_off"])]
            summaries.append({"workload_id": workload, "metric": metric, "qualified_pairs": len(values), "planned_pairs": 2,
                              "mean_on_minus_off": sum(values)/len(values) if values else None,
                              "min_on_minus_off": min(values) if values else None, "max_on_minus_off": max(values) if values else None,
                              "interval_type": "Observed pair range, not confidence interval"})
    return {"schema_version": 1, "analysis_version": VERSION, "scientific_verdict": "INCONCLUSIVE", "arms": arms, "pairs": pairs, "summaries": summaries,
            "limits": ["Arithmetic reports plus separately supplied, pinned source-qualification declaration are trusted; this utility does not reproduce native/wire/model qualification.",
                       "No randomized assignment, CI, significance, expected effect, equivalence threshold or zero imputation.",
                       "On/off includes common selection wall/light observers. Native-off is not all-observer-off.",
                       "Off native output_ready is unavailable; API return is a separate endpoint. All native-ready pair contrasts remain null."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.resolve().is_relative_to(args.index.resolve()):
        raise ValueError("fresh output directory required")
    index = json.loads(args.index.read_bytes()); reports = {}; sources = {"index": sha(args.index)}
    for row in index.get("arms", []):
        if not row.get("report"):
            continue
        path = Path(row["report"])
        if path.is_absolute() or ".." in path.parts or "\\" in row["report"] or ":" in row["report"]:
            raise ValueError("safe relative report path required")
        target = args.index.parent / path
        if not target.is_file() or target.is_symlink() or sha(target) != row["report_sha256"]:
            raise ValueError("report identity changed")
        reports[(row["ordinal"], row["workload_id"])] = json.loads(target.read_bytes())
        sources[path.as_posix()] = row["report_sha256"]
    result = summarize(index, reports)
    result.update(source_sha256=sources, analysis_source_sha256=sha(__file__))
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "summary.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (args.output / "pairs.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("workload_id", "pair", "status", "metric", "on_minus_off", "on_over_off")); writer.writeheader()
        for pair in result["pairs"]:
            for metric, values in pair["contrasts"].items():
                writer.writerow({"workload_id": pair["workload_id"], "pair": pair["pair"], "status": pair["status"], "metric": metric, "on_minus_off": values["on_minus_off"], "on_over_off": values["on_over_off"]})
    lines = ["# E1 descriptive pair summary", "", "Scientific verdict: INCONCLUSIVE. Two fixed adjacent deployment pairs per workload; no confidence interval or significance claim.", "", "Native-only contrast retains common selection wall/light observers. API return is not native-ready or SSE completion.", "", "| Workload | Metric | Complete pairs / planned | Mean on−off | Observed pair range |", "|---|---|---:|---:|---:|"]
    for row in result["summaries"]:
        fmt = lambda value: "missing" if value is None else f"{value:.8g}"
        lines.append(f"| {row['workload_id']} | {row['metric']} | {row['qualified_pairs']}/2 | {fmt(row['mean_on_minus_off'])} | {fmt(row['min_on_minus_off'])} to {fmt(row['max_on_minus_off'])} |")
    (args.output / "SUMMARY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"scientific_verdict": "INCONCLUSIVE", "pairs": len(result["pairs"]), "summary_sha256": sha(args.output / "summary.json")}))


if __name__ == "__main__":
    main()
