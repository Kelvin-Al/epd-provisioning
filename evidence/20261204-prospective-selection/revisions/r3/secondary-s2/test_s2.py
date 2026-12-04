"""CPU-only S2 identity/schedule and mandatory-completion guard checks."""
import importlib.util
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("secondary_s2_run", HERE / "run.py")
RUN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUN)


def fixture():
    rows = []
    for w in ("frontend_png_o8", "decoder_jpeg_o64"):
        for b in (1, 2, 3):
            for c in ("e1m1", "e1m4", "e2m1", "e2m4"):
                rows.append({"deployment": f"results/validation/b{b}/{w}/{c}", "workload_id": w, "config_id": c, "mode": "off", "status": "completed"})
            rows.append({"deployment": f"results/diagnostics/b{b}/{w}/e2m4", "workload_id": w, "config_id": "e2m4", "mode": "on", "status": "completed"})
    return {"execution": "completed", "phase": "finished", "attempts": rows}


class Tests(unittest.TestCase):
    def test_only_fresh_fixed_independent_output_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = (root, root / "results-s2", root / "code", root / "prepared", root / "results")
            self.assertEqual(RUN.independent_output(*args), (root / "results-s2").resolve())
            for output in (root / "code/nested", root / "prepared/nested", root / "results/nested", root):
                with self.assertRaises(ValueError): RUN.independent_output(root, output, *args[2:])
            for protected in (root / "results-s2", root / "results-s2/nested", root):
                with self.assertRaises(ValueError): RUN.independent_output(root, root / "results-s2", protected, root / "prepared", root / "results")
            (root / "results-s2").mkdir()
            with self.assertRaises(ValueError): RUN.independent_output(*args)

    def test_executing_runner_must_be_inside_and_exact_in_code_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); code = root / "code"; code.mkdir(); executable = code / "secondary-s2/run.py"
            executable.parent.mkdir(); executable.write_text("# synthetic executable\n", encoding="utf-8")
            row = {"path": "secondary-s2/run.py", "sha256": RUN.sha(executable), "bytes": executable.stat().st_size}
            manifest = code / "freeze-manifest.json"
            def document(items):
                manifest.write_text(json.dumps({"files": items}), encoding="utf-8")
                return RUN.sha(manifest)
            with patch.object(RUN, "__file__", str(executable)):
                RUN.verify_before_import(code, manifest, document([row]))
                with self.assertRaises(ValueError): RUN.verify_before_import(code, manifest, document([]))
                with self.assertRaises(ValueError): RUN.verify_before_import(code, manifest, document([{**row, "sha256": "0" * 64}]))
            outside = root / "unfrozen.py"; outside.write_text("# outside\n", encoding="utf-8")
            with patch.object(RUN, "__file__", str(outside)):
                with self.assertRaises(ValueError): RUN.verify_before_import(code, manifest, document([row]))

    def test_all_original_24_and6_required(self):
        self.assertTrue(RUN.primary_completed(fixture()))

    def test_missing_or_failed_original_refuses(self):
        value = fixture(); value["attempts"].pop(); self.assertFalse(RUN.primary_completed(value))
        value = fixture(); value["attempts"][0]["status"] = "failed"; self.assertFalse(RUN.primary_completed(value))

    def test_duplicate_cannot_replace_missing_slot(self):
        value = fixture(); value["attempts"][1] = dict(value["attempts"][0]); self.assertFalse(RUN.primary_completed(value))

    def test_wrong_mode_or_unfinished_refuses(self):
        value = fixture(); value["attempts"][0]["mode"] = "on"; self.assertFalse(RUN.primary_completed(value))
        value = fixture(); value["execution"] = "running"; self.assertFalse(RUN.primary_completed(value))

    def test_actual_static_and_inventory_identities(self):
        root = HERE / "prepared"
        self.assertEqual(RUN.sha(root / "prepared-manifest.json"), RUN.EXPECTED_INPUTS)
        for entry in RUN.load(root / "prepared-manifest.json")["files"]:
            self.assertEqual(RUN.sha(root / entry["path"]), entry["sha256"])
        self.assertEqual(RUN.sha(root / "input-manifest.json"), RUN.load(root / "s2-plan.json")["original_static_input_manifest_sha256"])

    def test_actual_four_schedules_independent_rng_replay(self):
        root = HERE / "prepared"; plan = RUN.load(root / "s2-plan.json")
        entities = [json.loads(line) for line in (root / "entities/frontend_png_o8/heldout.jsonl").read_bytes().splitlines()]
        for window in plan["windows"]:
            manifest = RUN.load(root / window["manifest"])
            actual = [json.loads(line) for line in (root / manifest["schedule_file"]).read_bytes().splitlines()]
            rng = random.Random(window["seed"]); elapsed = 0.; expected_offsets = []
            while True:
                elapsed += rng.expovariate(window["rate_rps"])
                if elapsed >= 300: break
                expected_offsets.append(round(elapsed * 1e9))
            self.assertEqual([r["offset_ns"] for r in actual], expected_offsets)
            rng = random.Random(window["seed"] ^ 0x5EED); expected_entities = []
            while len(expected_entities) < len(actual):
                cycle = list(entities); rng.shuffle(cycle); expected_entities.extend(cycle)
            for index, (row, entity) in enumerate(zip(actual, expected_entities)):
                self.assertEqual((row["entity_id"], row["payload_sha256"]), (entity["entity_id"], entity["payload_sha256"]))
                self.assertEqual(row["request_id"], f"sel4-service-frontend_png_o8-b{window['block']}-{window['load_id']}-{index:06d}")
                self.assertTrue(0 <= row["offset_ns"] < 300_000_000_000)

    def test_actual_qualified_client_rebuilds_four_manifests(self):
        root = HERE / "prepared"
        harness = HERE.parent / "revisions/r3/harness"
        sys.path.insert(0, str(harness))
        spec = importlib.util.spec_from_file_location("s2_client_identity_check", harness / "client_v2.py")
        client = importlib.util.module_from_spec(spec); spec.loader.exec_module(client)
        for window in RUN.load(root / "s2-plan.json")["windows"]:
            manifest, requests, payloads, identity = client.prepare_inputs(root, root / window["manifest"])
            self.assertEqual(len(requests), window["requests"])
            self.assertEqual(len(payloads), 32)
            self.assertEqual(identity["schedule"], window["schedule_sha256"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
