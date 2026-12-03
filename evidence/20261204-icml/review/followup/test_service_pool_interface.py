"""Mock-only P2 argument/cleanup check; never starts workers or a client."""

import argparse
from contextlib import nullcontext
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

sys.dont_write_bytecode = True


def check(source):
    spec = importlib.util.spec_from_file_location("reviewed_service_pool", source)
    pool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pool)
    results = []
    for encoders in [1, 2]:
        commands, groups = [], []
        class FakeProcess:
            def __init__(self, command, **kwargs):
                self.pid = 900_000 + len(commands)
                self.returncode = 0 if len(command) > 2 and command[2] == "run" else None
                commands.append((command, kwargs))
            def poll(self):
                return self.returncode
            def wait(self, timeout=None):
                self.returncode = 0
                return 0
        with tempfile.TemporaryDirectory(prefix="followup-service-interface-") as directory:
            root = Path(directory)
            proxy = root / "source/examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py"
            proxy.parent.mkdir(parents=True)
            proxy.write_text('import hashlib\ndef fixture(orig_request, req_id):\n    mm_items = extract_mm_items(orig_request)\n    return mm_items\n')
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"duration_s": 300, "primary_start_s": 60, "primary_end_s": 240}))
            args = SimpleNamespace(output=root/"new-arm", manifest=manifest, encoders=encoders, pd=4-encoders,
                                   model="Qwen/Qwen2.5-VL-3B-Instruct", revision="fixture-pinned-revision",
                                   kv_bytes=8*1024**3, chunk=512, max_model_len=8192, startup_timeout=600,
                                   port=30000, source=root/"source", client_script=root/"fixture-client.py",
                                   image_root=root/"fixture-images")
            with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "0,1,2,3"}), \
                 patch.object(pool.subprocess, "Popen", FakeProcess), \
                 patch.object(pool, "urlopen", lambda *a, **k: nullcontext()), \
                 patch.object(pool.signal, "signal"), \
                 patch.object(pool.signal, "SIGKILL", 9, create=True), \
                 patch.object(pool.os, "sched_getaffinity", lambda _: {0}, create=True), \
                 patch.object(pool.os, "killpg", lambda pid, sig: groups.append((pid, sig)), create=True):
                pool.run(args)
            workers = [command for command, _ in commands if command[:2] == ["vllm", "serve"]]
            pd_commands = [command for command in workers if "--mm-encoder-only" not in command]
            assert len(workers) == 4 and len(pd_commands) == 4-encoders
            for command in workers:
                assert command[command.index("--revision")+1] == args.revision
                assert command[command.index("--max-model-len")+1] == "8192"
            for command in pd_commands:
                assert command[command.index("--kv-cache-memory-bytes")+1] == "8589934592"
                assert command[command.index("--max-num-batched-tokens")+1] == "512"
            status = json.loads((args.output/"runner-status.json").read_text())
            assert status["children_reaped"] and status["ec_directory_removed"]
            assert len({pid for pid, _ in groups}) == 6
            results.append({"encoders": encoders, "pd": 4-encoders, "P2_memory_and_chunk_passed": True,
                            "revision_and_context_passed": True, "all_task_groups_signalled": True,
                            "new_EC_directory_removed": True})
    return {"test_kind": "mock_only_no_GPU_or_client_started", "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--service-pool", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Refuse to overwrite a prior test result")
    report = check(args.service_pool)
    args.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"mock_only": True, "splits_checked": 2, "passed": True}))
