"""Retain actual client outputs from an entirely synthetic loopback SSE server."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import shutil

import benchmark
from test_benchmark import ClientTests


async def generate(destination):
    if destination.exists():
        raise ValueError("Use a new fixture evidence directory")
    fixture = ClientTests()
    await fixture.asyncSetUp()
    try:
        manifest = fixture.prepare(duration=1.2, rate=15)
        runs = []
        for name, mode, timeout, cutoff, drain in (
            ("success-a", "success", 2, 15, .5),
            ("success-b", "success", 2, 15, .5),
            ("usage-missing", "missing_usage", 2, 15, .5),
            ("error-finish", "error_finish", 2, 15, .5),
            ("timeout", "hang", .05, 15, .5),
            ("early-cutoff", "hang", 2, .25, 0),
        ):
            fixture.mode = mode
            args = fixture.run_arguments(manifest, name, cutoff_seconds=cutoff, drain=drain, timeout=timeout)
            summary = await fixture.replay(args)
            runs.append({"name": name, "manifest": "frozen/seed-4120401/manifest.json",
                         "run_directory": name, "status_counts": summary["status_counts"]})
        source_directory = Path(__file__).resolve().parent
        index = {"schema_version": 1, "purpose": "synthetic_loopback_client_validation_only",
                 "contains_real_dataset_or_model": False,
                 "fixture_deadlines": "in-memory future test boundaries; not campaign execution",
                 "manifest": "frozen/seed-4120401/manifest.json", "image_root": "cohort",
                 "runs": runs,
                 "source_sha256": {name: hashlib.sha256((source_directory / name).read_bytes()).hexdigest()
                                   for name in ("benchmark.py", "test_benchmark.py", "make_selftest_evidence.py")}}
        (fixture.root / "fixture-index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
        (fixture.root / "README.md").write_text(
            "# Synthetic client fixture evidence\n\n"
            "All images, questions and answer text are synthetic. The endpoint was loopback only. "
            "These are actual outputs of benchmark.replay, not hand-authored event records. "
            "The tiny duration/rate, two-image cohort and in-memory future deadline overrides are test-only. "
            "They cannot support a serving-performance or campaign acceptance claim.\n\n"
            "fixture-index.json maps each run to the common frozen manifest. success-a and success-b "
            "share exactly the same request sequence. usage-missing completes SSE without token usage; "
            "error-finish has HTTP 200, usage and DONE but an invalid finish reason and stays failed; "
            "timeout hangs until each request timeout; early-cutoff retains unfinished and never-dispatched requests.\n",
            encoding="utf-8")
        shutil.copytree(fixture.root, destination)
        print(json.dumps(index, indent=2))
    finally:
        await fixture.asyncTearDown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(generate(parser.parse_args().output))
