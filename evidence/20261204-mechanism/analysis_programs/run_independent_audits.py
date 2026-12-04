"""Batch the immutable mechanism checker over a ready local capture.

This wrapper does not alter frozen checker/input bytes or infer missing runs.
No remote, GPU, model or scheduler operations. All failure reports are retained.
"""
import argparse
from collections import Counter, defaultdict
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
EXPECTED_VALIDATOR_SHA256 = "10cff6ad429fce194cde2fc01bf3209d1de0d0f41e97ed884c2e8d98ce25c17d"
VERSION = "1.0.0"


def digest(path):
    import hashlib
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def read(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("expected_object_json")
    return value


def write_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def within(base, path):
    if not path.resolve().is_relative_to(base.resolve()):
        raise ValueError("capture_reference_outside_root")
    return path


def terminal_description(path):
    counts, bad, total = Counter(), 0, 0
    if not path.is_file():
        return {"available": False}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError()
            if row.get("event") in ("result", "not_dispatched"):
                counts[str(row.get("status", "missing_status"))] += 1
                total += 1
        except (ValueError, TypeError):
            bad += 1
    return {"available": True, "scope": "Descriptive raw terminals, not validated conservation or a scientific verdict.",
            "records": total, "status_counts": dict(counts), "malformed_jsonl_lines": bad}


def run_batch(root, code, output):
    root, code, output = Path(root).resolve(strict=True), Path(code).resolve(strict=True), Path(output).resolve()
    validator_path = code / "validator_implementation/audit_mechanism.py"
    if digest(validator_path) != EXPECTED_VALIDATOR_SHA256:
        raise ValueError("frozen_validator_source_mismatch")
    client_source = code / "harness/client.py"
    if not client_source.is_file():
        raise ValueError("actual_executed_client_source_missing")
    protocol_path = code / "execution_protocol/protocol.json"
    protocol = read(protocol_path)
    cells, seeds = protocol["profile_order"], protocol["seeds"]
    if set(cells) != {"N1", "N4", "P1", "P4", "X1", "X4"} or len(cells) != 6 or seeds != [9120401, 9120402]:
        raise ValueError("unexpected_frozen_design")
    if output.exists():
        raise ValueError("output_already_exists")
    for protected in (code, root / "inputs", root / "calibration", root / "validation"):
        if output.is_relative_to(protected.resolve()) or protected.resolve().is_relative_to(output):
            raise ValueError("output_overlaps_source_or_measurements")
    spec = importlib.util.spec_from_file_location("immutable_mechanism_checker", validator_path)
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    sources = {}
    def bind(path, base=root, label=None):
        if path.is_file():
            within(base, path)
            name = label or path.relative_to(base).as_posix()
            sources[name] = {"sha256": digest(path), "bytes": path.stat().st_size, "path": path}
    bind(validator_path, code, "code/validator_implementation/audit_mechanism.py")
    bind(client_source, code, "code/harness/client.py")
    bind(protocol_path, code, "code/execution_protocol/protocol.json")
    input_manifest = root / "inputs/manifest.json"
    bind(input_manifest)
    progress, selection, discovery_errors = None, None, []
    for name in ("progress.json", "selected-validation-matrix.json"):
        path = root / name
        bind(path)
        if path.is_file():
            try:
                if name == "progress.json":
                    progress = read(path)
                else:
                    selection = read(path)
            except (OSError, ValueError, TypeError):
                discovery_errors.append(name + ":malformed")
    selected = None
    if selection is not None:
        arms = selection.get("arms")
        if isinstance(arms, list) and all(isinstance(a, list) and len(a) == 2 and a[0] in seeds and a[1] in cells for a in arms) and len({tuple(a) for a in arms}) == len(arms):
            selected = {tuple(a) for a in arms}
        else:
            discovery_errors.append("selected_validation_matrix:malformed_or_duplicate")
    attempts = progress.get("attempts", []) if isinstance(progress, dict) else []
    if not isinstance(attempts, list):
        attempts = []
        discovery_errors.append("progress_attempts:not_list")
    by_directory = defaultdict(list)
    for row in attempts:
        if not isinstance(row, dict) or not isinstance(row.get("directory"), str):
            discovery_errors.append("malformed_attempt_metadata")
            continue
        by_directory[row["directory"]].append(row)
    deployments = []
    for cell in cells:
        phases = [("warm", "warm", 2304)]
        for tokens in protocol["inputs"]["anchor_visual_tokens"]:
            phases += [(f"profile-serial-{tokens}", f"serial{tokens}", tokens),
                       (f"profile-backlog-{tokens}", f"backlog{tokens}", tokens)]
        deployments.append(("calibration/" + cell, cell, 9120401, phases, True))
    for seed in seeds:
        for cell in cells:
            deployments.append((f"validation/{seed}-{cell}", cell, seed,
                                [("warm", "warm", 2304), ("isolated", "isolated", 2304), ("service", "service", 2304)],
                                None if selected is None else (seed, cell) in selected))
    known = {row[0] for row in deployments}
    for family in ("calibration", "validation"):
        parent = root / family
        if parent.is_dir():
            for directory in sorted(parent.iterdir()):
                logical = directory.relative_to(root).as_posix()
                if directory.is_dir() and logical not in known:
                    within(root, directory)
                    phases = [(child.name, None, None) for child in sorted(directory.iterdir())
                              if child.is_dir() and ((child / "run.json").exists() or (child / "events.jsonl").exists())]
                    deployments.append((logical, None, None, phases, None))
                    discovery_errors.append("unplanned_deployment:" + logical)
    output.mkdir(parents=True, exist_ok=False)
    entries = []
    for logical, cell, seed, phases, is_selected in deployments:
        deployment = within(root, root / logical)
        hook_path = deployment / "hook-config.json"
        traces = sorted((deployment / "traces").glob("*.jsonl"))
        native = sorted((deployment / "epd-profile").glob("*.jsonl"))
        caches = [deployment / "ec-audit.jsonl"] if (deployment / "ec-audit.jsonl").is_file() else []
        for path in [hook_path, *traces, *native, *caches, deployment / "status.json", deployment / "metrics.jsonl"]:
            bind(path)
        hook, hook_error = None, None
        if hook_path.is_file():
            try:
                hook = read(hook_path)
                hook["_config_sha256"] = digest(hook_path)
            except (OSError, ValueError, TypeError):
                hook_error = "malformed_hook_config"
        seen = {phase[0] for phase in phases}
        if deployment.is_dir():
            phases = list(phases) + [(child.name, None, None) for child in sorted(deployment.iterdir())
                                     if child.is_dir() and child.name not in seen and
                                     ((child / "run.json").exists() or (child / "events.jsonl").exists())]
        for phase_dir, expected_phase, tokens in phases:
            run_dir = within(root, deployment / phase_dir)
            entry = {"deployment": logical, "phase_directory": phase_dir,
                     "planned_cell": cell, "planned_seed": seed, "selected_validation_arm": is_selected,
                     "attempt_metadata_records": by_directory.get(logical, []),
                     "scope": "warmup" if phase_dir == "warm" else "calibration" if logical.startswith("calibration/") else "independent_validation",
                     "capture_present": run_dir.exists(), "report": None}
            if not run_dir.exists():
                entry["state"] = "NOT_RUN_BY_FROZEN_SELECTION" if is_selected is False else "MISSING_FROM_CAPTURE"
                entry["missing_does_not_prove_unattempted"] = is_selected is not False
                entries.append(entry)
                continue
            for path in (run_dir / "run.json", run_dir / "events.jsonl"):
                bind(path)
            path_errors = []
            try:
                metadata = read(run_dir / "run.json")
                for field, wanted in (("phase", expected_phase), ("cell", cell), ("seed", seed), ("requested_visual_tokens", tokens)):
                    if wanted is not None and metadata.get(field) != wanted:
                        path_errors.append("path_metadata_mismatch:" + field)
            except (OSError, ValueError, TypeError):
                metadata = {}
                path_errors.append("run_metadata_missing_or_malformed")
            if expected_phase is None:
                path_errors.append("unplanned_phase_or_deployment")
            if is_selected is False:
                path_errors.append("capture_exists_outside_selected_validation_matrix")
            if cell and hook and (hook.get("case") != cell[0] or hook.get("pool_workers") != int(cell[1:])):
                path_errors.append("path_hook_configuration_mismatch")
            if len(by_directory.get(logical, [])) > 1:
                path_errors.append("duplicate_attempt_metadata_not_selected_away")
            if hook_error:
                path_errors.append(hook_error)
            try:
                # Exactly the immutable checker API; no altered phase/prefix, no
                # synthesized input rows, and no local live-client source fallback.
                report = checker.audit(run_dir, input_manifest if input_manifest.is_file() else None,
                                       traces, native, hook, client_source, caches)
            except Exception as error:
                report = {"schema_version": 1, "campaign_verdict": "INCONCLUSIVE", "audit_verdict": "INCONCLUSIVE",
                          "scope": "Wrapper captured checker exception; no raw exception text/private paths copied.",
                          "wrapper_exception_type": type(error).__name__, "validator_sha256": EXPECTED_VALIDATOR_SHA256}
            report_path = Path("reports") / logical / (phase_dir + ".json")
            write_new(output / report_path, report)
            entry.update(state="AUDITED", report=report_path.as_posix(), report_sha256=digest(output / report_path),
                         frozen_checker_verdict=report["audit_verdict"], path_identity_errors=path_errors,
                         descriptive_raw_terminals=terminal_description(run_dir / "events.jsonl"),
                         checker_arguments={"input_manifest": "inputs/manifest.json", "client_source": "code/harness/client.py",
                             "hook_config": hook_path.relative_to(root).as_posix() if hook_path.is_file() else None,
                             "trace_files": [p.relative_to(root).as_posix() for p in traces],
                             "native_files": [p.relative_to(root).as_posix() for p in native],
                             "cache_files": [p.relative_to(root).as_posix() for p in caches]})
            if phase_dir == "warm":
                entry["frozen_checker_scope_limit"] = "Warm phase/warm3 prefix unsupported by frozen v0.1.0; its FAIL is retained unchanged, not reinterpreted as a scientific treatment failure. No warm-contract PASS inferred."
            entries.append(entry)
    changed = []
    for name, row in sources.items():
        if not row["path"].is_file() or digest(row["path"]) != row["sha256"]:
            changed.append(name)
    index = {"schema_version": 1, "wrapper_version": VERSION, "wrapper_sha256": digest(__file__),
             "campaign_verdict": "INCONCLUSIVE", "scope": "Batch integration of immutable checker, retaining all outcomes and missing phases; no scientific/acceptance gate.",
             "frozen_validator_sha256": EXPECTED_VALIDATOR_SHA256, "source_stability_changed": changed,
             "bound_sources": {name: {k: v for k, v in row.items() if k != "path"} for name, row in sources.items()},
             "selection_present": selection is not None, "progress_present": progress is not None,
             "all_attempt_metadata": attempts, "discovery_errors": discovery_errors,
             "entries": entries, "state_counts": dict(Counter(e["state"] for e in entries)),
             "frozen_checker_verdict_counts": dict(Counter(e.get("frozen_checker_verdict", "NO_CAPTURE") for e in entries)),
             "frozen_checker_verdict_counts_by_scope": {
                 scope: dict(Counter(e.get("frozen_checker_verdict", "NO_CAPTURE") for e in entries if e["scope"] == scope))
                 for scope in ("warmup", "calibration", "independent_validation")},
             "notes": ["Missing capture directories are not inferred failed or never attempted.",
                       "Warm frozen-checker scope mismatch is explicitly retained; no source/data remapping.",
                       "Path/config identity errors are wrapper observations; original frozen reports are never edited.",
                       "No frozen model, runtime, queue, PD-headroom or observer qualification is added by this batching wrapper."]}
    write_new(output / "index.json", index)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Ready, immutable local measurement capture root")
    parser.add_argument("--code", type=Path, required=True, help="Exact executed campaign code root")
    parser.add_argument("--output", type=Path, required=True, help="New output directory; never overwritten")
    args = parser.parse_args()
    try:
        index = run_batch(args.root, args.code, args.output)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps({"wrapper_error_type": type(error).__name__, "reason": str(error) if isinstance(error, ValueError) else "input_or_output_contract_error"}))
        raise SystemExit(2)
    print(json.dumps({"campaign_verdict": index["campaign_verdict"], "states": index["state_counts"],
                      "checker_verdicts": index["frozen_checker_verdict_counts"], "source_changes": len(index["source_stability_changed"])}))


if __name__ == "__main__":
    main()
