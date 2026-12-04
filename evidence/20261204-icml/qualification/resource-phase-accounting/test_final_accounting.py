"""Small synthetic guards for unique-allocation accounting; no experiment I/O."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

from account_final import summarize


class FinalAccountingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="epd-final-resource-")
        self.root = Path(self.temp.name)
        jobs = []
        for job, gpu, state, seconds in [("1", 2, "COMPLETED", 60), ("2", 4, "COMPLETED", 20), ("3", 4, "FAILED", 0)]:
            end = "00:01:00" if seconds == 60 else f"00:00:{seconds:02d}"
            jobs.append({"JobIDRaw": job, "JobName": "synthetic", "State": state,
                "ElapsedRaw": str(seconds), "AllocTRES": f"cpu=4,gres/gpu={gpu}",
                "ExitCode": "0:0", "Start": "2026-12-04T00:00:00", "End": "2026-12-04T"+end,
                "allocated_gpu_count": gpu, "elapsed_seconds": seconds,
                "allocated_gpu_hours_so_far": seconds*gpu/3600})
        self.ledger = {"timezone": "UTC", "recorded_utc": "2026-12-04T01:00:00+00:00",
            "top_level_allocations_only": True, "jobs": jobs,
            "total_allocated_gpu_hours_so_far": 200/3600}
        self.specs = []
        for label, start, end in [("p2-synthetic", 2, 7), ("p3-synthetic", 8, 13)]:
            status = {"allocation": "2", "allocated_gpus": 4,
                "started_utc": f"2026-12-04T00:00:{start:02d}+00:00",
                "finished_utc": f"2026-12-04T00:00:{end:02d}+00:00"}
            status["attempts"] = [{"label": label, "started_utc": status["started_utc"], "finished_utc": status["finished_utc"]}]
            path = self.root/(label+".json")
            path.write_text(json.dumps(status), encoding="utf-8")
            self.specs.append(("2", label, path))

    def tearDown(self):
        self.temp.cleanup()

    def run_report(self, ledger=None, specs=None):
        path = self.root/"ledger.json"
        path.write_text(json.dumps(ledger or self.ledger), encoding="utf-8")
        return summarize(path, self.specs if specs is None else specs)

    def test_shared_allocation_charged_once_and_unknown_retained(self):
        result = self.run_report()
        self.assertTrue(all(result["checks"].values()))
        self.assertEqual(result["known_allocation_totals"]["top_level_allocation_count"], 3)
        self.assertEqual(result["known_allocation_totals"]["reserved_allocated_GPU_hours"], 200/3600)
        self.assertEqual(result["unassigned_allocation_total"]["wall_seconds"], 70)
        self.assertEqual(len(result["allocations"][1]["recorded_phases_union_once"]), 2)
        self.assertEqual(result["allocations"][2]["slurm_job"]["State"], "FAILED")

    def test_duplicate_ledger_job_rejected(self):
        data = copy.deepcopy(self.ledger)
        data["jobs"].append(data["jobs"][0])
        with self.assertRaises(ValueError):
            self.run_report(data)

    def test_nonterminal_job_rejected(self):
        data = copy.deepcopy(self.ledger)
        data["jobs"][0]["State"] = "RUNNING"
        with self.assertRaises(ValueError):
            self.run_report(data)

    def test_repeated_controller_phases_not_accepted(self):
        result = self.run_report(specs=self.specs+[self.specs[0]])
        self.assertFalse(result["checks"]["phase_plus_unknown_equals_unique_allocation_sum"])
        self.assertIsNone(result["unassigned_allocation_total"])

    def test_elapsed_mismatch_rejected(self):
        data = copy.deepcopy(self.ledger)
        data["jobs"][0]["ElapsedRaw"] = "59"
        with self.assertRaises(ValueError):
            self.run_report(data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
