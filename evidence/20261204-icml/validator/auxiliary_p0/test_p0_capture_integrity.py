"""Synthetic completeness fixtures; these are not experimental observations."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row)+"\n" for row in rows), encoding="utf-8")


def main():
    script = Path(__file__).with_name("audit_p0_capture_integrity.py")
    with tempfile.TemporaryDirectory(prefix="p0-integrity-selftest-") as directory:
        root = Path(directory)
        prepared, capture = root/"prepared", root/"capture"
        wave = {"name": "serial-0-1", "visual_tokens": 1, "pixels": 28, "seed": 7, "prompts": 2, "serial": True}
        write(prepared/"protocol.json", {"prepared_files": {}, "waves": {"training": [wave]}})
        write(capture/"run-config.json", {"base_port": 1000})
        write(capture/"serial-0-1-window.json", {"begin_ns": 0, "end_ns": 10_000_000_000})
        events, forwards = [], []
        for i in range(3):
            begin = (i*2+1)*1_000_000_000
            events.extend([{"stage": "ingress", "start_ns": begin, "end_ns": begin+100},
                           {"stage": "request", "start_ns": begin, "end_ns": begin+1_000_000, "status": 200}])
            forwards.append({"stage": "visual_forward", "start_ns": begin+100,
                             "time_ns": begin+1000, "items": 1, "status": "completed"})
        lines(capture/"native-profile/epd-fixture.jsonl", events)
        lines(capture/"forward-audit.jsonl", forwards)
        images = [{"sha256": str(i)*64, "bytes": 100, "width": 28, "height": 28,
                   "mode": "RGB", "format": "JPEG"} for i in [1, 2]]
        lines(capture/"serial-0-1-images.jsonl", images)
        write(capture/"serial-0-1.json", {"completed": 2, "failed": 0})
        metrics = []
        for second in [2, 8]:
            for port in [1001, 1002]:
                metrics.append({"monotonic_ns": second*1_000_000_000, "port": port, "metrics": [
                    f'vllm:request_success_total{{finished_reason="stop"}} {second}',
                    f'vllm:num_requests_waiting{{model_name="fixture"}} {int(port==1001)}']})
        lines(capture/"serial-0-1-metrics.jsonl", metrics)

        def audit(name):
            output = root/(name+".json")
            subprocess.run([sys.executable, str(script), "--prepared", str(prepared), "--capture", str(capture),
                            "--output", str(output)], check=True, capture_output=True)
            return json.loads(output.read_text(encoding="utf-8"))

        assert audit("complete")["no_detected_integrity_findings"]
        for row in metrics:
            if row["port"] == 1002:
                row["metrics"] = row["metrics"][:1]
        lines(capture/"serial-0-1-metrics.jsonl", metrics)
        lines(capture/"serial-0-1-images.jsonl", images[:1])
        incomplete = audit("incomplete")
        findings = incomplete["waves"][0]["integrity_findings"]
        assert not incomplete["no_detected_integrity_findings"]
        assert "generated_JPEG_count_does_not_equal_main_prompts" in findings
        assert "full_wave:pd:missing_queue_or_counter_evidence" in findings
    print(json.dumps({"synthetic_fixture_only": True, "complete_capture_consistent": True,
                      "truncated_JPEG_manifest_detected": True, "missing_PD_queue_detected": True}))


if __name__ == "__main__":
    main()
