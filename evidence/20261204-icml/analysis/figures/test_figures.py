import copy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import make_fixture
import plot_evidence as plot


class FigureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-figures-synthetic-")
        self.root = Path(self.temporary.name)
        self.predictors, self.results, self.pairs = make_fixture.fixtures(self.root / "inputs")

    def tearDown(self):
        self.temporary.cleanup()

    def test_missing_ineligible_and_measured_zero_remain_visible(self):
        data = plot.p0_data(plot.read(self.predictors), plot.read(self.results), make_fixture.INRANGE, make_fixture.EXTRA)
        self.assertEqual(data["summary"]["in_range"]["qualified_anchor_count"], 2)
        self.assertEqual(data["summary"]["extrapolation"]["qualified_anchor_count"], 1)
        self.assertEqual(len(data["anchors"]), 6)
        missing = next(a for a in data["anchors"] if a["visual_tokens"] == 10816)["observations"][1]
        self.assertEqual((missing["status"], missing["rate_rps"]), ("missing", None))
        zero = next(a for a in data["anchors"] if a["visual_tokens"] == 12544)["observations"][1]
        self.assertEqual((zero["status"], zero["rate_rps"]), ("ineligible", 0.))
        self.assertAlmostEqual(data["summary"]["in_range"]["metrics"]["components"]["mape_pct"], 2.)

    def test_pairs_never_substitute_drain_metric_and_keep_duplicate_attempts(self):
        data = plot.pair_data(plot.read(self.pairs))
        self.assertEqual(data["complete_pair_count"], 4)
        self.assertEqual(len(data["slots"]), 12)
        values = [attempt["completion_window_rps"] for slot in data["slots"] for attempt in slot["attempts"]]
        self.assertNotIn(999, values)
        self.assertTrue(any(len(slot["attempts"]) == 2 for slot in data["slots"]))
        self.assertTrue(any(not slot["attempts"] for slot in data["slots"]))

    def test_missing_completion_metric_is_null_even_when_drain_metric_exists(self):
        summary = plot.read(self.pairs)
        summary["all_recorded_attempts"][0]["metrics"].pop("completion_time_window_throughput_rps")
        data = plot.pair_data(summary)
        self.assertIsNone(data["slots"][0]["attempts"][0]["completion_window_rps"])

    def test_duplicates_are_not_silently_dropped_from_p0(self):
        results = plot.read(self.results)
        results["rows"].append(copy.deepcopy(results["rows"][0]))
        with self.assertRaisesRegex(ValueError, "duplicated"):
            plot.p0_data(plot.read(self.predictors), results, make_fixture.INRANGE, make_fixture.EXTRA)

    def test_svg_rendering_private_png_and_source_byte_binding(self):
        args = SimpleNamespace(predictors=self.predictors, results=self.results, inrange=make_fixture.INRANGE,
                               extrapolation=make_fixture.EXTRA, repeats=2, output=self.root / "public/p0",
                               private_preview_dir=self.root / "private/p0", fixture=False)
        plot.plot_p0(args)
        plot.plot_pairs(SimpleNamespace(summary=self.pairs, output=self.root / "public/pairs", private_preview_dir=self.root / "private/pairs", fixture=False))
        self.assertEqual(len(list((self.root / "public").rglob("*.svg"))), 3)
        self.assertFalse(list((self.root / "public").rglob("*.png")))
        self.assertEqual(len(list((self.root / "private").rglob("*.png"))), 3)
        self.assertIn("SYNTHETIC FIXTURE", (args.output / "p0-anchor-rates.svg").read_text())
        self.assertIn("r2 missing", (args.output / "p0-anchor-rates.svg").read_text())
        self.assertIn("2/3 qualified", (args.output / "p0-mape.svg").read_text())
        self.predictors.write_bytes(self.predictors.read_bytes() + b"\n")
        args.output = self.root / "must-not-exist"
        with self.assertRaisesRegex(ValueError, "exact predictor bytes"):
            plot.plot_p0(args)
        self.assertFalse(args.output.exists())


if __name__ == "__main__":
    unittest.main()
