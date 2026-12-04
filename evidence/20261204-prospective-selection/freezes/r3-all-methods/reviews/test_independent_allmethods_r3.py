"""Synthetic-only regression tests; no campaign capture access."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import independent_allmethods_r3 as audit


def save(path, value, lines=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(x) for x in value) + "\n" if lines else json.dumps(value), encoding="utf-8")


def wire_fixture(start=1_000_000_000, done_offset=1_000_000_000, late_first=False):
    entity = {"entity_id": "w-calibration-000", "payload_sha256": "a" * 64, "generation": {"max_tokens": 8}}
    scheduled = {"request_id": "sel4-calibration_open-w-b0-low-000000", "entity_id": entity["entity_id"], "offset_ns": 0}
    base = {"request_id": scheduled["request_id"], "entity_id": entity["entity_id"], "planned_dispatch_mono_ns": start,
            "payload_sha256": entity["payload_sha256"]}
    first = start + (2_000_000_001 if late_first else 100_000_000)
    done = max(start + done_offset, first + 2)
    events = [{**base, "event": "offered", "record_seq": 0},
              {**base, "event": "dispatch", "actual_dispatch_mono_ns": start, "executed_payload_sha256": "a" * 64, "record_seq": 1},
              {**base, "event": "sse_first_content", "time_ns": first, "record_seq": 2},
              {**base, "event": "sse_usage", "input_tokens": 3, "output_tokens": 8, "record_seq": 3},
              {**base, "event": "sse_finish", "finish_reason": "length", "record_seq": 4},
              {**base, "event": "final_last_content", "last_content_mono_ns": first + 1, "sealed_at_ns": done, "record_seq": 5},
              {**base, "event": "sse_done", "time_ns": done, "record_seq": 6}]
    seal = {"record_seq": 5, "sha256": hashlib.sha256(audit.canonical(events[5])).hexdigest()}
    events.append({**base, "event": "result", "status": "success", "input_tokens": 3, "output_tokens": 8,
                   "actual_dispatch_mono_ns": start, "first_token_mono_ns": first, "last_token_mono_ns": first + 1,
                   "done_mono_ns": done, "sse_done_marker": True, "finish_reason": "length", "last_content_milestone": seal,
                   "SLO_goodput_eligible": not late_first, "record_seq": 7})
    run = {"arrival_policy": "absolute_open_loop", "phase": "calibration_open", "block": 0, "duration_s": 30,
           "primary_start_s": 0, "primary_end_s": 30, "max_inflight": 256, "start_mono_ns": start,
           "admission_cutoff_mono_ns": start + 30_000_000_000, "end_mono_ns": max(start + 30_000_000_000, done),
           "slo": {"e2e_ms": None, "tpot_ms": 50, "ttft_clock": "planned_offer", "ttft_ms": 2000}, "load_id": "low",
           "planned_count": 1, "offered_count": 1, "terminal_count": 1, "dispatch_count": 1}
    return run, events, [scheduled], {entity["entity_id"]: entity}


class ReviewTests(unittest.TestCase):
    def replay(self, *args):
        return audit.replay_window(*args)

    def test_done_completion_boundary_and_drain(self):
        before = self.replay(*wire_fixture(done_offset=29_999_999_999))
        at = self.replay(*wire_fixture(done_offset=30_000_000_000))
        self.assertEqual(before["SLO_good_completion_count"], 1)
        self.assertEqual(at["SLO_good_completion_count"], 0)
        self.assertEqual(at["good_after_cutoff_excluded"], 1)

    def test_planned_offer_ttft_not_dispatch(self):
        run, events, schedule, entities = wire_fixture(late_first=True)
        for row in events:
            if row["event"] in ("dispatch", "result"):
                row["actual_dispatch_mono_ns"] = run["start_mono_ns"] + 2_000_000_000
        self.assertEqual(self.replay(run, events, schedule, entities)["SLO_good_completion_count"], 0)

    def test_late_tpot_and_forged_eligibility_rejected(self):
        run, events, schedule, entities = wire_fixture()
        events[-1]["SLO_goodput_eligible"] = False
        with self.assertRaisesRegex(ValueError, "eligibility"):
            self.replay(run, events, schedule, entities)

    def test_reported_tokens_tpot_boundary(self):
        for delta, expected in ((350_000_000, 1), (350_000_001, 0)):
            run, events, schedule, entities = wire_fixture()
            events[5]["last_content_mono_ns"] = events[2]["time_ns"] + delta
            events[-1]["last_token_mono_ns"] = events[5]["last_content_mono_ns"]
            events[-1]["last_content_milestone"]["sha256"] = hashlib.sha256(audit.canonical(events[5])).hexdigest()
            events[-1]["SLO_goodput_eligible"] = bool(expected)
            self.assertEqual(self.replay(run, events, schedule, entities)["SLO_good_completion_count"], expected)

    def test_missing_or_duplicate_terminal_rejected(self):
        run, events, schedule, entities = wire_fixture()
        for changed in (events[:-1], events + [dict(events[-1], record_seq=8)]):
            with self.assertRaisesRegex(ValueError, "conservation"):
                self.replay(run, changed, schedule, entities)

    def test_usage_and_last_content_seal_rejected(self):
        run, original, schedule, entities = wire_fixture()
        changed = copy.deepcopy(original)
        changed[3]["output_tokens"] = None
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.replay(run, changed, schedule, entities)
        changed = copy.deepcopy(original)
        changed[5]["last_content_mono_ns"] += 1
        changed[-1]["last_token_mono_ns"] += 1
        with self.assertRaisesRegex(ValueError, "seal"):
            self.replay(run, changed, schedule, entities)

    def test_failed_offers_retained_not_zero_imputed_success(self):
        run, events, schedule, entities = wire_fixture()
        events = [events[0], dict(events[-1], record_seq=1, status="rejected_overflow")]
        run["dispatch_count"] = 0
        result = self.replay(run, events, schedule, entities)
        self.assertEqual(result["planned_count"], 1)
        self.assertEqual(result["terminal_status_counts"], {"rejected_overflow": 1})
        self.assertEqual(result["SLO_good_completion_count"], 0)

    def test_wrong_wire_foreign_entity_and_inflight_rejected(self):
        for which in ("wire", "entity", "inflight"):
            run, events, schedule, entities = wire_fixture()
            if which == "wire":
                events[1]["executed_payload_sha256"] = "b" * 64
            elif which == "entity":
                entities = {}
            else:
                run["max_inflight"] = 8192
            with self.assertRaises(ValueError):
                self.replay(run, events, schedule, entities)

    def test_scheduled_misses_and_clock_shortening_rejected(self):
        run, events, schedule, entities = wire_fixture()
        with self.assertRaisesRegex(ValueError, "missing planned"):
            self.replay(run, [], schedule, entities)
        run["end_mono_ns"] -= 1
        with self.assertRaisesRegex(ValueError, "truncated"):
            self.replay(run, events, schedule, entities)

    def profiles(self):
        return [{"config_id": c, "qualified": True, "profile_sha256": str(i),
                 "windows": [{"load_id": "low", "seconds": 30, "SLO_good_completion_count": i},
                             {"load_id": "high", "seconds": 30, "SLO_good_completion_count": 2 * i}]}
                for i, c in enumerate(audit.CONFIGS)]

    def test_scores_equal_load_weights_and_zero_retention(self):
        result = audit.expected_ranking(self.profiles())
        self.assertEqual(result["recommended_config"], "e2m4")
        self.assertEqual(result["ranking"][0]["score_rps"], 9 / 60)
        self.assertEqual(result["ranking"][-1]["score_rps"], 0)
        p = self.profiles()
        for row in p:
            for window in row["windows"]:
                window["SLO_good_completion_count"] = 0
        self.assertEqual(audit.expected_ranking(p)["recommended_config"], "e1m1")

    def test_missing_unqualified_or_unknown_abstains(self):
        for mutation in ("missing", "unqualified", "unknown", "duplicate_load"):
            profiles = self.profiles()
            if mutation == "missing":
                profiles.pop()
            elif mutation == "unqualified":
                profiles[0]["qualified"] = False
            elif mutation == "unknown":
                profiles[0]["windows"][0]["SLO_good_completion_count"] = None
            else:
                profiles[0]["windows"][1]["load_id"] = "low"
            result = audit.expected_ranking(profiles)
            self.assertEqual(result["status"], "ABSTAIN")
            self.assertIsNone(result["recommended_config"])

    def test_tie_tolerance_order_and_duplicates(self):
        rows = [{"config_id": "e2m4", "score_rps": 1 + 5e-13}, {"config_id": "e1m1", "score_rps": 1}]
        self.assertEqual([x["config_id"] for x in audit.rank_scores(rows)], ["e1m1", "e2m4"])
        rows[0]["score_rps"] = 1 + 2e-12
        self.assertEqual(audit.rank_scores(rows)[0]["config_id"], "e2m4")
        with self.assertRaises(ValueError):
            audit.rank_scores(rows + [rows[0]])

    def test_drain_four_roles_and_late_snapshot(self):
        roles = {("encoder", 1), ("encoder", 2), ("pd", 1), ("pd", 2)}
        metrics = [{"role": role, "instance": instance,
                    "metrics": ["vllm:num_requests_running{engine=\"0\"} 0", "vllm:num_requests_waiting{engine=\"0\"} 0"]}
                   for role, instance in roles]
        obs = {"time_ns": 50, "queues_zero": True, "light": {"complete": True}, "proxy": {"complete": True}, "metrics": metrics}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "drain.json"
            save(path, {"complete": True, "observations": [obs, obs]})
            self.assertEqual(audit.drain_time(audit.Reader(), path, roles, 40, 60), 50)
            with self.assertRaisesRegex(ValueError, "deadline"):
                audit.drain_time(audit.Reader(), path, roles, 40, 49)
            with self.assertRaisesRegex(ValueError, "coverage"):
                audit.drain_time(audit.Reader(), path, {("encoder", 1), ("pd", 1), ("pd", 2), ("pd", 3)}, 40, 60)

    def test_reader_mutation_and_path_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "a.json"
            save(path, {})
            reader = audit.Reader()
            reader.json(path)
            save(path, {"edited": True})
            with self.assertRaises(ValueError):
                reader.unchanged()
            for label in ("../elsewhere", "C:/elsewhere", "a\\b"):
                with self.assertRaises(ValueError):
                    audit.safe(Path(directory), label)


if __name__ == "__main__":
    unittest.main()
