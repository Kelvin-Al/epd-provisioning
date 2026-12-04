"""Synthetic-only correction/negative tests using the real immutable checker."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validator_implementation"))
import audit_mechanism as base_checker
import wire_contract as wire
spec = importlib.util.spec_from_file_location("existing_fixture", ROOT / "validator_implementation/test_audit_mechanism.py")
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)


class WireTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.AuditTests("test_complete_native")
        self.f.setUp()
        self.f.audit()
        manifest = json.loads(self.f.manifest.read_text())
        import base64
        entry = manifest["entries"][0]
        body = {**manifest["generation"], "messages": [{"role": "user", "content": [
            {"type": "text", "text": manifest["prompt"]}, {"type": "image_url", "image_url": {
             "url": "data:image/jpeg;base64," + base64.b64encode((self.f.inputs / entry["path"]).read_bytes()).decode()}}]}]}
        value = hashlib.sha256(wire.canonical(body)).hexdigest()
        self.f.run["source_sha256"] = wire.CLIENT_SHA256
        (self.f.run_dir / "run.json").write_bytes(wire.canonical(self.f.run))
        for row in self.f.events:
            row["payload_sha256"] = value
            row["image_sha256"] = [entry["sha256"]]
            if row["event"] == "dispatch":
                row["executed_payload_sha256"] = value
        self.write_events()
        report = base_checker.audit(self.f.run_dir, self.f.manifest,
             [self.f.run_dir / "trace.jsonl"], [self.f.run_dir / "native.jsonl"],
             self.f.hook, ROOT / "harness/client.py", [self.f.run_dir / "cache.jsonl"])
        self.base = self.f.root / "base.json"
        self.base.write_text(json.dumps(report))
        self.assertEqual([c["id"] for c in report["checks"] if c["verdict"] != "PASS"], [wire.REPLACED_CHECK])

    def tearDown(self):
        self.f.tearDown()

    def write_events(self):
        (self.f.run_dir / "events.jsonl").write_bytes(b"".join(wire.canonical(r)+b"\n" for r in self.f.events))

    def result(self, source=None):
        return wire.compose(self.base, wire.audit_wire(self.f.run_dir, self.f.manifest, source or ROOT / "harness/client.py"))

    def test_literal_client_correction_retains_original_FAIL(self):
        before = wire.sha(self.base)
        report = self.result()
        self.assertEqual(report["composed_consistency_verdict"], "PASS")
        self.assertEqual(report["base_audit_verdict_retained"], "FAIL")
        self.assertEqual(report["base_report_sha256"], before)
        self.assertEqual(wire.sha(self.base), before)

    def test_executed_hash_tamper_rejected(self):
        next(r for r in self.f.events if r["event"] == "dispatch")["executed_payload_sha256"] = "a"*64
        self.write_events()
        self.assertNotEqual(self.result()["composed_consistency_verdict"], "PASS")

    def test_JPEG_mutation_rejected(self):
        (self.f.inputs / "image.jpg").write_bytes(b"changed")
        self.assertEqual(self.result()["wire_supplement"]["wire_verdict"], "FAIL")

    def test_different_client_cannot_be_substituted(self):
        source = self.f.root / "client.py"
        source.write_bytes((ROOT / "harness/client.py").read_bytes()+b"\n# changed\n")
        self.assertNotEqual(self.result(source)["composed_consistency_verdict"], "PASS")

    def test_other_actual_V_FAIL_not_overridden(self):
        report = json.loads(self.base.read_text())
        next(c for c in report["checks"] if c["id"] == "actual_visual_tokens")["verdict"] = "FAIL"
        self.base.write_text(json.dumps(report))
        self.assertEqual(self.result()["composed_consistency_verdict"], "FAIL")

    def test_missing_base_check_cannot_fake_full_PASS(self):
        report = json.loads(self.base.read_text())
        report["checks"] = [c for c in report["checks"] if c["id"] != "cold_cache_first_decisions"]
        self.base.write_text(json.dumps(report))
        self.assertNotEqual(self.result()["composed_consistency_verdict"], "PASS")

    def test_unsupported_warm_not_remapped(self):
        run = json.loads((self.f.run_dir / "run.json").read_text())
        run["phase"] = "warm"
        (self.f.run_dir / "run.json").write_text(json.dumps(run))
        self.assertNotEqual(self.result()["composed_consistency_verdict"], "PASS")

    def test_base_manifest_or_client_fingerprint_mismatch_blocks(self):
        original = json.loads(self.base.read_text())
        for field in ("input_manifest", "client_source"):
            changed = copy.deepcopy(original)
            changed["source_sha256"][field] = "f"*64
            self.base.write_text(json.dumps(changed))
            self.assertNotEqual(self.result()["composed_consistency_verdict"], "PASS")
        self.base.write_text(json.dumps(original))

    def test_missing_terminal_never_repaired(self):
        self.f.events = [r for r in self.f.events if not (r["event"] == "result" and r["index"] == 0)]
        self.write_events()
        self.assertEqual(self.result()["wire_supplement"]["wire_verdict"], "FAIL")


if __name__ == "__main__":
    unittest.main()
