"""CPU consistency checks using actual frozen entities; no images or results read."""

import ast
import copy
import json
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
import unittest

import prepare_followup as p2

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT.parent / "publication/evidence/20261204-icml"
SOURCE_MANIFEST = PUBLIC / "prepared/serving/seed-4120401/manifest.json"
PROTOCOL = PUBLIC / "plan/protocol.json"
BENCHMARK = PUBLIC / "harness/prospective_serving/benchmark.py"


class FrozenInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="epd-p2-input-tests-")
        cls.output = Path(cls.temporary.name) / "prepared"
        p2.prepare(SOURCE_MANIFEST, PROTOCOL, BENCHMARK, cls.output)
        cls.source = json.loads(SOURCE_MANIFEST.read_text())
        cls.entity_bytes = (SOURCE_MANIFEST.parent / cls.source["entities_file"]).read_bytes()
        cls.entities = p2.rows(cls.entity_bytes)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_exact_entity_reuse_and_inherited_identity(self):
        self.assertEqual((self.output / "entities.jsonl").read_bytes(), self.entity_bytes)
        self.assertEqual(len(self.entities), 720)
        for seed in (7120401, 7120402):
            manifest = json.loads((self.output / f"seed-{seed}/manifest.json").read_text())
            for key in ("entities_sha256", "cohort_source_sha256", "cohort_count", "generation", "model_revision", "runtime_revision", "image_encoding", "reference_slo", "software"):
                self.assertEqual(manifest[key], self.source[key])
            self.assertEqual(manifest["generation"]["max_tokens"], 64)

    def test_schedule_ranges_unique_ids_binding_and_shuffled_cycles(self):
        by_id = {entity["entity_id"]: entity for entity in self.entities}
        for seed in (7120401, 7120402):
            directory = self.output / f"seed-{seed}"
            manifest = json.loads((directory / "manifest.json").read_text())
            schedule_bytes = (directory / "requests.jsonl").read_bytes()
            requests = p2.rows(schedule_bytes)
            self.assertEqual(p2.sha(schedule_bytes), manifest["request_schedule_sha256"])
            self.assertEqual(p2.sha((directory / "manifest.json").read_bytes()), (directory / "manifest.sha256").read_text().strip())
            self.assertEqual(len({row["request_id"] for row in requests}), len(requests))
            self.assertTrue(all(0 < row["planned_offset_s"] < 300 for row in requests))
            self.assertTrue(all(a["planned_offset_s"] < b["planned_offset_s"] for a, b in zip(requests, requests[1:])))
            for index, row in enumerate(requests):
                self.assertEqual(row["request_id"], f"epd-{seed}-{index:06d}")
                self.assertEqual(row["in_primary"], 60 <= row["planned_offset_s"] < 240)
                entity = by_id[row["entity_id"]]
                self.assertEqual(row["payload_sha256"], entity["payload_sha256"])
                self.assertEqual(row["prompt_sha256"], entity["prompt_sha256"])
                self.assertEqual(row["image_sha256"], [image["sha256"] for image in entity["images"]])
            for start in range(0, len(requests), 720):
                cycle = requests[start:start + 720]
                self.assertEqual(len({row["entity_id"] for row in cycle}), len(cycle))

    def test_bytes_match_exact_frozen_freeze_algorithm(self):
        # Execute only the original schedule loop, stopping before file writes.
        # No image, model, network, or serving-result operations are executed.
        tree = ast.parse(BENCHMARK.read_text(encoding="utf-8"))
        freeze = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "freeze")
        loop = copy.deepcopy(next(node for node in freeze.body if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == "seed"))
        stop = next(index for index, node in enumerate(loop.body) if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "directory" for target in node.targets))
        loop.body = loop.body[:stop]
        reference_encoded = copy.deepcopy(next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "encoded"))
        module = ast.fix_missing_locations(ast.Module(body=[reference_encoded, loop], type_ignores=[]))
        for seed in (7120401, 7120402):
            scope = {"args": SimpleNamespace(seeds=[seed], rate=24.95, duration=300, trim=60), "entities": self.entities, "random": random, "json": json}
            exec(compile(module, "frozen-benchmark-schedule-reference", "exec"), scope)
            expected = b"".join(scope["encoded"](row) + b"\n" for row in scope["requests"])
            self.assertEqual((self.output / f"seed-{seed}/requests.jsonl").read_bytes(), expected)
            self.assertEqual(scope["encoded"]({"unicode": "\u56fe\u50cf", "float": .123, "nested": {"z": 0, "a": [1, 2]}}), p2.encoded({"unicode": "\u56fe\u50cf", "float": .123, "nested": {"z": 0, "a": [1, 2]}}))

    def test_provenance_and_configuration_boundaries(self):
        provenance = json.loads((self.output / "provenance.json").read_text())
        self.assertEqual(provenance["source_manifest_sha256"], p2.sha(SOURCE_MANIFEST.read_bytes()))
        self.assertEqual(provenance["reference_benchmark_sha256"], p2.sha(BENCHMARK.read_bytes()))
        self.assertEqual(provenance["inherited_entity_preparation_software"], self.source["software"])
        self.assertIn("schedule_generation_software", provenance)
        plan = json.loads((self.output / "plan.json").read_text())
        self.assertEqual(plan["orders"], [[1, 2], [2, 1]])
        self.assertEqual((plan["pd_kv_cache_bytes"], plan["pd_chunk_tokens"], plan["max_model_len"]), (8589934592, 512, 8192))
        self.assertTrue(plan["execute_only_after_primary_runs"])
        with self.assertRaises(FileExistsError):
            p2.prepare(SOURCE_MANIFEST, PROTOCOL, BENCHMARK, self.output)


if __name__ == "__main__":
    unittest.main()
