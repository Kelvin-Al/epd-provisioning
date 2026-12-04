"""Separate, fail-closed natural study; no main outcomes or sources are altered."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from pool import pool_class

CLIENT_SHA = "2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc"
PREPARE_SHA = "06453634472cffbab8e592146c9d5cc1966df1a45d3936a02016ae6ec3bb4060"
MODULE_SHA = "b33c7c9f4805ad2cced9f1c0fb5f9154b1f58faf86819614b7e83bce35c8845a"
SIF_SHA = "9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0"
ORDER = [(10120401, "N1"), (10120401, "N4"), (10120402, "N4"), (10120402, "N1")]
LATEST_START = datetime(2026, 12, 4, 9, 5, tzinfo=timezone.utc).timestamp()
LAST_DISPATCH = datetime(2026, 12, 4, 9, 45, tzinfo=timezone.utc).timestamp()
AUTH_END = datetime(2026, 12, 4, 9, 58, tzinfo=timezone.utc).timestamp()
OWNED_ROOT = None


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def write(path, data):
    path = Path(path)
    if OWNED_ROOT is not None and not path.resolve().is_relative_to(OWNED_ROOT):
        raise ValueError("Natural write escaped the task root")
    path.parent.mkdir(parents=True, exist_ok=True)
    if OWNED_ROOT is not None and not path.resolve().is_relative_to(OWNED_ROOT):
        raise ValueError("Natural write parent changed outside the task root")
    path.write_bytes((json.dumps(data, indent=2, allow_nan=False) + "\n").encode())


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone-aware allocation timestamp required")
    return parsed.timestamp()


def relative(base, name):
    part = Path(name)
    target = (base / part).resolve()
    if part.is_absolute() or ".." in part.parts or not target.is_relative_to(base.resolve()):
        raise ValueError("Task-relative artifact escaped its root")
    return target


def budget_fits(now, phase_end, seconds, dispatch_end=None):
    return now + seconds <= phase_end and (dispatch_end is None or dispatch_end <= LAST_DISPATCH)


def initial_gpu_idle(output):
    visible = os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",")
    if len(visible) != 4 or any(not item for item in visible):
        raise ValueError("Exactly four allocated GPU identifiers required")
    result = subprocess.run(["nvidia-smi", "--id=" + ",".join(visible), "--query-compute-apps=pid,used_gpu_memory",
                             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3)
    idle = result.returncode == 0 and not result.stdout.strip()
    write(output, {"time_ns": time.monotonic_ns(), "returncode": result.returncode,
                   "process_count": len(result.stdout.strip().splitlines()) if result.returncode == 0 else None,
                   "allocated_gpus_idle": idle})
    if not idle:
        raise RuntimeError("Allocated GPUs not independently observed idle before sampling")


def verify_main(main_root, admission):
    progress = main_root / "progress.json"
    if sha(progress) != admission["main_progress_sha256"]:
        raise ValueError("Main lifecycle snapshot changed")
    data = load(progress)
    expected = {(seed, f"{case}{workers}") for seed in (9120401, 9120402)
                for case in "NPX" for workers in (1, 4)}
    attempts = data.get("attempts")
    if not isinstance(attempts, list) or data.get("execution") != "completed":
        raise ValueError("Main lifecycle is not complete")
    actual = [row for row in attempts if row.get("phase") == "validation"]
    if len(actual) != 12 or {(row.get("seed"), row.get("cell")) for row in actual} != expected:
        raise ValueError("Require exactly the original twelve actual main slots")
    for row in actual:
        if row.get("status") != "completed":
            raise ValueError("Every original main arm must have completed")
        folder = relative(main_root, row["directory"])
        status = load(folder / "status.json")
        if status.get("execution") != "completed" or status.get("children_reaped") is not True or status.get("allocated_gpus_idle") is not True:
            raise ValueError("Main arm cleanup is unverified")
    if admission.get("source_healthy") is not True:
        raise ValueError("Independent main source health approval missing")


def verify_resource_ledger(document, declared):
    used, remaining = document.get("already_charged_reserved_gpu_hours"), document.get("remaining_reserved_gpu_hours")
    if (document.get("authority") != "sacct" or document.get("grant_reserved_gpu_hours_cap") != 12
            or document.get("all_main_allocations_terminal") is not True
            or type(used) not in (int, float) or type(remaining) not in (int, float)
            or not math.isfinite(used) or not math.isfinite(remaining) or used < 0
            or abs((12 - used) - remaining) > 1e-9
            or remaining < 3 or remaining != declared):
        raise ValueError("Authoritative resource ledger is incomplete or inconsistent")


def verify_review_sources(document, inventory, required):
    reviewed = document.get("reviewed_source_sha256")
    if not isinstance(reviewed, dict) or any(reviewed.get(name) != inventory.get(name) for name in required):
        raise ValueError("Independent review does not bind the current executable/protocol versions")


def verify_contract(root, main_code, bundle, admission_path, allocation_path):
    root, main_code, bundle = root.resolve(), main_code.resolve(), bundle.resolve()
    main_root = main_code.parent
    if root != main_root / "natural" or args_root_is_alias(root, main_root):
        raise ValueError("Natural output must be the dedicated main-root/natural directory")
    admission = load(admission_path)
    main_inventory = main_code / "freeze-manifest.json"
    if sha(main_inventory) != admission["main_code_manifest_sha256"]:
        raise ValueError("Immutable main code inventory changed")
    main_rows = load(main_inventory).get("files")
    if not isinstance(main_rows, list) or not main_rows:
        raise ValueError("Complete main code inventory required")
    for row in main_rows:
        if sha(relative(main_code, row["path"])) != row["sha256"]:
            raise ValueError("Immutable main code leaf changed")
    for path, expected in ((main_code / "harness/client.py", CLIENT_SHA),
                           (main_code / "harness/prepare.py", PREPARE_SHA),
                           (main_code / "harness/qualify_modules.py", MODULE_SHA)):
        if sha(path) != expected:
            raise ValueError("Immutable main dependency changed")
    verify_main(main_root, admission)
    for key in ("resource_ledger", "independent_code_review", "code_manifest"):
        entry = admission[key]
        path = relative(root, entry["file"])
        if sha(path) != entry["sha256"]:
            raise ValueError("Admission artifact identity changed: " + key)
    ledger = admission["resource_ledger"]
    remaining = ledger.get("remaining_reserved_gpu_hours")
    if type(remaining) not in (int, float) or not math.isfinite(remaining) or remaining < 3 or ledger.get("all_main_allocations_terminal") is not True:
        raise ValueError("Authoritative accounting does not admit three reserved GPU hours")
    verify_resource_ledger(load(relative(root, ledger["file"])), remaining)
    review = admission["independent_code_review"]
    if review.get("verdict") != "PASS":
        raise ValueError("Independent source review is required before launch")
    review_document = load(relative(root, review["file"]))
    if review_document.get("verdict", review_document.get("review_disposition")) != "PASS":
        raise ValueError("Independent source review artifact is not PASS")
    manifest = load(relative(root, admission["code_manifest"]["file"]))
    rows = manifest.get("files")
    if not isinstance(rows, list):
        raise ValueError("Code manifest files required")
    seen = set()
    for row in rows:
        if row["path"] in seen:
            raise ValueError("Duplicate code inventory path")
        seen.add(row["path"])
        if sha(relative(bundle, row["path"])) != row["sha256"]:
            raise ValueError("Reviewed natural code changed")
    required = {"natural_experiment/" + name for name in ("driver.py", "pool.py", "inputs.py", "run_inside.sh", "predictor.py", "validator.py")}
    required.update(path.relative_to(bundle).as_posix() for path in (bundle / "natural_experiment").iterdir()
                    if path.is_file() and path.suffix in (".py", ".sh"))
    required.add("natural_design/protocol-v3.json")
    if not required <= seen:
        raise ValueError("Code manifest omits a natural executable/protocol")
    verify_review_sources(review_document, {row["path"]: row["sha256"] for row in rows}, required)
    protocol_path = bundle / "natural_design/protocol-v3.json"
    if sha(protocol_path) != admission["protocol_sha256"]:
        raise ValueError("Natural protocol identity mismatch")
    protocol = load(protocol_path)
    if (protocol["admission"]["latest_actual_start_utc"] != "2026-12-04T09:05:00Z"
            or protocol["ledger_minutes"]["fixed_total"] != 42
            or protocol["ledger_minutes"]["allocation_margin"] != 3):
        raise ValueError("Natural calendar amendment missing")
    allocation = load(allocation_path)
    start, end = map(timestamp, (allocation["allocation_started_utc"], allocation["allocation_ends_utc"]))
    if end <= start or end - start > 45 * 60 or start > LATEST_START or time.time() < start - 5:
        raise ValueError("Actual allocation is outside the fixed calendar/reservation")
    if not str(allocation.get("job_id", "")).isdigit():
        raise ValueError("Allocation job identity missing")
    global_end = min(end, start + 45 * 60, AUTH_END)
    if time.time() >= global_end:
        raise ValueError("Allocation already ended")
    if (root / "container.sha256").read_text().strip() != SIF_SHA:
        raise ValueError("Fresh host SIF digest missing or changed")
    if sha(root / "inputs/manifest.json") != admission["input_manifest_sha256"]:
        raise ValueError("Published natural input bytes changed")
    inputs = load(root / "inputs/manifest.json")
    entries = inputs["entries"]
    if len(entries) != 8 or {row["index"] for row in entries} != set(range(8)):
        raise ValueError("Require all eight frozen natural images")
    if inputs.get("generator_source_sha256") != sha(bundle / "natural_experiment/inputs.py"):
        raise ValueError("Natural input generator identity changed")
    colours = protocol["input_locked_before_main_outcome_access"]["rgb_colors"]
    for row in entries:
        path = relative(root / "inputs", row["path"])
        if sha(path) != row["sha256"] or path.stat().st_size != row["bytes"] or row["visual_tokens"] != 2304 or row["pixels"] != [5600, 5600]:
            raise ValueError("Natural image bytes or requested geometry changed")
        if row["path"] != f"image-2304-{row['index']}.jpg" or row["seed"] != 10120400 + row["index"] or row["rgb"] != colours[row["index"]]:
            raise ValueError("Natural fixed colour/index metadata changed")
    if inputs["generation"] != {"model": "Qwen/Qwen2.5-VL-3B-Instruct", "max_tokens": 8, "ignore_eos": True, "temperature": 0,
                                "seed": 91204, "stream": True, "stream_options": {"include_usage": True}}:
        raise ValueError("Frozen generation settings changed")
    return admission, allocation, start, global_end


def args_root_is_alias(root, main_root):
    return (main_root / "natural").is_symlink() or root.parent != main_root


class Runner:
    def __init__(self, root, main_code, end_epoch):
        self.root, self.main_code = root, main_code
        self.end = time.monotonic() + end_epoch - time.time()
        # A separate process group for every command, with the audited PID-birth
        # registry used by the frozen Pool. No stale PID is authority to signal.
        sys.path.insert(0, str(main_code / "harness"))
        from ownership import process_identity, collect_groups, kill_groups
        self.identity, self.collect, self.kill = process_identity, collect_groups, kill_groups

    def command(self, argv, timeout, phase_end=None, pool=None):
        until = min(self.end, time.monotonic() + timeout, phase_end if phase_end is not None else self.end)
        if until <= time.monotonic():
            raise TimeoutError("Natural execution budget exhausted")
        known = {}; groups = set()
        process = subprocess.Popen([sys.executable, "-B", *map(str, argv)], start_new_session=True)
        try:
            try:
                known[process.pid] = self.identity(process.pid)["starttime"]
            except (FileNotFoundError, ProcessLookupError):
                pass
            while process.poll() is None:
                groups.update(self.collect(os.getpid(), known))
                if pool is not None:
                    pool.healthy()
                if time.monotonic() >= until:
                    raise TimeoutError("Natural phase execution cutoff")
                time.sleep(.1)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, argv)
        finally:
            groups.update(self.collect(os.getpid(), known))
            self.kill(groups, signal.SIGTERM, known)
            cleanup_until = min(self.end, (phase_end if phase_end is not None else until) + 30)
            if process.poll() is None and time.monotonic() < cleanup_until:
                try:
                    process.wait(timeout=min(2, max(.001, cleanup_until - time.monotonic())))
                except subprocess.TimeoutExpired:
                    pass
            self.kill(groups, signal.SIGKILL, known)
            if process.poll() is None and time.monotonic() < cleanup_until:
                process.wait(timeout=min(2, max(.001, cleanup_until - time.monotonic())))
            if process.poll() is None:
                raise RuntimeError("Natural command cleanup not verified within absolute budget")


def client(runner, pool, root, phase, output, seed, phase_end, duration, requests=0, concurrency=32, trim=0):
    runner.command([runner.main_code / "harness/client.py", "run", "--inputs", root / "inputs", "--output", output,
                    "--endpoint", f"http://127.0.0.1:{pool.port}/v1/chat/completions", "--phase", phase,
                    "--cell", pool.cell, "--seed", seed, "--tokens", 2304, "--concurrency", concurrency,
                    "--requests", requests, "--duration", duration, "--trim", trim, "--drain", 30],
                   timeout=duration + 35, phase_end=phase_end, pool=pool)
    data = load(output / "run.json")
    if data.get("status") != "completed" or data.get("admitted_count") != data.get("terminal_count"):
        raise ValueError("Natural client lifecycle incomplete")


def preflight(args):
    global OWNED_ROOT
    root, main_code, bundle = args.root.resolve(), args.main_code.resolve(), args.bundle.resolve()
    OWNED_ROOT = root
    _, allocation, started, _ = verify_contract(root, main_code, bundle, args.admission, args.allocation)
    if (root / "progress.json").exists() or (root / "preflight").exists():
        raise ValueError("Refuse existing natural execution")
    state = {"schema_version": 1, "execution": "preflight", "scientific_verdict": "INCONCLUSIVE",
             "allocation": allocation, "attempts": [], "source_main_root": "..",
             "admission_sha256": sha(args.admission), "allocation_metadata_sha256": sha(args.allocation),
             "input_manifest_sha256": sha(root / "inputs/manifest.json"),
             "planned_arms": [{"seed": s, "cell": c, "status": "NOT_RUN"} for s, c in ORDER]}
    write(root / "progress.json", state)
    work = root / "preflight"
    work.mkdir()
    (work / "code").symlink_to(main_code, target_is_directory=True)
    (work / "container.sha256").write_text(SIF_SHA + "\n")
    runner = Runner(root, main_code, started + 300)
    try:
        initial_gpu_idle(work / "initial-gpu-idle.json")
        runner.command([main_code / "harness/prepare.py", "--root", work], timeout=300)
        state.update(execution="preflight_prepared", preflight_prepared_utc=datetime.now(timezone.utc).isoformat())
    except BaseException as error:
        state.update(execution="NOT_RUN", reason="preflight_failed", error_category=type(error).__name__)
        raise
    finally:
        write(root / "progress.json", state)


def execute(args):
    global OWNED_ROOT
    root, main_code, bundle = args.root.resolve(), args.main_code.resolve(), args.bundle.resolve()
    OWNED_ROOT = root
    _, allocation, allocation_start, global_end = verify_contract(root, main_code, bundle, args.admission, args.allocation)
    state = load(root / "progress.json")
    if state.get("execution") != "preflight_prepared" or state["admission_sha256"] != sha(args.admission) or state["allocation_metadata_sha256"] != sha(args.allocation):
        raise ValueError("Natural preflight or immutable authorization binding changed")
    resolution = load(root / "preflight/qualification/module-resolution.json")
    if resolution.get("all_patched_modules_verified") is not True or time.time() > allocation_start + 300:
        raise ValueError("Fresh module qualification failed or exceeded preflight budget")
    initial_gpu_idle(root / "preflight/pre-sampling-gpu-idle.json")
    runner = Runner(root, main_code, global_end - 180)  # final cleanup/accounting reserve
    Pool = pool_class(main_code)
    predictor = bundle / "natural_experiment/predictor.py"
    entries = load(root / "inputs/manifest.json")["entries"]
    fixture = next(row for row in entries if row["index"] == 0)

    def config(cell, phase):
        return {"schema_version": 1, "case": "N", "pool_workers": int(cell[1]), "request_prefix": "mech3-", "repeats": 3,
                "fixture_path": str(root / "inputs" / fixture["path"]), "fixture_sha256": fixture["sha256"],
                "fixture_rgb_sha256": fixture["decoded_rgb_sha256"], "phase": phase}

    current = None
    analysis_spent = 0.0
    try:
        for cell in ("N1", "N4"):
            if not budget_fits(time.monotonic(), runner.end, 150):
                raise TimeoutError("No room for complete natural calibration cell")
            folder = relative(root, f"calibration/{cell}")
            current = {"phase": "calibration", "cell": cell, "directory": folder.relative_to(root).as_posix(),
                       "status": "started", "started_utc": datetime.now(timezone.utc).isoformat()}
            state["attempts"].append(current)
            write(root / "progress.json", state)
            calibration_started = time.monotonic()
            end = calibration_started + 120
            with Pool(folder, Path(os.environ["EPD_SOURCE"]), cell, config(cell, "calibration"), end, min(calibration_started + 150, runner.end), root) as pool:
                client(runner, pool, root, "warm", folder / "warm", 10120401, end, 90, requests=8, concurrency=1)
                client(runner, pool, root, "serial2304", folder / "profile-serial-2304", 10120401, end, 120, requests=24, concurrency=1)
                client(runner, pool, root, "backlog2304", folder / "profile-backlog-2304", 10120401, end, 20)
            analysis_started = time.monotonic()
            runner.command([predictor, "check-profile", "--deployment", folder, "--input-manifest", root / "inputs/manifest.json",
                            "--client-source", main_code / "harness/client.py", "--output", folder / "qualification.json"], timeout=30)
            analysis_spent += time.monotonic() - analysis_started
            if load(folder / "qualification.json").get("audit_verdict") != "PASS":
                raise ValueError("Natural profile qualification incomplete")
            current.update(status="completed", finished_utc=datetime.now(timezone.utc).isoformat())
            write(root / "progress.json", state)
        prediction = relative(root, "predictions/freeze.json")
        prediction.parent.mkdir()
        review_end = min(runner.end, time.monotonic() + max(0, 300 - analysis_spent))
        runner.command([predictor, "freeze", "--root", root, "--output", prediction], timeout=30, phase_end=review_end)
        if load(prediction).get("audit_verdict") != "PASS":
            raise ValueError("Natural fixed-point prediction qualification incomplete")
        frozen = sha(prediction)
        write(root / "freeze-ready.json", {"sha256": frozen, "file": "predictions/freeze.json", "ready_utc": datetime.now(timezone.utc).isoformat()})
        while not (root / "freeze-reviewed.json").exists():
            if time.monotonic() >= review_end:
                raise TimeoutError("Natural prediction review token absent")
            time.sleep(.5)
        token = load(root / "freeze-reviewed.json")
        if token.get("sha256") != frozen or token.get("verdict") != "PASS" or sha(prediction) != frozen:
            raise ValueError("Natural frozen prediction review token mismatch")
        state["prediction_sha256"] = frozen
        state["execution"] = "validation"
        write(root / "progress.json", state)
        for seed, cell in ORDER:
            if not budget_fits(time.monotonic(), runner.end, 360, time.time() + 120 + 180):
                raise TimeoutError("No room for next full natural arm or dispatch window")
            folder = relative(root, f"validation/{seed}-{cell}")
            current = {"phase": "validation", "cell": cell, "seed": seed, "directory": folder.relative_to(root).as_posix(),
                       "status": "started", "started_utc": datetime.now(timezone.utc).isoformat()}
            state["attempts"].append(current)
            for row in state["planned_arms"]:
                if (row["seed"], row["cell"]) == (seed, cell):
                    row["status"] = "started"
            write(root / "progress.json", state)
            arm_started = time.monotonic()
            setup_end = arm_started + 120
            with Pool(folder, Path(os.environ["EPD_SOURCE"]), cell, config(cell, "service"), setup_end, min(arm_started + 360, runner.end), root) as pool:
                client(runner, pool, root, "warm", folder / "warm", seed, setup_end, 90, requests=8, concurrency=1)
                client(runner, pool, root, "isolated", folder / "isolated", seed, setup_end, 120, requests=24, concurrency=1)
                service_end = min(runner.end - 30, time.monotonic() + 210)
                client(runner, pool, root, "service", folder / "service", seed, service_end, 180, trim=30)
            current.update(status="completed", finished_utc=datetime.now(timezone.utc).isoformat())
            for row in state["planned_arms"]:
                if (row["seed"], row["cell"]) == (seed, cell):
                    row["status"] = "completed"
            write(root / "progress.json", state)
        state["execution"] = "completed"
    except BaseException as error:
        status = "interrupted" if isinstance(error, (InterruptedError, KeyboardInterrupt)) else "failed_qualification"
        if current is not None and current["status"] == "started":
            current.update(status=status, error_category=type(error).__name__, finished_utc=datetime.now(timezone.utc).isoformat())
            for row in state["planned_arms"]:
                if (row["seed"], row["cell"]) == (current.get("seed"), current.get("cell")):
                    row["status"] = status
        state.update(execution=status if state["attempts"] else "NOT_RUN", error_category=type(error).__name__)
        raise
    finally:
        state.update(finished_utc=datetime.now(timezone.utc).isoformat(), remaining_future_attempts="NOT_RUN; no retry or outcome selection")
        write(root / "progress.json", state)


def main():
    global OWNED_ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("preflight", "run", "record-failure"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--main-code", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--admission", type=Path, required=True)
    parser.add_argument("--allocation", type=Path, required=True)
    args = parser.parse_args()
    def stop(sig, frame):
        raise InterruptedError("Natural allocation interrupted")
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    if args.command == "record-failure":
        root = args.root.resolve()
        if root != args.main_code.resolve().parent / "natural" or args_root_is_alias(root, args.main_code.resolve().parent):
            raise ValueError("Failure record escaped natural output")
        OWNED_ROOT = root
        if (root / "progress.json").exists():
            state = load(root / "progress.json")
            if state.get("execution") in ("preflight", "preflight_prepared"):
                state.update(execution="NOT_RUN", reason="run_inside_preflight_or_module_qualification_failed",
                             finished_utc=datetime.now(timezone.utc).isoformat())
                write(root / "progress.json", state)
        else:
            write(root / "progress.json", {"schema_version": 1, "execution": "NOT_RUN", "attempts": [],
                                          "scientific_verdict": "INCONCLUSIVE", "reason": "entry_qualification_or_authorization_failed",
                                          "finished_utc": datetime.now(timezone.utc).isoformat()})
    else:
        (preflight if args.command == "preflight" else execute)(args)


if __name__ == "__main__":
    main()
