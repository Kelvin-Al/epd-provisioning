"""CPU-only original-byte and once-fixed logical-block4 contract checks."""
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ORIGINAL = PROJECT / "private/captures/r3/all-methods/root/prepared-v2"
SPEC = importlib.util.spec_from_file_location("r4_input_owner", HERE / "prepare.py")
P = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(P)


class Tests(unittest.TestCase):
    def test_locked_plan_precedes_generation_and_seeds_extend_original_formula(self):
        plan, source = P.load(HERE / "plan.json"), P.load(HERE / "prepared/input-provenance.json")
        self.assertEqual(P.sha(HERE / "plan.json"), P.EXPECTED_PLAN)
        self.assertLess(datetime.fromisoformat(plan["plan_locked_utc"]), datetime.fromisoformat(source["generated_utc"]))
        self.assertEqual(plan["seeds"], {"low": 12124000 + 1000 + 4 * 10, "high": 12124000 + 1000 + 4 * 10 + 1})
        self.assertEqual(source["seed_draw_count_per_load"], 1)
        self.assertFalse(source["headroom_or_performance_selection"])

    def test_exact_original_static_and_profile_inventories(self):
        root = HERE / "prepared"
        for name in ("input-manifest.json", "profile-schedules-manifest.json"):
            self.assertEqual((root / name).read_bytes(), (ORIGINAL / name).read_bytes())
            for row in P.load(root / name)["files"]:
                self.assertEqual(P.sha(root / row["path"]), row["sha256"])
                self.assertEqual((root / row["path"]).read_bytes(), (ORIGINAL / row["path"]).read_bytes())

    def test_exact32_decoder_heldout_entities_and_generation64(self):
        label = "entities/decoder_jpeg_o64/heldout.jsonl"
        raw = (HERE / "prepared" / label).read_bytes()
        self.assertEqual(raw, (ORIGINAL / label).read_bytes())
        entities = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(len(entities), 32)
        for entity in entities:
            self.assertEqual(entity["generation"]["max_tokens"], 64)
            self.assertIs(entity["generation"]["ignore_eos"], True)
            self.assertEqual(entity["generation"]["temperature"], 0)
            self.assertEqual(P.sha(HERE / "prepared" / entity["image_relative_path"]), entity["image_sha256"])

    def test_exact_frozen_prepared_inventory_and_source_program(self):
        root = HERE / "prepared"; doc = P.load(root / "prepared-manifest.json")
        actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        self.assertEqual(actual, {r["path"] for r in doc["files"]} | {"prepared-manifest.json"})
        for row in doc["files"]:
            self.assertEqual(P.sha(root / row["path"]), row["sha256"])
            self.assertEqual((root / row["path"]).stat().st_size, row["bytes"])
        self.assertEqual(P.sha(HERE / "prepare.py"), P.load(root / "input-provenance.json")["source_program_sha256"])

    def test_original_algorithm_once_exact_offsets_and_entity_cycles(self):
        root = HERE / "prepared"; plan = P.load(HERE / "plan.json")
        entities = [json.loads(x) for x in (root / "entities/decoder_jpeg_o64/heldout.jsonl").read_bytes().splitlines()]
        for label in ("low", "high"):
            manifest = P.load(root / f"windows/decoder_jpeg_o64/b1/{label}/manifest.json")
            records = [json.loads(x) for x in (root / manifest["schedule_file"]).read_bytes().splitlines()]
            generator = random.Random(plan["seeds"][label]); expected = []; elapsed = 0.
            while True:
                elapsed += generator.expovariate(plan["rates_rps"][label])
                if elapsed >= 300: break
                expected.append(round(elapsed * 1e9))
            self.assertEqual([x["offset_ns"] for x in records], expected)
            order = []; generator = random.Random(plan["seeds"][label] ^ 0x5EED)
            while len(order) < len(records):
                cycle = list(entities); generator.shuffle(cycle); order.extend(cycle)
            for i, (record, entity) in enumerate(zip(records, order)):
                self.assertEqual((record["index"], record["entity_id"], record["payload_sha256"]), (i, entity["entity_id"], entity["payload_sha256"]))
                self.assertEqual(record["request_id"], f"sel4-service-decoder_jpeg_o64-b1-{label}-{i:06d}")
                self.assertTrue(0 <= record["offset_ns"] < 300_000_000_000)

    def test_nativeblock1_logical4_original_rates_window_SLO(self):
        root = HERE / "prepared"; plan = P.load(HERE / "plan.json")
        for label in ("low", "high"):
            manifest = P.load(root / f"windows/decoder_jpeg_o64/b1/{label}/manifest.json")
            old = P.load(ORIGINAL / f"windows/decoder_jpeg_o64/b1/{label}/manifest.json")
            self.assertEqual((manifest["block"], manifest["logical_block"]), (1, 4))
            self.assertEqual(manifest["rate_rps"], old["rate_rps"])
            self.assertEqual(manifest["slo"], old["slo"])
            self.assertEqual((manifest["duration_s"], manifest["primary_start_s"], manifest["primary_end_s"], manifest["max_inflight"]), (300, 60, 240, 256))
        self.assertEqual([(x["config_id"], x["mode"]) for x in plan["deployments"]], [("e2m4", "off"), ("e1m1", "off"), ("e1m4", "off"), ("e2m1", "off"), ("e2m1", "on")])

    def test_actual_unchanged_C1_client_reconstructs_both_payload_sets(self):
        harness = PROJECT / "private/frozen-code-r3/harness"; sys.path.insert(0, str(harness))
        spec = importlib.util.spec_from_file_location("r4_actual_C1_client", harness / "client_v2.py")
        client = importlib.util.module_from_spec(spec); spec.loader.exec_module(client)
        root = HERE / "prepared"
        for label in ("low", "high"):
            manifest, requests, payloads, identity = client.prepare_inputs(root, root / f"windows/decoder_jpeg_o64/b1/{label}/manifest.json")
            self.assertEqual(len(payloads), 32)
            self.assertTrue(all(x["expected_output_tokens"] == 64 for x in requests))
            self.assertEqual(identity["schedule"], manifest["schedule_sha256"])

    def test_no_second_generation_or_original_tree_write(self):
        for target in (HERE / "prepared", ORIGINAL, ORIGINAL / "forbidden-child"):
            with self.assertRaises(ValueError): P.prepare(ORIGINAL, HERE / "plan.json", target)

    def test_bad_plan_and_escape_reject_without_any_output(self):
        with tempfile.TemporaryDirectory(prefix="r4-input-negative-", dir=PROJECT / "private") as tmp:
            tmp = Path(tmp); self.assertTrue(tmp.resolve().is_relative_to((PROJECT / "private").resolve()))
            bad = tmp / "bad-plan.json"; bad.write_bytes(b"{}")
            with self.assertRaises(ValueError): P.prepare(ORIGINAL, bad, tmp / "not-created")
            self.assertFalse((tmp / "not-created").exists())
            for label in ("../escape", "/absolute", "x\\y", "C:drive"):
                with self.assertRaises(ValueError): P.safe(tmp, label)

    def test_original_forecasts_unmodified_and_whole_grant_limits(self):
        self.assertEqual(P.sha(PROJECT / "private/captures/r2/candidate/root/results/candidate-freeze.json"), "7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a")
        self.assertEqual(P.sha(PROJECT / "private/captures/r3/all-methods/root/results/all-methods-freeze.json"), "b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991")
        allocation = P.load(HERE / "plan.json")["allocation"]
        self.assertEqual(sum(allocation["envelope_seconds"].values()), 6300)
        self.assertEqual(allocation["fixed_max_reserved_GPUh"], 6300 * 4 / 3600)
        self.assertEqual(allocation["admission_remaining_reserved_GPUh_at_least"], 7.05)
        self.assertEqual(allocation["cumulative_reserved_GPUh_cap"], 40)


if __name__ == "__main__":
    unittest.main(verbosity=2)
