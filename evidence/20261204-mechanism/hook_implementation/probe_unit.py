"""Create or time a fixed preloaded JPEG CPU probe; no vLLM/model/GPU."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import time

from PIL import Image
from runtime_hook import decode_digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    fixture = sub.add_parser("fixture")
    fixture.add_argument("--side", type=int, required=True)
    fixture.add_argument("--seed", type=int, required=True)
    fixture.add_argument("--output", type=Path, required=True)
    unit = sub.add_parser("unit")
    unit.add_argument("--fixture", type=Path, required=True)
    unit.add_argument("--samples", type=int, required=True)
    unit.add_argument("--warmup-samples", type=int, default=5)
    unit.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        raise ValueError("Refuse probe output overwrite")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "fixture":
        if not 28 <= args.side <= 4096:
            raise ValueError("Probe dimensions out of declared safe range")
        data = random.Random(args.seed).randbytes(args.side*args.side*3)
        image = Image.frombytes("RGB", (args.side, args.side), data)
        image.save(args.output, format="JPEG")
        raw = args.output.read_bytes()
        with Image.open(io.BytesIO(raw)) as image:
            rgb = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
        print(json.dumps({"fixture_sha256": hashlib.sha256(raw).hexdigest(), "fixture_rgb_sha256": rgb, "side": args.side, "seed": args.seed}))
    else:
        if not 1 <= args.samples <= 1000:
            raise ValueError("Unit sample count out of range")
        raw = args.fixture.read_bytes()
        with Image.open(io.BytesIO(raw)) as image:
            rgb = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
        if not 0 <= args.warmup_samples <= 100:
            raise ValueError("Warmup sample count out of range")
        samples, warmups = [], []
        for index in range(args.warmup_samples+args.samples):
            start, cpu = time.monotonic_ns(), time.thread_time_ns()
            value = decode_digest(raw, 1, rgb)
            row = {"wall_ms": (time.monotonic_ns()-start)/1e6,
                   "cpu_ms": (time.thread_time_ns()-cpu)/1e6, "rgb_digest": value}
            (warmups if index < args.warmup_samples else samples).append(row)
        result = {"phase": "unit_work", "samples": samples, "warmup_samples": warmups, "repeats_per_sample": 1,
            "identities": {"operation_source_sha256": hashlib.sha256(Path(__file__).with_name("runtime_hook.py").read_bytes()).hexdigest(),
                "fixture_sha256": hashlib.sha256(raw).hexdigest(), "fixture_rgb_sha256": rgb},
            "scope": "Standalone CPU unit observations only, not encoder intervention or capacity."}
        args.output.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
        print(json.dumps(result))


if __name__ == "__main__":
    main()
