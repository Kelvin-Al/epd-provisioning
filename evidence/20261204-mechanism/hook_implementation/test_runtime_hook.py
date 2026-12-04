"""CPU-only integration contract checks, without importing vLLM or torch."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
import runtime_hook as hook


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mechanism-hook-cpu-")
        self.root = Path(self.temp.name)
        image = Image.new("RGB", (28, 28), (13, 42, 71))
        buffer = io.BytesIO(); image.save(buffer, format="JPEG")
        self.raw = buffer.getvalue()
        self.fixture = self.root/"fixture.jpg"; self.fixture.write_bytes(self.raw)
        with Image.open(io.BytesIO(self.raw)) as image:
            self.rgb = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
        self.states = []
        self.environment = patch.dict(os.environ, {"EPD_MECHANISM_ROLE": "encoder", "EPD_MECHANISM_PHASE": "test",
            "EPD_MECHANISM_FIXTURE": str(self.fixture), "EPD_MECHANISM_TRACE_DIR": str(self.root/"traces")})
        self.environment.start()
        self.configure("N")

    def configure(self, case, workers=1):
        config = {"schema_version": 1, "case": case, "pool_workers": workers, "request_prefix": "mech3-",
            "repeats": 2, "fixture_sha256": hashlib.sha256(self.raw).hexdigest(), "fixture_rgb_sha256": self.rgb}
        path = self.root/(case+str(workers)+".json")
        path.write_text(json.dumps(config), encoding="utf-8")
        os.environ.update(EPD_MECHANISM_CONFIG=str(path), EPD_MECHANISM_CONFIG_SHA256=hashlib.sha256(path.read_bytes()).hexdigest())
        value = hook.state()
        if all(value is not old for old in self.states): self.states.append(value)

    def tearDown(self):
        self.environment.stop()
        for value in self.states: os.close(value["fd"])
        hook._load.cache_clear()
        self.temp.cleanup()

    def events(self):
        path = next((self.root/"traces").glob("mechanism-*.jsonl"))
        return [json.loads(line) for line in path.read_text().splitlines()]

    async def api_call(self, name="mech3-test", case="N", workers=1):
        self.configure(case, workers)
        owner = SimpleNamespace(model_config=SimpleNamespace(multimodal_config=SimpleNamespace(mm_encoder_only=True)))
        request = SimpleNamespace(stream=False)
        raw = SimpleNamespace(headers={"x-request-id": name})
        with ThreadPoolExecutor(max_workers=workers) as pool, patch.object(hook, "native_pool", return_value=pool):
            @hook.api_scope
            async def function(self, request, raw_request):
                await hook.submit_media(asyncio.get_running_loop(), pool, lambda value:value, "native-result")
                await hook.frontend_hook("chatcmpl-"+name, 1)
                return "complete-response"
            return await function(owner, request, raw)

    async def test_P_real_work_in_native_pool_and_request_bound(self):
        result = await self.api_call(case="P", workers=4)
        self.assertEqual(result, "complete-response")
        events = self.events()
        work = [row for row in events if row["event"] == "cpu_work"]
        self.assertEqual(len(work), 1)
        self.assertEqual(work[0]["placement"], "front_pool")
        self.assertEqual(work[0]["completed_repeats"], 2)
        self.assertEqual(work[0]["rgb_digest"], self.rgb)
        self.assertEqual(work[0]["request"], "chatcmpl-mech3-test")
        media = [row for row in events if row["event"] == "native_media"]
        self.assertEqual(len(media), 1)
        self.assertEqual(media[0]["request"], "chatcmpl-mech3-test")

    async def test_N_common_observer_without_auxiliary_work(self):
        await self.api_call(case="N")
        self.assertFalse(any(row["event"] == "cpu_work" for row in self.events()))
        self.assertTrue(any(row["event"] == "native_media" for row in self.events()))

    async def test_warmup_and_probe_not_injected(self):
        await self.api_call(name="warm3-test", case="P")
        await self.api_call(name="probe3-test", case="P")
        self.assertFalse(any(row["event"] == "cpu_work" for row in self.events()))

    def worker_call(self, case="X", request="chatcmpl-mech3-worker", items=1, raises=False, no_forward=False):
        self.configure(case)
        order = []
        @hook.worker_scope
        def function(self, output):
            if not no_forward:
                with hook.physical_forward(items):
                    order.append("physical")
                    if raises: raise RuntimeError("synthetic-forward-failure")
            order.append("connector-complete")
            return "model-output"
        output = SimpleNamespace(scheduled_encoder_inputs={request:[0]})
        result = function(None, output)
        return result, order

    def test_X_actual_forward_once_and_work_inside_worker_span(self):
        result, order = self.worker_call()
        self.assertEqual(result, "model-output")
        self.assertEqual(order, ["physical", "connector-complete"])
        events = self.events()
        work = next(row for row in events if row["event"] == "cpu_work")
        worker = next(row for row in events if row["event"] == "worker_span")
        physical = next(row for row in events if row["event"] == "physical_forward")
        self.assertEqual(worker["successful_forward_calls"], 1)
        self.assertEqual(worker["successful_forward_items"], 1)
        self.assertEqual(worker["auxiliary_work_calls"], 1)
        self.assertLessEqual(physical["end_ns"], work["start_ns"])
        self.assertLessEqual(work["end_ns"], worker["end_ns"])

    def test_worker_warmup_not_injected(self):
        self.worker_call(request="chatcmpl-warm3-worker")
        self.assertFalse(any(row["event"] == "cpu_work" for row in self.events()))

    def test_failed_forward_preserved_without_work(self):
        with self.assertRaises(RuntimeError): self.worker_call(raises=True)
        events = self.events()
        self.assertEqual(next(row for row in events if row["event"]=="worker_span")["failed_forward_calls"], 1)
        self.assertFalse(any(row["event"] == "cpu_work" for row in events))

    def test_no_forward_or_changed_batch_not_silently_accepted(self):
        with self.assertRaisesRegex(RuntimeError, "primary_actual_forward_contract"):
            self.worker_call(no_forward=True)
        with self.assertRaisesRegex(RuntimeError, "primary_actual_forward_contract"):
            self.worker_call(items=2)

    def test_role_none_avoids_config_io(self):
        with patch.dict(os.environ, {"EPD_MECHANISM_ROLE": "pd", "EPD_MECHANISM_CONFIG": "must-not-read"}):
            self.assertIsNone(hook.state())

    def test_bad_config_hash_rejected(self):
        with patch.dict(os.environ, {"EPD_MECHANISM_CONFIG_SHA256": "0"*64}):
            with self.assertRaisesRegex(RuntimeError, "config_identity"):
                hook.state()

    async def test_wrong_pool_rejected(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            with self.assertRaisesRegex(RuntimeError, "actual_native_pool"):
                await hook.submit_media(asyncio.get_running_loop(), pool, lambda:None)

    async def test_wrong_ingress_id_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "ingress_and_engine"):
            await hook.frontend_hook("chatcmpl-mech3-unknown", 1)

    async def test_scientific_ingress_losing_prefix_is_rejected(self):
        token = hook._api_request.set("chatcmpl-mech3-ingress")
        try:
            with self.assertRaisesRegex(RuntimeError, "ingress_and_engine"):
                await hook.frontend_hook("chatcmpl-unexpected-random-id", 1)
        finally:
            hook._api_request.reset(token)

    def test_real_digest_guard(self):
        with self.assertRaisesRegex(RuntimeError, "rgb_digest_mismatch"):
            hook.decode_digest(self.raw, 1, "0"*64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
