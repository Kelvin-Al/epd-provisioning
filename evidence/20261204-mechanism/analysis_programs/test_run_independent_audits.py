"""CLI orchestration fixtures only; real frozen checker, synthetic captures."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validator_implementation"))
spec = importlib.util.spec_from_file_location("existing_synthetic_fixture", ROOT / "validator_implementation/test_audit_mechanism.py")
fixture_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture_module)
WRAPPER = ROOT / "analysis_programs/run_independent_audits.py"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


class CLISmoke(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.data, self.code = self.base / "capture", self.base / "code"
        self.data.mkdir()
        for name in ("validator_implementation/audit_mechanism.py", "harness/client.py", "execution_protocol/protocol.json"):
            target = self.code / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        fixture = fixture_module.AuditTests("test_complete_native")
        fixture.setUp()
        self.fixture = fixture
        fixture.audit()  # Generates only existing synthetic fixture bytes.
        shutil.copytree(fixture.inputs, self.data / "inputs")
        self.deployment = self.data / "validation/9120401-N1"
        isolated = self.deployment / "isolated"
        shutil.copytree(fixture.run_dir, isolated)
        run = json.loads((isolated / "run.json").read_text())
        run["source_sha256"] = sha(self.code / "harness/client.py")
        write(isolated / "run.json", run)
        config = {"schema_version": 1, "case": "N", "pool_workers": 1, "repeats": 2,
                  "request_prefix": "mech3-", "fixture_sha256": "a"*64, "fixture_rgb_sha256": "b"*64}
        write(self.deployment / "hook-config.json", config)
        rows = copy.deepcopy(fixture.trace)
        for row in rows:
            row["config_sha256"] = sha(self.deployment / "hook-config.json")
        for name, values in (("traces/mechanism-1.jsonl", rows), ("epd-profile/epd-1.jsonl", fixture.native), ("ec-audit.jsonl", fixture.cache)):
            target = self.deployment / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("".join(json.dumps(value)+"\n" for value in values), encoding="utf-8")
        warm = self.deployment / "warm"
        warm_run = {**run, "phase": "warm", "admitted_count": 8, "terminal_count": 8,
                    "request_id_prefix": "warm3-warm-N1-9120401-"}
        write(warm / "run.json", warm_run)
        warm_rows = []
        for row in fixture.events:
            if row["index"] >= 8:
                continue
            row = copy.deepcopy(row)
            row["request_id"] = "warm3-warm-N1-9120401-" + f"{row['index']:06d}"
            warm_rows.append(row)
        (warm / "events.jsonl").write_text("".join(json.dumps(row)+"\n" for row in warm_rows), encoding="utf-8")
        failed = self.data / "validation/9120402-X1/service"
        malformed_run = {**run, "phase": "service", "cell": "X1", "seed": 9120402,
                         "generation": [], "requested_visual_tokens": 2304}
        write(failed / "run.json", malformed_run)
        (failed / "events.jsonl").write_text(json.dumps({"event": "result", "request_id": "synthetic-failure", "status": "failed"})+"\n")
        cells = ["N1", "N4", "P1", "P4", "X1", "X4"]
        selected = [[9120401, cell] for cell in cells] + [[9120402, cell] for cell in cells if cell.endswith("1")]
        write(self.data / "selected-validation-matrix.json", {"arms": selected, "selection": "synthetic9arm_budget"})
        write(self.data / "progress.json", {"attempts": [
            {"phase": "validation", "seed": 9120401, "cell": "N1", "directory": "validation/9120401-N1", "status": "started"},
            {"phase": "validation", "seed": 9120402, "cell": "X1", "directory": "validation/9120402-X1", "status": "failed"}]})

    def tearDown(self):
        self.fixture.tearDown()
        self.tmp.cleanup()

    def cli(self, output):
        return subprocess.run([sys.executable, "-B", str(WRAPPER), "--root", str(self.data),
                               "--code", str(self.code), "--output", str(output)],
                              capture_output=True, text=True, timeout=30)

    def test_partial_cli_preserves_full_design_warm_scope_and_failures(self):
        output = self.base / "reports"
        result = self.cli(output)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        index = json.loads((output / "index.json").read_text())
        self.assertEqual(len(index["entries"]), 78)
        self.assertEqual(index["state_counts"]["AUDITED"], 3)
        self.assertEqual(index["state_counts"]["NOT_RUN_BY_FROZEN_SELECTION"], 9)
        self.assertFalse(index["source_stability_changed"])
        self.assertEqual(index["frozen_checker_verdict_counts_by_scope"]["warmup"]["FAIL"], 1)
        self.assertEqual(index["frozen_checker_verdict_counts_by_scope"]["independent_validation"]["PASS"], 1)
        isolated = next(e for e in index["entries"] if e["deployment"] == "validation/9120401-N1" and e["phase_directory"] == "isolated")
        self.assertEqual(isolated["frozen_checker_verdict"], "PASS")
        self.assertEqual(len(isolated["checker_arguments"]["cache_files"]), 1)
        self.assertEqual(len(isolated["checker_arguments"]["trace_files"]), 1)
        self.assertEqual(len(isolated["checker_arguments"]["native_files"]), 1)
        warm = next(e for e in index["entries"] if e["deployment"] == "validation/9120401-N1" and e["phase_directory"] == "warm")
        self.assertEqual(warm["frozen_checker_verdict"], "FAIL")
        self.assertIn("unsupported", warm["frozen_checker_scope_limit"])
        self.assertEqual(warm["descriptive_raw_terminals"]["status_counts"]["success"], 8)
        failed = next(e for e in index["entries"] if e["deployment"] == "validation/9120402-X1" and e["phase_directory"] == "service")
        self.assertEqual(failed["frozen_checker_verdict"], "INCONCLUSIVE")
        self.assertEqual(failed["descriptive_raw_terminals"]["status_counts"]["failed"], 1)
        report = json.loads((output / failed["report"]).read_text())
        self.assertEqual(report["wrapper_exception_type"], "AttributeError")

    def test_existing_reports_never_overwritten(self):
        output = self.base / "reports"
        self.assertEqual(self.cli(output).returncode, 0)
        original = sha(output / "index.json")
        self.assertEqual(self.cli(output).returncode, 2)
        self.assertEqual(sha(output / "index.json"), original)

    def test_changed_checker_refused_before_output_creation(self):
        path = self.code / "validator_implementation/audit_mechanism.py"
        path.write_bytes(path.read_bytes()+b"\n# synthetic bad source\n")
        output = self.base / "refused"
        self.assertEqual(self.cli(output).returncode, 2)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
