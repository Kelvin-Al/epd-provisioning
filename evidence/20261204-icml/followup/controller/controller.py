"""Bounded, separately authorized continuation and optional sensitivity only."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import signal
import subprocess
import sys
import time

VERSION = "1.0.1"
SOURCE_ALLOCATION = "845063"
AUTHORIZED_END = datetime(2026, 12, 4, 4, tzinfo=timezone.utc).timestamp()
HARD_STOP = AUTHORIZED_END - 120
DISPATCH_END = AUTHORIZED_END - 900
STARTUP_TIMEOUT_PER_READY = 300
STARTUP_ALLOWANCE = 600
DRAIN_ALLOWANCE = 180
CLEANUP_ALLOWANCE = 60
TERMINAL = {"completed", "failed", "interrupted"}
P1_LABEL = re.compile(r"p1-pair-([1-6])-seed-([0-9]+)-([12])e")
CONTAINER_PACKAGE_PREFIX = "/usr/local/lib/python3.12/dist-packages/vllm/"


def read(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def write(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def verify_task_paths(args):
    root = args.root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Campaign root must be an existing directory")
    for key in ("code", "bundle", "prepared", "runtime_manifest", "output"):
        if not getattr(args, key).resolve().is_relative_to(root):
            raise ValueError("Task-owned path escaped the campaign root: " + key)
    if args.output.resolve() != root / "results-followup":
        raise ValueError("Followup writes are restricted to the new results-followup directory")


def relative(base, name, allow_leaf_symlink=False):
    logical = PurePosixPath(name)
    if logical.is_absolute() or ".." in logical.parts or not logical.parts or "\\" in name:
        raise ValueError("Manifest path must remain relative to its declared root")
    target = base.joinpath(*logical.parts)
    if not allow_leaf_symlink and not target.resolve().is_relative_to(base.resolve()):
        raise ValueError("Manifest path escaped its declared root")
    return target


def verify_files(manifest_path, base):
    manifest = read(manifest_path)
    rows = manifest.get("files")
    if not isinstance(rows, list) or not rows or len({row["path"] for row in rows}) != len(rows):
        raise ValueError("Missing or duplicate manifest files")
    for row in rows:
        target = relative(base, row["path"])
        if not target.is_file() or digest(target) != row["sha256"] or ("bytes" in row and target.stat().st_size != row["bytes"]):
            raise ValueError("Frozen file identity changed")
    return {"files_verified": len(rows), "manifest_sha256": digest(manifest_path)}


def verify_runtime_leaves(manifest_path, package):
    rows = read(manifest_path)["files"]
    expected = {row["path"] for row in rows}
    observed = {path.relative_to(package).as_posix() for path in package.rglob("*")
                if "__pycache__" not in path.parts and path.suffix != ".pyc" and (path.is_symlink() or path.is_file())}
    if not rows or len(expected) != len(rows) or observed != expected:
        raise ValueError("Serving runtime leaf set changed")
    kinds = {"overlay_file": 0, "container_symlink": 0}
    for row in rows:
        path = relative(package, row["path"], allow_leaf_symlink=True)
        if row["kind"] == "container_symlink":
            if not path.is_symlink():
                raise ValueError("Container leaf is no longer a symlink")
            target = os.readlink(path)
            if not target.startswith(CONTAINER_PACKAGE_PREFIX) or hashlib.sha256(target.encode()).hexdigest() != row["link_target_sha256"]:
                raise ValueError("Container symlink identity changed")
        elif row["kind"] == "overlay_file":
            if path.is_symlink() or not path.is_file() or digest(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
                raise ValueError("Materialized serving override changed")
        else:
            raise ValueError("Unknown runtime leaf kind")
        kinds[row["kind"]] += 1
    return {"manifest_sha256": digest(manifest_path), "leaves_verified": len(rows), "kinds": kinds}


def original_attempts(status, phase):
    slots = {(seed, encoder): [] for seed in phase["seeds"] for encoder in (1, 2)}
    for attempt in status.get("attempts", []):
        label = attempt.get("label", "")
        match = P1_LABEL.fullmatch(label)
        if label.startswith("p1-") and match is None:
            raise ValueError("Unrecognized original primary attempt label")
        if match:
            pair_index, seed, encoder = map(int, match.groups())
            if seed not in phase["seeds"] or phase["seeds"].index(seed) + 1 != pair_index:
                raise ValueError("Original primary attempt does not match the frozen seed order")
            slots[(seed, encoder)].append({"label": label, "execution": attempt.get("execution"), "source": "original"})
    return slots


def primary_complete(slots):
    return bool(slots) and all(len(attempts) == 1 and attempts[0].get("execution") in TERMINAL for attempts in slots.values())


def primary_budget(status, phase):
    total = phase["gpu_walltime_budget_minutes"] * 60
    elapsed = 0.
    records = status.get("attempts")
    schema_known = isinstance(records, list) and all(isinstance(record, dict) and isinstance(record.get("label"), str) and record["label"] for record in records)
    attempts = [attempt for attempt in records if attempt["label"].startswith("p1-")] if schema_known else []
    invalid = [] if schema_known else ["status_attempts_missing_or_malformed"]
    for attempt in attempts:
        try:
            if attempt.get("execution") not in TERMINAL:
                raise ValueError("Nonterminal attempt")
            start = datetime.fromisoformat(attempt["started_utc"].replace("Z", "+00:00"))
            finish = datetime.fromisoformat(attempt["finished_utc"].replace("Z", "+00:00"))
            if start.tzinfo is None or finish.tzinfo is None or finish < start:
                raise ValueError("Invalid elapsed interval")
            elapsed += (finish - start).total_seconds()
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            invalid.append(attempt.get("label"))
    overhead = len(attempts) * CLEANUP_ALLOWANCE
    return {"declared_budget_seconds": total, "original_attempts_seen": len(attempts) if schema_known else None,
        "status_attempts_schema_known": schema_known,
        "original_known_elapsed_seconds": elapsed, "original_reserved_overhead_seconds": overhead,
        "original_known_charged_seconds": elapsed + overhead, "known": not invalid,
        "invalid_or_nonterminal_attempt_labels": invalid,
        "remaining_seconds": max(0., total - elapsed - overhead) if not invalid else 0.,
        "policy": "Every original actual P1 attempt consumes its elapsed time plus 60 seconds regardless of outcome. Unknown timing or nonterminal evidence leaves no additional primary budget."}


def budget_fits(now, allocation_end, arrival_seconds):
    arm_seconds = STARTUP_ALLOWANCE + arrival_seconds + DRAIN_ALLOWANCE + CLEANUP_ALLOWANCE
    execution_end = min(HARD_STOP, allocation_end) - CLEANUP_ALLOWANCE
    # The second arm's latest last arrival must precede the absolute cutoff.
    dispatch_fits = now + arm_seconds + STARTUP_ALLOWANCE + arrival_seconds <= DISPATCH_END
    return now + 2 * arm_seconds <= execution_end and dispatch_fits


def verify_qualification(actual, expected, versions, expected_versions):
    for field in ("model_repository", "model_revision", "model_manifest", "source_manifest", "torch", "vllm", "cuda_runtime"):
        if actual.get(field) != expected.get(field):
            raise ValueError("Runtime qualification changed: " + field)
    if actual.get("gpu_count") != 4 or actual.get("cpu_affinity_count") != 32 or len(actual.get("gpus", [])) != 4 or any("H800" not in gpu.get("name", "") for gpu in actual["gpus"]):
        raise ValueError("Followup requires exactly four H800 GPUs and 32 CPU affinity slots")
    if versions != expected_versions:
        raise ValueError("Prepared Python dependency versions changed")


def process_identity(pid):
    # /proc stat field 22 is the process start tick, unaffected by PID reuse.
    text = (Path("/proc") / str(pid) / "stat").read_text()
    fields = text[text.rfind(")") + 2:].split()
    return {"ppid": int(fields[1]), "pgid": int(fields[2]), "starttime": int(fields[19])}


def process_snapshot():
    records = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            records[int(entry.name)] = process_identity(int(entry.name))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return records


def discover_owned(records, known_pids):
    # A stale PID never becomes a parent merely because its integer reappears.
    alive = {pid for pid, birth in known_pids.items() if pid in records and records[pid]["starttime"] == birth}
    changed = True
    while changed:
        previous = len(alive)
        children = {pid for pid, record in records.items() if record["ppid"] in alive}
        for pid in children:
            if pid not in known_pids or records[pid]["starttime"] == known_pids[pid]:
                known_pids[pid] = records[pid]["starttime"]
                alive.add(pid)
        changed = len(alive) != previous
    return alive


def collect_groups(parent_pid, known_pids):
    records = process_snapshot()
    alive = discover_owned(records, known_pids)
    return {records[pid]["pgid"] for pid in alive if records[pid]["pgid"] > 1 and records[pid]["pgid"] != os.getpgrp()}


def kill_groups(groups, number, known_pids):
    records = process_snapshot()
    verified = {record["pgid"] for pid, record in records.items() if known_pids.get(pid) == record["starttime"]}
    for group in groups:
        if group <= 1 or group == os.getpgrp():
            raise ValueError("Refuse to signal an unowned controller process group")
        if group in verified:
            try:
                os.killpg(group, number)
            except ProcessLookupError:
                pass


def gpu_idle(devices, max_seconds=20):
    until = time.monotonic() + max_seconds
    while True:
        result = subprocess.run(["nvidia-smi", "--id=" + devices, "--query-compute-apps=pid", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=2)
        pids = [line.strip() for line in result.stdout.splitlines() if line.strip().isdigit()]
        if result.returncode == 0 and not pids:
            return
        if time.monotonic() >= until:
            raise RuntimeError("Allocated GPU process cleanup could not be verified")
        time.sleep(1)


class Executor:
    def __init__(self, results, state, deadline, devices):
        self.results, self.state, self.deadline, self.devices = results, state, deadline, devices
        self.current, self.groups, self.pids = None, set(), {}
        self.stop = False

    def save(self):
        write(self.results / "status.json", self.state)

    def signal(self, number, frame):
        self.stop = True
        self.state["stopped"] = True
        self.state["stop_signal"] = number
        if self.current is not None:
            kill_groups(self.groups, signal.SIGINT, self.pids)

    def cleanup(self):
        if self.current is not None:
            try:
                self.groups.update(collect_groups(self.current.pid, self.pids))
            except (OSError, subprocess.SubprocessError):
                # Discovery failure cannot prevent cleanup of already owned groups.
                self.state["process_discovery_incomplete"] = True
            kill_groups(self.groups, signal.SIGTERM, self.pids)
            try:
                self.current.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pass
            kill_groups(self.groups, signal.SIGKILL, self.pids)
            self.current.wait(timeout=5)
        gpu_idle(self.devices)
        self.state.setdefault("cleanup", []).append({"owned_process_groups": sorted(self.groups), "allocated_gpu_processes_absent": True})
        self.current, self.groups, self.pids = None, set(), {}
        self.save()

    def execute(self, label, command, environment, seconds, metadata=None):
        if self.stop or time.time() >= self.deadline - CLEANUP_ALLOWANCE:
            raise InterruptedError("No execution budget remains")
        record = {"label": label, "execution": "running", "started_utc": datetime.now(timezone.utc).isoformat(), **(metadata or {})}
        self.state["attempts"].append(record)
        self.save()
        interrupted = False
        try:
            with (self.results / (label + ".log")).open("xb") as stream:
                self.current = subprocess.Popen(command, env=environment, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            # Capture before poll/wait can reap this child and release its PID.
            identity = process_identity(self.current.pid)
            if identity["pgid"] != self.current.pid:
                raise ValueError("Child did not establish its task-owned session")
            self.groups, self.pids = {self.current.pid}, {self.current.pid: identity["starttime"]}
            until = min(time.time() + seconds, self.deadline - CLEANUP_ALLOWANCE)
            while self.current.poll() is None:
                self.groups.update(collect_groups(self.current.pid, self.pids))
                if self.stop or time.time() >= until:
                    interrupted = True
                    kill_groups(self.groups, signal.SIGINT, self.pids)
                    try:
                        self.current.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        kill_groups(self.groups, signal.SIGKILL, self.pids)
                        self.current.wait(timeout=5)
                    break
                time.sleep(1)
            rc = self.current.returncode
            interrupted |= rc < 0 or rc in (130, 137, 143)
            record.update(exit_code=rc, execution="interrupted" if interrupted else "completed" if rc == 0 else "failed")
        except BaseException as error:
            record.update(execution="interrupted" if isinstance(error, (InterruptedError, KeyboardInterrupt)) else "failed", error_category=type(error).__name__)
            raise
        finally:
            record["finished_utc"] = datetime.now(timezone.utc).isoformat()
            self.cleanup()
        if interrupted:
            self.stop = True
            raise InterruptedError("Forced interruption stops all remaining phases")
        return record["exit_code"], record


def verify_inputs(args):
    if digest(args.bundle / "EXECUTE") != args.expected_token_sha256:
        raise ValueError("Execution token differs from independently pinned publication digest")
    token = read(args.bundle / "EXECUTE")
    bindings = {
        "code_manifest_sha256": args.bundle / "code-manifest.json",
        "original_code_manifest_sha256": args.code / "code-manifest.json",
        "prepared_manifest_sha256": args.prepared / "prepared-manifest.json",
        "original_prepared_manifest_sha256": args.root / "prepared-manifest.json",
        "runtime_leaf_manifest_sha256": args.runtime_manifest,
        "protocol_sha256": args.code / "plan/protocol.json",
        "expected_environment_sha256": args.code / "qualification/environment.json",
    }
    if token.get("source_allocation") != SOURCE_ALLOCATION or not re.fullmatch(r"[0-9a-f]{40,64}", args.expected_freeze_commit) or token.get("freeze_commit") != args.expected_freeze_commit:
        raise ValueError("Execution token source allocation or independently pinned freeze commit differs")
    for key, path in bindings.items():
        if token.get(key) != digest(path):
            raise ValueError("Execution token binding mismatch: " + key)
    if token.get("container_sha256") != (args.root / "runtime-container.sha256").read_text().strip() or token["container_sha256"] != (args.bundle / "container-observed.sha256").read_text().strip():
        raise ValueError("Container identity changed")
    verification = {
        "followup_code": verify_files(args.bundle / "code-manifest.json", args.bundle),
        "original_code": verify_files(args.code / "code-manifest.json", args.code),
        "original_prepared": verify_files(args.root / "prepared-manifest.json", args.root / "prepared"),
        "sensitivity_prepared": verify_files(args.prepared / "prepared-manifest.json", args.prepared),
        "runtime": verify_runtime_leaves(args.runtime_manifest, args.root / "runtime/serving/vllm"),
    }
    expected_proxy = read(args.root / "prepared/extrapolation/protocol.json")["source_identity"]["proxy_sha256"]
    proxy = args.source / "examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py"
    if digest(proxy) != expected_proxy:
        raise ValueError("Frozen original proxy source changed")
    verification["original_proxy_sha256"] = expected_proxy
    return token, verification


def arm_command(args, protocol, seed, encoder, pair_index, phase):
    primary = phase == "p1"
    settings = protocol["long_cold_serving" if primary else "optional_configuration_sensitivity"]
    prepared = args.root / "prepared/serving" if primary else args.prepared
    label = f"{phase}-pair-{pair_index}-seed-{seed}-{encoder}e"
    output = args.output / label
    if output.exists():
        raise ValueError("Refuse to overwrite any arm attempt")
    manifest = prepared / f"seed-{seed}/manifest.json"
    frozen = read(manifest)
    interval = settings["primary_interval_offsets_seconds"]
    if frozen.get("seed") != seed or frozen.get("duration_s") != settings["arrival_seconds"] or frozen.get("primary_start_s") != interval[0] or frozen.get("primary_end_s") != interval[1] or frozen.get("rate_rps") != settings["offered_rps"] or frozen.get("model_revision") != protocol["model"]["snapshot_revision"]:
        raise ValueError("Serving manifest differs from the frozen phase settings")
    config = read(args.root / "private-runtime.json")
    command = [sys.executable, str(args.code / "harness/service_pool.py"), "--source", str(args.source),
        "--client-script", str(args.code / "harness/prospective_serving/benchmark.py"), "--manifest", str(manifest),
        "--image-root", config["cohort_root"], "--output", str(output), "--model", protocol["model"]["repository"],
        "--revision", protocol["model"]["snapshot_revision"], "--encoders", str(encoder), "--pd", str(4 - encoder),
        "--kv-bytes", str(settings["pd_kv_cache_bytes"]), "--chunk", str(settings["pd_chunk_tokens"]),
        "--max-model-len", str(protocol["long_cold_serving"]["max_model_len"]),
        "--startup-timeout", str(STARTUP_TIMEOUT_PER_READY),
        "--port", str((31000 if primary else 32000) + pair_index * 20 + encoder * 5)]
    return label, command


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "code", "source", "bundle", "prepared", "runtime-manifest", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--expected-token-sha256", required=True)
    parser.add_argument("--expected-freeze-commit", required=True)
    args = parser.parse_args(argv)
    verify_task_paths(args)
    token, verification = verify_inputs(args)
    protocol = read(args.code / "plan/protocol.json")
    sensitivity_plan = read(args.prepared / "plan.json")
    if sensitivity_plan.get("source_protocol_sha256") != digest(args.code / "plan/protocol.json") or sensitivity_plan.get("source_optional_protocol") != protocol["optional_configuration_sensitivity"] or sensitivity_plan.get("orders") != [[1, 2], [2, 1]] or sensitivity_plan.get("seeds") != protocol["optional_configuration_sensitivity"]["seeds"]:
        raise ValueError("Sensitivity inputs do not bind the declared optional plan and order")
    original_path = args.root / "results/status.json"
    original = read(original_path)
    slots = original_attempts(original, protocol["long_cold_serving"])
    p1_budget = primary_budget(original, protocol["long_cold_serving"])
    if args.output.exists():
        raise ValueError("Refuse to overwrite followup results")
    args.output.mkdir(parents=True)
    devices = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    if len(devices.split(",")) != 4 or any(not item for item in devices.split(",")):
        raise ValueError("Require four explicit allocated device identities")
    deadline = min(HARD_STOP, int(os.environ["SLURM_JOB_END_TIME"]))
    state = {"controller_version": VERSION, "controller_sha256": digest(Path(__file__)),
        "source_allocation": token["source_allocation"], "allocation": os.environ["SLURM_JOB_ID"],
        "original_status_sha256": digest(original_path), "token": token, "verification": verification,
        "p1_cumulative_budget": p1_budget,
        "started_utc": datetime.now(timezone.utc).isoformat(), "phase": "qualification", "attempts": [],
        "stopped": False, "pair_dispositions": [], "hard_stop_utc": datetime.fromtimestamp(deadline, timezone.utc).isoformat(),
        "scientific_scope": "Continue never-attempted primary pairs; optional 8-GiB sensitivity only, without recalibration or a new win gate.",
        "startup_policy": "Two existing ready stages receive timeout=300s each; aggregate startup allowance remains 600s. This changes launch tolerance only, not measured request/model/scheduling parameters."}
    executor = Executor(args.output, state, deadline, devices)
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, executor.signal)
    executor.save()
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["PYTHONPATH"] = str(args.root / "runtime/serving") + os.pathsep + environment.get("PYTHONPATH", "")
    p1_started = p1_finished = None
    try:
        gpu_idle(devices)
        actual_path = args.output / "environment.json"
        executor.execute("qualification", [sys.executable, str(args.code / "harness/qualify_environment.py"), "--source", str(args.source), "--output", str(actual_path)], environment, 600, {"phase": "qualification"})
        versions = {name: importlib.metadata.version(name) for name in read(args.root / "prepared/dependency-versions.json")}
        verify_qualification(read(actual_path), read(args.code / "qualification/environment.json"), versions, read(args.root / "prepared/dependency-versions.json"))
        state["dependency_versions"] = versions
        state["phase"] = "p1_continuation"
        primary = protocol["long_cold_serving"]
        p1_started = time.time()
        p1_end = min(deadline, p1_started + p1_budget["remaining_seconds"])
        state["p1_cumulative_budget"].update(continuation_started_utc=datetime.fromtimestamp(p1_started, timezone.utc).isoformat(),
            continuation_phase_end_utc=datetime.fromtimestamp(p1_end, timezone.utc).isoformat())
        executor.deadline = p1_end
        executor.save()
        for pair_index, (seed, order) in enumerate(zip(primary["seeds"], primary["orders"]), 1):
            if any(slots[(seed, encoder)] for encoder in (1, 2)):
                state["pair_dispositions"].append({"phase": "p1", "seed": seed, "disposition": "not_repeated_previous_attempt_exists"})
                continue
            if executor.stop or not p1_budget["known"] or p1_budget["remaining_seconds"] <= 0 or not budget_fits(time.time(), p1_end, primary["arrival_seconds"]):
                state["pair_dispositions"].append({"phase": "p1", "seed": seed, "disposition": "not_run_pair_budget"})
                break
            state["pair_dispositions"].append({"phase": "p1", "seed": seed, "disposition": "reserved_complete_pair_before_either_arm"})
            executor.save()
            for encoder in order:
                label, command = arm_command(args, protocol, seed, encoder, pair_index, "p1")
                _, record = executor.execute(label, command, environment,
                    STARTUP_ALLOWANCE + primary["arrival_seconds"] + DRAIN_ALLOWANCE + CLEANUP_ALLOWANCE,
                    {"phase": "p1", "seed": seed, "encoders": encoder, "pd": 4 - encoder})
                slots[(seed, encoder)].append({"label": label, "execution": record["execution"], "source": "followup"})
        p1_finished = time.time()
        # Sensitivity retains the allocation/global budget, never the P1 remainder.
        executor.deadline = deadline
        state["primary_slots"] = [{"seed": seed, "encoders": encoder, "attempts": attempts} for (seed, encoder), attempts in slots.items()]
        state["primary_all_twelve_actual_attempts_terminal"] = primary_complete(slots)
        state["phase"] = "p2_sensitivity"
        executor.save()
        if not primary_complete(slots):
            state["sensitivity_disposition"] = "not_run_primary_attempts_missing_duplicate_or_nonterminal"
        else:
            sensitivity = protocol["optional_configuration_sensitivity"]
            for pair_index, (seed, order) in enumerate(zip(sensitivity["seeds"], sensitivity_plan["orders"]), 1):
                if executor.stop or not budget_fits(time.time(), deadline, sensitivity["arrival_seconds"]):
                    state["pair_dispositions"].append({"phase": "p2", "seed": seed, "disposition": "not_run_pair_budget"})
                    break
                state["pair_dispositions"].append({"phase": "p2", "seed": seed, "disposition": "reserved_complete_pair_before_either_arm"})
                executor.save()
                for encoder in order:
                    label, command = arm_command(args, protocol, seed, encoder, pair_index, "p2")
                    executor.execute(label, command, environment,
                        STARTUP_ALLOWANCE + sensitivity["arrival_seconds"] + DRAIN_ALLOWANCE + CLEANUP_ALLOWANCE,
                        {"phase": "p2", "seed": seed, "encoders": encoder, "pd": 4 - encoder})
        state["phase"] = "finished"
    except BaseException as error:
        state["phase"] = "stopped_or_failed"
        state["error_category"] = type(error).__name__
        raise
    finally:
        try:
            executor.cleanup()
            state["final_cleanup_verified"] = True
        except BaseException as error:
            state["final_cleanup_verified"] = False
            state["cleanup_error_category"] = type(error).__name__
            state["phase"] = "cleanup_failed"
            raise
        finally:
            if p1_started is not None:
                consumed = max(0., (p1_finished if p1_finished is not None else time.time()) - p1_started)
                state["p1_cumulative_budget"].update(continuation_actual_elapsed_seconds=consumed,
                    known_cumulative_charged_seconds=p1_budget["original_known_charged_seconds"] + consumed,
                    remaining_after_continuation_seconds=max(0., p1_budget["remaining_seconds"] - consumed))
            state["finished_utc"] = datetime.now(timezone.utc).isoformat()
            executor.save()


if __name__ == "__main__":
    main()
