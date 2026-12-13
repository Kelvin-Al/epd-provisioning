"""Task-owned four-GPU E/PD deployment with explicit CPU and drain contracts."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen

from ownership import process_identity, collect_groups, kill_groups

CONFIGS = {"e1m4": (1, 3, 4), "e2m4": (2, 2, 4), "e3m4": (3, 1, 4)}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, indent=2, allow_nan=False) + "\n").encode())


def owned(root, target):
    root, target = Path(root).resolve(), Path(target).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError("Task artifact escaped its owned root")
    return target


def cpu_partition(allowed):
    allowed = sorted(set(allowed))
    if len(allowed) != 32 or any(type(cpu) is not int or cpu < 0 for cpu in allowed):
        raise ValueError("Require the original allocated32 logical CPU set")
    return {"allocated_logical_ids": allowed, "client_logical_ids": allowed[-2:], "server_logical_ids": allowed[:-2],
            "scope": "Logical affinity partition, not exclusive physical cores"}


def affinity_command(code_root, command, cpus):
    return [sys.executable, "-B", str(Path(code_root) / "harness/exec_affinity.py"),
            "--cpus", ",".join(map(str, sorted(cpus))), "--", *map(str, command)]


def proxy_balance(path):
    if not Path(path).exists():
        return {"complete": False, "reason": "proxy_counter_missing"}
    count = {}; issues = []
    try:
        for line in Path(path).read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("event") in ("proxy_started", "proxy_finished"):
                key = row.get("request_id")
                count[key] = count.get(key, 0) + (1 if row["event"] == "proxy_started" else -1)
                if count[key] < 0:
                    issues.append("proxy_counter_underflow")
    except (OSError, ValueError):
        issues.append("proxy_counter_malformed")
    return {"complete": not issues and not any(count.values()), "active_proxy_calls": sum(max(0, value) for value in count.values()), "issues": issues}


def metric_values(lines, prefix):
    values = []
    for line in lines:
        if line.startswith(prefix + "{") or line.startswith(prefix + " "):
            value = float(line.split()[-1])
            if not math.isfinite(value) or value < 0:
                raise ValueError("Invalid queue metric")
            values.append(value)
    if not values:
        raise ValueError("Required queue metric missing")
    return values


def cpu_snapshot(policy, text=None):
    text = Path("/proc/stat").read_text() if text is None else text
    wanted = set(policy["allocated_logical_ids"])
    values = []
    for line in text.splitlines():
        fields = line.split()
        if not fields or not fields[0].startswith("cpu") or not fields[0][3:].isdigit():
            continue
        index = int(fields[0][3:])
        if index in wanted:
            values.append({"logical_id": index, "cumulative_ticks": [int(value) for value in fields[1:]],
                           "partition": "client" if index in policy["client_logical_ids"] else "server"})
    if {row["logical_id"] for row in values} != wanted:
        raise ValueError("Allocated logical CPU counters missing")
    return {"kind": "cpu_partition_snapshot", "time_ns": time.monotonic_ns(), "cpus": values,
            "scope": "OS counters on allocated logical CPUs; not exclusive physical-core or per-process attribution"}


def light_balance(paths):
    """Application-level pending work, not an exact CUDA-idle assertion."""
    pending = {}; api = {}; issues = []
    for path in sorted(paths):
        for index, line in enumerate(Path(path).read_text().splitlines()):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                issues.append("malformed_light_record")
                continue
            event, pid = row.get("event"), row.get("pid")
            if event == "guard_failure":
                issues.append("runtime_guard_failure")
            if event in ("api_started", "api_finished"):
                key = (pid, row.get("raw_request_id"))
                api[key] = api.get(key, 0) + (1 if event == "api_started" else -1)
                if api[key] < 0:
                    issues.append("API_counter_underflow")
            elif event in ("media_submitted", "processor_submitted", "native_worker_started", "encoder_worker_started"):
                key = (pid, row.get("work_id"))
                if key in pending:
                    issues.append("duplicate_pending_work_identity")
                pending[key] = True
            elif event in ("media_finished", "media_cancelled", "processor_finished", "processor_cancelled",
                           "native_worker_finished", "worker_complete", "worker_span"):
                key = (pid, row.get("work_id"))
                if key not in pending:
                    issues.append("work_terminal_without_start")
                pending.pop(key, None)
    return {"complete": not issues and not pending and not any(api.values()), "pending_work": len(pending),
            "active_API_calls": sum(max(0, count) for count in api.values()), "issues": sorted(set(issues)),
            "scope": "Observed API/media/processor/Python worker quiescence; no native-ready or CUDA timestamp fabricated"}


class Pool:
    def __init__(self, root, task_root, code_root, config_id, workload_id, settings, cpu_policy,
                 setup_deadline, arm_deadline, mode="on", role_modes=None, calibration_only=False, base_port=24700,
                 encoder_max_seqs=1, native_profile_roles=None):
        self.task_root = Path(task_root).resolve()
        self.root = owned(self.task_root, root)
        if self.root.exists() or config_id not in CONFIGS or mode not in ("off", "on"):
            raise ValueError("Require a fresh supported deployment")
        self.code_root, self.config_id, self.workload_id = Path(code_root), config_id, workload_id
        self.encoders, self.pd, self.media = CONFIGS[config_id]
        if type(encoder_max_seqs) is not int or encoder_max_seqs != 1 or config_id not in ('e1m4', 'e2m4', 'e3m4'):
            raise ValueError('Require B1/B4 and a supported four-GPU media4 split')
        self.encoder_max_seqs = encoder_max_seqs
        self.mode = mode
        self.role_modes = {"encoder": "on", "pd": "off"} if role_modes is None else dict(role_modes)
        if self.role_modes != {"encoder": "on", "pd": "off"}:
            raise ValueError("Selection observer roles must stay encoder on, PD off")
        self.native_profile_roles = {"encoder": "on", "pd": "off"} if native_profile_roles is None else dict(native_profile_roles)
        if (set(self.native_profile_roles) != {"encoder", "pd"}
                or self.native_profile_roles["encoder"] not in ("on", "off") or self.native_profile_roles["pd"] != "off"):
            raise ValueError("Native profile roles must explicitly select encoder on/off and PD off")
        from iv_contracts import validate_settings
        validate_settings(settings)
        self.settings, self.cpu_policy = settings, cpu_policy
        model, revision = settings.get("model"), settings.get("revision")
        if (not isinstance(model, str) or len(model.split('/')) != 2
                or any(not part or part in ('.', '..') or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-' for c in part) for part in model.split('/'))
                or not isinstance(revision, str) or len(revision) != 40 or any(c not in '0123456789abcdef' for c in revision)):
            raise ValueError("Require explicit model repository and immutable model revision")
        mm = settings.get("mm_processor_kwargs")
        kv = settings.get("kv_bytes")
        self.pd_gpu_memory_utilization = settings.get("pd_gpu_memory_utilization", 0.80)
        # An empty override for the declared 9B repository preserves its pinned
        # HF processor defaults. Do not substitute the 3B pixel-area policy.
        explicit_mm = (isinstance(mm, dict) and set(mm) == {"min_pixels", "max_pixels"}
                       and all(type(mm[key]) is int and mm[key] > 0 for key in mm)
                       and mm["min_pixels"] <= mm["max_pixels"])
        model_default_mm = model == 'OpenGVLab/InternVL2_5-8B' and mm == {}
        if ('kv_bytes' not in settings or kv is not None and (type(kv) is not int or kv <= 0)
                or any(type(settings.get(key)) is not int or settings[key] <= 0 for key in ("chunk_tokens", "max_model_len"))
                or not (explicit_mm or model_default_mm)
                or type(self.pd_gpu_memory_utilization) not in (int, float)
                or self.pd_gpu_memory_utilization not in (0.80, 0.85)):
            raise ValueError("Invalid explicit KV/context/chunk/native processor policy")
        if model == 'Qwen/Qwen3.5-9B' and self.pd_gpu_memory_utilization != 0.85:
            raise ValueError("The declared 9B primary requires explicit PD utilization0.85")
        self.setup_deadline, self.arm_deadline = setup_deadline, arm_deadline
        self.calibration_only, self.port = calibration_only, base_port
        self.processes, self.known, self.groups, self.roles = [], {}, set(), []
        self.metrics_lock = threading.Lock()
        self.deployment_id = self.root.relative_to(self.task_root).as_posix()
        self.cache = self.root / "ec-cache"
        self.status = {"execution": "starting", "config_id": config_id, "workload_id": workload_id,
                       "deployment_id": self.deployment_id, "encoders": self.encoders, "pd": self.pd,
                       "media_pool_per_encoder": self.media, "encoder_max_seqs": self.encoder_max_seqs, "pd_max_num_seqs": 128, "mode": mode, "role_modes": self.role_modes,
                       "native_profile_roles": self.native_profile_roles, "pd_gpu_memory_utilization": self.pd_gpu_memory_utilization,
                       "cpu_policy": cpu_policy, "started_mono_ns": time.monotonic_ns(), "calibration_only": calibration_only}

    def collect_owned(self):
        self.groups.update(collect_groups(os.getpid(), self.known))

    def start(self, label, command, environment, cpus):
        if time.monotonic() >= self.setup_deadline:
            raise TimeoutError("Shared deployment setup deadline")
        with (self.root / (label + ".log")).open("xb") as log:
            process = subprocess.Popen(affinity_command(self.code_root, command, cpus), env=environment,
                                       stdout=log, stderr=subprocess.STDOUT, start_new_session=True, cwd=self.root)
        self.processes.append(process)
        try:
            self.known[process.pid] = process_identity(process.pid)["starttime"]
        except (FileNotFoundError, ProcessLookupError):
            pass
        self.collect_owned()
        return process

    def healthy(self):
        self.collect_owned()
        if any(process.poll() is not None for process in self.processes):
            raise RuntimeError("Deployment child exited")

    def ready(self, pending):
        pending = dict(pending)
        while pending:
            self.healthy()
            for port in list(pending):
                left = self.setup_deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("Shared deployment setup deadline")
                try:
                    with urlopen(f"http://127.0.0.1:{port}/health", timeout=min(.5, left)):
                        pending.pop(port)
                except (URLError, TimeoutError):
                    pass
            if pending:
                time.sleep(min(.1, max(0, self.setup_deadline - time.monotonic())))

    def __enter__(self):
        self.root.mkdir(parents=True, exist_ok=False)
        write(self.root / "status.json", self.status)
        try:
            self.cache.mkdir()
            visible = os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",")
            if len(visible) != 4 or any(not gpu for gpu in visible):
                raise ValueError("Exactly four explicitly allocated GPUs required")
            probe = subprocess.run(["nvidia-smi", "--id=" + ",".join(visible), "--query-compute-apps=pid,used_gpu_memory",
                                    "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                   timeout=min(3, max(.01, self.setup_deadline - time.monotonic())))
            write(self.root / "initial-gpu-idle.json", {"returncode": probe.returncode,
                  "process_count": len(probe.stdout.strip().splitlines()) if probe.returncode == 0 else None,
                  "observed_mono_ns": time.monotonic_ns()})
            if probe.returncode != 0 or probe.stdout.strip():
                raise RuntimeError("Allocated GPUs not observed idle before deployment")
            pending = {}
            for index in range(4):
                encoder = index < self.encoders
                role, instance = ("encoder", index + 1) if encoder else ("pd", index - self.encoders + 1)
                port = self.port + index + 1
                role_dir = self.root / "traces" / f"{role}-{instance}"
                role_dir.mkdir(parents=True)
                native_dir = self.root / "epd-profile" / f"{role}-{instance}"
                native_dir.mkdir(parents=True)
                config = {"schema_version": 1, "config_id": self.config_id, "workload_id": self.workload_id,
                          "deployment_id": self.deployment_id, "role": role, "instance": instance,
                          "mode": self.role_modes[role], "pool_workers": self.media if encoder else 1,
                          "native_profile_enabled": self.native_profile_roles[role] == "on",
                          "candidate_media_workers": self.media, "encoder_max_seqs": self.encoder_max_seqs, "request_prefix": "sel4-", "auxiliary_work_calls": 0,
                          "cache_dir": str(self.cache), "deployment_root": str(self.root), "calibration_only": self.calibration_only,
                          "pd_clone_gate": str(self.root / "pd-clone-gate.json") if self.calibration_only and not encoder else None}
                config_path = self.root / "configs" / f"{role}-{instance}.json"
                write(config_path, config)
                environment = dict(os.environ)
                for key in list(environment):
                    if key.startswith("EPD_MECHANISM_") or key.startswith("EPD_SELECTION_"):
                        environment.pop(key)
                for key in ("VLLM_EPD_PROFILE_DIR", "VLLM_EPD_PD_DIAGNOSTICS", "EPD_EC_AUDIT_FILE"):
                    environment.pop(key, None)
                environment.update(CUDA_VISIBLE_DEVICES=visible[index], VLLM_MEDIA_LOADING_THREAD_COUNT=str(config["pool_workers"]),
                                   EPD_SELECTION_CONFIG=str(config_path), EPD_SELECTION_CONFIG_SHA256=sha(config_path),
                                   EPD_SELECTION_TRACE_DIR=str(role_dir), EPD_EC_AUDIT_FILE=str(self.root / f"ec-audit-{role}-{instance}.jsonl"),
                                   PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
                if config["native_profile_enabled"]:
                    environment["VLLM_EPD_PROFILE_DIR"] = str(native_dir)
                connector = {"ec_connector": "ECExampleConnector", "ec_role": "ec_producer" if encoder else "ec_consumer",
                             "ec_connector_extra_config": {"shared_storage_path": str(self.cache)}}
                command = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", os.environ["IV_TRANSFER_MODEL_DIR"], "--revision", self.settings["revision"],
                           "--host", "127.0.0.1", "--port", str(port), "--enforce-eager", "--disable-prefix-caching",
                           "--max-model-len", str(self.settings["max_model_len"]), "--max-num-seqs", str(self.encoder_max_seqs) if encoder else "128",
                           "--enable-request-id-headers", "--ec-transfer-config", json.dumps(connector),
                           "--mm-processor-kwargs", json.dumps(self.settings["mm_processor_kwargs"]), "--trust-remote-code", "--dtype", "bfloat16", "--served-model-name", self.settings["model"]]
                if encoder:
                    command += ["--mm-encoder-only", "--max-num-batched-tokens", "114688", "--renderer-num-workers", "1"]
                else:
                    command += ["--gpu-memory-utilization", str(self.pd_gpu_memory_utilization),
                                "--max-num-batched-tokens", str(self.settings["chunk_tokens"]), "--no-async-scheduling"]
                    if self.settings["kv_bytes"] is not None:
                        command += ["--kv-cache-memory-bytes", str(self.settings["kv_bytes"])]
                process = self.start(f"{role}-{instance}", command, environment, self.cpu_policy["server_logical_ids"])
                pending[port] = process
                self.roles.append({"role": role, "instance": instance, "port": port, "config_sha256": sha(config_path),
                                   "mode": config["mode"], "native_profile_enabled": config["native_profile_enabled"], "resolved_max_num_seqs": self.encoder_max_seqs if encoder else 128,
                                   "config_file": config_path.relative_to(self.root).as_posix(),
                                   "server_command_sha256": hashlib.sha256(json.dumps(command).encode()).hexdigest()})
            self.ready(pending)
            original = self.code_root / "source/proxy/disagg_epd_proxy.py"
            text = original.read_text(encoding="utf-8")
            anchor = "    mm_items = extract_mm_items(orig_request)\n"
            if text.count(anchor) != 1:
                raise ValueError("Frozen proxy context differs")
            text = text.replace(anchor, anchor + '    for _idx, _item in enumerate(mm_items):\n        _item["uuid"] = hashlib.sha256(f"selection:{req_id}:{_idx}".encode()).hexdigest()\n', 1)
            uvicorn_anchor = "    uvicorn.run(\n"
            if text.count(uvicorn_anchor) != 1:
                raise ValueError("Frozen proxy ASGI context differs")
            text = text.replace(uvicorn_anchor, "    from proxy_observer import attach as attach_selection_observer\n    attach_selection_observer(app)\n" + uvicorn_anchor, 1)
            compile(text, str(original), "exec")
            proxy = self.root / "proxy.py"
            proxy.write_text(f"import sys\nsys.path.insert(0,{str(self.code_root / 'harness')!r})\nsys.path.insert(0,{str(original.parent)!r})\n__file__={str(original)!r}\nexec(compile({text!r},__file__,'exec'))\n", encoding="utf-8")
            proxy_config = self.root / "configs/proxy.json"
            write(proxy_config, {"config_id": self.config_id, "deployment_id": self.deployment_id})
            proxy_environment = {**os.environ, "EPD_SELECTION_PROXY_CONFIG": str(proxy_config),
                                 "EPD_SELECTION_PROXY_CONFIG_SHA256": sha(proxy_config),
                                 "EPD_SELECTION_PROXY_LOG": str(self.root / "proxy-observer.jsonl")}
            process = self.start("proxy", [sys.executable, "-B", str(proxy), "--host", "127.0.0.1", "--port", str(self.port),
                                           "--encode-servers-urls", ",".join(self.url(row) for row in self.roles if row["role"] == "encoder"),
                                           "--decode-servers-urls", ",".join(self.url(row) for row in self.roles if row["role"] == "pd")],
                                 proxy_environment, self.cpu_policy["server_logical_ids"])
            self.ready({self.port: process})
            deployment_config = {**self.status, "roles": self.roles, "settings": self.settings,
                                 "proxy_source_sha256": sha(original), "adapted_proxy_sha256": hashlib.sha256(text.encode()).hexdigest()}
            write(self.root / "deployment-config.json", deployment_config)
            self.status.update(execution="ready", roles=self.roles, ready_mono_ns=time.monotonic_ns(),
                               deployment_config_sha256=sha(self.root / "deployment-config.json"))
            write(self.root / "status.json", self.status)
            self.metric_stop = threading.Event()
            (self.root / "metrics.jsonl").touch(exist_ok=False)
            self.metric_thread = threading.Thread(target=self.metrics, daemon=True)
            self.metric_thread.start()
            return self
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise

    @staticmethod
    def url(role):
        return f"http://127.0.0.1:{role['port']}"

    def snapshot(self, deadline):
        result = []
        prefixes = ("vllm:num_requests_running", "vllm:num_requests_waiting", "vllm:request_success_total",
                    "vllm:mm_cache_queries_total", "vllm:mm_cache_hits_total", "vllm:kv_cache_usage_perc", "vllm:num_preemptions")
        for role in self.roles:
            begin = time.monotonic_ns()
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Queue scrape deadline")
            try:
                with urlopen(self.url(role) + "/metrics", timeout=min(.5, left)) as response:
                    values = [line for line in response.read().decode().splitlines() if line.startswith(prefixes)]
                result.append({"role": role["role"], "instance": role["instance"], "port": role["port"],
                               "start_ns": begin, "end_ns": time.monotonic_ns(), "metrics": values})
            except (URLError, TimeoutError) as error:
                result.append({"role": role["role"], "instance": role["instance"], "start_ns": begin,
                               "end_ns": time.monotonic_ns(), "error_category": type(error).__name__, "metrics": []})
        return result

    def metrics(self):
        with (self.root / "metrics.jsonl").open("a") as stream:
            while not self.metric_stop.is_set():
                try:
                    values = self.snapshot(time.monotonic() + 3)
                except Exception as error:
                    values = [{"kind": "collector_error", "error_category": type(error).__name__, "time_ns": time.monotonic_ns()}]
                values.append({"kind": "host_load", "time_ns": time.monotonic_ns(), "load_average": os.getloadavg()})
                try:
                    values.append(cpu_snapshot(self.cpu_policy))
                except (OSError, ValueError) as error:
                    values.append({"kind": "cpu_partition_snapshot", "error_category": type(error).__name__, "time_ns": time.monotonic_ns()})
                with self.metrics_lock:
                    for row in values:
                        stream.write(json.dumps(row) + "\n")
                    stream.flush()
                self.metric_stop.wait(1)

    def capture_metrics(self, deadline, label):
        values = self.snapshot(deadline)
        with self.metrics_lock, (self.root / "metrics.jsonl").open("a") as stream:
            for row in values:
                stream.write(json.dumps({**row, "boundary_capture": label}) + "\n")
            stream.flush()
        return values

    def drain(self, deadline, label):
        deadline = min(deadline, self.arm_deadline)
        snapshots, consecutive = [], 0
        while time.monotonic() < deadline:
            self.healthy()
            snapshot = self.snapshot(deadline)
            light = light_balance((self.root / "traces").rglob("*.jsonl"))
            proxy = proxy_balance(self.root / "proxy-observer.jsonl")
            try:
                queues_zero = len(snapshot) == 4 and all(not row.get("error_category")
                    and all(value == 0 for prefix in ("vllm:num_requests_running", "vllm:num_requests_waiting")
                            for value in metric_values(row["metrics"], prefix)) for row in snapshot)
            except (ValueError, TypeError):
                queues_zero = False
            observed_ns = time.monotonic_ns()
            observed_before_deadline = observed_ns / 1e9 <= deadline
            consecutive = consecutive + 1 if observed_before_deadline and queues_zero and light["complete"] and proxy["complete"] else 0
            snapshots.append({"time_ns": observed_ns, "queues_zero": queues_zero, "light": light, "proxy": proxy,
                              "metrics": snapshot, "consecutive_empty_observations": consecutive,
                              "observed_before_deadline": observed_before_deadline})
            if not observed_before_deadline:
                break
            if consecutive >= 2:
                write(self.root / "drains" / (label + ".json"), {"complete": True, "observations": snapshots})
                return snapshots[-1]
            time.sleep(min(.2, max(0, deadline - time.monotonic())))
        write(self.root / "drains" / (label + ".json"), {"complete": False, "observations": snapshots})
        raise TimeoutError("Backend quiescence not established; following window is NOT_RUN")

    def source_qualification(self, client_source, runtime_qualification):
        if runtime_qualification.get("audit_verdict") != "PASS":
            raise ValueError("Fresh source/runtime qualification missing")
        hook_sha = sha(self.code_root / "harness/runtime_hook.py")
        role_rows = []
        for role in self.roles:
            ready = []
            scheduler_rows = []
            api_pids, worker_pids = set(), set()
            for path in (self.root / "traces" / f"{role['role']}-{role['instance']}").glob("*.jsonl"):
                for line in path.read_text().splitlines():
                    row = json.loads(line)
                    if row.get("event") == "runtime_ready":
                        ready.append(row)
                    if row.get("event") == "internvl_scheduler_config":
                        scheduler_rows.append(row)
                    if row.get("event") in ("api_started", "frontend_observed", "actual_tokens"):
                        api_pids.add(row.get("pid"))
                    if row.get("event") in ("physical_forward", "worker_span", "worker_complete", "native_worker_started"):
                        worker_pids.add(row.get("pid"))
            if not ready or any(row.get("hook_source_sha256") != hook_sha or row.get("config_sha256") != role["config_sha256"]
                                or row.get("role") != role["role"] or row.get("instance") != role["instance"]
                                or row.get("mode") != role["mode"]
                                or type(row.get("native_profile_enabled")) is not bool
                                or row["native_profile_enabled"] is not role["native_profile_enabled"] for row in ready):
                raise ValueError("Actual launched observer identity missing or mismatched")
            if any(not isinstance(row.get("effective_logical_cpu_ids"), list)
                   or not row["effective_logical_cpu_ids"]
                   or not set(row["effective_logical_cpu_ids"]).issubset(self.cpu_policy["server_logical_ids"]) for row in ready):
                raise ValueError("Server observer outside the frozen30 logical CPU partition")
            expected_max = self.encoder_max_seqs if role["role"] == "encoder" else 128
            if not scheduler_rows or any(row.get("resolved_max_num_seqs") != expected_max or row.get("pid") not in {r["pid"] for r in ready} for row in scheduler_rows):
                raise ValueError("Actual worker scheduler max_num_seqs missing or mismatched")
            role_rows.append({**role, "observed_pids": sorted({row["pid"] for row in ready}),
                              "observed_api_pids": sorted(pid for pid in api_pids if type(pid) is int),
                              "observed_worker_pids": sorted(pid for pid in worker_pids if type(pid) is int)})
        result = {"audit_verdict": "PASS", "scope": "Source capability qualification; per-request evidence is independently audited",
                  "source_sha256": {"client": sha(client_source), "lightweight_hook": hook_sha}, "config_id": self.config_id,
                  "config_sha256": self.status["deployment_config_sha256"], "mode": self.mode, "roles": role_rows,
                  "native_profile_roles": self.native_profile_roles,
                  "cpu_policy": self.cpu_policy, "runtime_qualification_sha256": runtime_qualification.get("record_sha256"),
                  "proxy_observer": {"source_sha256": sha(self.code_root / "harness/proxy_observer.py"), "file": "proxy-observer.jsonl"},
                  "capture_contract": {"schema": "epd-selection-batching-v1", "actual_tokens": True, "physical_forward": True,
                                       "cache_decisions": True, "one_image_per_request": True, "canonical_request_ids": True}}
        write(self.root / "source-qualification.json", result)
        return result

    def __exit__(self, kind, value, tb):
        end = min(time.monotonic() + 60, self.arm_deadline)
        if hasattr(self, "metric_stop"):
            self.metric_stop.set()
            self.metric_thread.join(timeout=min(4, max(0, end - time.monotonic())))
        self.collect_owned()
        kill_groups(self.groups, signal.SIGTERM, self.known)
        graceful = min(end, time.monotonic() + 10)
        for process in reversed(self.processes):
            if time.monotonic() >= graceful:
                break
            try:
                process.wait(timeout=max(.001, graceful - time.monotonic()))
            except subprocess.TimeoutExpired:
                pass
        self.collect_owned()
        kill_groups(self.groups, signal.SIGKILL, self.known)
        for process in reversed(self.processes):
            if time.monotonic() >= end:
                break
            try:
                process.wait(timeout=min(2, max(.001, end - time.monotonic())))
            except subprocess.TimeoutExpired:
                pass
        idle, observations = False, []
        while time.monotonic() < end - .1:
            try:
                result = subprocess.run(["nvidia-smi", "--id=" + os.environ["CUDA_VISIBLE_DEVICES"],
                                         "--query-compute-apps=pid,used_gpu_memory", "--format=csv,noheader,nounits"],
                                        capture_output=True, text=True, timeout=min(2, max(.01, end - time.monotonic())))
                observations.append({"time_ns": time.monotonic_ns(), "returncode": result.returncode,
                                     "process_count": len(result.stdout.strip().splitlines()) if result.returncode == 0 else None})
                if result.returncode == 0 and not result.stdout.strip():
                    idle = True
                    break
            except (OSError, subprocess.TimeoutExpired):
                observations.append({"time_ns": time.monotonic_ns(), "status": "probe_unavailable"})
            time.sleep(min(.2, max(0, end - time.monotonic())))
        removed = not self.cache.exists()
        if idle and not removed and time.monotonic() < end - 1:
            # Cleanup is a separate owned process so slow filesystem deletion
            # cannot silently extend the sixty-second deployment boundary.
            cleanup_script = self.code_root / "harness/cache_cleanup.py"
            process = subprocess.Popen(affinity_command(self.code_root, [sys.executable, "-B", str(cleanup_script),
                                       "--deployment", str(self.root), "--cache", str(self.cache)], self.cpu_policy["server_logical_ids"]),
                                       start_new_session=True)
            try:
                self.known[process.pid] = process_identity(process.pid)["starttime"]
            except (FileNotFoundError, ProcessLookupError):
                pass
            self.processes.append(process)
            try:
                process.wait(timeout=max(.01, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                self.collect_owned()
                kill_groups(self.groups, signal.SIGKILL, self.known)
            removed = not self.cache.exists()
        self.status.update(execution="failed" if kind else "completed", error_category=kind.__name__ if kind else None,
                           children_reaped=all(process.poll() is not None for process in self.processes), allocated_gpus_idle=idle,
                           gpu_idle_observations=observations, ec_directory_removed=removed, finished_mono_ns=time.monotonic_ns(),
                           cleanup_deadline_mono_s=end, cleanup_deadline_reached=time.monotonic() > end,
                           metrics_collector_stopped=not getattr(self, "metric_thread", None) or not self.metric_thread.is_alive())
        write(self.root / "status.json", self.status)
        if not idle or not self.status["children_reaped"] or not removed or self.status["cleanup_deadline_reached"] or not self.status["metrics_collector_stopped"]:
            raise RuntimeError("Owned deployment cleanup not fully verified")
