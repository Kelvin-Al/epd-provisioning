"""Task-scoped audit hooks adapted from Kelvin-Al/epd-provisioning.

Source: a0037f7ddc4b1af5f59fbef0a86b2a5627b69feb,
experiments/ec-cache/audit.py. Apache-2.0 repository license applies.
"""

from pathlib import Path

def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Expected one occurrence of {old!r}")
    return source.replace(old, new)


def instrument(overlay):
    def edit(name, update):
        path = overlay / "vllm" / name
        if not path.parent.resolve().is_relative_to(overlay.resolve()):
            raise ValueError('Refuse to write through a directory symlink outside the task overlay')
        source = update(path.read_text(encoding="utf-8"))
        compile(source, str(path), "exec")
        if path.is_symlink():
            path.unlink()
        path.write_text(source, encoding="utf-8")

    def profiling(source):
        base = source + '''

_AUDIT_FILE = os.environ.get("EPD_EC_AUDIT_FILE")


@cache
def _audit_fd():
    return os.open(_AUDIT_FILE, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)


def audit(stage, **fields):
    if _AUDIT_FILE:
        event = {"stage": stage, "time_ns": time.monotonic_ns(), **fields}
        os.write(_audit_fd(), (json.dumps(event, separators=(",", ":")) + "\\n").encode())
'''
        return replace_once(
            base, "    events = _gpu_events.get()\n    if events is None:\n        yield\n        return\n",
            '    events = _gpu_events.get()\n    if events is None:\n        yield\n'
            '        audit("visual_forward", items=num_items)\n        return\n',
        )

    def scheduler(source):
        marker = "                if self.encoder_cache_manager.check_and_update_cache(request, i):\n"
        source = replace_once(
            source, marker,
            marker + '                    if self.is_mm_encoder_only:\n'
            '                        audit("resident", request=request.request_id, image=i)\n',
        )
        marker = "                external_load_encoder_input.append(i)\n"
        source = replace_once(
            source, marker,
            marker + '                if self.is_mm_encoder_only:\n'
            '                    audit("ec_hit", request=request.request_id, image=i)\n',
        )
        marker = "            encoder_inputs_to_schedule.append(i)\n"
        source = replace_once(
            source, marker,
            marker + '            if self.is_mm_encoder_only:\n'
            '                audit("ec_miss", request=request.request_id, image=i)\n',
        )
        # Place the import before the engine imports, after any future import.
        return replace_once(
            source, "from vllm.distributed.ec_transfer.ec_connector.base import",
            "from vllm.epd_profiling import audit\nfrom vllm.distributed.ec_transfer.ec_connector.base import",
        )

    edit("epd_profiling.py", profiling)
    edit("v1/core/sched/scheduler.py", scheduler)



