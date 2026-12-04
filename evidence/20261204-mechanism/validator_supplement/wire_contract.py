"""Explicit pre-intervention correction of one frozen wire-reconstruction check.

Never edits the immutable checker, its report or any measurement. No win gate.
"""
import argparse
import base64
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

VERSION = "1.0.0"
CLIENT_SHA256 = "2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc"
BASE_VALIDATOR_SHA256 = "10cff6ad429fce194cde2fc01bf3209d1de0d0f41e97ed884c2e8d98ce25c17d"
REPLACED_CHECK = "frozen_images_and_executed_payloads"
REQUIRED_CHECKS = {
    "actual_output_budget", "actual_visual_tokens", "admission_cutoff_and_concurrency", "admitted_identity_contract",
    "client_jsonl", "client_source_binding", "client_worker_exceptions", "cold_cache_first_decisions", "complete_observation",
    "frozen_images_and_executed_payloads", "latency_recomputation", "lifecycle_and_contiguous_indices",
    "mechanism_trace_schema_and_guards", "native_gpu_duration_coverage", "native_media_pool_observation",
    "one_actual_forward_per_success", "per_admitted_id_accounting", "phase_and_load_contract",
    "probe_work_and_ownership", "run_clock_contract", "symmetric_stop_observation"}
SUPPORTED_PHASES = {"serial1600", "serial3136", "serial5184", "backlog1600", "backlog3136", "backlog5184", "isolated", "service"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def audit_wire(run_dir, input_manifest, client_source):
    run_dir, input_manifest, client_source = map(Path, (run_dir, input_manifest, client_source))
    issues = []
    sources = {"run.json": sha(run_dir / "run.json"), "events.jsonl": sha(run_dir / "events.jsonl"),
               "input_manifest": sha(input_manifest), "actual_frozen_client": sha(client_source)}
    run, manifest = read(run_dir / "run.json"), read(input_manifest)
    if run.get("phase") not in SUPPORTED_PHASES:
        issues.append("unsupported_phase_no_warm_remapping")
    if sources["actual_frozen_client"] != CLIENT_SHA256 or run.get("source_sha256") != CLIENT_SHA256:
        issues.append("actual_client_source_pin_mismatch")
    if run.get("input_manifest_sha256") != sources["input_manifest"]:
        issues.append("input_manifest_binding_mismatch")
    if run.get("generation") != manifest.get("generation"):
        issues.append("generation_binding_mismatch")
    generation = manifest.get("generation", {})
    if type(generation.get("max_tokens")) is not int or generation.get("max_tokens") != 8 or generation.get("ignore_eos") is not True:
        issues.append("fixed_output_generation_contract_mismatch")
    entries = {row["path"]: row for row in manifest["entries"]}
    if len(entries) != len(manifest["entries"]):
        issues.append("duplicate_entity_path")
    events = []
    for line in (run_dir / "events.jsonl").read_text(encoding="utf-8-sig").splitlines():
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError()
            events.append(row)
        except (ValueError, TypeError):
            issues.append("malformed_event_record")
    admitted, dispatch, terminals = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in events:
        key = row.get("request_id")
        if row.get("event") == "admit":
            admitted[key].append(row)
        elif row.get("event") == "dispatch":
            dispatch[key].append(row)
        elif row.get("event") in ("result", "not_dispatched"):
            terminals[key].append(row)
    count = run.get("admitted_count")
    if type(count) is not int or count <= 0:
        issues.append("invalid_admitted_count")
        count = 0
    prefix = f"mech3-{run.get('phase')}-{run.get('cell')}-{run.get('seed')}-"
    if run.get("request_id_prefix") != prefix:
        issues.append("unsupported_or_mismatched_request_prefix")
    ids = [prefix + f"{i:06d}" for i in range(count)]
    if set(admitted) != set(ids) or set(terminals) != set(ids) or not set(dispatch) <= set(ids):
        issues.append("admitted_identity_set_mismatch")
    bodies, files, used = {}, {}, Counter()
    for index, key in enumerate(ids):
        if len(admitted[key]) != 1 or len(terminals[key]) != 1 or len(dispatch[key]) > 1:
            issues.append("per_id_record_conservation")
            continue
        admission, terminal = admitted[key][0], terminals[key][0]
        name = admission.get("entity_id")
        entry = entries.get(name)
        if entry is None:
            issues.append("unknown_entity")
            continue
        if entry.get("visual_tokens") != run.get("requested_visual_tokens"):
            issues.append("requested_entity_geometry_mismatch")
        if (entry.get("index", -1) >= 4) != (run.get("phase") in ("service", "isolated")):
            issues.append("calibration_validation_image_partition_mismatch")
        if name not in bodies:
            image = (input_manifest.parent / name).resolve()
            if not image.is_relative_to(input_manifest.parent.resolve()) or not image.is_file():
                issues.append("image_reference_outside_manifest_root_or_missing")
                continue
            raw = image.read_bytes()
            image_sha = hashlib.sha256(raw).hexdigest()
            if image_sha != entry.get("sha256") or ("bytes" in entry and len(raw) != entry["bytes"]):
                issues.append("actual_jpeg_byte_identity_mismatch")
            files[name] = {"sha256": image_sha, "bytes": len(raw)}
            # Literal frozen client's body: image_url contains URL ONLY.
            body = {**generation, "messages": [{"role": "user", "content": [
                {"type": "text", "text": manifest["prompt"]},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(raw).decode()}}]}]}
            bodies[name] = hashlib.sha256(canonical(body)).hexdigest()
        for row in [admission, terminal, *dispatch[key]]:
            if row.get("index") != index or row.get("entity_id") != name or row.get("payload_sha256") != bodies[name]:
                issues.append("admit_dispatch_terminal_payload_binding_mismatch")
            if row.get("image_sha256") != [entry["sha256"]]:
                issues.append("image_identity_field_mismatch")
        if dispatch[key] and dispatch[key][0].get("executed_payload_sha256") != bodies[name]:
            issues.append("executed_body_bytes_mismatch")
        if not dispatch[key] and terminal.get("status") != "not_dispatched":
            issues.append("missing_dispatched_request")
        used[name] += 1
    return {"schema_version": 1, "supplement_version": VERSION, "wire_verdict": "FAIL" if issues else "PASS",
            "issues": dict(Counter(issues)), "source_sha256": sources, "actual_frozen_client_sha256": CLIENT_SHA256,
            "admitted_count": count, "dispatch_count": sum(map(len, dispatch.values())),
            "jpeg_files_verified": files, "entity_uses": dict(used),
            "wire_recipe": "Frozen client literal image_url object has only url; global processor configuration and native actual-V checks remain separate.",
            "scope": "Input/source/byte identity only. Actual V, output8, failures, cache and every other original check are required from the immutable base audit, not inferred from requested geometry."}


