"""CPU-only membership tests. Supply --capture for pinned-source compile/replay."""
import argparse
import ast
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import importlib.util
import itertools
from pathlib import Path
import sys
import time
import types
import unittest

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = load("batch_test_hook", HERE / "runtime_hook.py")
adapter = load("batch_test_adapter", HERE / "runtime_adapter.py")
CAPTURE = None


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.config = {"mode": "on", "role": "encoder", "instance": 1, "encoder_max_seqs": 4}
        self.old_state, self.old_emit = hook.state, hook.emit
        hook.state = lambda: self.config
        hook.emit = lambda event, **fields: self.rows.append({"event": event, **fields})

    def tearDown(self):
        hook.state, hook.emit = self.old_state, self.old_emit
        self.assertIsNone(hook._batch.get())
        self.assertIsNone(hook._forward.get())

    def run_batch(self, sizes, fail_at=None, omit=False, duplicate=False, mode="on"):
        self.config["mode"] = mode
        count = sum(sizes)
        ids = [f"sel4-batch-{i:06d}" for i in range(count)]
        scheduled = {raw: [0] for raw in ids}
        @hook.worker_scope
        def execute(_self, _schedule):
            for index, raw in enumerate(ids):
                hook.encoder_feature(raw, 0, f"hash{index}", "image", 4096)
                hook.encoder_item_prepared(raw, 0)
            hook.encoder_groups_begin([("image", {}) for _ in ids], list(range(count)))
            for index, size in enumerate(sizes):
                with hook.forward_members(size, "image"), hook.physical_forward(size):
                    if fail_at == index:
                        raise ValueError("synthetic_model_failure")
                if duplicate:
                    with hook.physical_forward(size):
                        pass
            if omit:
                hook._batch.get()["encoded"].pop()
            hook.encoder_groups_complete()
            hook.cache_event("cache_save", "hash0")
        execute(None, types.SimpleNamespace(scheduled_encoder_inputs=scheduled))
        return ids

    def test_b4_single_physical_forward(self):
        ids = self.run_batch([4])
        forward = [row for row in self.rows if row["event"] == "physical_forward"]
        self.assertEqual(len(forward), 1)
        self.assertEqual(forward[0]["items"], 4)
        self.assertEqual([m["request_id"] for m in forward[0]["members"]], ids)
        self.assertEqual({m["actual_visual_tokens"] for m in forward[0]["members"]}, {4096})

    def test_b1(self):
        self.config["encoder_max_seqs"] = 1
        self.run_batch([1])

    def test_split_groups_are_disjoint(self):
        ids = self.run_batch([2, 2])
        forwards = [row for row in self.rows if row["event"] == "physical_forward"]
        self.assertEqual([len(row["members"]) for row in forwards], [2, 2])
        self.assertEqual([m["request_id"] for row in forwards for m in row["members"]], ids)
        self.assertEqual(len({row["forward_id"] for row in forwards}), 2)

    def test_four_singletons_not_batch_proof(self):
        self.run_batch([1, 1, 1, 1])
        self.assertFalse(any(row.get("items", 0) > 1 for row in self.rows if row["event"] == "physical_forward"))

    def test_cap_one_rejects_four(self):
        self.config["encoder_max_seqs"] = 1
        with self.assertRaisesRegex(RuntimeError, "sequence_cap"):
            self.run_batch([4])

    def test_missing_item_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "exactly_once"):
            self.run_batch([4], omit=True)

    def test_duplicate_forward_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "missing_exact_membership"):
            self.run_batch([2, 2], duplicate=True)

    def test_failure_retained_and_context_reset(self):
        with self.assertRaisesRegex(ValueError, "synthetic_model_failure"):
            self.run_batch([2, 2], fail_at=1)
        forwards = [row for row in self.rows if row["event"] == "physical_forward"]
        self.assertEqual([row["status"] for row in forwards], ["completed", "failed"])
        self.assertEqual(self.rows[-1]["failed_forward_calls"], 1)

    def test_off_still_exact_membership(self):
        self.run_batch([4], mode="off")
        row = next(row for row in self.rows if row["event"] == "physical_forward")
        self.assertEqual(len(row["members"]), 4)
        self.assertNotIn("start_ns", row)

    def test_cache_save_exact_hash_lineage(self):
        ids = self.run_batch([4])
        row = next(row for row in self.rows if row["event"] == "cache_save")
        self.assertEqual(row["request_id"], ids[0])
        self.assertEqual(len(row["members"]), 1)

    def test_singleton_unknown_cache_hash_not_assigned(self):
        @hook.worker_scope
        def execute(_self, _schedule):
            raw = "sel4-cache-000000"
            hook.encoder_feature(raw, 0, "known", "image", 4096)
            hook.encoder_item_prepared(raw, 0)
            hook.encoder_groups_begin([("image", {})], [0])
            with hook.forward_members(1, "image"), hook.physical_forward(1):
                pass
            hook.encoder_groups_complete()
            hook.cache_event("cache_save", "unknown")
        execute(None, types.SimpleNamespace(scheduled_encoder_inputs={"sel4-cache-000000": [0]}))
        row = next(row for row in self.rows if row["event"] == "cache_save")
        self.assertNotIn("request_id", row)
        self.assertNotIn("members", row)

    def test_unprepared_or_wrong_modality_rejected(self):
        @hook.worker_scope
        def execute(_self, _schedule):
            raw = "sel4-batch-000000"
            hook.encoder_feature(raw, 0, "hash", "image", 4096)
            hook.encoder_item_prepared(raw, 0)
            hook.encoder_groups_begin([("video", {})], [0])
        with self.assertRaisesRegex(RuntimeError, "modality_lineage"):
            execute(None, types.SimpleNamespace(scheduled_encoder_inputs={"sel4-batch-000000": [0]}))

    def test_canonical_child_suffix(self):
        self.assertEqual(hook.canonical("chatcmpl-sel4-batch-000001:0:abcdef-1234abcd"), "sel4-batch-000001")
        self.assertIsNone(hook.canonical("sel4-batch-000001-foreign"))


