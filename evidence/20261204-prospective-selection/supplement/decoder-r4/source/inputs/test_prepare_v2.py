"""CPU checks of actual v2 source policy, pixels/wire, splits and arrival recipe."""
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

import arrival_windows
import prepare

ROOT = Path(__file__).resolve().parent.parent
PREPARED = ROOT / "prepared-v2"


class V2Inputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entities = [json.loads(line) for path in sorted((PREPARED / "entities").rglob("*.jsonl")) for line in path.read_bytes().splitlines()]
        cls.metadata = prepare.load(ROOT / "inputs/original-metadata-review.json")["rows_sorted_by_source_SHA"]

    def test_original_metadata_selection_and_stratified_disjoint_split(self):
        top = sorted(self.metadata, key=lambda e: (-e["pixels"], e["source_sha256"]))[:48]
        front = {e["source_sha256"] for e in top}
        decoder = {e["source_sha256"] for e in sorted((e for e in self.metadata if e["source_sha256"] not in front), key=lambda e: e["source_sha256"])[:48]}
        old = prepare.load(ROOT / "inputs/reference/old720-public-row-identities.json")["rows"]
        old_ids = {e["public_row_id"] for e in old}
        old_sha = {e["raw_public_image_sha256"] for e in old}
        all_source = {e["source"]["raw_image_sha256"] for e in self.entities}
        self.assertEqual(len(all_source), 96)
        self.assertFalse(all_source & old_sha)
        self.assertFalse({e["source"]["row_id"] for e in self.entities} & old_ids)
        for workload, selected in (("frontend_png_o8", front), ("decoder_jpeg_o64", decoder)):
            entities = [e for e in self.entities if e["workload_id"] == workload]
            self.assertEqual({e["source"]["raw_image_sha256"] for e in entities}, selected)
            self.assertEqual(sum(e["split"] == "calibration" for e in entities), 16)
            by_sha = {e["source"]["raw_image_sha256"]: e for e in entities}
            ranked = sorted((e for e in self.metadata if e["source_sha256"] in selected), key=lambda e: (-e["pixels"], e["source_sha256"]))
            for start in range(0, 48, 3):
                triple = ranked[start:start + 3]
                chosen = min(triple, key=lambda e: prepare.sha(("selection4-v2-split:" + workload + ":" + e["source_sha256"]).encode()))
                self.assertEqual(by_sha[chosen["source_sha256"]]["split"], "calibration")
                self.assertEqual(sum(by_sha[e["source_sha256"]]["split"] == "calibration" for e in triple), 1)

    def test_actual_image_bytes_RGB_and_v2_wire(self):
        wire = prepare.module(ROOT / "harness/wire_v2.py", "test_v2_wire")
        for e in self.entities:
            data = (PREPARED / e["image_relative_path"]).read_bytes()
            self.assertEqual(prepare.sha(data), e["image_sha256"])
            self.assertIsNone(e["actual_visual_tokens"])
            self.assertEqual(e["runtime_max_pixels"], 1254400)
            with Image.open(io.BytesIO(data)) as im:
                self.assertEqual(im.size, (e["width"], e["height"]))
                self.assertEqual(prepare.sha(im.convert("RGB").tobytes()), e["rgb_sha256"])
                if e["workload_id"] == "frontend_png_o8":
                    self.assertEqual(im.format, "PNG")
                    self.assertEqual(e["image_sha256"], e["source"]["raw_image_sha256"])
                    self.assertEqual(list(im.size), e["source"]["original_size"])
                    self.assertFalse(e["offline_downsampled"])
                else:
                    self.assertEqual(im.format, "JPEG")
                    self.assertFalse(im.info.get("progressive", False))
                    self.assertLessEqual(im.width, e["source"]["original_size"][0])
                    self.assertLessEqual(im.height, e["source"]["original_size"][1])
                    if e["source"]["original_pixels"] <= 1254400:
                        self.assertEqual(list(im.size), e["source"]["original_size"])
                    else:
                        self.assertLessEqual(im.width * im.height, 1254400)
            payload = wire.payload_bytes(e, data)
            self.assertEqual(prepare.sha(payload), e["payload_sha256"])
            body = json.loads(payload)
            url = body["messages"][0]["content"][1]["image_url"]
            self.assertEqual(set(url), {"url"})
            self.assertTrue(url["url"].startswith("data:" + e["image_mime_type"] + ";base64,"))

    def test_static_inventory_and_actual_profile_client(self):
        for row in prepare.load(PREPARED / "input-manifest.json")["files"]:
            path = PREPARED / row["path"]
            self.assertEqual(path.stat().st_size, row["bytes"])
            self.assertEqual(prepare.sha(path.read_bytes()), row["sha256"])
        sys.path.insert(0, str(ROOT / "harness"))
        try:
            client = prepare.module(ROOT / "harness/client_v2.py", "test_v2_client")
        finally:
            sys.path.pop(0)
        for wid in ("frontend_png_o8", "decoder_jpeg_o64"):
            for phase, count in (("warm", 8), ("serial", 24), ("backlog", 8192)):
                _, rows, _, _ = client.prepare_inputs(PREPARED, PREPARED / f"profiles/{wid}/{phase}/manifest.json")
                self.assertEqual(len(rows), count)
                self.assertTrue(all("calibration" in e["entity_id"] for e in rows))

    def test_single_workload_arrivals_equal_batch_recipe_and_finalize(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            first, second = directory / "per_workload", directory / "batch"
            for target in (first, second):
                target.mkdir()
                shutil.copy2(PREPARED / "input-plan.json", target / "input-plan.json")
                shutil.copy2(PREPARED / "input-manifest.json", target / "input-manifest.json")
                shutil.copy2(PREPARED / "public-image-identities.jsonl", target / "public-image-identities.jsonl")
                shutil.copytree(PREPARED / "entities", target / "entities")
                # Fresh private fixture copies; no prepared image is mutated.
                shutil.copytree(PREPARED / "images", target / "images", copy_function=shutil.copy2)
            rates = directory / "synthetic-rates.json"
            prepare.write(rates, {"synthetic_fixture": True, "workloads": {wid: {"common_cold_baseline_sse_rps": 1.0} for wid in ("frontend_png_o8", "decoder_jpeg_o64")}})
            prepare.arrivals(SimpleNamespace(prepared=second, rates=rates))
            for wid in ("frontend_png_o8", "decoder_jpeg_o64"):
                arrival_windows.build(SimpleNamespace(prepared=first, rates=rates, workload=wid))
            for path in (second / "windows").rglob("*"):
                if path.is_file() and path.name == "requests.jsonl":
                    self.assertEqual(path.read_bytes(), (first / path.relative_to(second)).read_bytes())
                elif path.is_file() and path.name == "manifest.json":
                    old, new = prepare.load(path), prepare.load(first / path.relative_to(second))
                    self.assertEqual(old.pop("max_inflight"), 8192)
                    self.assertEqual(new.pop("max_inflight"), 256)
                    self.assertEqual(old, new)
            for wi, wid in enumerate(("frontend_png_o8", "decoder_jpeg_o64")):
                for block in (1, 2, 3):
                    for li, (label, factor) in enumerate((("low", .8), ("high", 1.1))):
                        rows = [json.loads(line) for line in (first / f"windows/{wid}/b{block}/{label}/requests.jsonl").read_bytes().splitlines()]
                        rng = random.Random(12124000 + wi * 1000 + block * 10 + li)
                        expected, elapsed = [], 0.0
                        while True:
                            elapsed += rng.expovariate(factor)
                            if elapsed >= 300:
                                break
                            expected.append(round(elapsed * 1e9))
                        self.assertEqual([r["offset_ns"] for r in rows], expected)
                        self.assertTrue(all("heldout" in r["entity_id"] for r in rows))
                        self.assertTrue(all("e1m" not in r["request_id"] and "e2m" not in r["request_id"] for r in rows))
            arrival_windows.finalize(SimpleNamespace(prepared=first))
            manifest = prepare.load(first / "prepared-manifest.json")
            self.assertEqual(len(manifest["arrival_freezes"]), 2)


if __name__ == "__main__":
    unittest.main()