def compose(base_report, wire):
    base_report = Path(base_report)
    base = read(base_report)
    checks = base.get("checks", [])
    matching = [c for c in checks if c.get("id") == REPLACED_CHECK]
    other = [c for c in checks if c.get("id") != REPLACED_CHECK]
    reasons = []
    if base.get("validator_sha256") != BASE_VALIDATOR_SHA256 or base.get("validator_version") != "0.1.0":
        reasons.append("base_validator_pin_mismatch")
    if len(matching) != 1 or not other or {c.get("id") for c in checks} != REQUIRED_CHECKS or len({c.get("id") for c in checks}) != len(checks):
        reasons.append("base_check_structure_mismatch")
    if len(matching) == 1 and matching[0].get("verdict") != "FAIL":
        reasons.append("base_wire_check_not_the_declared_false_FAIL")
    if any(c.get("verdict") != "PASS" for c in other):
        reasons.append("other_base_checks_not_all_PASS")
    for name in ("run.json", "events.jsonl"):
        if base.get("source_sha256", {}).get(name) != wire.get("source_sha256", {}).get(name):
            reasons.append("base_and_supplement_capture_mismatch")
    for base_name, wire_name in (("input_manifest", "input_manifest"), ("client_source", "actual_frozen_client")):
        if base.get("source_sha256", {}).get(base_name) != wire.get("source_sha256", {}).get(wire_name):
            reasons.append("base_and_supplement_" + base_name + "_mismatch")
    if wire.get("wire_verdict") != "PASS":
        reasons.append("supplement_wire_not_PASS")
    composed = "PASS" if not reasons else "FAIL" if any(c.get("verdict") == "FAIL" for c in other) or wire.get("wire_verdict") == "FAIL" else "INCONCLUSIVE"
    return {"schema_version": 1, "kind": "explicit_wire_contract_supplement_composition", "supplement_version": VERSION,
            "supplement_source_sha256": sha(__file__), "base_report_sha256": sha(base_report),
            "base_validator_sha256": BASE_VALIDATOR_SHA256, "base_audit_verdict_retained": base.get("audit_verdict"),
            "replaced_check_id_only": REPLACED_CHECK, "original_check_retained": matching,
            "all_other_base_checks_retained": other, "wire_supplement": wire,
            "composition_reasons": reasons, "composed_consistency_verdict": composed,
            "campaign_verdict": "INCONCLUSIVE", "correction": "Base checker added optional URL min_pixels/max_pixels absent from the actual frozen client. Only this reconstruction mismatch is replaced, without modifying the original checker/report or any data.",
            "scope": "Consistency correction, not scientific acceptance, model fitting, a new threshold or a change to candidate/workload. Warm remains unsupported and is never remapped."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run-dir", "input-manifest", "client-source", "base-report", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refuse existing supplement output")
    result = compose(args.base_report, audit_wire(args.run_dir, args.input_manifest, args.client_source))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps({"composed_consistency_verdict": result["composed_consistency_verdict"], "base_audit_verdict_retained": result["base_audit_verdict_retained"], "campaign_verdict": "INCONCLUSIVE"}))


if __name__ == "__main__":
    main()
