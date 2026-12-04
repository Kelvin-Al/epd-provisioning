"""Exact, independently approved import of closed common-only R2 evidence.

No scientific measurement or remote action. Original predictions and ready
bytes are preserved; approval is explicitly new and belongs to R3.
"""
import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import shutil

WORKLOADS = ("frontend_png_o8", "decoder_jpeg_o64")
KIND = "closed_common_only_resume_v1"
APPROVAL_KIND = "r3_common_resume_candidate_approval"
PROFILE_SECONDS = 1920
MANDATORY_SECONDS = PROFILE_SECONDS + 30 * 900 + 60


def load(path): return json.loads(Path(path).read_bytes())
def sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""): value.update(block)
    return value.hexdigest()
def encoded(value): return (json.dumps(value, indent=2, allow_nan=False) + "\n").encode()
def safe(root, label):
    if not isinstance(label, str) or "\\" in label or ":" in label or Path(label).is_absolute() or ".." in Path(label).parts:
        raise ValueError("Unsafe resume inventory path")
    path = (Path(root) / label).resolve()
    if not path.is_relative_to(Path(root).resolve()): raise ValueError("Resume inventory escapes root")
    return path
def epoch(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None: raise ValueError("Approval UTC offset required")
    return result.timestamp()


def inventory(root, scopes):
    result = {}
    for label in scopes:
        path = safe(root, label)
        if not path.exists(): raise ValueError("Required resume source missing: " + label)
        paths = [path] if path.is_file() else sorted(path.rglob("*"))
        if path.is_symlink() or any(p.is_symlink() for p in paths): raise ValueError("Resume evidence may not contain symlinks")
        for p in paths:
            if p.is_file(): result[p.relative_to(root).as_posix()] = {"sha256": sha(p), "bytes": p.stat().st_size}
    return result


def verify_files(root, rows):
    if not isinstance(rows, dict) or not rows: raise ValueError("Nonempty exact resume inventory required")
    for label, row in rows.items():
        p = safe(root, label)
        if not p.is_file() or p.is_symlink() or p.stat().st_size != row["bytes"] or sha(p) != row["sha256"]:
            raise ValueError("Resume source leaf changed: " + label)


def verify_code(root, digest):
    manifest = Path(root) / "freeze-manifest.json"
    if sha(manifest) != digest: raise ValueError("R2 code manifest identity differs")
    entries = load(manifest)["files"]
    rows = {x["path"]: {"sha256": x["sha256"], "bytes": x["bytes"]} for x in entries}
    if len(rows) != len(entries): raise ValueError("Duplicate R2 code leaf")
    verify_files(root, rows)
    actual = inventory(root, ["."])
    if set(actual) - set(rows) != {"freeze-manifest.json", "execution/frozen-identities.json"}:
        raise ValueError("Unexpected R2 code leaf set")
    return rows


def source_contract(source, code):
    source, code = Path(source).resolve(), Path(code).resolve()
    identity = load(source / "code-identity.json")
    verify_code(source / "code", identity["code_manifest_sha256"])
    state = load(source / "results/status.json")
    runtime_path = source / "qualification/preflight/runtime.json"
    source_runtime = load(runtime_path); source_allocation = load(source / "execution/allocation.json")
    if (source_runtime.get("audit_verdict") != "PASS" or source_runtime.get("code_manifest_sha256") != identity["code_manifest_sha256"]
            or source_runtime.get("environment_sha256") != sha(source / "qualification/preflight/environment.json")
            or str(source_allocation.get("job_id")) != str(state.get("allocation_id"))
            or source_allocation.get("runtime_qualification_sha256") != sha(runtime_path)
            or state.get("source_sha256", {}).get("runtime") != sha(runtime_path)):
        raise ValueError("Original allocation/code/runtime/environment source chain differs")
    expected = {f"results/profiles/{w}/common/{cell}" for w in WORKLOADS for cell in ("A", "B")}
    attempts = state.get("attempts")
    if (not isinstance(attempts, list) or len(attempts) != 4 or {a.get("deployment") for a in attempts} != expected
            or any(a.get("status") != "completed" or a.get("config_id") != "e1m1" for a in attempts)):
        raise ValueError("Resume requires the four unique completed common attempts only")
    if state.get("approved_freezes") or (source / "results/freezes/candidate-reviewed.json").exists():
        raise ValueError("This migration must preserve the unapproved R2 candidate history")
    if any((source / "results" / name).exists() for name in ("validation", "diagnostics", "all-methods-freeze.json", "empirical-index.json")):
        raise ValueError("Source already contains later scientific stages")
    for w in WORKLOADS:
        if (source / f"results/profiles/{w}/empirical").exists(): raise ValueError("Source already contains candidate probes")
        for cell in ("A", "B"):
            status = load(source / f"results/profiles/{w}/common/{cell}/status.json")
            if status.get("execution") != "completed" or any(status.get(k) is not True for k in
                    ("children_reaped", "allocated_gpus_idle", "ec_directory_removed", "metrics_collector_stopped")):
                raise ValueError("Imported common deployment cleanup incomplete")
    candidate = load(source / "results/candidate-freeze.json")
    ready = load(source / "results/freezes/candidate-ready.json")
    if (candidate.get("kind") != "common_only_candidate_freeze" or candidate.get("validation_outcome_access") is not False
            or candidate.get("empirical_candidate_probe_access") is not False): raise ValueError("Not a common-only frozen prediction")
    old_driver = sha(source / "code/harness/driver.py")
    if (ready.get("stage") != "candidate" or ready.get("artifact") != "results/candidate-freeze.json"
            or ready.get("artifact_sha256") != sha(source / "results/candidate-freeze.json")
            or ready.get("driver_sha256") != old_driver or ready.get("validation_started") is not False
            or state.get("source_sha256", {}).get("driver") != old_driver): raise ValueError("Original candidate ready/source binding differs")
    policy_sha = sha(code / "plan/campaign-policy.json")
    if ready.get("policy_sha256") != policy_sha or identity["policy_sha256"] != policy_sha:
        raise ValueError("Resume may not change the scientific policy")
    protected = ["plan/authority.json", "plan/campaign-policy.json", "harness/runtime_adapter.py", "harness/runtime_hook.py",
                 "harness/pool.py", "harness/qualification.py", "harness/client_v2.py", "harness/wire_v2.py", "harness/pd_profile.py",
                 "harness/ownership.py", "validator/selection_audit_v2.py", "predictor/predict.py", "predictor/reduce_common.py",
                 "predictor/reduce_empirical.py", "predictor/rules-v1.json", "input-identities/profile-schedules-manifest.json"]
    for name in protected:
        if sha(source / "code" / name) != sha(code / name): raise ValueError("Resume changed protected source: " + name)
    if candidate.get("source_program_sha256") != sha(code / "predictor/predict.py") or candidate.get("rule_sha256") != sha(code / "predictor/rules-v1.json"):
        raise ValueError("Forecast source or rules changed")
    prepared = source / "prepared-v2"
    if sha(prepared / "input-manifest.json") != identity["input_manifest_sha256"] or candidate.get("static_input_manifest_sha256") != identity["input_manifest_sha256"]:
        raise ValueError("Static input identity differs")
    if sha(prepared / "prepared-manifest.json") != candidate.get("complete_prepared_manifest_sha256"):
        raise ValueError("Complete input identity differs")
    for row in load(prepared / "prepared-manifest.json")["files"]:
        p = safe(prepared, row["path"])
        if sha(p) != row["sha256"]: raise ValueError("Prepared input leaf differs")
    index = load(source / "results/common-index.json")
    if candidate.get("common_index_sha256") != sha(source / "results/common-index.json") or index.get("kind") != "common_baseline_only_index":
        raise ValueError("Frozen common index differs")
    common = index.get("profiles", [])
    if len(common) != 2 or {p.get("workload_id") for p in common} != set(WORKLOADS): raise ValueError("Common source workload coverage differs")
    empirical = []
    for w in WORKLOADS:
        path = source / f"results/profiles/{w}/common/B/empirical-profile.json"
        doc = load(path)
        if doc.get("workload_id") != w or doc.get("config_id") != "e1m1" or doc.get("uses_heldout_images") is not False or doc.get("kind") != "calibration_open_goodput":
            raise ValueError("Imported empirical seed is not the common baseline")
        empirical.append({"workload_id": w, "config_id": "e1m1", "file": path.relative_to(source).as_posix(), "sha256": sha(path)})
    for p in common:
        if sha(safe(source, p["file"])) != p["sha256"]: raise ValueError("Common profile hash differs")
    return identity, state, candidate, ready, common, empirical


def prepare(source, code, archive_sha256):
    source, code = Path(source).resolve(), Path(code).resolve()
    if len(archive_sha256) != 64 or any(c not in "0123456789abcdef" for c in archive_sha256): raise ValueError("Exact archive SHA required")
    identity, state, candidate, ready, common, empirical = source_contract(source, code)
    scopes = ["code", "prepared-v2", "results", "qualification", "execution", "code-identity.json"]
    files = inventory(source, scopes)
    imported = ["results/common-index.json", "results/candidate-freeze.json", "results/freezes/candidate-ready.json"]
    imported += [f"results/profiles/{w}/common" for w in WORKLOADS]
    return {"schema_version": 1, "kind": KIND, "scientific_campaign_verdict": "INCONCLUSIVE", "source_allocation_id": str(state["allocation_id"]),
            "source_archive_sha256": archive_sha256, "source_inventory_scopes": scopes, "source_files": files,
            "import_files": inventory(source, imported), "source_code_manifest_sha256": identity["code_manifest_sha256"],
            "source_driver_sha256": ready["driver_sha256"], "r3_driver_sha256": sha(code / "harness/driver.py"),
            "resume_helper_sha256": sha(code / "harness/resume.py"), "policy_sha256": ready["policy_sha256"],
            "static_input_manifest_sha256": candidate["static_input_manifest_sha256"],
            "complete_prepared_manifest_sha256": candidate["complete_prepared_manifest_sha256"],
            "candidate_sha256": sha(source / "results/candidate-freeze.json"), "candidate_ready_sha256": sha(source / "results/freezes/candidate-ready.json"),
            "common_entries": common, "empirical_seed_entries": empirical, "remaining_profile_cap_seconds": PROFILE_SECONDS,
            "remaining_mandatory_seconds": MANDATORY_SECONDS, "original_candidate_approval_issued": False,
            "validation_outcome_access": False, "new_approval_required_before_allocation": True,
            "cross_allocation_limits": "Calibration and validation use different allocations; same model/runtime/class and32 logical2+30 policy must be freshly qualified; logical/device IDs may differ. No independent-hardware replication claim."}


def verify(source, code, manifest_path, manifest_sha, approval_path, approval_sha, allocation_start=None):
    if sha(manifest_path) != manifest_sha or sha(approval_path) != approval_sha: raise ValueError("Resume manifest/approval identity differs")
    m, a = load(manifest_path), load(approval_path)
    if (m.get("kind") != KIND or m.get("validation_outcome_access") is not False or m.get("original_candidate_approval_issued") is not False
            or m.get("remaining_profile_cap_seconds") != PROFILE_SECONDS or m.get("remaining_mandatory_seconds") != MANDATORY_SECONDS):
        raise ValueError("Unsupported resume scope")
    if m.get("r3_driver_sha256") != sha(Path(code) / "harness/driver.py") or m.get("resume_helper_sha256") != sha(__file__):
        raise ValueError("Resumed implementation identity differs")
    if (a.get("kind") != APPROVAL_KIND or a.get("audit_verdict") != "PASS" or a.get("resume_manifest_sha256") != manifest_sha
            or a.get("ready_sha256") != m["candidate_ready_sha256"] or a.get("artifact_sha256") != m["candidate_sha256"]
            or a.get("resumed_driver_sha256") != m["r3_driver_sha256"] or a.get("source_driver_sha256") != m["source_driver_sha256"]
            or a.get("source_allocation_id") != m["source_allocation_id"] or a.get("approved_before_empirical") is not True
            or a.get("approved_before_allocation") is not True): raise ValueError("Exact prospective R3 migration approval missing")
    approved = epoch(a["approved_utc"])
    if allocation_start is not None and approved >= epoch(allocation_start): raise ValueError("Migration was not approved before this allocation")
    minimum = a.get("prior_reserved_gpu_hours_minimum")
    old_state = load(Path(source) / "results/status.json")
    old_prior = load(Path(source) / "execution/prior-ledger.json")["charged_reserved_gpu_hours"]
    recorded_elapsed = (old_state["finished_mono_ns"] - old_state["started_mono_ns"]) / 1e9
    if type(minimum) not in (int, float) or not math.isfinite(minimum) or minimum < old_prior + max(0, recorded_elapsed) * 4 / 3600:
        raise ValueError("Resume approval does not debit the completed source allocation and its prior charges")
    if inventory(source, m["source_inventory_scopes"]) != m["source_files"]: raise ValueError("Closed source capture leaf set changed")
    verify_files(source, m["source_files"])
    expected = prepare(source, code, m["source_archive_sha256"])
    if expected != m: raise ValueError("Resume manifest does not describe the exact closed source")
    return m, a


def fresh_environment(controller, source):
    old_runtime = load(source / "qualification/preflight/runtime.json")
    old = load(source / "qualification/preflight/environment.json")
    fresh = load(Path(controller.args.runtime_qualification).parent / "environment.json")
    for name in ("model_manifest", "source_manifest", "torch", "vllm", "cuda_runtime", "model_repository", "model_revision"):
        if old.get(name) != fresh.get(name): raise ValueError("Cross-allocation environment differs: " + name)
    if (old_runtime.get("audit_verdict") != "PASS" or controller.runtime.get("audit_verdict") != "PASS"
            or old_runtime.get("sif_sha256") != controller.runtime.get("sif_sha256")
            or old_runtime.get("runtime_manifest_sha256") != controller.runtime.get("runtime_manifest_sha256")):
        raise ValueError("Cross-allocation SIF/runtime patch identity differs")
    for record in (old, fresh):
        if record.get("gpu_count") != 4 or record.get("cpu_affinity_count") != 32 or len(record.get("gpus", [])) != 4 or any("H800" not in gpu["name"] for gpu in record["gpus"]):
            raise ValueError("Cross-allocation hardware class differs")
    policy = controller.cpu
    if (len(set(policy["allocated_logical_ids"])) != 32 or len(set(policy["client_logical_ids"])) != 2 or len(set(policy["server_logical_ids"])) != 30
            or set(policy["client_logical_ids"]) & set(policy["server_logical_ids"])
            or set(policy["allocated_logical_ids"]) != set(policy["client_logical_ids"]) | set(policy["server_logical_ids"])):
        raise ValueError("Fresh32 logical2+30 partition differs")


def install(controller):
    args = controller.args; root = controller.root; code = controller.code
    source = Path(args.resume_source_root).resolve()
    if source != root / "resume-source" or controller.output != root / "results" or controller.prepared != root / "prepared-v2":
        raise ValueError("Resume requires fixed task-owned results/prepared/source layout")
    manifest, approval = verify(source, code, args.resume_manifest, args.resume_manifest_sha256, args.resume_approval,
                                args.resume_approval_sha256, load(args.allocation)["start_utc"])
    fresh_environment(controller, source)
    charged = load(args.prior_ledger)["charged_reserved_gpu_hours"]
    if charged < approval["prior_reserved_gpu_hours_minimum"]:
        raise ValueError("Fresh allocation ledger would reset previous resource charges")
    if sha(controller.prepared / "prepared-manifest.json") != manifest["complete_prepared_manifest_sha256"]:
        raise ValueError("Fresh allocation prepared inputs differ from imported freeze")
    for label, row in manifest["import_files"].items():
        target = safe(root, label); target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists(): raise ValueError("Resume may not overwrite any existing imported artifact")
        with target.open("xb") as output, safe(source, label).open("rb") as original: shutil.copyfileobj(original, output)
        if sha(target) != row["sha256"]: raise ValueError("Imported bytes differ")
    provenance = controller.output / "resume-provenance"; provenance.mkdir(exist_ok=False)
    for name, original in (("migration.json", args.resume_manifest), ("migration-approved.json", args.resume_approval),
                           ("source-status.json", source / "results/status.json"), ("source-code-identity.json", source / "code-identity.json")):
        shutil.copyfile(original, provenance / name)
    token = controller.output / "freezes/candidate-reviewed.json"
    shutil.copyfile(args.resume_approval, token)  # new R3 approval; never written to original R2 capture
    ready = controller.output / "freezes/candidate-ready.json"
    candidate = controller.output / "candidate-freeze.json"
    controller.common = manifest["common_entries"]; controller.empirical = manifest["empirical_seed_entries"]
    controller.frozen_prepared_sha256 = manifest["complete_prepared_manifest_sha256"]
    controller.frozen_artifacts.update({candidate: manifest["candidate_sha256"], ready: manifest["candidate_ready_sha256"],
                                       token: args.resume_approval_sha256, Path(args.resume_manifest): args.resume_manifest_sha256})
    controller.state["approved_freezes"] = [{"stage": "candidate", "ready_sha256": manifest["candidate_ready_sha256"],
        "token_sha256": args.resume_approval_sha256, "artifact_sha256": manifest["candidate_sha256"], "approval_context": "r3_migrated_common_only",
        "source_allocation_id": manifest["source_allocation_id"], "resume_manifest_sha256": args.resume_manifest_sha256}]
    controller.state["resume"] = {"manifest_sha256": args.resume_manifest_sha256, "approval_sha256": args.resume_approval_sha256,
        "source_allocation_id": manifest["source_allocation_id"], "fresh_allocation_id": args.allocation_id,
        "source_common_attempts_imported": 4, "source_costs_recharged": False, "original_R2_approval_issued": False,
        "prior_charged_gpu_hours": charged,
        "forecast_public_commit": approval.get("forecast_public_commit"),
        "remaining_profile_cap_seconds": PROFILE_SECONDS, "source_driver_sha256": manifest["source_driver_sha256"],
        "cross_allocation_limits": manifest["cross_allocation_limits"]}
    controller.save()
    return candidate


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True); parser.add_argument("--code-root", type=Path, required=True)
    parser.add_argument("--source-archive-sha256", required=True); parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if len(args.source_archive_sha256) != 64 or any(c not in "0123456789abcdef" for c in args.source_archive_sha256): raise ValueError("Exact source archive SHA required")
    result = prepare(args.source_root, args.code_root, args.source_archive_sha256)
    with args.output.open("xb") as stream: stream.write(encoded(result))
    print(json.dumps({"resume_manifest_sha256": sha(args.output), "source_files": len(result["source_files"]), "import_files": len(result["import_files"])}))
