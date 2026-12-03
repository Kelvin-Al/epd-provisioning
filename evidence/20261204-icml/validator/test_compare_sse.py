import json
import shutil
import unittest

from audit_evidence import digest
from compare_sse import compare
import test_audit_sse as fixture_module


class PairedAuditTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.SseAuditTests(methodName="runTest")
        self.fixture.setUp()
        self.fixture.result()
        self.second = self.fixture.run.parent / "arm-b"
        shutil.copytree(self.fixture.run, self.second)

    def tearDown(self):
        self.fixture.tearDown()

    def result(self):
        return compare(self.fixture.run, self.second, self.fixture.seed / "manifest.json", self.fixture.seed / "manifest.json")

    @staticmethod
    def check(result, identifier):
        return next(row for row in result["checks"] if row["id"] == identifier)

    def mutate(self, operation):
        path = self.second / "events.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        operation(rows)
        path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        summary = json.loads((self.second / "summary.json").read_text())
        summary["events_sha256"] = digest(path)
        fixture_module.write(self.second / "summary.json", summary)

    def test_matched_inputs_remain_inconclusive_without_server_qualification(self):
        result = self.result()
        self.assertEqual(result["audit_verdict"], "INCONCLUSIVE")
        self.assertEqual(self.check(result, "paired_request_schedule")["verdict"], "PASS")
        self.assertEqual(self.check(result, "paired_executed_payload")["verdict"], "PASS")

    def test_reordering_independent_request_execution_does_not_change_identity(self):
        self.mutate(lambda rows: rows.__setitem__(slice(None), rows[3:6] + rows[:3] + rows[6:]))
        self.assertEqual(self.check(self.result(), "paired_executed_payload")["verdict"], "PASS")

    def test_different_actual_payload_is_detected(self):
        self.mutate(lambda rows: rows[0].update(executed_payload_sha256="e" * 64))
        self.assertEqual(self.check(self.result(), "paired_executed_payload")["verdict"], "FAIL")

    def test_different_effective_input_lengths_are_detected(self):
        self.mutate(lambda rows: rows[-1].update(input_tokens=322))
        self.assertEqual(self.check(self.result(), "paired_actual_token_lengths")["verdict"], "FAIL")

    def test_missing_dispatch_is_not_a_paired_pass(self):
        self.mutate(lambda rows: rows.pop(0))
        self.assertEqual(self.check(self.result(), "paired_executed_payload")["verdict"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
