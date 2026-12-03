"""CPU-only check of physical counters in both native profiling branches."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import types
from unittest.mock import patch

sys.dont_write_bytecode = True
import prospective


class FakeEvent:
    def record(self):
        pass


def check(source):
    adapted = prospective.audited_profiling(source.read_text(encoding="utf-8"))
    module = types.ModuleType("prospective_forward_fixture")
    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(Event=lambda **_: FakeEvent())
    with tempfile.TemporaryDirectory(prefix="epd-forward-audit-test-") as directory:
        capture = Path(directory) / "forward.jsonl"
        with patch.dict(os.environ, {"EPD_FORWARD_AUDIT_FILE": str(capture)}), patch.dict(sys.modules, {"torch": torch}):
            exec(compile(adapted, "adapted_profiling_fixture", "exec"), module.__dict__)
            with module.gpu_forward(1):
                pass
            events = []
            token = module._gpu_events.set(events)
            try:
                with module.gpu_forward(1):
                    pass
                try:
                    with module.gpu_forward(1):
                        raise ValueError("fixture forward failed")
                except ValueError:
                    pass
            finally:
                module._gpu_events.reset(token)
            rows = [json.loads(line) for line in capture.read_text().splitlines()]
            assert [row["status"] for row in rows] == ["completed", "completed", "failed"]
            assert all(row["items"] == 1 for row in rows)
            assert len(events) == 1, "Only the successful profiled forward should supply CUDA timing events"
            os.close(module._prospective_forward_fd())
            module._prospective_forward_fd.cache_clear()
    print(json.dumps({"profiled_and_unprofiled_counts_verified": True, "failed_forward_preserved": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-source", type=Path, required=True)
    check(parser.parse_args().profile_source)
