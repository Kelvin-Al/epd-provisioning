"""Loopback SSE/lifecycle tests; synthetic payloads, no model/GPU/SSH."""
import asyncio
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aiohttp import web, ClientSession

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("reviewed_client", ROOT / "harness/client.py")
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        entries = []
        for i in range(8):
            data = b"synthetic-loopback-image-" + str(i).encode()
            name = f"image-{i}.jpg"
            (self.inputs / name).write_bytes(data)
            entries.append({"visual_tokens": 2304, "index": i, "path": name,
                            "sha256": hashlib.sha256(data).hexdigest(), "pixels": [1344, 1344]})
        self.generation = {"model": "synthetic", "max_tokens": 8, "ignore_eos": True,
                           "stream": True, "stream_options": {"include_usage": True}}
        (self.inputs / "manifest.json").write_text(json.dumps({"entries": entries,
             "generation": self.generation, "prompt": "Synthetic loopback only"}))
        self.runners = []

    async def asyncTearDown(self):
        for runner in self.runners:
            await runner.cleanup()
        self.tmp.cleanup()

    async def server(self, finish="length", usage=True, delay=.005):
        async def handler(request):
            await request.read()
            await asyncio.sleep(delay)
            values = [{"choices": [{"delta": {"content": "synthetic"}, "finish_reason": None}]},
                      {"choices": [{"delta": {}, "finish_reason": finish}]}]
            if usage:
                values.append({"choices": [], "usage": {"prompt_tokens": 2310, "completion_tokens": 8}})
            body = "".join("data: " + json.dumps(v) + "\n\n" for v in values) + "data: [DONE]\n\n"
            return web.Response(text=body, content_type="text/event-stream")
        app = web.Application()
        app.router.add_post("/v1/chat/completions", handler)
        runner = web.AppRunner(app, shutdown_timeout=.01)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        self.runners.append(runner)
        return f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/v1/chat/completions"

    async def run_client(self, endpoint, name="run", **changes):
        args = SimpleNamespace(inputs=self.inputs, output=self.root / name, endpoint=endpoint,
            phase="service", cell="N1", seed=9120401, tokens=2304, concurrency=3,
            requests=0, duration=.12, trim=0, drain=.12)
        vars(args).update(changes)
        await client.run(args)
        rows = [json.loads(line) for line in (args.output / "events.jsonl").read_text().splitlines()]
        return json.loads((args.output / "run.json").read_text()), rows

    def assert_conserved(self, run, events):
        admissions = [r for r in events if r["event"] == "admit"]
        terminals = [r for r in events if r["event"] in ("result", "not_dispatched")]
        self.assertEqual(len(admissions), run["admitted_count"])
        self.assertEqual(len(terminals), run["admitted_count"])
        self.assertEqual(sorted(r["index"] for r in admissions), list(range(run["admitted_count"])))
        self.assertEqual({r["request_id"] for r in admissions}, {r["request_id"] for r in terminals})
        self.assertTrue(all(isinstance(r["done_mono_ns"], int) for r in terminals))
        self.assertTrue(all(r["admitted_mono_ns"] < run["admission_cutoff_mono_ns"] for r in admissions))

    async def test_success_closed_loop_conservation(self):
        run, rows = await self.run_client(await self.server())
        self.assert_conserved(run, rows)
        terminal = [r for r in rows if r["event"] == "result"]
        self.assertTrue(terminal and all(r["status"] == "success" and r["output_tokens"] == 8 for r in terminal))
        self.assertEqual(run["status"], "completed")

    async def test_missing_usage_is_retained_unknown(self):
        run, rows = await self.run_client(await self.server(usage=False))
        self.assert_conserved(run, rows)
        terminal = [r for r in rows if r["event"] == "result"]
        self.assertTrue(all(r["status"] == "success" and not r["usage_known"] for r in terminal))

    async def test_http200_invalid_finish_is_failed(self):
        run, rows = await self.run_client(await self.server(finish="error"))
        self.assert_conserved(run, rows)
        self.assertTrue(all(r["status"] == "failed" and r["error"] == "invalid_finish_reason"
                            for r in rows if r["event"] == "result"))

    async def test_drain_cancels_and_accounts_all_admissions(self):
        start = time.monotonic()
        run, rows = await self.run_client(await self.server(delay=2), duration=.04, drain=.04)
        self.assertLess(time.monotonic() - start, .5)
        self.assert_conserved(run, rows)
        self.assertTrue(all(r["status"] in ("unfinished", "timeout") for r in rows if r["event"] == "result"))

    async def test_cutoff_before_send_keeps_admitted_terminal(self):
        journal = client.Journal(self.root / "cutoff.jsonl")
        now = time.monotonic_ns()
        req = {"request_id": "mech3-service-N1-1-000000", "index": 0,
               "admitted_mono_ns": now - 10000, "planned_offset_s": 0}
        journal.write({"event": "admit", **req})
        async with ClientSession() as session:
            await client.send_one(session, "http://127.0.0.1:1/never", req, b"{}", journal,
                                  now - 10000, 1, False, now - 1)
        journal.flush()
        journal.stream.close()
        terminal = journal.terminals[req["request_id"]]
        self.assertEqual(terminal["status"], "not_dispatched")
        self.assertEqual(terminal["admitted_mono_ns"], req["admitted_mono_ns"])
        self.assertIsInstance(terminal["done_mono_ns"], int)

    async def test_one_worker_exception_does_not_bypass_drain_watchdog(self):
        original = client.send_one
        calls = 0
        async def injected(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("synthetic_worker_failure")
            return await original(*args, **kwargs)
        start = time.monotonic()
        with patch.object(client, "send_one", injected):
            run, rows = await self.run_client(await self.server(delay=2), duration=.04, drain=.04)
        self.assertLess(time.monotonic() - start, .5)
        self.assertIn("RuntimeError", run["worker_exception_types"])
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["admitted_count"] - run["terminal_count"], 1)

    def test_duplicate_terminal_is_not_silently_discarded(self):
        journal = client.Journal(self.root / "duplicate.jsonl")
        value = {"event": "result", "request_id": "synthetic", "status": "failed"}
        journal.write(value)
        with self.assertRaises(Exception):
            journal.write(value)
        journal.stream.close()


if __name__ == "__main__":
    unittest.main()
