"""Inventory measurement-window metadata without printing benchmark contents."""

import argparse
from hashlib import sha256
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    invalid = 0
    source_hashes = {}
    for path in sorted(args.root.rglob("*window.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            source_hashes[path.relative_to(args.root).as_posix()] = sha256(path.read_bytes()).hexdigest()
            row = {"relative_source": path.relative_to(args.root).as_posix(),
                   "runner_window_s": (data["end_ns"] - data["begin_ns"]) / 1e9,
                   "nominal_offered_s": data.get("offered_seconds"), "rate": data.get("rate"),
                   "prompts": data.get("prompts"), "seed": data.get("seed")}
            rows.append(row)
        except (ValueError, KeyError, OSError, TypeError):
            invalid += 1
    configurations = []
    for path in sorted(args.root.rglob("run-config.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            seconds = data.get("seconds")
            if type(seconds) in (int, float):
                configurations.append({"relative_source": path.relative_to(args.root).as_posix(), "seconds": seconds})
                source_hashes[path.relative_to(args.root).as_posix()] = sha256(path.read_bytes()).hexdigest()
        except (ValueError, OSError, TypeError):
            invalid += 1
    report = {"source_label": args.root.name, "windows": len(rows), "invalid_windows": invalid,
              "max_runner_window_s": max((row["runner_window_s"] for row in rows), default=None),
              "long_windows": [row for row in rows if row["runner_window_s"] >= 500 or (row["nominal_offered_s"] or 0) >= 500],
              "declared_run_configs": configurations,
              "max_declared_wave_seconds": max((row["seconds"] for row in configurations), default=None),
              "source_sha256": source_hashes,
              "note": "A long runner window can include native-client startup and drain; it does not establish a long offered-arrival or steady-state measurement window."}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key not in {"source_sha256", "declared_run_configs"}}, indent=2))


if __name__ == "__main__":
    main()
