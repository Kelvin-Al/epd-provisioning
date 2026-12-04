"""Bounded subclass of the byte-pinned main deployment; only MM size changes."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

MAIN_POOL_SHA256 = "3d320f62152d5bba952b36131b2d075f597a3f77c3810ec21febaad96a416f02"
OWNERSHIP_SHA256 = "c901ee151da4a17d570abce322682ed178fe5f932ffa8943286767b1e78bfdd4"
OLD_MM = {"min_pixels": 784, "max_pixels": 4064256}
NEW_MM = {"min_pixels": 1806336, "max_pixels": 1806336}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def replace_processor_size(command):
    command = list(command)
    if command[:2] != ["vllm", "serve"]:
        return command, False
    if command.count("--mm-processor-kwargs") != 1:
        raise ValueError("Expected exactly one frozen MM processor argument")
    index = command.index("--mm-processor-kwargs") + 1
    if index >= len(command) or json.loads(command[index]) != OLD_MM:
        raise ValueError("Frozen original MM processor argument changed")
    result = command[:]
    result[index] = json.dumps(NEW_MM)
    assert [(i, a, b) for i, (a, b) in enumerate(zip(command, result)) if a != b] == [(index, command[index], result[index])]
    return result, True


def pool_class(main_code):
    main_code = Path(main_code).resolve()
    source = main_code / "harness/pool.py"
    if digest(source) != MAIN_POOL_SHA256 or digest(main_code / "harness/ownership.py") != OWNERSHIP_SHA256:
        raise ValueError("Frozen main Pool/ownership source mismatch")
    sys.path.insert(0, str(main_code / "harness"))
    spec = importlib.util.spec_from_file_location("_natural_frozen_pool", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class NaturalPool(module.Pool):
        def __init__(self, root, source, cell, config, phase_deadline, cleanup_deadline, owned_root):
            if cell not in ("N1", "N4") or config["case"] != "N" or config["repeats"] != 3:
                raise ValueError("Natural study only permits the frozen no-aux N cases")
            if not Path(root).resolve().is_relative_to(Path(owned_root).resolve()) or Path(root).exists():
                raise ValueError("Require a fresh deployment inside the natural task root")
            super().__init__(root, source, cell, config)
            self.phase_deadline = phase_deadline
            self.cleanup_deadline = cleanup_deadline

        def start(self, label, command, env=None):
            updated, changed = replace_processor_size(command)
            if changed:
                self.status.update(global_min_pixels=1806336, global_max_pixels=1806336,
                                   resolved_mm_processor_kwargs=NEW_MM)
                record = {"label": label, "changed_flag_only": "--mm-processor-kwargs",
                          "before": OLD_MM, "after": NEW_MM,
                          "frozen_main_pool_sha256": MAIN_POOL_SHA256,
                          "before_command_sha256": hashlib.sha256(json.dumps(command).encode()).hexdigest(),
                          "after_command_sha256": hashlib.sha256(json.dumps(updated).encode()).hexdigest()}
                with (self.root / "command-contract.jsonl").open("a") as stream:
                    stream.write(json.dumps(record) + "\n")
            if time.monotonic() >= self.phase_deadline:
                raise TimeoutError("Natural setup execution deadline reached")
            return super().start(label, updated, env)

        def ready(self, pending):
            self.startup_deadline = min(self.startup_deadline, self.phase_deadline)
            pending = dict(pending)
            while pending:
                self.collect_owned()
                for port, process in list(pending.items()):
                    remaining = self.startup_deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError("Natural shared startup deadline")
                    if process.poll() is not None:
                        raise RuntimeError("worker_exited_during_startup")
                    try:
                        with module.urlopen(f"http://127.0.0.1:{port}/health", timeout=min(2, remaining)):
                            pending.pop(port)
                    except (module.URLError, TimeoutError):
                        pass
                if pending:
                    time.sleep(min(.2, max(0, self.startup_deadline - time.monotonic())))

        def __exit__(self, kind, value, tb):
            # The main cleanup can exceed thirty seconds. This separate study
            # retains its ownership logic but bounds every wait by one deadline.
            end = min(time.monotonic() + 30, self.cleanup_deadline)
            if hasattr(self, "metric_stop"):
                self.metric_stop.set()
                self.metric_thread.join(timeout=min(3, max(0, end - time.monotonic())))
            self.collect_owned()
            module.kill_groups(self.groups, signal.SIGTERM, self.known_pids)
            graceful_end = min(end, time.monotonic() + 5)
            for process in reversed(self.processes):
                if time.monotonic() >= graceful_end:
                    break
                try:
                    process.wait(timeout=max(.001, graceful_end - time.monotonic()))
                except subprocess.TimeoutExpired:
                    pass
            self.collect_owned()
            module.kill_groups(self.groups, signal.SIGKILL, self.known_pids)
            for process in reversed(self.processes):
                if time.monotonic() >= end:
                    break
                try:
                    process.wait(timeout=min(1, max(.001, end - time.monotonic())))
                except subprocess.TimeoutExpired:
                    pass
            observations = []
            idle = False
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
                time.sleep(min(.1, max(0, end - time.monotonic())))
            self.status.update(execution="failed" if kind else "completed", error_category=kind.__name__ if kind else None,
                               children_reaped=all(p.poll() is not None for p in self.processes),
                               allocated_gpus_idle=idle, gpu_idle_observations=observations,
                               finished_ns=time.monotonic_ns(), cleanup_cap_s=30,
                               cleanup_deadline_mono_s=self.cleanup_deadline,
                               cleanup_deadline_reached=time.monotonic() > self.cleanup_deadline,
                               cache_retained=True)
            module.write(self.root / "status.json", self.status)
            if not idle or not self.status["children_reaped"] or self.status["cleanup_deadline_reached"]:
                raise RuntimeError("Natural cleanup not verified; stop remaining attempts")

    return NaturalPool
