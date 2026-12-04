"""Compatibility entry for the standalone CPU-unit qualification."""
import argparse
from probe_unit import main as probe_main

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=5)
    args = parser.parse_args()
    probe_main(["unit", "--fixture", args.fixture, "--output", args.output,
                "--samples", str(args.samples), "--warmup-samples", str(args.warmup)])
