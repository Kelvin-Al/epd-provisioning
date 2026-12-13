"""Birth-time bound task process ownership, reused from audited prior controller."""
import os,signal
from pathlib import Path
def process_identity(pid):
    # /proc stat field 22 is the process start tick, unaffected by PID reuse.
    text = (Path("/proc") / str(pid) / "stat").read_text()
    fields = text[text.rfind(")") + 2:].split()
    return {"ppid": int(fields[1]), "pgid": int(fields[2]), "starttime": int(fields[19])}


def process_snapshot():
    records = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            records[int(entry.name)] = process_identity(int(entry.name))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return records


def discover_owned(records, known_pids):
    # A stale PID never becomes a parent merely because its integer reappears.
    alive = {pid for pid, birth in known_pids.items() if pid in records and records[pid]["starttime"] == birth}
    changed = True
    while changed:
        previous = len(alive)
        children = {pid for pid, record in records.items() if record["ppid"] in alive}
        for pid in children:
            if pid not in known_pids or records[pid]["starttime"] == known_pids[pid]:
                known_pids[pid] = records[pid]["starttime"]
                alive.add(pid)
        changed = len(alive) != previous
    return alive


def collect_groups(parent_pid, known_pids):
    records = process_snapshot()
    alive = discover_owned(records, known_pids)
    return {records[pid]["pgid"] for pid in alive if records[pid]["pgid"] > 1 and records[pid]["pgid"] != os.getpgrp()}


def kill_groups(groups, number, known_pids):
    records = process_snapshot()
    verified = {record["pgid"] for pid, record in records.items() if known_pids.get(pid) == record["starttime"]}
    for group in groups:
        if group <= 1 or group == os.getpgrp():
            raise ValueError("Refuse to signal an unowned controller process group")
        if group in verified:
            try:
                os.killpg(group, number)
            except ProcessLookupError:
                pass

