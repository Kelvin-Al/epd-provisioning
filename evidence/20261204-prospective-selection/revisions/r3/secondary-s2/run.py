"""Optional S2 entry; reuse the qualified controller methods without edits.

Owner host must invoke only after all original main/diagnostic deployments.
This executable neither submits nor queries allocations and never refits.
"""
import argparse
import importlib
import json
from pathlib import Path
import sys
import time
import hashlib

EXPECTED_INPUTS = "2316b054e0e47de5e8d8fe9ef36ec54a4f9de9474145f82b177651eaa991e505"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def primary_completed(status):
    if status.get("execution") != "completed" or status.get("phase") != "finished":
        return False
    expected_main = {(w, b, c) for w in ("frontend_png_o8", "decoder_jpeg_o64") for b in (1, 2, 3) for c in ("e1m1", "e1m4", "e2m1", "e2m4")}
    main, diagnostic = [], []
    for row in status.get("attempts", []):
        parts = Path(row.get("deployment", "")).parts
        category = "validation" if "validation" in parts else "diagnostics" if "diagnostics" in parts else None
        if category:
            at = parts.index(category)
            if len(parts) != at + 4 or parts[at + 1] not in ("b1", "b2", "b3") or row.get("status") != "completed":
                return False
            key = (row.get("workload_id"), int(parts[at + 1][1:]), row.get("config_id"))
            if parts[at + 2:] != (key[0], key[2]) or row.get("mode") != ("off" if category == "validation" else "on"):
                return False
            (main if category == "validation" else diagnostic).append(key)
    return (len(main) == 24 and set(main) == expected_main and len(diagnostic) == 6
            and {(w, b) for w, b, _ in diagnostic} == {(w, b) for w in ("frontend_png_o8", "decoder_jpeg_o64") for b in (1, 2, 3)}
            and len(set(diagnostic)) == 6)


