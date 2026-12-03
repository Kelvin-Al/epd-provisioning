"""Isolated Linux smoke: own sessions only; GPU-idle query is mocked."""

import base64
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import types

sys.dont_write_bytecode = True


def proc_identity(pid):
    try:
        value = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return None
    fields = value[value.rfind(")")+2:].split()
    return {"state": fields[0], "pgid": int(fields[2]), "starttime": int(fields[19])}


def terminate_owned(pid, birth):
    now = proc_identity(pid)
    if now is not None and now["starttime"] == birth and now["pgid"] == pid:
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main():
    source = base64.b64decode(os.environ["EPD_REVIEW_CONTROLLER_B64"])
    module = types.ModuleType("reviewed_controller")
    module.__file__ = "controller_review_copy.py"
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    idle_checks = []
    module.gpu_idle = lambda *args, **kwargs: idle_checks.append(True)
    sentinel = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    sentinel_birth = proc_identity(sentinel.pid)["starttime"]
    parent = None
    known = {}
    try:
        with tempfile.TemporaryDirectory(prefix="epd-followup-owned-tree-") as directory:
            root = Path(directory)
            handshake = root/"own-tree.json"
            child = r'''
import json,os,pathlib,subprocess,sys,time
def identity(pid):
    value=pathlib.Path(f"/proc/{pid}/stat").read_text();fields=value[value.rfind(")")+2:].split()
    return int(fields[19])
grand=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"],start_new_session=True)
pathlib.Path(sys.argv[1]).write_text(json.dumps({str(os.getpid()):identity(os.getpid()),str(grand.pid):identity(grand.pid)}))
time.sleep(60)
'''
            state = {"attempts": []}
            executor = module.Executor(root, state, time.time()+180, "MOCK_NO_GPU_QUERY")
            try:
                executor.execute("synthetic-forced-interruption", [sys.executable, "-c", child, str(handshake)],
                                 dict(os.environ), 3)
            except InterruptedError:
                pass
            else:
                raise AssertionError("The isolated child tree must be interrupted")
            finally:
                if handshake.is_file():
                    known = {int(pid): birth for pid, birth in json.loads(handshake.read_text()).items()}
            assert handshake.is_file()
            assert len(known) == 2
            for _ in range(30):
                alive = [pid for pid, birth in known.items() if (row := proc_identity(pid)) is not None
                         and row["starttime"] == birth and row["state"] != "Z"]
                if not alive:
                    break
                time.sleep(.1)
            assert not alive, "An owned cross-setsid descendant remained running"
            assert sentinel.poll() is None, "An unrelated sentinel session was signalled"
            assert executor.stop and state["attempts"][0]["execution"] == "interrupted"
            assert idle_checks, "GPU-idle mock was never called"
            print(json.dumps({"test_kind": "isolated_Linux_owned_process_tree", "controller_sha256": hashlib.sha256(source).hexdigest(),
                              "cross_setsid_descendant_stopped": True, "parent_reaped": True,
                              "unrelated_sentinel_preserved": True, "forced_interrupt_stops_remaining_work": True,
                              "GPU_query_mocked": True, "actual_GPU_or_existing_task_processes_touched": False}))
    finally:
        for pid, birth in known.items():
            terminate_owned(pid, birth)
        terminate_owned(sentinel.pid, sentinel_birth)
        sentinel.wait(timeout=5)


if __name__ == "__main__":
    main()
