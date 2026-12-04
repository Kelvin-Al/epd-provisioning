"""CPU consistency checks against actual prepared real images and synthetic rates."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import random
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest

from PIL import Image

import prepare

ROOT = Path(__file__).resolve().parent.parent
PREPARED = ROOT / "prepared"


def read(path):
    return json.loads(path.read_bytes())


class PreparedTests(unittest.TestCase):
    def test_actual_source_split_pixels_and_wire(self):
        wire = prepare.module(ROOT / "harness/wire.py", "test_selection_wire")
        groups = []
        ids = set()
        raw = set()
        for path in sorted((PREPARED / "entities").rglob("*.jsonl")):
            entities = [json.loads(x) for x in path.read_bytes().splitlines()]
            self.assertEqual(len(entities), 16 if path.stem == "calibration" else 32)
            shas = set()
            for entity in entities:
                self.assertNotIn(entity["source"]["row_id"], ids)
                self.assertNotIn(entity["source"]["raw_image_sha256"], raw)
                ids.add(entity["source"]["row_id"])
                raw.add(entity["source"]["raw_image_sha256"])
                self.assertIsNone(entity["actual_visual_tokens"])
                data = (PREPARED / entity["image_relative_path"]).read_bytes()
                self.assertEqual(prepare.sha(data), entity["source_jpeg_sha256"])
                with Image.open(io.BytesIO(data)) as image:
                    self.assertEqual(image.size, (entity["width"], entity["height"]))
                    self.assertEqual(prepare.sha(image.convert("RGB").tobytes()), entity["rgb_sha256"])
                    self.assertEqual(image.width % 28, 0)
                    self.assertEqual(image.height % 28, 0)
                self.assertEqual(entity["geometry_visual_tokens"], entity["width"] * entity["height"] // 784)
                self.assertLessEqual(entity["geometry_visual_tokens"], entity["requested_visual_tokens"])
                self.assertEqual(prepare.sha(wire.payload_bytes(entity, data)), entity["payload_sha256"])
                shas.add(entity["source"]["raw_image_sha256"])
            groups.append(shas)
        self.assertEqual(len(raw), 96)
        for i, first in enumerate(groups):
            for second in groups[i + 1:]:
                self.assertFalse(first & second)

    def test_inventory_and_profile_client_contract(self):
        manifest = read(PREPARED / "input-manifest.json")
        for entry in manifest["files"]:
            path = PREPARED / entry["path"]
            self.assertEqual(path.stat().st_size, entry["bytes"])
            self.assertEqual(prepare.sha(path.read_bytes()), entry["sha256"])
        sys.path.insert(0, str(ROOT / "harness"))
        try:
            client = prepare.module(ROOT / "harness/client.py", "test_selection_client")
        finally:
            sys.path.pop(0)
        for workload, _, _ in prepare.WORKLOADS:
            for phase, count in (("warm", 8), ("serial", 24), ("backlog", 8192)):
                _, rows, _, _ = client.prepare_inputs(PREPARED, PREPARED / f"profiles/{workload}/{phase}/manifest.json")
                self.assertEqual(len(rows), count)
                self.assertEqual(len({r["request_id"] for r in rows}), count)
                self.assertTrue(all("calibration" in r["entity_id"] for r in rows))

    def test_arrivals_frozen_algorithm_with_synthetic_rates(self):
        # No measured calibration or heldout outcome is read by this fixture.
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            shutil.copy2(PREPARED / "input-plan.json", root / "input-plan.json")
            shutil.copy2(PREPARED / "input-manifest.json", root / "input-manifest.json")
            shutil.copytree(PREPARED / "entities", root / "entities")
            rates = root / "synthetic-rates.json"
            prepare.write(rates, {"synthetic_fixture": True, "workloads": {w: {"common_cold_baseline_sse_rps": 1.0} for w, _, _ in prepare.WORKLOADS}})
            prepare.arrivals(SimpleNamespace(prepared=root, rates=rates))
            for wi, (wid, _, _) in enumerate(prepare.WORKLOADS):
                entity_sets = {split: {json.loads(line)["entity_id"] for line in (root / f"entities/{wid}/{split}.jsonl").read_bytes().splitlines()} for split in ("calibration", "heldout")}
                for block in (1, 2, 3):
                    for li, (load_id, factor) in enumerate((("low", .8), ("high", 1.1))):
                        directory = root / f"windows/{wid}/b{block}/{load_id}"
                        manifest = read(directory / "manifest.json")
                        rows = [json.loads(x) for x in (directory / "requests.jsonl").read_bytes().splitlines()]
                        rng = random.Random(12124000 + wi * 1000 + block * 10 + li)
                        expected = []
                        elapsed = 0.0
                        while True:
                            elapsed += rng.expovariate(factor)
                            if elapsed >= 300:
                                break
                            expected.append(round(elapsed * 1e9))
                        self.assertEqual([r["offset_ns"] for r in rows], expected)
                        self.assertEqual([r["index"] for r in rows], list(range(len(rows))))
                        self.assertTrue(all(r["entity_id"] in entity_sets["heldout"] for r in rows))
                        self.assertTrue(all("e1m" not in r["request_id"] and "e2m" not in r["request_id"] for r in rows))
                        self.assertEqual(manifest["primary_start_s"], 60)
                        self.assertEqual(manifest["primary_end_s"], 240)
                        self.assertEqual(manifest["schedule_sha256"], prepare.sha((directory / "requests.jsonl").read_bytes()))


if __name__ == "__main__":
    unittest.main()
