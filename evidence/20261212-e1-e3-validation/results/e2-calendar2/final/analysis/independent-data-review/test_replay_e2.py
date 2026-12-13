"""Synthetic checks for the independent calculator only."""
import json
import unittest

import replay_e2 as replay


class ReplayTests(unittest.TestCase):
    def test_explicit_quantile_conventions(self):
        result = replay.quantiles(list(range(1, 11)))
        self.assertEqual(result["nearest_rank"], {"P50_ms": 5, "P90_ms": 9})
        self.assertAlmostEqual(result["linear_type7"]["P50_ms"], 5.5)
        self.assertAlmostEqual(result["linear_type7"]["P90_ms"], 9.1)

    def test_strict_done_rejects_missing_marker_protocol_or_clock(self):
        result = {"status": "success", "transport_success": True, "protocol_success": True,
                  "sse_done_marker": True, "error": None, "http_status": 200,
                  "sse_done_mono_ns": 20, "done_mono_ns": 20}
        self.assertTrue(replay.strict_success(result, {"time_ns": 20}))
        for mutation in ({"protocol_success": False}, {"transport_success": None},
                         {"sse_done_marker": False}, {"done_mono_ns": 21}, {"http_status": True}):
            self.assertFalse(replay.strict_success({**result, **mutation}, {"time_ns": 20}))
        self.assertFalse(replay.strict_success(result, None))

    def test_primary_half_open_done_unknown_and_unoffered_tail_preserved(self):
        start = 100_000_000_000
        rows = []
        for key, seconds in (("a", 15), ("b", 75), ("c", 20)):
            offered = start + seconds * 1_000_000_000
            rows += [{"event": "offered", "request_id": key, "planned_dispatch_mono_ns": offered,
                      "observed_offer_mono_ns": offered}, {"event": "dispatch", "request_id": key}]
            if key == "c":
                rows.append({"event": "result", "request_id": key, "status": "failure"})
                continue
            token = offered + 3_000_000
            done = offered
            rows += [{"event": "sse_first_content", "request_id": key, "time_ns": token},
                     {"event": "sse_done", "request_id": key, "time_ns": done},
                     {"event": "result", "request_id": key, "status": "success", "transport_success": True,
                      "protocol_success": True, "sse_done_marker": True, "error": None, "http_status": 200,
                      "done_mono_ns": done, "sse_done_mono_ns": done, "offered_ttft_ms": 3.}]
        rows.append({"event": "result", "request_id": "tail", "status": "not_dispatched_deadline"})
        raw = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        run = {"events_sha256": replay.sha(raw), "primary_start_s": 15, "primary_end_s": 75, "duration_s": 90,
               "start_mono_ns": start, "status": "completed", "offered_count": 3, "dispatch_count": 3,
               "terminal_count": 4, "planned_count": 4, "unoffered_tail_count": 1}
        class Fixture:
            @staticmethod
            def read(_):
                return raw

            @staticmethod
            def document(_):
                return run
        result, _ = replay.client_window(Fixture(), "B1", "1:3", "cold_mmmu_o64")
        self.assertEqual(result["primary_SSE_strict_DONE_count"], 1)
        self.assertEqual(result["primary_offered_count"], 2)
        self.assertEqual(result["primary_offered_unknown_or_non_strict_TTFT_count"], 1)
        self.assertIsNone(result["offered_TTFT_ms"])
        self.assertEqual(result["unoffered_tail_count"], 1)
        self.assertEqual(result["offered_non_strict_success_count"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
