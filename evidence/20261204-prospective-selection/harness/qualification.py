"""Fresh source/model/runtime capability qualification before serving starts."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

from pool import cpu_partition, owned, write
from runtime_adapter import install, SIF_SHA256


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def verify_inventory(root, manifest, expected_sha):
    root = Path(root).resolve()
    if sha(manifest) != expected_sha:
        raise ValueError("Frozen inventory identity changed")
    rows = load(manifest).get("files")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Nonempty frozen file inventory required")
    seen = set()
    for row in rows:
        path = Path(row["path"])
        if path.is_absolute() or ".." in path.parts or row["path"] in seen:
            raise ValueError("Unsafe/duplicate frozen inventory path")
        seen.add(row["path"])
        actual = (root / path).resolve()
        if not actual.is_relative_to(root) or sha(actual) != row["sha256"]:
            raise ValueError("Frozen source/input leaf changed")
        if "bytes" in row and actual.stat().st_size != row["bytes"]:
            raise ValueError("Frozen leaf byte count changed")
    return len(rows)


def modules(package, manifest, output):
    package = Path(package).resolve()
    rows = []
    for row in load(manifest)["files"]:
        path = Path(row["path"]).relative_to("vllm")
        name = "vllm." + ".".join(path.with_suffix("").parts)
        spec = importlib.util.find_spec(name)
        if spec is None or spec.origin is None:
            raise ValueError("Patched module cannot resolve")
        actual = Path(spec.origin)
        if actual.resolve() != (package / path).resolve() or sha(actual) != row["sha256"]:
            raise ValueError("Patched module resolved outside qualified package")
        rows.append({"module": name, "package_relative_path": path.as_posix(), "sha256": sha(actual),
                     "expected_sha256": row["sha256"], "resolved_in_task_package": True})
    result = {"all_patched_modules_verified": True, "modules": rows}
    write(output, result)
    return result


def prepare(args):
    root, code = args.root.resolve(), args.code_root.resolve()
    target = owned(root, root / "qualification/preflight")
    if target.exists():
        raise ValueError("Refuse any existing qualification attempt")
    target.mkdir(parents=True)
    status = {"schema_version": 1, "audit_verdict": "INCONCLUSIVE", "scope": "Fresh source and runtime capability only"}
    try:
        status["code_leaves_verified"] = verify_inventory(code, args.code_manifest, args.code_manifest_sha256)
        if args.container_sha256_file.read_text().strip() != SIF_SHA256:
            raise ValueError("Fresh full SIF SHA mismatch")
        policy = cpu_partition(os.sched_getaffinity(0))
        write(target / "cpu-policy.json", policy)
        environment_path = target / "environment.json"
        subprocess.run([sys.executable, "-B", str(code / "harness/collect_environment.py"), "--source", str(args.epd_source),
                        "--output", str(environment_path)], check=True)
        actual, expected = load(environment_path), load(code / "source/expected-environment.json")
        for field in ("model_revision", "model_manifest", "source_manifest", "torch", "vllm", "cuda_runtime"):
            if actual[field] != expected[field]:
                raise ValueError("Fresh environment mismatch: " + field)
        if actual["gpu_count"] != 4 or actual["cpu_affinity_count"] != 32 or len(actual["gpus"]) != 4 or any("H800" not in row["name"] for row in actual["gpus"]):
            raise ValueError("Fresh allocation hardware mismatch")
        package = owned(root, root / "runtime/selection/vllm")
        manifest = install(code / "source", args.base_package, package, code / "harness/runtime_hook.py")
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(package.parent) + os.pathsep + str(code / "harness")}
        subprocess.run([sys.executable, "-B", str(code / "harness/qualification.py"), "modules", "--package", str(package),
                        "--manifest", str(package.parent / "selection-patch-manifest.json"), "--output", str(target / "module-resolution.json")],
                       check=True, env=env)
        status.update(audit_verdict="PASS", sif_sha256=SIF_SHA256, model_revision=actual["model_revision"],
                      environment_sha256=sha(environment_path), code_manifest_sha256=args.code_manifest_sha256,
                      module_resolution_sha256=sha(target / "module-resolution.json"), runtime_manifest_sha256=sha(package.parent / "selection-patch-manifest.json"),
                      runtime_hook_sha256=manifest["runtime_hook_sha256"], cpu_policy=policy,
                      source_sha256={"client": sha(code / "harness/client_v2.py"), "wire": sha(code / "harness/wire_v2.py"),
                                     "lightweight_hook": sha(code / "harness/runtime_hook.py"), "proxy_observer": sha(code / "harness/proxy_observer.py")})
    except BaseException as error:
        status.update(error_category=type(error).__name__)
        raise
    finally:
        write(target / "runtime.json", status)
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare")
    for name in ("root", "code-root", "epd-source", "base-package", "code-manifest", "container-sha256-file"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--code-manifest-sha256", required=True)
    p = commands.add_parser("modules")
    for name in ("package", "manifest", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = prepare(args) if args.command == "prepare" else modules(args.package, args.manifest, args.output)
    print(json.dumps({"audit_verdict": result.get("audit_verdict"), "all_patched_modules_verified": result.get("all_patched_modules_verified")}))
