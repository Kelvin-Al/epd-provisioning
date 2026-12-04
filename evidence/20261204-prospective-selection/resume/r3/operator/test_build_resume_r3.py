"""CPU-only generated-operator helpers; never execute its scheduler body."""
import ast
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tarfile
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("r3_builder_under_test", HERE / "build_resume_r3.py")
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)
PYTHON = BUILDER.REMOTE_TEMPLATE.split("python3 -B - <<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]
TREE = ast.parse(PYTHON)
NAMESPACE = {"hashlib": hashlib, "json": json, "Path": Path, "PurePosixPath": PurePosixPath,
             "os": os, "shutil": shutil, "stat": stat, "tarfile": tarfile}
exec(compile(ast.Module(body=[n for n in TREE.body if isinstance(n, ast.FunctionDef)], type_ignores=[]), "r3_helpers_only", "exec"), NAMESPACE)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def archive(path, bodies):
    with tarfile.open(path, "w:gz") as target:
        for label, body in bodies.items():
            member = tarfile.TarInfo(label); member.size = len(body)
            target.addfile(member, io.BytesIO(body))


class Tests(unittest.TestCase):
    def workspace(self):
        result = tempfile.TemporaryDirectory(prefix="r3-helper-test-", dir=HERE)
        self.assertTrue(Path(result.name).resolve().is_relative_to(HERE.resolve()))
        self.addCleanup(result.cleanup)
        return Path(result.name)

    def test_wrapper_and_embedded_parse_without_execution(self):
        ast.parse((HERE / "build_resume_r3.py").read_text(encoding="utf-8"))
        ast.parse(PYTHON)

    def test_safe_regular_paths_reject_escape_and_backslash(self):
        root = self.workspace()
        for label in ("../escape", "/absolute", "a\\b", "C:drive", "a//b", "./name"):
            with self.assertRaises(ValueError): NAMESPACE["owned_path"](root, label)
        path = NAMESPACE["owned_path"](root, "valid/file")
        self.assertEqual(path, root / "valid/file")

    def test_json_newlines_are_actual_newlines(self):
        root = self.workspace(); path = root / "record.json"
        NAMESPACE["write_json_new"](path, {"scope": "synthetic"})
        self.assertTrue(path.read_bytes().endswith(b"\n"))
        self.assertEqual(json.loads(path.read_bytes()), {"scope": "synthetic"})
        with self.assertRaises(FileExistsError): NAMESPACE["write_json_new"](path, {})

    def test_physical_copy_only_exact_selected_leaves(self):
        root = self.workspace(); origin = root / "old"; origin.mkdir()
        (origin / "kept").write_bytes(b"selected")
        (origin / "unselected").write_bytes(b"not imported")
        rows = {"kept": {"bytes": 8, "sha256": digest(b"selected")}}
        NAMESPACE["copy_rows"](origin, root / "fresh", rows)
        self.assertEqual(set(NAMESPACE["inventory"](root / "fresh")), {"kept"})
        self.assertNotEqual((origin / "kept").stat().st_ino, (root / "fresh/kept").stat().st_ino)
        with self.assertRaises(ValueError): NAMESPACE["copy_rows"](origin, root / "fresh", rows)
        with self.assertRaises(ValueError): NAMESPACE["copy_rows"](origin, root / "wrong", {"kept": {"bytes": 8, "sha256": "0" * 64}})

    def test_tar_rejects_links_duplicates_and_escape(self):
        root = self.workspace()
        for name, member in [("escape", tarfile.TarInfo("../outside")), ("link", tarfile.TarInfo("link"))]:
            if name == "link": member.type = tarfile.SYMTYPE; member.linkname = "elsewhere"
            path = root / (name + ".tar.gz")
            with tarfile.open(path, "w:gz") as target: target.addfile(member)
            with self.assertRaises(ValueError): NAMESPACE["tar_files"](path)
        path = root / "duplicate.tar.gz"
        with tarfile.open(path, "w:gz") as target:
            for _ in range(2): target.addfile(tarfile.TarInfo("same"))
        with self.assertRaises(ValueError): NAMESPACE["tar_files"](path)

    def test_secondary_hydrates_exact_reuse_and_delta(self):
        root = self.workspace(); old = root / "old"; old.mkdir()
        (old / "entity.jsonl").write_bytes(b"same entity bytes")
        plan = b'{"phase":"synthetic"}\n'; changed = b"new offsets\n"
        rows = [{"path": p, "bytes": len(b), "sha256": digest(b)} for p, b in [("entity.jsonl", b"same entity bytes"), ("s2-plan.json", plan), ("requests.jsonl", changed)]]
        manifest = json.dumps({"files": rows}).encode()
        path = root / "delta.tar.gz"
        archive(path, {"prepared-manifest.json": manifest, "s2-plan.json": plan, "requests.jsonl": changed})
        controls = {"secondary_S2_input_manifest_sha256": digest(manifest), "secondary_S2_plan_sha256": digest(plan)}
        expected = {"secondary_inputs_bundle_sha256": NAMESPACE["sha"](path), "secondary_inputs_bundle_bytes": path.stat().st_size}
        report = NAMESPACE["hydrate_secondary"](old, root / "fresh", path, controls, expected)
        self.assertEqual((report["reused_exact_original_files"], report["delta_files"], report["total_files"]), (1, 2, 4))
        self.assertEqual((root / "fresh/entity.jsonl").read_bytes(), (old / "entity.jsonl").read_bytes())
        self.assertNotEqual((root / "fresh/entity.jsonl").stat().st_ino, (old / "entity.jsonl").stat().st_ino)

    def test_secondary_refuses_extra_non_delta_or_corrupt_identity(self):
        root = self.workspace(); old = root / "old"; old.mkdir()
        (old / "same").write_bytes(b"same")
        plan = b"{}"; rows = [{"path": p, "bytes": len(b), "sha256": digest(b)} for p, b in [("same", b"same"), ("s2-plan.json", plan)]]
        manifest = json.dumps({"files": rows}).encode(); path = root / "delta.tar.gz"
        archive(path, {"prepared-manifest.json": manifest, "s2-plan.json": plan, "same": b"same"})
        controls = {"secondary_S2_input_manifest_sha256": digest(manifest), "secondary_S2_plan_sha256": digest(plan)}
        expected = {"secondary_inputs_bundle_sha256": NAMESPACE["sha"](path), "secondary_inputs_bundle_bytes": path.stat().st_size}
        with self.assertRaises(ValueError): NAMESPACE["hydrate_secondary"](old, root / "bad", path, controls, expected)
        with self.assertRaises(ValueError): NAMESPACE["hydrate_secondary"](old, root / "badsha", path, controls, {**expected, "secondary_inputs_bundle_sha256": "0" * 64})

    def test_actual_S2_delta_reconstructs_exact_frozen_inputs(self):
        root = self.workspace(); project = HERE.parent
        old = project / "private/captures/r2/candidate/root/prepared-v2"
        expected = json.loads((project / "private/frozen-bundle-identity-r3.json").read_bytes())
        controls = json.loads((project / "private/frozen-code-r3/execution/frozen-identities.json").read_bytes())
        report = NAMESPACE["hydrate_secondary"](old, root / "actual-secondary", project / "private/secondary-inputs-r3.tar.gz", controls, expected)
        self.assertEqual(report["delta_files"], 9)
        self.assertEqual(report["prepared_manifest_sha256"], "2316b054e0e47de5e8d8fe9ef36ec54a4f9de9474145f82b177651eaa991e505")


if __name__ == "__main__":
    unittest.main(verbosity=2)
