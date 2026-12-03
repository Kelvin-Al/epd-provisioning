"""CPU-only checks that error/abort counters cannot increase measured capacity."""

import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
import prospective


def sample(second, stop, length, abort, error):
    values = {"stop": stop, "length": length, "abort": abort, "error": error}
    metrics = [f'vllm:request_success_total{{model_name="fixture",finished_reason="{reason}"}} {value}'
               for reason, value in values.items()]
    metrics += ['vllm:num_requests_waiting{model_name="fixture"} 2']
    return {"monotonic_ns": second * 1_000_000_000, "port": 12345, "metrics": metrics}


def main():
    with tempfile.TemporaryDirectory(prefix="epd-counter-test-") as directory:
        path = Path(directory) / "metrics.jsonl"
        rows = [sample(1, 100, 10, 4, 3), sample(3, 110, 30, 6, 4)]
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        summary = prospective.metric_summary(path, 0, 4_000_000_000)[12345]
        assert summary["completion_rps"] == 15, "Abort/error must not increase successful completion rate"
        assert summary["non_success_finishes"] == 3
        assert summary["finished_reason_start"]["abort"] == 4
        assert summary["finished_reason_end"]["error"] == 4
        assert not summary["counter_reset"]
        rows = [sample(1, 100, 10, 4, 3), sample(3, 90, 30, 4, 3)]
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        assert prospective.metric_summary(path, 0, 4_000_000_000)[12345]["counter_reset"]
    print(json.dumps({"stop_length_only": True, "abort_error_retained": True, "counter_reset_detected": True}))


if __name__ == "__main__":
    main()
