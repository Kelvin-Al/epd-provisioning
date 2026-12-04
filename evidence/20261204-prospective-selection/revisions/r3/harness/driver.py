"""Bounded prospective selection controller. No outcome-dependent retries.

All source/input and scientific rules are frozen externally before this entry.
Calendar and resource authorization are explicit arguments plus signed-by-hash
local records. This process never submits, cancels or queries Slurm jobs.
"""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from ownership import process_identity, collect_groups, kill_groups
from pool import Pool, CONFIGS, affinity_command, owned, sha, write
from qualification import verify_inventory
import pd_profile
import resume as resume_tools

WORKLOADS = ("frontend_png_o8", "decoder_jpeg_o64")


def load(path):
    return json.loads(Path(path).read_bytes())


def epoch(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Explicit UTC offset required")
    return parsed.timestamp()


def utc_from_mono(value):
    return datetime.fromtimestamp(time.time() + value - time.monotonic(), timezone.utc).isoformat()


def resource_deadline(authority, allocation, ledger, deadline_utc, last_start_utc, maximum_gpu_hours, maximum_wall_seconds, now=None, mandatory_remaining=3840 + 30 * 900 + 60):
    now = time.time() if now is None else now
    if allocation.get("state") != "RUNNING" or allocation.get("gpu_count") != 4 or allocation.get("cpu_count") != 32:
        raise ValueError("Four-H800/32-logical-CPU running allocation metadata required")
    if (authority.get("max_simultaneous_h800_gpus") != 4 or maximum_gpu_hours != authority.get("max_cumulative_reserved_gpu_hours")
            or maximum_wall_seconds != authority.get("allocation_minutes_total_max") * 60
            or epoch(deadline_utc) != epoch(authority["gpu_hard_stop_utc"])
            or epoch(last_start_utc) != epoch(authority["latest_full_budget_actual_start_utc"])):
        raise ValueError("Explicit grant arguments differ from governing authority")
    charged = ledger.get("charged_reserved_gpu_hours")
    remaining = ledger.get("remaining_reserved_gpu_hours")
    if (ledger.get("all_prior_allocations_terminal") is not True or ledger.get("cap_reserved_gpu_hours") != maximum_gpu_hours
            or type(charged) not in (int, float) or type(remaining) not in (int, float)
            or not all(math.isfinite(v) and v >= 0 for v in (charged, remaining))
            or charged + remaining > maximum_gpu_hours + 1e-9):
        raise ValueError("Authoritative prior-resource ledger unknown or inconsistent")
    start, end = epoch(allocation["start_utc"]), epoch(allocation["end_utc"])
    if not start <= now < end or start > epoch(last_start_utc) or end <= start:
        raise ValueError("Actual allocation does not satisfy full-budget calendar admission")
    end = min(end, epoch(deadline_utc), epoch(authority["deadline_utc"]), start + maximum_wall_seconds,
              start + remaining / 4 * 3600)
    # The allocation/resource values are upper bounds. A one-second rounded
    # end or charged failed attempt may reduce optional reserve, never science.
    if end - now < mandatory_remaining:
        raise ValueError("Mandatory complete profiles,30deployments and final cleanup cannot fit")
    return end


def execution_end(resource_end, explicit_utc, now=None, mandatory_remaining=3840 + 30 * 900 + 60):
    now = time.time() if now is None else now
    explicit = epoch(explicit_utc)
    if not math.isfinite(explicit) or explicit > resource_end or explicit - now < mandatory_remaining:
        raise ValueError("Actual driver deadline cannot fit complete mandatory stages or exceeds resource authority")
    return explicit


def validate_order(policy):
    execution = policy["execution_order"]
    order = [{"workload_id": w, "block": block["block"], "config_id": c,
              "diagnostic_position": block["diagnostic_position"]}
             for block in execution["blocks"] for w in block["workloads"] for c in block["configurations"]]
    expected = {(w, b, c) for w in WORKLOADS for b in (1, 2, 3) for c in CONFIGS}
    if not isinstance(order, list) or len(order) != 24:
        raise ValueError("Explicit frozen24-deployment validation_order required")
    tuples = [(r.get("workload_id"), r.get("block"), r.get("config_id")) for r in order]
    if len(set(tuples)) != 24 or set(tuples) != expected:
        raise ValueError("Validation order must contain all workload/block/config slots exactly once")
    if execution.get("load_ids_each_deployment") != ["low", "high"] or any(r["diagnostic_position"] not in ("before_prediction_selected_main", "after_prediction_selected_main") for r in order):
        raise ValueError("Frozen low/high and matched diagnostic order missing")
    return order


def validate_window(document, policy):
    phase = document.get("phase")
    expected = {"service": ("absolute_open_loop", 300, 60, 240, policy["service"]["max_client_inflight"]),
                "calibration_open": ("absolute_open_loop", 30, 0, 30, policy["service"]["max_client_inflight"]),
                "profile_serial": ("serial", 120, 0, 120, 1), "profile_backlog": ("closed_loop", 20, 0, 20, 32),
                "warm": ("serial", 90, 0, 90, 1)}
    actual = tuple(document.get(key) for key in ("arrival_policy", "duration_s", "primary_start_s", "primary_end_s", "max_inflight"))
    if phase not in expected or actual != expected[phase]:
        raise ValueError("Input phase/window/inflight policy differs from central protocol")
    if document.get("slo") != {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None, "ttft_clock": "planned_offer"}:
        raise ValueError("Frozen SLO clock/limits differ")
    return phase


def profile_inputs_check(code, prepared, static_input_sha256):
    manifest = Path(prepared) / "profile-schedules-manifest.json"
    mirror = Path(code) / "input-identities/profile-schedules-manifest.json"
    expected = sha(mirror)
    if sha(manifest) != expected or load(manifest).get("source_input_manifest_sha256") != static_input_sha256:
        raise ValueError("Initial profile schedules are not bound to frozen code/static input")
    return verify_inventory(prepared, manifest, expected)


class Commands:
    def __init__(self, controller):
        self.controller = controller; self.known = {}; self.groups = set(); self.index = 0

    def command(self, label, args, deadline, client=False, health=None):
        c = self.controller; deadline = min(deadline, c.phase_deadline, c.deadline - 20)
        if time.monotonic() >= deadline:
            raise TimeoutError("Command admission deadline")
        directory = c.output / "commands"; directory.mkdir(exist_ok=True)
        prefix = directory / f"{self.index:04d}-{label}"; self.index += 1
        command = affinity_command(c.code, [sys.executable, "-B", *map(str, args)], c.cpu["client_logical_ids"] if client else c.cpu["server_logical_ids"])
        start = time.monotonic_ns(); interrupted = False
        with prefix.with_suffix(".log").open("xb") as stream:
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
                                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        try:
            self.known[process.pid] = process_identity(process.pid)["starttime"]
            while process.poll() is None:
                self.groups.update(collect_groups(os.getpid(), self.known))
                if health:
                    health()
                if time.monotonic() >= deadline:
                    interrupted = True
                    raise TimeoutError("Owned command reached absolute phase deadline")
                time.sleep(.05)
        finally:
            if process.poll() is None:
                self.groups.update(collect_groups(os.getpid(), self.known))
                kill_groups(self.groups, signal.SIGTERM, self.known)
                try:
                    process.wait(timeout=min(2, max(.001, c.deadline - time.monotonic() - 10)))
                except subprocess.TimeoutExpired:
                    self.groups.update(collect_groups(os.getpid(), self.known))
                    kill_groups(self.groups, signal.SIGKILL, self.known)
                    try:
                        process.wait(timeout=min(2, max(.001, c.deadline - time.monotonic() - 5)))
                    except subprocess.TimeoutExpired:
                        pass
            write(prefix.with_suffix(".json"), {"label": label, "command": command, "started_mono_ns": start,
                  "finished_mono_ns": time.monotonic_ns(), "deadline_mono_s": deadline, "returncode": process.poll(),
                  "forced_interruption": interrupted, "client_partition": client})
        if process.poll() != 0:
            raise RuntimeError("Command failed; all outputs retained: " + label)


class Controller:
    def __init__(self, args):
        self.args = args; self.root = args.root.resolve(); self.code = args.code_root.resolve(); self.prepared = args.prepared.resolve()
        self.output = owned(self.root, args.output)
        if self.output.exists() or not self.code.is_relative_to(self.root) or not self.prepared.is_relative_to(self.root):
            raise ValueError("Require fresh task-owned results and task-owned source/inputs")
        authority, allocation, ledger = map(load, (args.authority, args.allocation, args.prior_ledger))
        resume_values = [getattr(args, name, None) for name in ("resume_manifest", "resume_manifest_sha256", "resume_approval", "resume_approval_sha256")]
        if any(resume_values) and not all(resume_values):
            raise ValueError("All four explicit resume identity arguments are required together")
        self.resuming = all(resume_values)
        if self.resuming and getattr(args, "resume_source_root", None) is None:
            args.resume_source_root = self.root / "resume-source"
        elif not self.resuming and getattr(args, "resume_source_root", None) is not None:
            raise ValueError("Resume source requires the complete approved resume identity")
        mandatory = resume_tools.MANDATORY_SECONDS if self.resuming else 3840 + 30 * 900 + 60
        if str(allocation.get("job_id")) != args.allocation_id or allocation.get("source_qualification_passed") is not True:
            raise ValueError("Actual allocation ID/fresh source admission mismatch")
        end = resource_deadline(authority, allocation, ledger, args.deadline_utc, args.last_full_start_utc,
                                args.max_gpu_hours, args.max_wall_seconds, mandatory_remaining=mandatory)
        end = execution_end(end, args.execution_deadline_utc, mandatory_remaining=mandatory)
        self.deadline = time.monotonic() + end - time.time()
        self.phase_deadline = self.deadline - 20
        self.policy = load(args.policy); self.order = validate_order(self.policy)
        if sha(args.policy) != args.policy_sha256:
            raise ValueError("Frozen central policy identity differs")
        self.runtime = load(args.runtime_qualification)
        if self.runtime.get("audit_verdict") != "PASS":
            raise ValueError("Fresh global source/runtime capability missing")
        self.runtime["record_sha256"] = sha(args.runtime_qualification)
        if self.runtime.get("code_manifest_sha256") != args.code_manifest_sha256:
            raise ValueError("Code manifest differs from freshly qualified source")
        verify_inventory(self.code, args.code_manifest, args.code_manifest_sha256)
        if self.resuming and (not Path(args.resume_manifest).resolve().is_relative_to(self.code)
                or sha(args.resume_manifest) != args.resume_manifest_sha256):
            raise ValueError("Approved resume manifest must be in frozen task code")
        if self.resuming:
            manifest_relative = Path(args.resume_manifest).resolve().relative_to(self.code).as_posix()
            entries = {row["path"]: row["sha256"] for row in load(args.code_manifest)["files"]}
            if entries.get(manifest_relative) != args.resume_manifest_sha256:
                raise ValueError("Code inventory does not pin the exact resume manifest")
        self.cpu = self.runtime["cpu_policy"]
        if len(self.cpu["allocated_logical_ids"]) != 32 or len(self.cpu["client_logical_ids"]) != 2 or len(self.cpu["server_logical_ids"]) != 30:
            raise ValueError("Frozen logicalCPU partition missing")
        resources = self.policy["resources"]
        self.settings = {"model": resources["model"], "revision": resources["model_revision"],
                         "kv_bytes": resources["PD_KV_cache_bytes_each"], "chunk_tokens": resources["PD_chunk_tokens"],
                         "max_model_len": resources["max_model_len"],
                         "mm_processor_kwargs": {"min_pixels": resources["min_pixels"], "max_pixels": resources["max_pixels"]}}
        self.output.mkdir(parents=True)
        self.state = {"schema_version": 1, "scientific_verdict": "INCONCLUSIVE", "phase": "preparing", "attempts": [],
                      "allocation_id": args.allocation_id, "source_sha256": {"policy": sha(args.policy), "authority": sha(args.authority),
                       "allocation": sha(args.allocation), "prior_ledger": sha(args.prior_ledger), "runtime": sha(args.runtime_qualification),
                       "driver": sha(__file__)}, "planned_headline": self.order, "diagnostics_planned": 6,
                      "deadline_utc": utc_from_mono(self.deadline), "started_mono_ns": time.monotonic_ns(), "cost_intervals": []}
        self.commands = Commands(self); self.common = []; self.empirical = []; self.active = None
        self.frozen_artifacts = {}; self.frozen_prepared_sha256 = None
        self.save()

    def save(self):
        write(self.output / "status.json", self.state)

    def inputs_check(self, final=False):
        final = final or self.frozen_prepared_sha256 is not None
        verify_inventory(self.code, self.args.code_manifest, self.args.code_manifest_sha256)
        for path, expected in self.frozen_artifacts.items():
            if sha(path) != expected:
                raise ValueError("Prospective prediction/review artifact changed after approval")
        if sha(self.prepared / "input-manifest.json") != self.args.input_manifest_sha256:
            raise ValueError("Original frozen static input inventory changed")
        profile_inputs_check(self.code, self.prepared, self.args.input_manifest_sha256)
        manifest = self.prepared / ("prepared-manifest.json" if final else "input-manifest.json")
        if final and sha(manifest) != self.frozen_prepared_sha256:
            raise ValueError("Final schedules changed after prospective candidate freeze")
        verify_inventory(self.prepared, manifest, sha(manifest))
        if self.runtime["source_sha256"]["client"] != sha(self.code / "harness/client_v2.py"):
            raise ValueError("Actual invoked v2 client differs from fresh frozen source")

    def client(self, pool, manifest, output, phase_deadline, label, remaining_windows=0):
        doc = load(manifest)
        validate_window(doc, self.policy)
        end = min(phase_deadline, pool.arm_deadline - 60, self.deadline - 60) - remaining_windows * 330
        # Preparation is outside the client's measured clock, inside this whole
        # deployment deadline. Never hard-limit this process to duration+drain.
        if time.monotonic() + doc["duration_s"] + 30 >= end:
            raise TimeoutError("Full client window plus shared drain cannot fit")
        command = [self.code / "harness/client_v2.py", "run" if doc["arrival_policy"] == "absolute_open_loop" else "run-profile",
                   "--inputs", self.prepared, "--manifest", manifest, "--endpoint", f"http://127.0.0.1:{pool.port}/v1/chat/completions",
                   "--output", output, "--deployment-id", pool.deployment_id, "--drain", "30", "--deadline-utc", utc_from_mono(end),
                   "--last-dispatch-utc", self.args.last_dispatch_utc, "--cpu-affinity", ",".join(map(str, self.cpu["client_logical_ids"]))]
        # A request-limited warm/serial phase can end early; its nominal profile
        # safety duration is not silently shortened by the external phase cap.
        self.commands.command(label, command, end, client=True, health=pool.healthy)
        run = load(output / "run.json")
        if run.get("status") != "completed":
            raise RuntimeError("Client interruption/exception retained")
        drain_end = min(end, run["drain_deadline_mono_ns"] / 1e9)
        pool.drain(drain_end, label)
        return run

    def warm(self, pool):
        manifest = self.prepared / "profiles" / pool.workload_id / "warm/manifest.json"
        validate_window(load(manifest), self.policy)
        # Setup/warm total180 (or120 empirical) is an external absolute cap;
        # the request-limited client's declared120s guard stays unchanged.
        command = [self.code / "harness/client_v2.py", "run-profile", "--inputs", self.prepared, "--manifest", manifest,
                   "--endpoint", f"http://127.0.0.1:{pool.port}/v1/chat/completions", "--output", pool.root / "warm",
                   "--deployment-id", pool.deployment_id, "--drain", "30", "--deadline-utc", utc_from_mono(pool.arm_deadline - 60),
                   "--last-dispatch-utc", self.args.last_dispatch_utc, "--cpu-affinity", ",".join(map(str, self.cpu["client_logical_ids"]))]
        self.commands.command("warm", command, pool.setup_deadline, client=True, health=pool.healthy)
        if load(pool.root / "warm/run.json").get("status") != "completed":
            raise RuntimeError("Warmup interrupted")
        pool.drain(pool.setup_deadline, "warm")
        pool.source_qualification(self.code / "harness/client_v2.py", self.runtime)

    def audit(self, deployment, phase, manifest, label):
        output = deployment / (label + "-audit.json")
        args = [self.code / "validator/selection_audit_v2.py", "--run-dir", phase, "--inputs", self.prepared,
                "--manifest", manifest, "--client-source", self.code / "harness/client_v2.py", "--source-qualification", deployment / "source-qualification.json",
                "--artifact-root", deployment, "--output", output]
        for path in sorted((deployment / "traces").rglob("*.jsonl")):
            args += ["--lightweight-trace", path]
        for path in sorted(deployment.glob("ec-audit-*.jsonl")):
            args += ["--cache-trace", path]
        self.commands.command("audit-" + label, args, self.deadline - 60)
        return output

    def deployment(self, relative, workload, config, cap, setup, mode, action, role_modes=None):
        self.inputs_check(final=(relative.startswith("validation/") or relative.startswith("diagnostics/")))
        begin = time.monotonic(); end = min(begin + cap, self.phase_deadline, self.deadline - 20)
        if end - begin < cap - 1e-6:
            raise TimeoutError("Whole deployment cap cannot fit; no partial launch")
        path = self.output / relative
        row = {"deployment": path.relative_to(self.root).as_posix(), "workload_id": workload, "config_id": config, "mode": mode,
               "status": "running", "started_mono_ns": time.monotonic_ns(), "cap_seconds": cap}
        self.state["attempts"].append(row); self.save(); self.active = path
        try:
            with Pool(path, self.root, self.code, config, workload, self.settings, self.cpu,
                      min(begin + setup, end - 60), end, mode=mode, role_modes=role_modes,
                      calibration_only=relative.startswith("profiles/"), base_port=self.policy.get("base_port", 24700)) as pool:
                self.warm(pool)
                action(pool)
            row["status"] = "completed"
            return pool
        except BaseException as error:
            row.update(status="failed", error_category=type(error).__name__)
            raise
        finally:
            row["finished_mono_ns"] = time.monotonic_ns()
            self.state["cost_intervals"].append({"label": relative, "start_mono_ns": row["started_mono_ns"],
                                               "end_mono_ns": row["finished_mono_ns"], "allocated_gpu_count": 4,
                                               "reserved_gpu_hours": (row["finished_mono_ns"] - row["started_mono_ns"]) / 1e9 / 3600 * 4})
            self.active = None; self.save()

    def empirical_reduce(self, pool):
        low = pool.root / "open-low"; high = pool.root / "open-high"
        la = self.audit(pool.root, low, self.prepared / f"profiles/{pool.workload_id}/open-low/manifest.json", "open-low")
        ha = self.audit(pool.root, high, self.prepared / f"profiles/{pool.workload_id}/open-high/manifest.json", "open-high")
        out = pool.root / "empirical-profile.json"
        self.commands.command("reduce-empirical", [self.code / "predictor/reduce_empirical.py", "--campaign-root", self.root,
            "--deployment", pool.root, "--prepared", self.prepared, "--workload", pool.workload_id, "--config-id", pool.config_id,
            "--low-dir", low, "--high-dir", high, "--low-audit", la, "--high-audit", ha, "--output", out], self.deadline - 60)
        self.empirical.append({"workload_id": pool.workload_id, "config_id": pool.config_id, "file": out.relative_to(self.root).as_posix(), "sha256": sha(out)})

    def common_workload(self, workload):
        previous_phase_deadline = self.phase_deadline
        self.phase_deadline = min(previous_phase_deadline, time.monotonic() + 960)
        seeds = None; drains = {}; pd_error = None
        def A(pool):
            nonlocal seeds, pd_error
            self.client(pool, self.prepared / f"profiles/{workload}/serial/manifest.json", pool.root / "profile_serial", pool.arm_deadline - 60, "serial")
            self.client(pool, self.prepared / f"profiles/{workload}/backlog/manifest.json", pool.root / "profile_backlog", pool.arm_deadline - 60, "A-backlog")
            try:
                seeds = pd_profile.export_seeds(pool, self.prepared, workload)
            except (ValueError, KeyError, OSError) as error:
                pd_error = type(error).__name__
                return  # unknown PD reference is retained; never fallback to raw media
            for level in (32, 64):
                pd_profile.prepare_level(pool, seeds, level)
                pool.capture_metrics(pool.arm_deadline - 60, f"pd-C{level}-before")
                self.commands.command(f"PD-C{level}", [self.code / "harness/pd_profile.py", "--deployment", pool.root, "--level", str(level),
                    "--deadline-utc", utc_from_mono(pool.arm_deadline - 60), "--cpu-affinity", ",".join(map(str, self.cpu["client_logical_ids"]))],
                    pool.arm_deadline - 60, client=True, health=pool.healthy)
                run = load(pool.root / f"pd_isolation/level{level}/pd1/run.json")
                pool.drain(min(pool.arm_deadline - 60, run["drain_end_mono_ns"] / 1e9), f"pd-C{level}")
                pool.capture_metrics(pool.arm_deadline - 60, f"pd-C{level}-after")
                drains[level] = True
                write(pool.root / "pd-clone-gate.json", {"enabled": False})
        a = self.deployment(f"profiles/{workload}/common/A", workload, "e1m1", 570, 120, "off", A,
                            role_modes={"encoder": "on", "pd": "off"})
        if seeds is not None:
            pd_profile.summarize(a, seeds, drains)
        else:
            write(a.root / "pd_isolation/pdprofile.json", {"schema_version": 1, "kind": "baseline_cached_embedding_PD_isolation", "workload_id": workload,
                "baseline_config_id": "e1m1", "levels": [], "qualification": {"status": "INCONCLUSIVE", "error_category": pd_error},
                "PD_runtime": {"kv_cache_bytes": 8589934592, "chunk_tokens": 512, "max_model_len": 8192},
                "calibration_entities_sha256": sha(self.prepared / f"entities/{workload}/calibration.jsonl"),
                "source_root_relative_to_common": "A/pd_isolation", "source_sha256": {}, "no_raw_media_fallback": True})
        def B(pool):
            self.client(pool, self.prepared / f"profiles/{workload}/backlog/manifest.json", pool.root / "profile_backlog", pool.arm_deadline - 60, "B-backlog")
            rate = pool.root / "profile_backlog/rate.json"
            self.commands.command("rate-from-backlog", [self.code / "predictor/predict.py", "rate-from-backlog", "--run-dir", pool.root / "profile_backlog",
                "--prepared", self.prepared, "--workload", workload, "--output", rate], pool.arm_deadline - 180, health=pool.healthy)
            self.commands.command("freeze-arrivals", [self.code / "inputs/arrival_windows.py", "build", "--prepared", self.prepared, "--rates", rate,
                "--workload", workload], pool.arm_deadline - 180, health=pool.healthy)
            for label in ("low", "high"):
                self.client(pool, self.prepared / f"profiles/{workload}/open-{label}/manifest.json", pool.root / ("open-" + label), pool.arm_deadline - 60, "open-" + label)
        b = self.deployment(f"profiles/{workload}/common/B", workload, "e1m1", 390, 120, "off", B)
        self.empirical_reduce(b)
        sa = self.audit(a.root, a.root / "profile_serial", self.prepared / f"profiles/{workload}/serial/manifest.json", "serial")
        ba = self.audit(b.root, b.root / "profile_backlog", self.prepared / f"profiles/{workload}/backlog/manifest.json", "backlog")
        common = a.root.parent; normalized = common / "common-profile.json"
        self.commands.command("normalize-common", [self.code / "predictor/reduce_common.py", "--campaign-root", self.root, "--deployment", common,
            "--resource-deployment", a.root, "--serial-dir", a.root / "profile_serial", "--backlog-dir", b.root / "profile_backlog",
            "--serial-artifact-root", a.root, "--backlog-artifact-root", b.root, "--serial-audit", sa, "--backlog-audit", ba,
            "--pd-profile", a.root / "pd_isolation/pdprofile.json", "--rate-file", b.root / "profile_backlog/rate.json", "--prepared", self.prepared,
            "--workload", workload, "--output", normalized], self.deadline - 60)
        self.common.append({"workload_id": workload, "file": normalized.relative_to(self.root).as_posix(), "sha256": sha(normalized)})
        self.phase_deadline = previous_phase_deadline

    def review(self, name, artifact, mandatory_remaining):
        directory = self.output / "freezes"; directory.mkdir(exist_ok=True)
        ready = directory / (name + "-ready.json"); token = directory / (name + "-reviewed.json")
        document = {"schema_version": 1, "stage": name, "artifact": artifact.relative_to(self.root).as_posix(), "artifact_sha256": sha(artifact),
                    "policy_sha256": self.args.policy_sha256, "driver_sha256": sha(__file__), "validation_started": False}
        write(ready, document)
        self.state.update(phase="awaiting_" + name + "_review", freeze_ready_file=ready.relative_to(self.root).as_posix()); self.save()
        maximum_wait = self.policy["profiles"]["review_wait_seconds_max_each"]
        if maximum_wait != 1200:
            raise ValueError("Explicit predeclared20-minute review cap missing")
        review_end = min(time.monotonic() + maximum_wait, self.deadline - mandatory_remaining)
        self.state["review_deadline_utc"] = utc_from_mono(review_end); self.save()
        while time.monotonic() < review_end:
            if token.exists():
                approved = load(token)
                if approved.get("audit_verdict") != "PASS" or approved.get("ready_sha256") != sha(ready) or approved.get("artifact_sha256") != sha(artifact):
                    raise ValueError("Review token not bound to current freeze")
                self.frozen_artifacts[artifact] = sha(artifact)
                self.state.setdefault("approved_freezes", []).append({"stage": name, "ready_sha256": sha(ready), "token_sha256": sha(token), "artifact_sha256": sha(artifact)})
                self.save()
                return
            time.sleep(.5)
        raise TimeoutError("Prospective freeze approval not received within allocation")

    def main(self):
        self.inputs_check()
        if self.resuming:
            candidate = resume_tools.install(self)
            self.inputs_check(final=True)
            self.phase_deadline = min(self.deadline - 20, time.monotonic() + resume_tools.PROFILE_SECONDS)
        else:
            self.state["phase"] = "common_profiles"; self.save()
            self.phase_deadline = min(self.deadline - 20, time.monotonic() + 3840)
            for workload in self.policy["workloads"]:
                if workload not in WORKLOADS:
                    raise ValueError("Unknown workload")
                self.common_workload(workload)
            self.commands.command("finalize-inputs", [self.code / "inputs/arrival_windows.py", "finalize", "--prepared", self.prepared], self.deadline - 60)
            index = self.output / "common-index.json"; write(index, {"kind": "common_baseline_only_index", "profiles": self.common})
            candidate = self.output / "candidate-freeze.json"
            self.commands.command("freeze-candidate", [self.code / "predictor/predict.py", "candidate", "--campaign-root", self.root,
                "--index", index, "--prepared", self.prepared, "--output", candidate], self.deadline - 60)
            self.frozen_prepared_sha256 = load(candidate)["complete_prepared_manifest_sha256"]
            if self.frozen_prepared_sha256 != sha(self.prepared / "prepared-manifest.json"):
                raise ValueError("Candidate not bound to current complete prepared inventory")
            remaining_profile_seconds = self.phase_deadline - time.monotonic()
            self.phase_deadline = self.deadline - 20
            self.review("candidate", candidate, mandatory_remaining=6 * 300 + 30 * 900 + 60)
            self.phase_deadline = min(self.deadline - 20, time.monotonic() + remaining_profile_seconds)
        self.state["phase"] = "empirical_calibration"; self.save()
        for workload in self.policy["workloads"]:
            for config in [c for c in self.policy["configuration_ids"] if c != "e1m1"]:
                if config not in CONFIGS or config == "e1m1":
                    raise ValueError("Unexpected nonbaseline empirical configuration")
                def action(pool):
                    for label in ("low", "high"):
                        self.client(pool, self.prepared / f"profiles/{workload}/open-{label}/manifest.json", pool.root / ("open-" + label), pool.arm_deadline - 60, "open-" + label)
                pool = self.deployment(f"profiles/{workload}/empirical/{config}", workload, config, 300, 120, "off", action)
                self.empirical_reduce(pool)
        index = self.output / "empirical-index.json"; write(index, {"kind": "calibration_empirical_only_index", "profiles": self.empirical})
        freeze = self.output / "all-methods-freeze.json"
        self.commands.command("freeze-empirical", [self.code / "predictor/predict.py", "empirical", "--campaign-root", self.root,
            "--index", index, "--candidate", candidate, "--output", freeze], self.deadline - 60)
        self.phase_deadline = self.deadline - 20
        self.review("all-methods", freeze, mandatory_remaining=30 * 900 + 60)
        candidate_rows = {r["workload_id"]: r for r in load(candidate)["workloads"]}
        self.state["phase"] = "validation"; self.save()
        diagnostics = set()
        remaining_deployments = 30
        for row in self.order:
            w, block, config = row["workload_id"], row["block"], row["config_id"]
            selected = candidate_rows[w]["diagnostic_config"]
            modes = (["on", "off"] if row["diagnostic_position"] == "before_prediction_selected_main" else ["off", "on"]) if config == selected else ["off"]
            for mode in modes:
                if time.monotonic() + remaining_deployments * 900 + 60 > self.deadline:
                    raise TimeoutError("All remaining complete900-second deployment caps no longer fit")
                stage = "validation" if mode == "off" else "diagnostics"
                def action(pool):
                    for i, label in enumerate(("low", "high")):
                        self.client(pool, self.prepared / f"windows/{w}/b{block}/{label}/manifest.json", pool.root / label,
                                    pool.arm_deadline - 60, label, remaining_windows=1 - i)
                pool = self.deployment(f"{stage}/b{block}/{w}/{config}", w, config, 900, 180, mode, action)
                for label in ("low", "high"):
                    self.audit(pool.root, pool.root / label, self.prepared / f"windows/{w}/b{block}/{label}/manifest.json", label)
                if mode == "on":
                    diagnostics.add((w, block))
                remaining_deployments -= 1
        if len(diagnostics) != 6:
            raise ValueError("All six frozen matched diagnostics were not attempted")
        self.state.update(phase="finished", execution="completed", finished_mono_ns=time.monotonic_ns()); self.save()


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "code-root", "prepared", "output", "authority", "policy", "allocation", "prior-ledger", "runtime-qualification", "code-manifest"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--policy-sha256", required=True); p.add_argument("--allocation-id", required=True)
    p.add_argument("--code-manifest-sha256", required=True); p.add_argument("--input-manifest-sha256", required=True)
    p.add_argument("--deadline-utc", required=True); p.add_argument("--last-dispatch-utc", required=True)
    p.add_argument("--execution-deadline-utc", required=True)
    p.add_argument("--last-full-start-utc", required=True); p.add_argument("--max-gpu-hours", type=float, required=True)
    p.add_argument("--max-wall-seconds", type=int, required=True)
    for name in ("resume-source-root", "resume-manifest", "resume-approval"):
        p.add_argument("--" + name, type=Path)
    p.add_argument("--resume-manifest-sha256"); p.add_argument("--resume-approval-sha256")
    return p


if __name__ == "__main__":
    args = parser().parse_args(); controller = None
    def requested_stop(number, frame):
        raise KeyboardInterrupt("Allocation stop requested")
    signal.signal(signal.SIGTERM, requested_stop)
    try:
        controller = Controller(args)
        os.sched_setaffinity(0, controller.cpu["server_logical_ids"])
        controller.main()
    except BaseException as error:
        if controller is not None:
            controller.state.update(phase="stopped", execution="failed", error_category=type(error).__name__,
                                    finished_mono_ns=time.monotonic_ns(), unattempted_policy_slots="NOT_RUN; no automatic retry")
            controller.save()
        raise
