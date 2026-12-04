"""CPU-only exact frozen scheduler-loop AST counterfactual; no HTTP or clocks.

This demonstrates the cutoff branch, not the unrecorded actual wake time.
"""
import ast
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace


def reproduce(source, offset, overshoot):
    tree = ast.parse(source.read_text(encoding="utf-8"))
    run = next(x for x in tree.body if isinstance(x, ast.AsyncFunctionDef) and x.name == "run")
    loop = next(x for x in ast.walk(run) if isinstance(x, ast.While) and ast.unparse(x.test).replace(" ", "") == "cursor<len(requests)")
    clock = SimpleNamespace(now=offset - 1_000_000)
    cutoff = 300_000_000_000
    issued = []

    class Stop:
        def is_set(self): return False
        async def wait(self): return None

    async def wait_for(coro, timeout):
        await coro
        clock.now = offset + overshoot
        raise asyncio.TimeoutError

    async def issue(request, planned):
        issued.append((request["request_id"], planned))

    namespace = {"requests": [{"request_id": "synthetic-last", "offset_ns": offset}], "cursor": 0,
                 "policy": "absolute_open_loop", "start": 0, "cutoff": cutoff, "tasks": set(), "maximum": 256,
                 "stop": Stop(), "time": SimpleNamespace(monotonic_ns=lambda: clock.now), "issue": issue,
                 "asyncio": SimpleNamespace(wait_for=wait_for, TimeoutError=asyncio.TimeoutError)}
    wrapper = ast.AsyncFunctionDef(name="critical_loop", args=ast.arguments(posonlyargs=[], args=[], kwonlyargs=[], kw_defaults=[], defaults=[]),
                                   body=[ast.Global(names=["cursor"]), loop], decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[]))
    exec(compile(module, "exact_frozen_scheduler_loop", "exec"), namespace)
    asyncio.run(namespace["critical_loop"]())
    return {"timer_overshoot_from_planned_ns": overshoot, "wake_minus_cutoff_ns": clock.now - cutoff,
            "offered_by_original_outer_loop": len(issued), "cursor_after_loop": namespace["cursor"],
            "remaining_tail_terminal_would_be_not_dispatched_deadline": namespace["cursor"] == 0}


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    source = root / "private/frozen-code-r3/harness/client_v2.py"
    offset = 299_999_772_977
    results = [reproduce(source, offset, n) for n in (0, 227_022, 227_023, 500_000)]
    assert [r["offered_by_original_outer_loop"] for r in results] == [1, 1, 0, 0]
    print(json.dumps({"client_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "last_offset_ns": offset,
                      "cutoff_headroom_ns": 300_000_000_000 - offset, "results": results, "HTTP_or_remote_executed": False}, indent=2))
