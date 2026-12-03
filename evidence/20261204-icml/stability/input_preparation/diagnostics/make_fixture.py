"""Retain synthetic-only diagnostic inputs and invoke the actual plotting CLI."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

import plot_stability as plot
from test_diagnostics import fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inputs = args.output / "inputs"
    inputs.mkdir(parents=True, exist_ok=False)
    manifest, schedule, events, config, summary, runner, metrics = fixture()
    for name, records in (("requests.jsonl", schedule), ("events.jsonl", events), ("metrics.jsonl", metrics)):
        (inputs / name).write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    manifest["request_schedule_sha256"] = plot.sha(inputs / "requests.jsonl")
    for name, value in (("manifest.json", manifest), ("run-config.json", config), ("summary.json", summary), ("runner-status.json", runner)):
        (inputs / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    source = Path(__file__).resolve().parent / "plot_stability.py"
    subprocess.run([sys.executable, str(source), "--manifest", str(inputs / "manifest.json"),
                    "--events", str(inputs / "events.jsonl"), "--config", str(inputs / "run-config.json"),
                    "--summary", str(inputs / "summary.json"), "--runner", str(inputs / "runner-status.json"),
                    "--metrics", str(inputs / "metrics.jsonl"), "--output", str(args.output / "public"),
                    "--private-preview", str(args.output / "private-preview"), "--fixture"], check=True)
    print(json.dumps({"synthetic_cli_figure_written": True}))


if __name__ == "__main__":
    main()
