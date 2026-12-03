"""Synthetic-only reduction and rendering checks."""

import copy
from pathlib import Path
import tempfile
import unittest

import plot_stability as plot


def fixture():
    start = 10 ** 12
    manifest = {"duration_s": 1200, "request_count": 120, "primary_start_s": 60, "primary_end_s": 1140,
                "seed": 8120401, "requests_file": "requests.jsonl", "synthetic_fixture": True,
                "reference_slo": {"ttft_ms": 2000, "tpot_ms": 50}}
    schedule, events, metrics = [], [], []
    for index in range(120):
        offset = index * 10 + .5
        identifier = f"synthetic-{index}"
        schedule.append({"request_id": identifier, "planned_offset_s": offset})
        actual = start + round(offset * 1e9)
        if index == 95:
            continue  # Explicit unknown terminal, retained in its planned cohort.
        first = actual + (3_000_000_000 if index % 13 == 0 else 100_000_000)
        events.append({"event": "result", "request_id": identifier, "status": "failed" if index % 17 == 0 else "success",
                       "finish_reason": "error" if index % 17 == 0 else "length", "input_tokens": 320,
                       "output_tokens": None if index % 19 == 0 else 64, "actual_dispatch_mono_ns": actual,
                       "first_token_mono_ns": first, "done_mono_ns": first + 630_000_000})
    roles = {"20001": "encoder", "20002": "encoder", "20003": "pd", "20004": "pd"}
    for second in range(0, 1200, 5):
        for index, port in enumerate(roles):
            if port == "20003" and 420 <= second < 480:
                continue
            value = max(0, second // 300 - 1) * (index + 1) + second % 3
            metrics.append({"monotonic_ns": start + second * 10 ** 9, "port": int(port),
                            "metrics": [f'vllm:num_requests_waiting{{model_name="synthetic"}} {value}']})
    return manifest, schedule, events, {"start_mono_ns": start, "cutoff_mono_ns": start + 1200 * 10 ** 9}, {"end_mono_ns": start + 1205 * 10 ** 9}, {"worker_roles_by_port": roles}, metrics


class DiagnosticTests(unittest.TestCase):
    def test_full_primary_fixed_bins_and_unknowns(self):
        data = plot.reduce(*fixture())
        self.assertEqual(len(data["bins"]), 20)
        self.assertEqual(data["full_window"]["duration_s"], 1200)
        self.assertEqual(data["primary_window"]["duration_s"], 1080)
        self.assertEqual(sum(row["primary_bin"] for row in data["bins"]), 18)
        self.assertEqual(data["full_window"]["planned_arrivals"], 120)
        self.assertEqual(data["full_window"]["missing_terminal_count"], 1)
        self.assertGreater(data["full_window"]["joint_reference_violations_actual_dispatch"], 1)
        self.assertEqual(data["worker_queues"]["PD1"][7]["sample_count"], 0)
        self.assertIsNone(data["worker_queues"]["PD1"][7]["mean_sampled_waiting"])
        self.assertGreater(data["worker_queues"]["E1"][0]["peak_sampled_waiting"], data["worker_queues"]["E1"][0]["mean_sampled_waiting"])

    def test_done_time_and_planned_arrival_have_distinct_bins(self):
        manifest, schedule, events, config, summary, runner, metrics = fixture()
        events[0]["status"], events[0]["finish_reason"] = "success", "length"
        events[0]["done_mono_ns"] = config["start_mono_ns"] + 61 * 10 ** 9
        data = plot.reduce(manifest, schedule, events, config, summary, runner, metrics)
        original = plot.reduce(*fixture())
        self.assertEqual(data["bins"][0]["planned_arrivals"], original["bins"][0]["planned_arrivals"])
        self.assertEqual(data["bins"][1]["successful_completions_by_done_time"], original["bins"][1]["successful_completions_by_done_time"] + 1)

    def test_incomplete_observation_does_not_create_zero_throughput(self):
        values = list(fixture())
        values[4] = {"end_mono_ns": values[3]["start_mono_ns"] + 1100 * 10 ** 9}
        data = plot.reduce(*values)
        self.assertIsNone(data["bins"][-1]["completion_window_throughput_rps"])
        self.assertFalse(data["full_window"]["observation_window_complete"])

    def test_duplicate_terminal_is_not_silently_selected(self):
        values = list(fixture())
        values[2].append(copy.deepcopy(values[2][0]))
        with self.assertRaisesRegex(ValueError, "duplicated"):
            plot.reduce(*values)

    def test_synthetic_render_svg_and_private_png(self):
        data = plot.reduce(*fixture())
        with tempfile.TemporaryDirectory(prefix="epd-stability-diag-") as directory:
            root = Path(directory)
            plot.render(data, root / "public", root / "private-preview", True)
            self.assertIn("SYNTHETIC FIXTURE", (root / "public/stability-timeseries.svg").read_text())
            self.assertFalse(list((root / "public").glob("*.png")))
            self.assertTrue((root / "private-preview/stability-timeseries.png").exists())


if __name__ == "__main__":
    unittest.main()
