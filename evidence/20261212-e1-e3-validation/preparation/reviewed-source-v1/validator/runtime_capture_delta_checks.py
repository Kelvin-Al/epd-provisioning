"""Synthetic CAPTURE execution only: mock sacct, transport import and POSIX flags."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
stub = types.ModuleType("remote_session")
stub.CONFIG = {}
spec = importlib.util.spec_from_file_location("runtime_delta_capture", ROOT / "private/capture_closed.py")
capture = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"remote_session": stub}):
    spec.loader.exec_module(capture)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class RuntimeSourceDelta(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / "validator")
        self.root = Path(self.temp.name)
        self.task = self.root / "synthetic-task"
        self.task.mkdir()
        self.runtime = self.task / "runtime/selection"
        (self.runtime / "vllm/pkg").mkdir(parents=True)
        (self.runtime / "basepackage").mkdir()
        self.patched = self.runtime / "vllm/pkg/patched.py"
        self.patched.write_bytes(b"# exact synthetic patched source\r\n")
        (self.runtime / "basepackage/not-selected.py").write_bytes(b"# base package must not be traversed\n")
        self.manifest = self.runtime / "selection-patch-manifest.json"
        self.document = {"files": [{"path": "vllm/pkg/patched.py", "bytes": self.patched.stat().st_size, "sha256": sha(self.patched.read_bytes())}]}
        self.save_manifest()
        (self.task / "submission-receipt.json").write_text(json.dumps({"job_id": 999, "public_source_commit": "a" * 40}))
        (self.task / "host-finished.json").write_text('{"returncode":0}')

    def tearDown(self):
        self.temp.cleanup()

    def save_manifest(self):
        self.manifest.write_text(json.dumps(self.document, sort_keys=True))

    def execute(self, alias_parent=None, mutate_at_archive=False):
        output = io.StringIO()
        original_lstat = Path.lstat
        original_fstat = os.fstat
        class PortableStat:
            def __init__(self, observed):
                self.observed = observed
            def __getattr__(self, name):
                # Windows lstat/fstat expose different ctime meanings; this
                # fixture emulates the target's POSIX timestamp contract.
                return self.observed.st_mtime_ns if name == "st_ctime_ns" and os.name == "nt" else getattr(self.observed, name)
        def lstat(path, *args, **kwargs):
            observed = original_lstat(path, *args, **kwargs)
            if alias_parent is not None and path == alias_parent:
                values = list(observed)
                values[0] = stat.S_IFLNK | 0o777
                return PortableStat(os.stat_result(values))
            return PortableStat(observed)
        def sacct(argv, **kwargs):
            if argv[0] != "sacct":
                raise AssertionError("unexpected external operation")
            return "999|COMPLETED|1|gres/gpu=4|2026-12-12T00:00:00|2026-12-12T00:00:01\n"
        original_tar_open = tarfile.open
        def open_archive(*args, **kwargs):
            if mutate_at_archive and len(args) > 1 and args[1] == "x:gz":
                self.patched.write_bytes(self.patched.read_bytes().replace(b"exact", b"dirty"))
            return original_tar_open(*args, **kwargs)
        # Windows does not implement O_NOFOLLOW/O_NONBLOCK. These aliases permit
        # CPU execution of the remaining program; physical POSIX syscall
        # semantics are explicitly not qualified by this fixture.
        with patch.object(subprocess, "check_output", sacct), patch.object(os, "O_NOFOLLOW", getattr(os, "O_NOFOLLOW", 0), create=True), patch.object(os, "O_NONBLOCK", getattr(os, "O_NONBLOCK", 0), create=True), patch.object(os, "fstat", lambda fd: PortableStat(original_fstat(fd))), patch.object(Path, "lstat", lstat), patch.object(tarfile, "open", open_archive), redirect_stdout(output):
            exec(compile(capture.CAPTURE, "<synthetic-remote-CAPTURE>", "exec"), {"config": {"task_root": str(self.task)}, "json": json})
        return json.loads(output.getvalue())

    def test_exact_manifest_and_only_selected_regular_patched_leaf(self):
        metadata = self.execute(alias_parent=self.runtime / "basepackage")
        archive = self.task / "captures/closed-raw.tar.gz"
        with tarfile.open(archive, "r:gz") as tar:
            names = tar.getnames()
            self.assertIn("runtime/selection/selection-patch-manifest.json", names)
            self.assertIn("runtime/selection/vllm/pkg/patched.py", names)
            self.assertNotIn("runtime/selection/basepackage/not-selected.py", names)
            self.assertTrue(all(member.isfile() for member in tar))
        result = capture.extract(archive, self.root / "verified", metadata)
        self.assertTrue(result["exact_capture_verified"])
        self.assertEqual((self.root / "verified/runtime/selection/vllm/pkg/patched.py").read_bytes(), self.patched.read_bytes())

    def test_patched_leaf_SHA_mismatch_rejected_before_archive(self):
        self.patched.write_bytes(b"changed patched source")
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse((self.task / "captures/closed-raw.tar.gz").exists())

    def test_component_symlink_marker_rejected_before_archive(self):
        for path in (self.task / "runtime", self.runtime, self.runtime / "vllm/pkg"):
            with self.subTest(component=path.relative_to(self.task).as_posix()):
                with self.assertRaises(ValueError):
                    self.execute(alias_parent=path)
        self.assertFalse((self.task / "captures/closed-raw.tar.gz").exists())

    def test_duplicate_patched_leaf_rejected_before_archive(self):
        self.document["files"].append(dict(self.document["files"][0]))
        self.save_manifest()
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse((self.task / "captures/closed-raw.tar.gz").exists())

    def test_patched_leaf_change_after_precheck_has_no_success_metadata(self):
        with self.assertRaises(ValueError):
            self.execute(mutate_at_archive=True)
        self.assertFalse((self.task / "captures/closed-raw-metadata.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
