"""Run the new inside shell with isolated mock entries, never real controllers."""

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

host = base64.b64decode(os.environ["REVIEW_STABILITY_HOST_B64"])
sequence = base64.b64decode(os.environ["REVIEW_STABILITY_SEQUENCE_B64"])
subprocess.run(["bash", "-n"], input=host, check=True)
subprocess.run(["bash", "-n"], input=sequence, check=True)
assert host.count(b"flock -n") == 1
assert host.count(b"apptainer exec") == 1

with tempfile.TemporaryDirectory(prefix="epd-stability-sequence-review-") as directory:
    root = Path(directory)
    (root/"old").mkdir()
    (root/"new").mkdir()
    (root/"old/run_inside.sh").write_text('printf "old\\n" >> "$TRACE_FILE"\nexit "$MOCK_OLD_EXIT"\n')
    (root/"new/stability_driver.py").write_text('import os,pathlib\nwith pathlib.Path(os.environ["TRACE_FILE"]).open("a") as stream: stream.write("new\\n")\n')
    entry = root/"sequence_inside.sh"
    entry.write_bytes(sequence)
    environment = {**os.environ, "EPD_CAMPAIGN_ROOT": str(root), "EPD_FOLLOWUP_DIR": str(root/"old"),
        "EPD_STABILITY_DIR": str(root/"new"), "EPD_SOURCE": str(root/"source"),
        "EPD_FOLLOWUP_PREPARED": str(root/"old-inputs"), "EPD_STABILITY_PREPARED": str(root/"new-inputs"),
        "EPD_FOLLOWUP_TOKEN_SHA256": "a"*64, "EPD_STABILITY_TOKEN_SHA256": "b"*64,
        "EPD_FOLLOWUP_FREEZE_COMMIT": "c"*40, "EPD_STABILITY_FREEZE_COMMIT": "d"*40}
    for code, expected in [(0, ["old", "new"]), (7, ["old"])]:
        trace = root/f"trace-{code}.txt"
        result = subprocess.run(["bash", str(entry)], env={**environment, "TRACE_FILE": str(trace),
                                 "MOCK_OLD_EXIT": str(code)}, capture_output=True, text=True)
        assert result.returncode == code
        assert trace.read_text().splitlines() == expected

print(json.dumps({"test_kind": "isolated_Linux_mock_sequence", "both_shell_scripts_bash_n": True,
                  "one_host_lock_and_container": True, "old_entry_runs_before_new": True,
                  "failed_old_entry_prevents_new": True, "real_controller_GPU_or_existing_processes_touched": False,
                  "host_sha256": hashlib.sha256(host).hexdigest(),
                  "sequence_sha256": hashlib.sha256(sequence).hexdigest()}))