def verify_before_import(code, manifest, expected):
    if sha(manifest) != expected:
        raise ValueError("Qualified r3 code inventory differs")
    entries = load(manifest)["files"]
    executable = Path(__file__).resolve()
    code = code.resolve()
    if not executable.is_relative_to(code):
        raise ValueError("Executing S2 runner is outside the frozen code root")
    matches = [row for row in entries if row["path"] == executable.relative_to(code).as_posix()]
    if len(matches) != 1 or matches[0]["sha256"] != sha(executable) or matches[0]["bytes"] != executable.stat().st_size:
        raise ValueError("Executing S2 runner is not an exact inventoried source leaf")
    for row in entries:
        path = (code / row["path"]).resolve()
        if not path.is_relative_to(code.resolve()) or sha(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
            raise ValueError("Qualified r3 source changed before import")


def independent_output(root, output, code, prepared, primary_results):
    root = Path(root).resolve()
    output = Path(output).resolve()
    if output != root / "results-s2" or output.exists():
        raise ValueError("Require fresh fixed ROOT/results-s2 output")
    for protected in (code, prepared, primary_results):
        protected = Path(protected).resolve()
        if output.is_relative_to(protected) or protected.is_relative_to(output):
            raise ValueError("S2 output overlaps protected code, inputs or original results")
    return output


def run(args):
    verify_before_import(args.code_root, args.code_manifest, args.code_manifest_sha256)
    sys.path.insert(0, str(args.code_root / "harness"))
    driver = importlib.import_module("driver")
    if Path(driver.__file__).resolve() != (args.code_root / "harness/driver.py").resolve():
        raise ValueError("Wrong controller import")
    if not primary_completed(load(args.primary_status)):
        raise ValueError("NOT_RUN: complete original24 main plus6 diagnostic deployments required")
    if sha(args.prepared / "prepared-manifest.json") != EXPECTED_INPUTS:
        raise ValueError("S2 arrivals are not the pre-validation frozen input set")
    plan = load(args.prepared / "s2-plan.json")
    authority, allocation, ledger = map(load, (args.authority, args.allocation, args.prior_ledger))
    end = driver.resource_deadline(authority, allocation, ledger, args.deadline_utc, args.last_full_start_utc, 40, 36000, mandatory_remaining=3660)
    end = driver.execution_end(end, args.execution_deadline_utc, mandatory_remaining=3660)
    if str(allocation["job_id"]) != args.allocation_id or allocation.get("source_qualification_passed") is not True:
        raise ValueError("Actual source-qualified allocation differs")
    runtime = load(args.runtime_qualification)
    if runtime.get("audit_verdict") != "PASS" or runtime.get("code_manifest_sha256") != args.code_manifest_sha256:
        raise ValueError("Fresh source/runtime qualification missing")

    class Secondary(driver.Controller):
        def __init__(self):
            self.args = args
            self.root, self.code, self.prepared = args.root.resolve(), args.code_root.resolve(), args.prepared.resolve()
            self.output = independent_output(self.root, args.output, self.code, self.prepared, args.primary_status.parent)
            if not self.code.is_relative_to(self.root) or not self.prepared.is_relative_to(self.root):
                raise ValueError("Require fresh owned S2 result root and owned source/inputs")
            self.policy = load(args.policy)
            if sha(args.policy) != args.policy_sha256:
                raise ValueError("Original central policy identity changed")
            self.runtime = runtime
            self.runtime["record_sha256"] = sha(args.runtime_qualification)
            self.cpu = runtime["cpu_policy"]
            if (len(self.cpu["allocated_logical_ids"]), len(self.cpu["client_logical_ids"]), len(self.cpu["server_logical_ids"])) != (32, 2, 30):
                raise ValueError("Qualified CPU partition differs")
            resource = self.policy["resources"]
            self.settings = {"model": resource["model"], "revision": resource["model_revision"], "kv_bytes": resource["PD_KV_cache_bytes_each"],
                             "chunk_tokens": resource["PD_chunk_tokens"], "max_model_len": resource["max_model_len"],
                             "mm_processor_kwargs": {"min_pixels": resource["min_pixels"], "max_pixels": resource["max_pixels"]}}
            self.deadline = time.monotonic() + end - time.time()
            self.phase_deadline = self.deadline - 20
            self.inputs_check()
            self.output.mkdir(parents=True)
            self.state = {"schema_version": 1, "phase": "secondary-S2", "execution": "running", "scientific_verdict": "INCONCLUSIVE", "attempts": [], "cost_intervals": [],
                          "plan_sha256": sha(self.prepared / "s2-plan.json"), "prepared_manifest_sha256": EXPECTED_INPUTS,
                          "primary_status_sha256": sha(args.primary_status), "source_sha256": {"S2_runner": sha(__file__), "qualified_driver": sha(self.code / "harness/driver.py")}}
            self.commands = driver.Commands(self)
            self.active = None
            self.save()

        def inputs_check(self, final=False):
            driver.verify_inventory(self.code, args.code_manifest, args.code_manifest_sha256)
            driver.verify_inventory(self.prepared, self.prepared / "prepared-manifest.json", EXPECTED_INPUTS)
            if sha(self.prepared / "input-manifest.json") != plan["original_static_input_manifest_sha256"]:
                raise ValueError("Original static entities/image identity changed")
            driver.profile_inputs_check(self.code, self.prepared, plan["original_static_input_manifest_sha256"])
            if runtime["source_sha256"]["client"] != sha(self.code / "harness/client_v2.py"):
                raise ValueError("Invoked qualified client differs")

    controller = Secondary()
    remaining = 4
    try:
        for block in plan["orders"]:
            for config in block["configs"]:
                if time.monotonic() + remaining * 900 + 60 > controller.deadline:
                    raise TimeoutError("Complete remaining S2 caps cannot fit; no shortened deployment")
                wid, b = "frontend_png_o8", block["block"]

                def action(pool):
                    for i, label in enumerate(("low", "high")):
                        controller.client(pool, controller.prepared / f"windows/{wid}/b{b}/{label}/manifest.json", pool.root / label,
                                          pool.arm_deadline - 60, label, remaining_windows=1 - i)

                pool = controller.deployment(f"validation/b{b}/{wid}/{config}", wid, config, 900, 180, "off", action)
                for label in ("low", "high"):
                    controller.audit(pool.root, pool.root / label, controller.prepared / f"windows/{wid}/b{b}/{label}/manifest.json", label)
                remaining -= 1
        controller.state.update(execution="completed", phase="finished", finished_mono_ns=time.monotonic_ns())
    except BaseException as error:
        controller.state.update(execution="failed", error_category=type(error).__name__)
        raise
    finally:
        controller.save()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "code-root", "prepared", "output", "primary-status", "authority", "allocation", "prior-ledger", "runtime-qualification", "code-manifest", "policy"):
        p.add_argument("--" + key, type=Path, required=True)
    for key in ("code-manifest-sha256", "policy-sha256", "allocation-id", "deadline-utc", "last-full-start-utc", "execution-deadline-utc", "last-dispatch-utc"):
        p.add_argument("--" + key, required=True)
    run(p.parse_args())
