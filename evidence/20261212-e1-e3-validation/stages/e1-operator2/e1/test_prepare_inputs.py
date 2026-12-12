"""Synthetic adapter boundaries; image bytes never leave this E1 directory."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("e1_prepare", HERE / "prepare_inputs.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="e1-input-test-", dir=HERE)
        self.root = Path(self.tmp.name)
        self.n4 = self.root / "n4"; self.n4.mkdir()
        self.images = self.root / "mmmu"; self.images.mkdir()
        self.client = self.root / "client.py"; self.client.write_bytes(b"synthetic-client")
        self.wire = self.root / "wire.py"; self.wire.write_bytes(b"synthetic-wire")
        entries = []
        generation = {"model": "Qwen/Qwen2.5-VL-3B-Instruct", "max_tokens": 8, "ignore_eos": True,
                      "stream": True, "stream_options": {"include_usage": True}, "temperature": 0, "seed": 91204}
        for index in (4, 5, 6, 7):
            raw = b"\xff\xd8\xffn4" + bytes([index])
            name = f"image-2304-{index}.jpg"; (self.n4 / name).write_bytes(raw)
            entries.append({"visual_tokens": 2304, "index": index, "path": name, "bytes": len(raw), "sha256": module.digest(raw)})
        (self.n4 / "manifest.json").write_bytes(module.encoded({"entries": entries, "generation": generation, "prompt": "Describe briefly."}))
        rows = []
        for index in range(2):
            raw = b"\xff\xd8\xffmmmu" + bytes([index]); (self.images / f"{index:04d}.jpg").write_bytes(raw)
            prompt = f"Synthetic question {index} \u00e9"
            rows.append({"entity_id": f"entity-{index:04d}", "prompt": prompt, "prompt_sha256": module.digest(prompt.encode()),
                         "images": [{"path": f"cohort/images/{index:04d}.jpg", "mime": "image/jpeg", "sha256": module.digest(raw), "byte_count": len(raw)}]})
        self.entities = self.root / "old-entities.jsonl"
        self.entities.write_bytes(b"".join(module.encoded(row) + b"\n" for row in rows))
        self.expected = {"expected_n4": module.sha(self.n4 / "manifest.json"), "expected_mmmu": module.sha(self.entities),
                         "expected_client": module.sha(self.client), "expected_wire": module.sha(self.wire), "mmmu_count": 2}
        self.old_count = module.SERVICE_REQUESTS; module.SERVICE_REQUESTS = 64

    def tearDown(self):
        module.SERVICE_REQUESTS = self.old_count
        self.tmp.cleanup()

    def build(self, output=None):
        output = output or self.root / "prepared"
        return module.build(self.n4, self.entities, self.images, self.client, self.wire, output, **self.expected)

    def test_complete_inventory_and_paired_namespaces(self):
        report = self.build(); output = self.root / "prepared"
        self.assertEqual(report["physical_image_count"], 6)
        inventory = json.loads((output / "prepared-manifest.json").read_bytes())["files"]
        self.assertEqual({r["path"] for r in inventory}, {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file() and p.name != "prepared-manifest.json"})
        all_ids = set()
        for manifest in output.glob("pairs/*/*/*/manifest.json"):
            d = json.loads(manifest.read_bytes())
            schedule = [json.loads(line) for line in (output / d["schedule_file"]).read_bytes().splitlines()]
            self.assertEqual(len(schedule), 12 if d["phase"] == "warm" else 64)
            ids = {r["request_id"] for r in schedule}
            self.assertFalse(ids & all_ids); all_ids.update(ids)
            self.assertEqual(module.sha(output / d["schedule_file"]), d["schedule_sha256"])
        self.assertEqual(len(all_ids), 4 * (12 + 64))
        self.assertFalse(any(str(self.root) in p.read_text() for p in output.rglob("*.json")))

    def test_bad_image_or_client_fails_before_output(self):
        (self.images / "0000.jpg").write_bytes(b"bad")
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse((self.root / "prepared").exists())
        self.client.write_bytes(b"mutated-client")
        with self.assertRaises(ValueError):
            self.build()

    def test_output_is_fresh_and_sequence_deterministic(self):
        self.build()
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(module.sequence(["a", "b", "c"], 1212201, 12), module.sequence(["a", "b", "c"], 1212201, 12))
        self.assertNotEqual(module.sequence(["a", "b", "c"], 1212201, 12), module.sequence(["a", "b", "c"], 1212202, 12))


if __name__ == "__main__":
    unittest.main()
