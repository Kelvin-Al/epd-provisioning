"""Synthetic CPU cases only; no old capture or performance result reads."""
import argparse
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("feature_extractor", HERE / "derive_features.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


class FeatureTests(unittest.TestCase):
    def fixture(self, root):
        source = root / "input"
        source.mkdir()
        (source / "images").mkdir()
        entities, ids, hashes = [], [], []
        for index, split in enumerate(("PD_calibration", "heldout")):
            image = Image.new("RGB", (448 * (index + 1), 448), (index * 40, 50, 90))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG")
            raw = buffer.getvalue()
            name = f"images/{index}.jpg"
            (source / name).write_bytes(raw)
            sid = f"source-{index}"
            ids.append(sid)
            hashes.append(d.sha(raw))
            for output in (64, 192):
                prompt = f"Synthetic source prompt {index}"
                entities.append({"entity_id": f"entity-{index}-o{output}",
                                 "source_entity_id": sid, "source_split": split,
                                 "prompt": prompt, "prompt_sha256": d.sha(prompt.encode()),
                                 "image_relative_path": name, "image_mime_type": "image/jpeg",
                                 "image_sha256": d.sha(raw), "image_bytes": len(raw),
                                 "payload_sha256": d.sha(f"old-body-{index}-{output}".encode()),
                                 "payload_bytes": len(raw) + output,
                                 "generation": {"max_tokens": output, "model": "old-source-model"}})
        (source / "entities.jsonl").write_bytes(b"".join(encoded(row) for row in entities))
        (source / "train-heldout-split.json").write_bytes(encoded({
            "PD_calibration_source_ids": [ids[0]], "PD_calibration_JPEG_sha256": [hashes[0]],
            "heldout_source_ids": [ids[1]], "heldout_JPEG_sha256": [hashes[1]]}))
        for output in (64, 192):
            prefix = f"pd_calibration/o{output}/seeds"
            folder = source / prefix
            folder.mkdir(parents=True)
            row = next(r for r in entities if r["generation"]["max_tokens"] == output)
            schedule = encoded({"index": 0, "entity_id": row["entity_id"],
                                "request_id": f"old-source-o{output}-000000",
                                "payload_sha256": row["payload_sha256"]})
            (folder / "schedule.jsonl").write_bytes(schedule)
            (folder / "manifest.json").write_bytes(encoded({
                "entities_sha256": d.sha((source / "entities.jsonl").read_bytes()),
                "schedule_file": prefix + "/schedule.jsonl", "schedule_sha256": d.sha(schedule)}))
        inventory = {"files": [{"path": p.relative_to(source).as_posix(),
                                "sha256": d.sha(p.read_bytes()), "bytes": p.stat().st_size}
                               for p in sorted(source.rglob("*")) if p.is_file()]}
        raw = encoded(inventory)
        (source / "prepared-manifest.json").write_bytes(raw)
        oracle, config = HERE.parent / "prepare_anchors.py", HERE.parent / "source-snapshot.json"
        return argparse.Namespace(source_prepared=source, source_manifest_sha256=d.sha(raw),
                                  source_label="synthetic_input_bank", source_public_commit=None,
                                  oracle=oracle, oracle_sha256=d.sha(oracle.read_bytes()),
                                  config_snapshot=config, config_sha256=d.sha(config.read_bytes()),
                                  output=root / "output")

    def test_moments_retain_duplicate_image_weight(self):
        rows = [{"cpu_expected_tile_count": t, "cpu_expected_visual_tokens": t * 256,
                 "source_pixel_area": 100, "source_image_bytes": 10,
                 "extrapolation_T_gt_10": False} for t in (1, 1, 3)]
        result = d.moments(rows)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["T_histogram"], {1: 2, 3: 1})
        self.assertAlmostEqual(result["T"]["mean"], 5 / 3)
        self.assertEqual(result["T"]["second_moment"], 11 / 3)
        self.assertIsNone(result["actual_native_V"])
        self.assertIsNone(result["measured_media_lane_M_ms"])

    def test_720_source_partition_1440_occurrences_and_repeated_SHA(self):
        rows = []
        for index in range(720):
            partition = "PD_calibration" if index < 16 else "heldout"
            image = f"pd-{index}" if index < 16 else f"held-{index % 13}"
            for output in (64, 192):
                rows.append({"source_entity_id": f"source-{index}", "source_split": partition,
                             "source_image_sha256": image, "source_prompt_sha256": f"prompt-{index}",
                             "source_width": 448, "source_height": 448,
                             "source_output_tokens": output, "source_entity_row_id": f"entity-{index}-{output}",
                             "SOURCE_payload_sha256": f"SOURCE-{index}-{output}", "SOURCE_payload_bytes": 100})
        split = {}
        for label in ("PD_calibration", "heldout"):
            values = [r for r in rows if r["source_split"] == label and r["source_output_tokens"] == 64]
            split[label + "_source_ids"] = [r["source_entity_id"] for r in values]
            split[label + "_JPEG_sha256"] = [r["source_image_sha256"] for r in values]
        canonical, proof = d.partition_proof(rows, split)
        self.assertEqual((len(rows), len(canonical)), (1440, 720))
        self.assertEqual(proof["verdict"], "PASS")
        self.assertEqual(proof["heldout_sources"], 704)
        self.assertEqual(proof["heldout_unique_image_SHA"], 13)
        rows.pop()
        self.assertEqual(d.partition_proof(rows, split)[1]["verdict"], "INCONCLUSIVE")
        split["heldout_source_ids"][0] = "wrong-source"
        self.assertEqual(d.partition_proof(rows, split)[1]["verdict"], "INCONCLUSIVE")

    def test_unknown_partition_is_not_guessed(self):
        canonical, proof = d.partition_proof([], None)
        self.assertEqual(canonical, [])
        self.assertEqual(proof["verdict"], "INCONCLUSIVE")
        self.assertIn("Frozen source partition file is unavailable", proof["issues"])

    def test_bound_source_rejects_consumed_mutation(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-") as tmp:
            args = self.fixture(Path(tmp))
            bound = d.BoundInputs(args.source_prepared, args.source_manifest_sha256)
            bound.read("entities.jsonl")
            (args.source_prepared / "entities.jsonl").write_bytes(b"mutated")
            with self.assertRaises(ValueError):
                bound.recheck()

    def test_manifest_wrong_pin_and_unsafe_path_rejected(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-") as tmp:
            args = self.fixture(Path(tmp))
            with self.assertRaises(ValueError):
                d.BoundInputs(args.source_prepared, "0" * 64)
            raw = encoded({"files": [{"path": "../foreign", "sha256": "0" * 64, "bytes": 0}]})
            (args.source_prepared / "prepared-manifest.json").write_bytes(raw)
            with self.assertRaises(ValueError):
                d.BoundInputs(args.source_prepared, d.sha(raw))

    def test_wrong_oracle_pin_rejects_without_import(self):
        with self.assertRaises(ValueError):
            d.load_oracle(HERE.parent / "prepare_anchors.py", "0" * 64)

    def test_tiny_complete_interface_preserves_rows_but_not_720_claim(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-") as tmp:
            args = self.fixture(Path(tmp))
            before = {p.relative_to(args.source_prepared).as_posix(): d.sha(p.read_bytes())
                      for p in args.source_prepared.rglob("*") if p.is_file()}
            summary = d.derive(args)
            rows = [json.loads(line) for line in (args.output / "entity-occurrences.jsonl").read_bytes().splitlines()]
            self.assertEqual(len(rows), 4)
            self.assertEqual(summary["source_ID_weighted_corpus"]["count"], 2)
            self.assertEqual(summary["partition_proof"]["verdict"], "INCONCLUSIVE")
            self.assertTrue(all(r["native_actual_T"] is None and r["native_actual_V"] is None and
                                r["new_family_payload_sha256"] is None for r in rows))
            self.assertTrue(all(r["SOURCE_payload_sha256"] for r in rows))
            self.assertEqual(before, {p.relative_to(args.source_prepared).as_posix(): d.sha(p.read_bytes())
                                      for p in args.source_prepared.rglob("*") if p.is_file()})
            for path in args.output.iterdir():
                self.assertNotIn(str(Path(tmp)).encode(), path.read_bytes())
            with self.assertRaises(ValueError):
                d.derive(args)

    def test_private_alias_and_write_into_source_rejected(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-") as tmp:
            args = self.fixture(Path(tmp))
            args.source_label = "C:/private"
            with self.assertRaises(ValueError):
                d.derive(args)
            args.source_label = "safe"
            args.output = args.source_prepared / "forbidden-output"
            with self.assertRaises(ValueError):
                d.derive(args)
            self.assertFalse(args.output.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
