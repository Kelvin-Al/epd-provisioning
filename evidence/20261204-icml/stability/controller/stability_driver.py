"""Post-planned single-arm duration extension after all planned attempts."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import sys
import time
from types import SimpleNamespace

sys.dont_write_bytecode = True

VERSION = "1.0.0"
OLD_CONTROLLER_SHA256 = "67bc69b06c52e9da63165c4d3330c4b0bf7eeb5f423ae8eb49447151348a6686"
SOURCE_ALLOCATION = "845063"
SEED = 8120401
ARRIVAL_SECONDS = 1200
PRIMARY = [60, 1140]
RATE = 24.95
KV_BYTES = 1073741824
CHUNK = 512
CONTEXT = 8192
WHOLE_ARM_SECONDS = 600 + ARRIVAL_SECONDS + 180 + 60
TERMINAL = {"completed", "failed", "interrupted"}
P2_LABEL = re.compile(r"p2-pair-([12])-seed-([0-9]+)-([12])e")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def read(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def load_old(path):
    if digest(path) != OLD_CONTROLLER_SHA256:
        raise ValueError("Only the unchanged frozen 67bc controller may supply helpers")
    spec = importlib.util.spec_from_file_location("frozen_followup_67bc", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_paths(args):
    root = args.root.resolve(strict=True)
    for key in ("code", "old_bundle", "old_prepared", "bundle", "prepared", "runtime_manifest", "output"):
        if not getattr(args, key).resolve().is_relative_to(root):
            raise ValueError("Task-owned path escaped the campaign root: " + key)
    if args.output.resolve() != root / "results-stability":
        raise ValueError("New writes must target only results-stability")


def verify_inputs(args):
    if digest(args.bundle / "EXECUTE") != args.expected_token_sha256:
        raise ValueError("New authorization token differs from its independently pinned digest")
    token = read(args.bundle / "EXECUTE")
    if token.get("source_allocation") != SOURCE_ALLOCATION or token.get("post_planned") is not True or token.get("freeze_commit") != args.expected_freeze_commit or not re.fullmatch(r"[0-9a-f]{40,64}", args.expected_freeze_commit):
        raise ValueError("New authorization does not bind the declared post-planned scope")
    bindings = {
        "code_manifest_sha256": args.bundle / "code-manifest.json",
        "prepared_manifest_sha256": args.prepared / "prepared-manifest.json",
        "old_execute_token_sha256": args.old_bundle / "EXECUTE",
        "old_controller_sha256": args.old_bundle / "controller.py",
        "protocol_sha256": args.code / "plan/protocol.json",
        "runtime_leaf_manifest_sha256": args.runtime_manifest,
    }
    for key, path in bindings.items():
        if token.get(key) != digest(path):
            raise ValueError("New token binding mismatch: " + key)
    if token["old_controller_sha256"] != OLD_CONTROLLER_SHA256 or token["old_execute_token_sha256"] != args.old_expected_token_sha256 or token.get("old_freeze_commit") != args.old_expected_freeze_commit:
        raise ValueError("Original frozen followup token/source identity changed")
    old = load_old(args.old_bundle / "controller.py")
    old_args = SimpleNamespace(root=args.root, code=args.code, source=args.source,
        bundle=args.old_bundle, prepared=args.old_prepared, runtime_manifest=args.runtime_manifest,
        output=args.root / "results-followup", expected_token_sha256=args.old_expected_token_sha256,
        expected_freeze_commit=args.old_expected_freeze_commit)
    old.verify_task_paths(old_args)
    old_token, old_verification = old.verify_inputs(old_args)
    if token.get("container_sha256") != old_token["container_sha256"]:
        raise ValueError("Stability must use the same observed SIF identity")
    verification = {"old_followup": old_verification,
        "new_code": old.verify_files(args.bundle / "code-manifest.json", args.bundle),
        "new_prepared": old.verify_files(args.prepared / "prepared-manifest.json", args.prepared)}
    return old, token, old_token, verification


def prerequisites(old, original, followup, protocol, old_token, current_allocation, original_digest, source_terminal_marker_matches):
    reasons = []
    if source_terminal_marker_matches is not True:
        reasons.append("original_campaign_terminal_marker_missing_or_mismatched")
    if followup.get("phase") != "finished" or followup.get("stopped") is not False or followup.get("final_cleanup_verified") is not True or followup.get("error_category") or followup.get("cleanup_error_category") or followup.get("process_discovery_incomplete"):
        reasons.append("old_followup_not_normally_finished_with_verified_cleanup")
    if followup.get("controller_sha256") != OLD_CONTROLLER_SHA256 or followup.get("allocation") != current_allocation or followup.get("source_allocation") != SOURCE_ALLOCATION or followup.get("token") != old_token or followup.get("original_status_sha256") != original_digest:
        reasons.append("old_followup_same_allocation_source_or_status_binding")
    primary = protocol["long_cold_serving"]
    try:
        original_slots = old.original_attempts(original, primary)
        new_slots = old.original_attempts(followup, primary)
        slots = {key: original_slots[key] + new_slots[key] for key in original_slots}
        primary_count = sum(len(rows) for rows in slots.values())
        primary_ok = old.primary_complete(slots) and len(slots) == 12
    except (KeyError, ValueError, TypeError, AttributeError):
        primary_ok, primary_count = False, None
    if not primary_ok or followup.get("primary_all_twelve_actual_attempts_terminal") is not True:
        reasons.append("twelve_unique_actual_primary_terminal_attempts_required")
    sensitivity = protocol["optional_configuration_sensitivity"]
    p2_slots = {(seed, encoder): [] for seed in sensitivity["seeds"] for encoder in (1, 2)}
    records = followup.get("attempts")
    if not isinstance(records, list):
        reasons.append("missing_followup_attempt_records")
        records = []
    for record in records:
        if not isinstance(record, dict):
            reasons.append("malformed_followup_attempt")
            continue
        label = record.get("label", "")
        if not isinstance(label, str):
            reasons.append("malformed_followup_attempt_label")
            continue
        if not label.startswith("p2-"):
            continue
        match = P2_LABEL.fullmatch(label)
        if match is None:
            reasons.append("unknown_sensitivity_attempt_label")
            continue
        pair_index, seed, encoder = map(int, match.groups())
        if (seed, encoder) not in p2_slots or sensitivity["seeds"].index(seed) + 1 != pair_index or record.get("phase") != "p2" or record.get("encoders") != encoder or record.get("pd") != 4 - encoder:
            reasons.append("sensitivity_attempt_identity_mismatch")
            continue
        p2_slots[(seed, encoder)].append(record)
    sensitivity_ok = len(p2_slots) == 4 and all(len(rows) == 1 and rows[0].get("execution") in TERMINAL for rows in p2_slots.values())
    if not sensitivity_ok:
        reasons.append("four_unique_actual_sensitivity_terminal_attempts_required")
    return {"eligible": not reasons, "reasons": sorted(set(reasons)),
        "actual_primary_attempt_records": primary_count,
        "actual_sensitivity_attempt_records": sum(len(rows) for rows in p2_slots.values()),
        "count_policy": "Actual records only, regardless of success or failure. Missing/skipped/duplicate slots do not satisfy the gate."}


def validate_plan(plan, manifest, protocol, source_manifest):
    if plan.get("post_planned") is not True or plan.get("source_protocol_sha256") != source_manifest:
        raise ValueError("Stability plan must disclose its post-planned timing and bind the original protocol")
    required = {"seed": SEED, "encoders": 2, "pd": 2, "pd_kv_cache_bytes": KV_BYTES,
        "pd_chunk_tokens": CHUNK, "max_model_len": CONTEXT, "duration_s": ARRIVAL_SECONDS,
        "primary_interval_offsets_seconds": PRIMARY, "rate_rps": RATE}
    if any(plan.get(key) != value for key, value in required.items()):
        raise ValueError("Post-planned configuration differs from the separately frozen single arm")
    requirements = plan.get("scheduling_requirements", {})
    if requirements.get("require_P1_actual_attempt_count") != 12 or requirements.get("require_P2_actual_attempt_count") != 4:
        raise ValueError("Post-planned disclosure must retain all twelve primary and four sensitivity attempts")
    if manifest.get("seed") != SEED or manifest.get("duration_s") != ARRIVAL_SECONDS or manifest.get("primary_start_s") != PRIMARY[0] or manifest.get("primary_end_s") != PRIMARY[1] or manifest.get("rate_rps") != RATE or manifest.get("model_revision") != protocol["model"]["snapshot_revision"]:
        raise ValueError("Stability manifest differs from the separately declared inputs")


def budget_fits(now, deadline, dispatch_end):
    return now + WHOLE_ARM_SECONDS + 60 <= deadline and now + 600 + ARRIVAL_SECONDS <= dispatch_end


def verify_checkpoint(old, expected, hf_home):
    repository, revision = expected["model_repository"], expected["model_revision"]
    if not isinstance(repository, str) or not isinstance(revision, str) or "/" in revision or ".." in revision:
        raise ValueError("Invalid frozen checkpoint identity")
    snapshot = Path(hf_home) / "hub" / ("models--" + repository.replace("/", "--")) / "snapshots" / revision
    rows = expected.get("model_manifest")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Frozen checkpoint byte manifest is missing")
    present = {path.relative_to(snapshot).as_posix() for path in snapshot.rglob("*") if path.is_file()}
    if present != {row["path"] for row in rows} or len(present) != len(rows):
        raise ValueError("Checkpoint snapshot file set changed")
    for row in rows:
        # HuggingFace snapshots intentionally use leaf symlinks into blobs.
        path = old.relative(snapshot, row["path"], allow_leaf_symlink=True)
        if digest(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
            raise ValueError("Frozen checkpoint bytes changed")
    return {"files_verified": len(rows), "model_revision": revision,
        "manifest_identity": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()}


def command(args, protocol):
    label = "p3-exploratory-seed-8120401-2e"
    output = args.output / label
    if output.exists():
        raise ValueError("Refuse to overwrite any stability arm attempt")
    runtime = read(args.root / "private-runtime.json")
    argv = [sys.executable, str(args.code / "harness/service_pool.py"), "--source", str(args.source),
        "--client-script", str(args.code / "harness/prospective_serving/benchmark.py"),
        "--manifest", str(args.prepared / f"seed-{SEED}/manifest.json"), "--image-root", runtime["cohort_root"],
        "--output", str(output), "--model", protocol["model"]["repository"],
        "--revision", protocol["model"]["snapshot_revision"], "--encoders", "2", "--pd", "2",
        "--kv-bytes", str(KV_BYTES), "--chunk", str(CHUNK), "--max-model-len", str(CONTEXT),
        "--startup-timeout", "300", "--port", "34025"]
    return label, argv


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "code", "source", "old-bundle", "old-prepared", "bundle", "prepared", "runtime-manifest", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("expected-token-sha256", "expected-freeze-commit", "old-expected-token-sha256", "old-expected-freeze-commit"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    verify_paths(args)
    old, token, old_token, verification = verify_inputs(args)
    protocol = read(args.code / "plan/protocol.json")
    plan, manifest = read(args.prepared / "plan.json"), read(args.prepared / f"seed-{SEED}/manifest.json")
    validate_plan(plan, manifest, protocol, digest(args.code / "plan/protocol.json"))
    primary_manifest = read(args.root / "prepared/serving/seed-4120401/manifest.json")
    for key in ("generation", "entities_sha256", "runtime_revision", "model_revision", "reference_slo"):
        if manifest.get(key) != primary_manifest.get(key):
            raise ValueError("Stability must inherit the original generation/entity/runtime/reference identity")
    original_path, followup_path = args.root / "results/status.json", args.root / "results-followup/status.json"
    original, followup = read(original_path), read(followup_path)
    terminal_marker = args.root / "CAMPAIGN_FINISHED"
    marker_matches = terminal_marker.is_file() and bool(original.get("finished_utc")) and terminal_marker.read_text().strip() == original["finished_utc"]
    gate = prerequisites(old, original, followup, protocol, old_token, os.environ["SLURM_JOB_ID"], digest(original_path), marker_matches)
    if args.output.exists():
        raise ValueError("Refuse to overwrite stability results")
    args.output.mkdir(parents=True)
    devices = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    if len(devices.split(",")) != 4 or any(not item for item in devices.split(",")):
        raise ValueError("Require four explicit allocated device identities")
    deadline = min(old.HARD_STOP, int(os.environ["SLURM_JOB_END_TIME"]))
    state = {"driver_version": VERSION, "driver_sha256": digest(Path(__file__)), "phase": "preflight",
        "allocation": os.environ["SLURM_JOB_ID"], "source_allocation": SOURCE_ALLOCATION,
        "old_controller_sha256": OLD_CONTROLLER_SHA256, "token": token, "verification": verification,
        "original_status_sha256": digest(original_path), "followup_status_sha256": digest(followup_path),
        "original_terminal_marker_sha256": digest(terminal_marker) if terminal_marker.is_file() else None,
        "post_planned": True, "prerequisites": gate, "attempts": [], "stopped": False,
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "scientific_scope": "Exploratory duration observation added after P0 and the first 1E/3PD arm were seen. Configuration selected from the old frozen recommendation, not new-result optimization. No replacement for primary pairs/P2, paired inference, answer-quality or general long-horizon SLO claim."}
    executor = old.Executor(args.output, state, deadline, devices)
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, executor.signal)
    executor.save()
    try:
        old.gpu_idle(devices)
        if not gate["eligible"]:
            state["phase"] = "not_run_prerequisites"
            return 0
        # Same allocation/container: use the freshly verified original qualification,
        # with current dependency identity and exact overlay/source rechecks above.
        versions = {name: importlib.metadata.version(name) for name in read(args.root / "prepared/dependency-versions.json")}
        expected_environment = read(args.code / "qualification/environment.json")
        old.verify_qualification(read(args.root / "results-followup/environment.json"),
            expected_environment, versions,
            read(args.root / "prepared/dependency-versions.json"))
        state["checkpoint_reverification"] = verify_checkpoint(old, expected_environment, os.environ["HF_HOME"])
        if executor.stop or not budget_fits(time.time(), deadline, old.DISPATCH_END):
            state["phase"] = "not_run_full_arm_budget"
            return 0
        label, argv = command(args, protocol)
        environment = dict(os.environ)
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONPATH"] = str(args.root / "runtime/serving") + os.pathsep + environment.get("PYTHONPATH", "")
        state["phase"] = "exploratory_stability"
        executor.save()
        rc, _ = executor.execute(label, argv, environment, WHOLE_ARM_SECONDS,
            {"phase": "p3_exploratory", "seed": SEED, "encoders": 2, "pd": 2})
        state["phase"] = "finished" if rc == 0 else "attempt_failed"
        return rc
    except BaseException as error:
        state["phase"] = "stopped_or_failed"
        state["error_category"] = type(error).__name__
        raise
    finally:
        try:
            executor.cleanup()
            state["final_cleanup_verified"] = True
        except BaseException as error:
            state["phase"] = "cleanup_failed"
            state["final_cleanup_verified"] = False
            state["cleanup_error_category"] = type(error).__name__
            raise
        finally:
            state["finished_utc"] = datetime.now(timezone.utc).isoformat()
            executor.save()


if __name__ == "__main__":
    raise SystemExit(main())
