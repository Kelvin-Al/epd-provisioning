import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from PIL import Image

import benchmark


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-sse-fixture-")
        self.root = Path(self.temporary.name)
        self.images = self.root / "cohort"
        self.images.mkdir()
        Image.new("RGB", (56, 56), (12, 34, 56)).save(self.images / "one.png")
        Image.new("RGB", (56, 56), (56, 34, 12)).save(self.images / "two.png")
        self.cohort = self.root / "requests.jsonl"
        self.cohort.write_text('\n'.join(json.dumps({"prompt": f"Question {i}", "image_files": [name]})
                                          for i, name in enumerate(("one.png", "two.png"))) + '\n')
        self.mode = "success"
        self.received = []
        app = web.Application()
        app.router.add_post("/v1/chat/completions", self.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.endpoint = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/v1/chat/completions"

    async def asyncTearDown(self):
        await self.runner.cleanup()
        self.temporary.cleanup()

    async def handle(self, request):
        raw = await request.read()
        body = json.loads(raw)
        request_id = request.headers["X-Request-Id"]
        self.received.append((request_id, hashlib.sha256(raw).hexdigest(), body))
        index = int(request_id.rsplit("-", 1)[1])
        mode = ("success", "missing_usage", "http_error", "incomplete")[index % 4] if self.mode == "mixed" else self.mode
        if mode == "http_error":
            return web.Response(status=500, text="Fixture-only server error")
        if mode == "hang":
            await asyncio.sleep(.8)
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        try:
            await response.prepare(request)
            await response.write(b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n')
            await asyncio.sleep(.002)
            for text in ("hello", "world"):
                chunk = ('data: ' + json.dumps({"choices": [{"delta": {"content": text}}]}) + '\r\n\r\n').encode()
                # Split the SSE field prefix and JSON across network writes.
                await response.write(chunk[:3])
                await response.write(chunk[3:])
                await asyncio.sleep(.002)
            finish = {"choices": [{"delta": {}, "finish_reason": "error" if mode == "error_finish" else "length"}]}
            if mode != "missing_usage":
                finish["usage"] = {"prompt_tokens": 321, "completion_tokens": 2}
            await response.write(('data: ' + json.dumps(finish) + '\n\n').encode())
            if mode != "incomplete":
                await response.write(b'data: [DONE]\n\n')
            await response.write_eof()
        except (ConnectionResetError, RuntimeError):
            pass
        return response

    def prepare(self, duration=1.0, rate=15):
        directory = self.root / "frozen"
        args = argparse.Namespace(cohort=self.cohort, image_root=self.images, output=directory,
                                  expected_cohort=2, model="fixture-model", model_revision="fixture-model-revision",
                                  runtime_revision="fixture-runtime-revision", image_encoding="jpeg", max_tokens=2,
                                  generation_seed=0, seeds=[4120401], rate=rate, duration=duration, trim=.1)
        benchmark.freeze(args)
        return directory / "seed-4120401/manifest.json"

    def run_arguments(self, manifest, output_name="run", cutoff_seconds=15, drain=.5, timeout=2):
        now = datetime.now(timezone.utc)
        return argparse.Namespace(manifest=manifest, image_root=self.images, endpoint=self.endpoint,
                                  output=self.root / output_name, arm_label=output_name,
                                  deadline_utc=(now + timedelta(seconds=20)).isoformat(),
                                  dispatch_cutoff_utc=(now + timedelta(seconds=cutoff_seconds)).isoformat(),
                                  request_timeout=timeout, drain_seconds=drain, retain_text=True)

    async def replay(self, args):
        now = datetime.now(timezone.utc)
        with patch.object(benchmark, "AUTHORIZED_END", now + timedelta(seconds=30)), patch.object(benchmark, "DISPATCH_END", now + timedelta(seconds=30)):
            return await benchmark.replay(args)

    async def test_success_pair_has_identical_entities_and_payloads(self):
        # Keep a generous gap between the last deterministic arrival and cutoff:
        # a sub-millisecond tail gap tests scheduler jitter rather than SSE success.
        manifest = self.prepare(duration=1.1)
        first = self.run_arguments(manifest, "arm-a")
        summary = await self.replay(first)
        sent_a = [(i, h) for i, h, _ in self.received]
        self.received.clear()
        second = self.run_arguments(manifest, "arm-b")
        summary_b = await self.replay(second)
        # Concurrent HTTP connections may reach the server in a different order;
        # stable request IDs bind the same ordered planned schedule and payloads.
        self.assertEqual(sorted(sent_a), sorted((i, h) for i, h, _ in self.received))
        self.assertTrue(summary["measurement_window_fully_observed"])
        self.assertEqual(summary["status_counts"], {"success": summary["terminal_request_count"]})
        events = benchmark.load_rows(first.output / "events.jsonl")
        terminal = [e for e in events if e["event"] == "result"]
        self.assertEqual(len(terminal), len(sent_a))
        self.assertTrue(all(e["output_tokens"] == 2 and e["input_tokens"] == 321 for e in terminal))
        self.assertTrue(all(e["generated_text"] == "helloworld" for e in terminal))
        self.assertTrue(all(e["first_token_mono_ns"] < e["done_mono_ns"] for e in terminal))
        self.assertTrue(all(e["ttft_ms"] > 0 for e in terminal))
        dispatch = [e for e in events if e["event"] == "dispatch"]
        self.assertTrue(all(e["executed_payload_sha256"] == e["payload_sha256"] for e in dispatch))
        self.assertEqual(summary["request_schedule_sha256"], summary_b["request_schedule_sha256"])

    async def test_failures_and_missing_usage_stay_in_denominator(self):
        self.mode = "mixed"
        manifest = self.prepare()
        args = self.run_arguments(manifest)
        summary = await self.replay(args)
        events = benchmark.load_rows(args.output / "events.jsonl")
        terminal = [e for e in events if e["event"] in ("result", "not_dispatched")]
        self.assertEqual(len(terminal), json.loads(manifest.read_text())["request_count"])
        self.assertEqual(len({e["request_id"] for e in terminal}), len(terminal))
        self.assertTrue(any(e["error"] == "http_non_200" for e in terminal))
        self.assertTrue(any(e["error"] == "incomplete_sse_protocol" for e in terminal))
        self.assertTrue(any(e["status"] == "success" and e["output_tokens"] is None and e["tpot_ms"] is None for e in terminal))
        self.assertGreater(summary["primary_arrival_slo_violation_fraction"], 0)

    async def test_cutoff_keeps_unfinished_and_never_dispatched(self):
        self.mode = "hang"
        manifest = self.prepare(duration=1.2, rate=25)
        args = self.run_arguments(manifest, cutoff_seconds=.25, drain=0, timeout=2)
        summary = await self.replay(args)
        self.assertGreater(summary["status_counts"].get("unfinished", 0), 0)
        self.assertGreater(summary["status_counts"].get("not_dispatched", 0), 0)
        self.assertEqual(summary["terminal_request_count"], json.loads(manifest.read_text())["request_count"])
        self.assertFalse(summary["measurement_window_fully_observed"])
        self.assertIsNone(summary["completion_window_throughput_rps"])

    async def test_journal_is_flushed_before_wave_ends(self):
        manifest = self.prepare(duration=1.2)
        args = self.run_arguments(manifest)
        task = asyncio.create_task(self.replay(args))
        await asyncio.sleep(.7)
        self.assertFalse(task.done())
        self.assertGreater((args.output / "events.jsonl").stat().st_size, 0)
        await task

    async def test_error_finish_is_failed_despite_http_200_done_and_usage(self):
        self.mode = "error_finish"
        manifest = self.prepare(duration=.5, rate=12)
        args = self.run_arguments(manifest)
        summary = await self.replay(args)
        terminal = [row for row in benchmark.load_rows(args.output / "events.jsonl") if row["event"] == "result"]
        self.assertTrue(terminal)
        self.assertTrue(all(row["status"] == "failed" and row["error"] == "invalid_finish_reason" for row in terminal))
        self.assertTrue(all(row["http_status"] == 200 and row["sse_done_marker"] and row["usage_known"] for row in terminal))
        self.assertEqual(summary["completion_window_count"], 0)
        self.assertEqual(summary["primary_arrival_slo_violation_fraction"], 1)

    async def test_tampering_fails_before_any_request(self):
        manifest = self.prepare()
        schedule = manifest.parent / "requests.jsonl"
        schedule.write_bytes(schedule.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, "schedule changed"):
            await self.replay(self.run_arguments(manifest))
        self.assertFalse(self.received)


if __name__ == "__main__":
    unittest.main()
