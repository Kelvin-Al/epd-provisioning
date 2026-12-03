"""Actual-frozen-input CPU tests; no image, result, inference or remote access."""

import ast
import copy
import json
from pathlib import Path
import random
import tempfile
from types import SimpleNamespace
import unittest

import prepare_stability as stability

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT.parent / "publication/evidence/20261204-icml"
SOURCE = PUBLIC / "prepared/serving/seed-4120401/manifest.json"
PROTOCOL = PUBLIC / "plan/protocol.json"
BENCHMARK = PUBLIC / "harness/prospective_serving/benchmark.py"
P2 = ROOT.parent / "followup_inputs/prepare_followup.py"


class StabilityInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="epd-stability-input-tests-")
        cls.output = Path(cls.temporary.name) / "prepared"
        stability.prepare(SOURCE, PROTOCOL, P2, BENCHMARK, cls.output)
        cls.source = json.loads(SOURCE.read_text())
        cls.raw_entities = (SOURCE.parent / cls.source["entities_file"]).read_bytes()
        cls.entities = [json.loads(line) for line in cls.raw_entities.splitlines()]
        cls.manifest = json.loads((cls.output / "seed-8120401/manifest.json").read_text())
        cls.requests = [json.loads(line) for line in (cls.output / "seed-8120401/requests.jsonl").read_bytes().splitlines()]

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_exact_entities_and_generation_reuse(self):
        self.assertEqual((self.output / "entities.jsonl").read_bytes(), self.raw_entities)
        for key in ("entities_sha256", "cohort_source_sha256", "cohort_count", "generation", "model_revision", "runtime_revision", "reference_slo", "image_encoding", "software"):
            self.assertEqual(self.manifest[key], self.source[key])
        self.assertEqual(self.manifest["generation"]["max_tokens"], 64)
        self.assertEqual(len(self.entities), 720)

    def test_arrivals_identity_scope_and_hashes(self):
        m = self.manifest
        self.assertEqual((m["seed"], m["duration_s"], m["rate_rps"], m["primary_start_s"], m["primary_end_s"]), (8120401, 1200, 24.95, 60, 1140))
        directory = self.output / "seed-8120401"
        self.assertEqual(stability.sha((directory / "requests.jsonl").read_bytes()), m["request_schedule_sha256"])
        self.assertEqual(stability.sha((directory / "manifest.json").read_bytes()), (directory / "manifest.sha256").read_text().strip())
        self.assertEqual(len(self.requests), m["request_count"])
        self.assertEqual(len({row["request_id"] for row in self.requests}), len(self.requests))
        by_id = {row["entity_id"]: row for row in self.entities}
        for index, row in enumerate(self.requests):
            self.assertEqual(row["request_id"], f"epd-8120401-{index:06d}")
            self.assertTrue(0 < row["planned_offset_s"] < 1200)
            self.assertEqual(row["in_primary"], 60 <= row["planned_offset_s"] < 1140)
            entity = by_id[row["entity_id"]]
            self.assertEqual(row["payload_sha256"], entity["payload_sha256"])
            self.assertEqual(row["prompt_sha256"], entity["prompt_sha256"])
            self.assertEqual(row["image_sha256"], [im["sha256"] for im in entity["images"]])
        self.assertTrue(all(a["planned_offset_s"] < b["planned_offset_s"] for a, b in zip(self.requests, self.requests[1:])))
        for index in range(0, len(self.requests), 720):
            cycle = self.requests[index:index + 720]
            self.assertEqual(len(cycle), len({row["entity_id"] for row in cycle}))

    def test_exact_frozen_benchmark_algorithm_bytes(self):
        tree = ast.parse(BENCHMARK.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "freeze")
        loop = copy.deepcopy(next(n for n in function.body if isinstance(n, ast.For) and isinstance(n.target, ast.Name) and n.target.id == "seed"))
        stop = next(i for i, n in enumerate(loop.body) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "directory" for t in n.targets))
        loop.body = loop.body[:stop]
        encoder = copy.deepcopy(next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "encoded"))
        module = ast.fix_missing_locations(ast.Module(body=[encoder, loop], type_ignores=[]))
        scope = {"args": SimpleNamespace(seeds=[8120401], rate=24.95, duration=1200, trim=60), "entities": self.entities, "random": random, "json": json}
        exec(compile(module, "frozen-benchmark-schedule-reference", "exec"), scope)
        expected = b"".join(scope["encoded"](row) + b"\n" for row in scope["requests"])
        self.assertEqual((self.output / "seed-8120401/requests.jsonl").read_bytes(), expected)

    def test_disclosure_prerequisites_budget_and_no_overwrite(self):
        plan = json.loads((self.output / "plan.json").read_text())
        self.assertEqual((plan["encoders"], plan["pd"], plan["pd_kv_cache_bytes"], plan["pd_chunk_tokens"], plan["max_model_len"]), (2, 2, 1073741824, 512, 8192))
        self.assertEqual(plan["classification"], "exploratory_post_planned_addition")
        self.assertTrue(plan["post_planned"])
        self.assertEqual(plan["source_protocol_sha256"], stability.sha(PROTOCOL.read_bytes()))
        self.assertIn("first 1E:3PD", plan["disclosure"])
        self.assertIn("not selection", plan["disclosure"])
        requirements = plan["scheduling_requirements"]
        self.assertEqual(requirements["require_P1_actual_attempt_count"], 12)
        self.assertEqual(requirements["require_P2_actual_attempt_count"], 4)
        self.assertEqual(requirements["complete_arm_budget_seconds"], 600 + 1200 + 180 + 60)
        self.assertTrue(requirements["require_all_actual_P1_attempts_terminal"])
        self.assertIsNone(requirements["scientific_outcome_gate"])
        self.assertEqual(plan["analysis_design"]["report_full_interval_offsets_seconds"], [0, 1200])
        self.assertEqual(plan["analysis_design"]["report_primary_interval_offsets_seconds"], [60, 1140])
        provenance = json.loads((self.output / "provenance.json").read_text())
        self.assertFalse(provenance["scientific_results_read_by_preparer"])
        self.assertEqual(provenance["source_p2_preparer_sha256"], stability.sha(P2.read_bytes()))
        with self.assertRaises(FileExistsError):
            stability.prepare(SOURCE, PROTOCOL, P2, BENCHMARK, self.output)


if __name__ == "__main__":
    unittest.main()
