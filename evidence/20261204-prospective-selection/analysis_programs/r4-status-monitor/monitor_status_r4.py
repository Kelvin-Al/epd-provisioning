"""Read-only independent R4 status polling through the existing owner-managed bridge.

Default once. Only this helper's explicit invocation contacts the bridge; import
and tests do not read transport configuration or open any connection.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

R4_JOB = None
JOB_IDS = [849300, 849407, 850989]
TERMINAL = {"COMPLETED", "CANCELLED", "FAILED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "PREEMPTED", "BOOT_FAIL", "DEADLINE", "REVOKED"}
STATUS_FILES = ("execution/allocation.json", "qualification/preflight/runtime.json", "results-decoder-r4/status.json", "execution/container-finished.json", "execution/host-finished.json")
INFO_KEYS = {"audit_verdict", "execution", "phase", "source_qualification_passed", "job_id", "start_utc", "end_utc", "review_deadline_utc", "freeze_ready_file", "error_category", "postflight_audit_verdict", "postflight_exception_category", "container_returncode", "stop_reason", "snapshot"}
LEDGER_KEYS = {"authority", "grant_reserved_gpu_hours_cap", "reserved_gpu_hours_total", "remaining_reserved_gpu_hours", "maximum_simultaneous_allocated_gpus", "all_known_allocations_terminal"}
JOB_KEYS = {"job_id", "state", "elapsed_seconds", "charged_seconds", "gpu_count", "reserved_gpu_hours", "start_utc", "end_utc"}


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def finite(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def clean_text(value):
    # The existing bridge cleans identities first. Do not retain unexpected
    # local/remote absolute paths or arbitrary large text in this status layer.
    if not isinstance(value, str) or len(value) > 300 or any(token in value for token in ("/scratch/", "/home/", "C:\\", "C:/", "@")):
        return None
    return value


def scalar(value):
    if isinstance(value, str):
        return clean_text(value)
    if type(value) is float and not math.isfinite(value):
        return None
    return value if value is None or type(value) in (bool, int, float) else None


def sanitize(raw):
    if not isinstance(raw, dict):
        raise ValueError("Status must be a JSON object")
    out = {}
    for key in ("new_task_job_registry_exists", "active_attempt"):
        if key in raw:
            out[key] = scalar(raw[key])
    if isinstance(raw.get("ledger"), dict):
        out["ledger"] = {k: scalar(v) for k, v in raw["ledger"].items() if k in LEDGER_KEYS}
    if isinstance(raw.get("jobs"), list):
        out["jobs"] = [{k: scalar(v) for k, v in row.items() if k in JOB_KEYS} for row in raw["jobs"] if isinstance(row, dict)]
    for key in STATUS_FILES:
        if not isinstance(raw.get(key), dict):
            continue
        row = raw[key]
        out[key] = {k: scalar(v) for k, v in row.items() if k in INFO_KEYS}
        if isinstance(row.get("attempts"), list):
            out[key]["attempts"] = [{k: scalar(v) for k, v in a.items() if k in {"deployment", "status", "error_category", "cap_seconds"}} for a in row["attempts"] if isinstance(a, dict)]
    # queue output is redundant to authoritative accounting and can contain
    # site-specific free text; it is deliberately never copied or printed.
    if "accounting_exception" in raw:
        out["accounting_exception"] = "accounting_unavailable"
    return out


def identity_valid(status):
    jobs = status.get("jobs", [])
    if status.get("active_attempt") != "attempts/r4" or not isinstance(jobs, list) or len(jobs) != 4:
        return False
    if any(type(row.get("job_id")) is not int for row in jobs) or sorted(row["job_id"] for row in jobs) != JOB_IDS:
        return False
    allocation = status.get("execution/allocation.json", {})
    return not allocation or str(allocation.get("job_id")) == str(R4_JOB)


def accounting_valid(status):
    ledger, jobs = status.get("ledger", {}), status.get("jobs", [])
    if not isinstance(ledger, dict) or not isinstance(jobs, list):
        return False
    if not identity_valid(status) or ledger.get("authority") != "sacct":
        return False
    used, remaining = ledger.get("reserved_gpu_hours_total"), ledger.get("remaining_reserved_gpu_hours")
    if ledger.get("grant_reserved_gpu_hours_cap") != 40 or not finite(used) or not finite(remaining) or abs(used + remaining - 40) > 1e-8:
        return False
    if len(jobs) != 4 or any(type(j.get("job_id")) is not int for j in jobs) or sorted(j["job_id"] for j in jobs) != JOB_IDS:
        return False
    if any(not finite(j.get("reserved_gpu_hours")) or j.get("gpu_count") not in (0, 4) for j in jobs):
        return False
    allocation = status.get("execution/allocation.json", {})
    if allocation and str(allocation.get("job_id")) != str(R4_JOB):
        return False
    for row in jobs:
        if row["job_id"] == R4_JOB:
            continue
        if row.get("state") not in TERMINAL or row.get("gpu_count") != 4:
            return False
        elapsed, charged = row.get("elapsed_seconds"), row.get("charged_seconds")
        if type(elapsed) is not int or elapsed < 0 or not finite(charged):
            return False
        try:
            start, end = (datetime.fromisoformat(row[k].replace("Z", "+00:00")) for k in ("start_utc", "end_utc"))
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            if end.tzinfo is None:
                end = end.replace(tzinfo=timezone.utc)
            duration = (end - start).total_seconds()
        except (ValueError, TypeError, KeyError, AttributeError):
            return False
        if duration < 0 or abs(charged - max(elapsed, duration, 1)) > 1e-6:
            return False
        if charged < {849300: 231, 849407: 2004}.get(row["job_id"], 1):
            return False
        if abs(row["reserved_gpu_hours"] - charged * 4 / 3600) > 1e-8:
            return False
    return abs(sum(j["reserved_gpu_hours"] for j in jobs) - used) <= 1e-8


def progress_counts(status):
    attempts = status.get("results-decoder-r4/status.json", {}).get("attempts", [])
    counts = {"observed_attempts": len(attempts), "completed": 0, "running": 0, "failed": 0,
              "empirical_completed": 0, "off_completed": 0, "on_completed": 0}
    for row in attempts:
        state = row.get("status")
        if state in ("completed", "running", "failed"):
            counts[state] += 1
        parts = (row.get("deployment") or "").replace("\\", "/").split("/")
        if state == "completed":
            if "off" in parts:
                counts["off_completed"] += 1
            elif "on" in parts:
                counts["on_completed"] += 1
            elif "empirical" in parts:
                counts["empirical_completed"] += 1
    return counts


def compact(status, error=None):
    allocation = status.get("execution/allocation.json", {})
    runtime = status.get("qualification/preflight/runtime.json", {})
    scientific = status.get("results-decoder-r4/status.json", {})
    jobs = {r.get("job_id"): r for r in status.get("jobs", [])}
    current = jobs.get(R4_JOB, {})
    valid = accounting_valid(status)
    phase = scientific.get("phase")
    if phase is None:
        phase = "qualification_pending" if allocation and allocation.get("source_qualification_passed") is not True else "unknown"
    return {"job": allocation.get("job_id", R4_JOB if current else None), "state": current.get("state", "UNKNOWN"),
            "qualification": runtime.get("audit_verdict", "PENDING" if allocation.get("source_qualification_passed") is not True else "UNKNOWN"),
            "phase": phase, "counts": progress_counts(status),
            "used_GPUh": status.get("ledger", {}).get("reserved_gpu_hours_total") if valid else None,
            "remaining_GPUh": status.get("ledger", {}).get("remaining_reserved_gpu_hours") if valid else None,
            "review_deadline_utc": scientific.get("review_deadline_utc"), "scheduler_end_utc": allocation.get("end_utc"),
            "error": error}


def stop_reason(status):
    if not identity_valid(status):
        return None
    phase = status.get("results-decoder-r4/status.json", {}).get("phase")
    current = next((r for r in status.get("jobs", []) if r.get("job_id") == R4_JOB), {})
    if current.get("state", "").split(" ")[0] in TERMINAL:
        return "allocation_terminal"
    if phase in ("awaiting_all-methods_review", "awaiting_all_methods_review"):
        return "awaiting_all-methods_review"
    final = status.get("execution/container-finished.json", {})
    scientific = status.get("results-decoder-r4/status.json", {})
    final_exists = bool(final) and "snapshot" not in final
    if final_exists and (scientific.get("execution") in ("completed", "failed", "stopped") or phase in ("finished", "stopped") or status.get("execution/host-finished.json", {}).get("stop_reason")):
        return "container_final"
    return None


def merged_handoff(existing, record, snapshot_relative):
    out = copy.deepcopy(existing)
    status = record["status"]
    if status and not identity_valid(status):
        status = {}
    summary = compact(status, record.get("error"))
    out.update(last_status_capture_utc=record["captured_utc"], last_status_snapshot=snapshot_relative,
               last_status_monitor_error=record.get("error"), last_status_accounting_valid=accounting_valid(status))
    if status:
        out.update(active_phase=summary["phase"], phase=summary["phase"], active_counts=summary["counts"],
                   active_review_deadline_utc=summary["review_deadline_utc"], current_job_status=summary["state"])
        if status.get("active_attempt") is not None:
            out["active_attempt_relative_root"] = status["active_attempt"]
        allocation = status.get("execution/allocation.json", {})
        for source, target in (("job_id", "active_job"), ("start_utc", "active_start_utc"), ("end_utc", "active_scheduler_end_utc")):
            if allocation.get(source) is not None:
                out[target] = allocation[source]
    if accounting_valid(status):
        out.update(known_new_gpu_jobs=sorted(j["job_id"] for j in status["jobs"]),
                   cumulative_new_reserved_gpu_hours=summary["used_GPUh"], current_total_gpu_hours=summary["used_GPUh"],
                   remaining_new_reserved_gpu_hours=summary["remaining_GPUh"], last_verified_resource_ledger=copy.deepcopy(status["ledger"]),
                   last_verified_resource_jobs=copy.deepcopy(status["jobs"]))
    return out


def update_handoff(path, record, snapshot_relative):
    # Re-read/merge if another owner update races the initial read. Grant and
    # frozen/provenance fields are never selected for modification.
    for _ in range(3):
        before = path.read_bytes()
        existing = json.loads(before)
        if not isinstance(existing, dict):
            raise ValueError("Existing handoff must remain a JSON object")
        updated = merged_handoff(existing, record, snapshot_relative)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            json.dump(updated, stream, indent=2, allow_nan=False); stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
            temporary = Path(stream.name)
        if hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(before).digest():
            temporary.unlink()
            continue
        os.replace(temporary, path)
        return
    raise RuntimeError("Concurrent handoff owner update; original state retained")


def capture(root, python, timeout=60, runner=subprocess.run):
    now = utc_now()
    command = [str(python), "-B", str(root / "persistent_remote.py"), "--script", str(root / "private/status-r4.sh"), "--timeout", "60"]
    error, status = None, {}
    try:
        result = runner(command, capture_output=True, timeout=min(60, timeout), check=False)
        if result.returncode:
            error = "status_helper_nonzero"
        else:
            output = result.stdout.decode("utf-8-sig") if isinstance(result.stdout, bytes) else result.stdout
            status = sanitize(json.loads(output))
            if not identity_valid(status):
                status, error = {}, "status_identity_mismatch"
    except subprocess.TimeoutExpired:
        error = "status_transport_timeout"
    except (ValueError, UnicodeError, TypeError):
        error = "status_JSON_invalid"
    except OSError:
        error = "status_transport_unavailable"
    return {"schema_version": 1, "captured_utc": now, "completed_utc": utc_now(), "status": status, "error": error,
            "accounting_valid": accounting_valid(status), "stop_reason": stop_reason(status), "read_only": True}


def main(argv=None):
    global R4_JOB, JOB_IDS
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--job-id", type=int, required=True)
    p.add_argument("--watch-seconds", type=int, choices=(0, 600, 1800), default=0)
    p.add_argument("--interval-seconds", type=float, default=30)
    p.add_argument("--python", type=Path, default=Path.home() / ".codex/tools/superpod/.venv/Scripts/python.exe")
    args = p.parse_args(argv)
    if args.job_id <= 0 or args.job_id in JOB_IDS:
        p.error("Require the new fourth allocation ID")
    R4_JOB = args.job_id
    JOB_IDS = sorted([*JOB_IDS, R4_JOB])
    if not 0 < args.interval_seconds <= 55:
        p.error("interval must be positive and at most55 seconds")
    root = Path(__file__).resolve().parents[1]
    snapshots = root / "private/status-snapshots-r4"; snapshots.mkdir(exist_ok=True)
    end = time.monotonic() + args.watch_seconds
    previous = None; sequence = 0
    while True:
        remaining = end - time.monotonic() if args.watch_seconds else 60
        if remaining <= 0:
            return 0
        record = capture(root, args.python, timeout=min(60, remaining))
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        snapshot = snapshots / f"{stamp}-{os.getpid()}-{sequence:04d}.json"; sequence += 1
        # One new snapshot for every observation, including transport errors.
        with snapshot.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(record, stream, indent=2, allow_nan=False); stream.write("\n")
        try:
            update_handoff(root / "private/HANDOFF-state.json", record, snapshot.relative_to(root).as_posix())
        except (OSError, ValueError, RuntimeError):
            record["handoff_update_error"] = "handoff_update_failed_original_preserved"
            # The status snapshot is an append-created observation; do not
            # rewrite it after capture. Compact output surfaces this local error.
        summary = compact(record["status"], record.get("error") or record.get("handoff_update_error"))
        signature = (summary["state"], summary["phase"], json.dumps(summary["counts"], sort_keys=True))
        if previous is None or signature != previous or not args.watch_seconds or record.get("handoff_update_error"):
            print(json.dumps(summary, separators=(",", ":"), allow_nan=False), flush=True)
            previous = signature
        if record.get("handoff_update_error"):
            return 1
        if record["stop_reason"] or not args.watch_seconds:
            return 0 if record["error"] is None else 1
        remaining = end - time.monotonic()
        if remaining <= 0:
            return 0
        time.sleep(min(args.interval_seconds, 55, remaining))


if __name__ == "__main__":
    raise SystemExit(main())