class PatchTests(unittest.TestCase):
    def test_context_guard_rejects_drift(self):
        with self.assertRaises(ValueError):
            adapter.replace_once("unsupported", "required", "new")

    def test_pinned_patches_compile_and_decorator_order(self):
        if CAPTURE is None:
            self.skipTest("Use --capture")
        sources, verified = adapter.patches(CAPTURE, HERE / "runtime_hook.py")
        self.assertEqual(len(sources), 9)
        self.assertEqual(len(verified), 35)
        self.assertIn("@selection.worker_scope\n    @profile_encoder_batch", sources["v1/worker/mm_encoder_model_runner.py"])
        self.assertIn("**selection.batch_identity()", sources["epd_profiling.py"])
        self.assertIn("for before, after, items, identity in events", sources["epd_profiling.py"])
        self.assertIn("num_encoder_token = request.get_num_encoder_embeds(index)\n        selection.cache_event", sources["distributed/ec_transfer/ec_connector/example_connector.py"])

    def test_actual_patched_grouping_and_output_order(self):
        if CAPTURE is None:
            self.skipTest("Use --capture")
        sources, _ = adapter.patches(CAPTURE, HERE / "runtime_hook.py")
        tree = ast.parse(sources["v1/worker/gpu/mm/encoder_runner.py"])
        cls = next(item for item in tree.body if isinstance(item, ast.ClassDef) and item.name == "EncoderRunner")
        methods = [item for item in cls.body if isinstance(item, ast.FunctionDef) and item.name in ("prepare_mm_inputs", "execute_mm_encoder")]
        for method in methods:
            method.decorator_list = []
        cls.body = methods
        module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), cls], type_ignores=[])
        ast.fix_missing_locations(module)
        old_state, old_emit = hook.state, hook.emit
        rows = []
        hook.state = lambda: {"role": "encoder", "instance": 1, "mode": "on", "encoder_max_seqs": 4}
        hook.emit = lambda event, **fields: rows.append({"event": event, **fields})
        @contextmanager
        def forward(size):
            with hook.physical_forward(size):
                yield
        def grouping(pairs, **_):
            for (modality, tag), group in itertools.groupby(pairs, key=lambda pair: (pair[0], pair[1]["tag"])):
                values = [pair[1]["value"] for pair in group]
                yield modality, len(values), {"values": values}
        def check(outputs, expected_num_items):
            if len(outputs) != expected_num_items:
                raise ValueError("output count")
        scope = {"selection": hook, "gpu_forward": forward, "PIN_MEMORY": False,
                 "group_and_batch_mm_kwargs": grouping, "sanity_check_mm_encoder_outputs": check,
                 "np": types.SimpleNamespace(argsort=lambda order: sorted(range(len(order)), key=order.__getitem__))}
        exec(compile(module, "qualified_encoder_methods", "exec"), scope)
        runner = scope["EncoderRunner"]()
        ids = [f"sel4-ast-{i:06d}" for i in range(4)]
        # Stable-sort video/image/video/image, with one group per modality.
        modalities = ["video", "image", "video", "image"]
        features = {raw: [types.SimpleNamespace(identifier=f"hash{i}", modality=modalities[i],
                    data={"tag": 0, "value": i}, mm_position=types.SimpleNamespace(is_embed=None, length=4096))]
                    for i, raw in enumerate(ids)}
        runner.encoder_cache = types.SimpleNamespace(mm_features=features, encoder_outputs={})
        runner.device, runner.cudagraph_manager = "cpu", None
        runner.model = types.SimpleNamespace(embed_multimodal=lambda values: values)
        @hook.worker_scope
        def execute(_self, schedule):
            _, kwargs = runner.prepare_mm_inputs(schedule.scheduled_encoder_inputs)
            return runner.execute_mm_encoder(kwargs)
        try:
            outputs = execute(None, types.SimpleNamespace(scheduled_encoder_inputs={raw: [0] for raw in ids}))
            self.assertEqual(outputs, [0, 1, 2, 3])
            forwards = [row for row in rows if row["event"] == "physical_forward"]
            self.assertEqual([[member["request_id"] for member in row["members"]] for row in forwards],
                             [[ids[1], ids[3]], [ids[0], ids[2]]])
        finally:
            hook.state, hook.emit = old_state, old_emit

    def test_native_cuda_records_exact_forward_id_once(self):
        if CAPTURE is None:
            self.skipTest("Use --capture")
        sources, _ = adapter.patches(CAPTURE, HERE / "runtime_hook.py")
        tree = ast.parse(sources["epd_profiling.py"])
        functions = [item for item in tree.body if isinstance(item, ast.FunctionDef)
                     and item.name in ("gpu_forward", "profile_encoder_batch")]
        module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), *functions], type_ignores=[])
        ast.fix_missing_locations(module)
        native_rows, light_rows = [], []
        old_state, old_emit = hook.state, hook.emit
        old_torch = sys.modules.get("torch")
        class FakeEvent:
            def __init__(self, **_):
                pass
            def record(self):
                pass
            def query(self):
                return True
            def elapsed_time(self, _other):
                return 0.5
        sys.modules["torch"] = types.SimpleNamespace(cuda=types.SimpleNamespace(Event=FakeEvent))
        hook.state = lambda: {"role": "encoder", "instance": 1, "mode": "on", "encoder_max_seqs": 4}
        hook.emit = lambda event, **fields: light_rows.append({"event": event, **fields})
        scope = {"contextmanager": contextmanager, "wraps": wraps, "selection": hook,
                 "time": time, "enabled": lambda: True, "_gpu_events": ContextVar("test_events", default=None),
                 "emit": lambda stage, start, end, **fields: native_rows.append({"stage": stage, **fields}),
                 "audit": lambda *args, **kwargs: None}
        exec(compile(module, "qualified_profiling_functions", "exec"), scope)
        @hook.worker_scope
        @scope["profile_encoder_batch"]
        def execute(_self, scheduled):
            ids = list(scheduled.scheduled_encoder_inputs)
            for index, raw in enumerate(ids):
                hook.encoder_feature(raw, 0, f"hash{index}", "image", 4096)
                hook.encoder_item_prepared(raw, 0)
            hook.encoder_groups_begin([("image", {}) for _ in ids], list(range(len(ids))))
            with hook.forward_members(len(ids), "image"), scope["gpu_forward"](len(ids)):
                pass
            hook.encoder_groups_complete()
        try:
            execute(None, types.SimpleNamespace(scheduled_encoder_inputs={f"sel4-profile-{i:06d}": [0] for i in range(4)}))
            physical = next(row for row in light_rows if row["event"] == "physical_forward")
            self.assertEqual(len(native_rows), 1)
            self.assertEqual(native_rows[0]["batch_id"], physical["batch_id"])
            self.assertEqual(native_rows[0]["gpu_forwards"], [{"items": 4, "gpu_ms": 0.5,
                             **{key: physical[key] for key in ("batch_id", "forward_id", "call_id", "members", "modality")}}])
            self.assertEqual(native_rows[0]["gpu_ms"], 0.5)
        finally:
            hook.state, hook.emit = old_state, old_emit
            if old_torch is None:
                del sys.modules["torch"]
            else:
                sys.modules["torch"] = old_torch


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", type=Path)
    args, remaining = parser.parse_known_args()
    CAPTURE = args.capture
    unittest.main(argv=[sys.argv[0], *remaining])
