"""CPU mocks for generated native-profile branches and source guards."""
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import generate_overlay
import install
import runtime_hook as hook

OWNER = Path(__file__).parent
SOURCE = OWNER.parent/"source"


class GeneratedOverlayTests(unittest.TestCase):
    def test_profile_on_and_off_each_record_exactly_one_actual_forward(self):
        for profile in (False, True):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as temp:
                output = Path(temp)/"generated"
                generate_overlay.generate(SOURCE/"runtime-overlay", SOURCE/"container-base",
                    SOURCE/"serving-overlay-manifest.json", SOURCE/"base-extraction.json", output)
                sequence, native_rows, audits, mechanism_rows = [], [], [], []
                parent = ModuleType("vllm"); parent.epd_mechanism = hook
                class Event:
                    def __init__(self, **kw): pass
                    def record(self): sequence.append("cuda-record")
                    def query(self): return True
                    def elapsed_time(self, other): return 1.25
                torch = SimpleNamespace(cuda=SimpleNamespace(Event=Event))
                spec = importlib.util.spec_from_file_location("test_native_profile", output/"vllm/epd_profiling.py")
                module = importlib.util.module_from_spec(spec)
                env = {"VLLM_EPD_PROFILE_DIR": "synthetic" if profile else ""}
                with patch.dict(os.environ, env), patch.dict(sys.modules, {"vllm": parent, "torch": torch}):
                    spec.loader.exec_module(module)
                    config = {"case": "X"}
                    def work(*args): sequence.append("cpu-work")
                    with patch.object(hook, "state", return_value=config), \
                         patch.object(hook, "emit", side_effect=lambda event, **fields:mechanism_rows.append({"event":event,**fields})), \
                         patch.object(hook, "cpu_work", side_effect=work), \
                         patch.object(module, "emit", side_effect=lambda stage,start,end,**fields:native_rows.append({"stage":stage,"start":start,"end":end,**fields})), \
                         patch.object(module, "audit", side_effect=lambda stage,**fields:audits.append({"stage":stage,**fields})):
                        @module.profile_encoder_batch
                        @hook.worker_scope
                        def function(self, scheduled):
                            with module.gpu_forward(1): sequence.append("actual-forward")
                            sequence.append("connector-complete")
                            return "output"
                        output_value = function(None, SimpleNamespace(scheduled_encoder_inputs={"chatcmpl-mech3-test":[0]}))
                    self.assertEqual(output_value, "output")
                    self.assertEqual(sequence.count("actual-forward"), 1)
                    self.assertEqual(audits, [{"stage":"visual_forward","items":1}])
                    physical = [row for row in mechanism_rows if row["event"]=="physical_forward"]
                    self.assertEqual(len(physical), 1)
                    self.assertEqual(physical[0]["items"], 1)
                    self.assertLess(sequence.index("connector-complete"), sequence.index("cpu-work"))
                    if profile:
                        self.assertEqual(native_rows[0]["gpu_ms"], 1.25)
                        self.assertEqual(native_rows[0]["request_ids"], ["chatcmpl-mech3-test"])
                        self.assertLess(sequence.index("cuda-record", 1), sequence.index("cpu-work"))

    def test_bad_source_identity_fails_before_output(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            manifest = json.loads((SOURCE/"serving-overlay-manifest.json").read_bytes())
            next(row for row in manifest["files"] if row["kind"]=="overlay_file")["sha256"] = "0"*64
            mutated = temp/"bad.json"; mutated.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                generate_overlay.generate(SOURCE/"runtime-overlay",SOURCE/"container-base",mutated,SOURCE/"base-extraction.json",temp/"output")
            self.assertFalse((temp/"output").exists())

    def test_install_interface_preserves_all_input_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp); native = temp/"native/vllm"
            for folder, manifest_name in [("container-base","base-extraction.json"),("runtime-overlay","serving-overlay-manifest.json")]:
                manifest = json.loads((SOURCE/manifest_name).read_bytes())
                for row in manifest["files"]:
                    if "sha256" not in row or ("kind" in row and row["kind"]!="overlay_file"): continue
                    target = native/row["path"]; target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(SOURCE/folder/row["path"],target)
            before = {p.relative_to(native).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in native.rglob("*") if p.is_file()}
            # File copies replace symlinks only in this Windows CPU test; runtime
            # install uses genuine file symlinks on the qualified Linux node.
            with patch.object(install.os,"symlink",side_effect=lambda source,target:shutil.copyfile(source,target)):
                result = install.install(native,temp/"mechanism/vllm")
            after = {p.relative_to(native).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in native.rglob("*") if p.is_file()}
            self.assertEqual(before,after)
            self.assertEqual(len(result["files"]),5)
            self.assertTrue((temp/"mechanism/vllm/epd_mechanism.py").exists())
            with self.assertRaises(ValueError): install.install(native,temp/"mechanism/vllm")


if __name__ == "__main__":
    unittest.main(verbosity=2)
