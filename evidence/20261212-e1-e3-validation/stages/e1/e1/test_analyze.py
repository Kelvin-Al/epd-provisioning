"""Pure synthetic ABBA pair arithmetic and identity/missing-data tests."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("e1_pairs", Path(__file__).with_name("analyze.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def fixture():
    index, reports = {"arms": []}, {}
    for ordinal, pair, mode in module.ORDER:
        for workload in module.WORKLOADS:
            row = {"ordinal": ordinal, "pair": pair, "workload_id": workload, "native_mode": mode,
                   "report_sha256": "a" * 64, "native_only_identity": {"source_qualification_verdict": "PASS",
                   "source_qualification_sha256": "b" * 64, "E_selection_mode": "on", "PD_selection_mode": "off",
                   "E_native_profile_enabled": mode == "on", "PD_native_profile_enabled": False, "fresh_deployment": True}}
            index["arms"].append(row)
            value = {1: 9, 2: 10, 3: 10, 4: 11}[ordinal]
            report = {"arithmetic_integrity": "PASS", "native_mode_declared": mode,
                      "run_identity": {"workload_id": workload, "block": f"pair{pair}", "phase": "service"},
                      "client_input_sha256": {key: "c" * 64 for key in ("manifest", "entities", "schedule", "client", "wire")},
                      "SSE": {"primary_success_DONE_rps": value}, "E_API": {"primary_returned_rps": value + 1}}
            reports[(ordinal, workload)] = report
    return index, reports


class PairTests(unittest.TestCase):
    def test_signed_ABBA_pair_differences_not_pooled_requests(self):
        index, reports = fixture(); result = module.summarize(index, reports)
        self.assertEqual(len(result["arms"]), 8); self.assertEqual(len(result["pairs"]), 4)
        n4 = [row for row in result["pairs"] if row["workload_id"] == "N4"]
        self.assertEqual(n4[0]["contrasts"]["SSE_rps"]["on_minus_off"], -1)
        self.assertEqual(n4[1]["contrasts"]["SSE_rps"]["on_minus_off"], 1)
        summary = next(row for row in result["summaries"] if row["workload_id"] == "N4" and row["metric"] == "SSE_rps")
        self.assertEqual(summary["qualified_pairs"], 2); self.assertEqual(summary["mean_on_minus_off"], 0)
        self.assertEqual((summary["min_on_minus_off"], summary["max_on_minus_off"]), (-1, 1))
        self.assertEqual(result["scientific_verdict"], "INCONCLUSIVE")

    def test_missing_keeps_full_matrix_no_zero_imputation(self):
        index, reports = fixture(); del reports[(2, "N4")]
        result = module.summarize(index, reports)
        pair = result["pairs"][0]
        self.assertEqual(pair["status"], "INCONCLUSIVE")
        self.assertIsNone(pair["contrasts"]["SSE_rps"]["on_minus_off"])
        self.assertEqual(result["arms"][2]["status"], "INCONCLUSIVE")
        self.assertIsNone(result["arms"][2]["metrics"]["SSE_rps"])

    def test_native_only_joint_toggle_and_mismatched_input_rejected(self):
        index, reports = fixture(); index["arms"][2]["native_only_identity"]["E_selection_mode"] = "off"
        self.assertEqual(module.summarize(index, reports)["pairs"][0]["status"], "INCONCLUSIVE")
        index, reports = fixture(); reports[(2, "N4")]["client_input_sha256"]["schedule"] = "d" * 64
        self.assertIn("pair_input_or_client_mismatch:schedule", module.summarize(index, reports)["pairs"][0]["findings"])

    def test_duplicated_or_wrong_order_index_rejected(self):
        index, reports = fixture(); index["arms"].append(copy.deepcopy(index["arms"][0]))
        with self.assertRaises(ValueError): module.summarize(index, reports)
        index, reports = fixture(); index["arms"][0]["native_mode"] = "off"
        with self.assertRaises(ValueError): module.summarize(index, reports)

    def test_zero_rate_denominator_explicit_undefined(self):
        value = module.contrast(1, 0)
        self.assertEqual(value["on_minus_off"], 1)
        self.assertIsNone(value["on_over_off"]); self.assertTrue(value["ratio_denominator_zero"])


if __name__ == "__main__":
    unittest.main()
