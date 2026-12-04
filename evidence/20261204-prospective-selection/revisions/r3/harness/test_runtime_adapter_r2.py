"""Actual patched EC allocation-method regression; CPU only, no vLLM import.

The copied25-contract suite uses the unchanged local prepared-v2 fixtures via
--baseline-workspace. Implementation imports always resolve to this r2 copy.
"""
import argparse
import ast
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REVISION = Path(__file__).resolve().parents[1]
WORKSPACE = REVISION.parents[1]
sys.path.insert(0, str(REVISION / "harness"))
import runtime_adapter
import runtime_hook

MODULE = "distributed/ec_transfer/ec_connector/example_connector.py"
HASH = "actual-rendered-mm-hash"
RAW_ID = "chatcmpl-sel4-profile-decoder_jpeg_o64-serial-000001:0:abcdef-12345678"


def source_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def actual_patched_method(adapter, capture, hook, selection):
    # Match the actual Linux source decoding explicitly on the Windows reviewer.
    original = Path.read_text
    def utf8(self, *args, **kwargs):
        if not args and kwargs.get("encoding") is None:
            kwargs["encoding"] = "utf-8"
        return original(self, *args, **kwargs)
    with patch.object(Path, "read_text", utf8):
        sources, _ = adapter.patches(capture, hook)
    tree = ast.parse(sources[MODULE])
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ECExampleConnector"]
    methods = [node for node in classes[0].body if isinstance(node, ast.FunctionDef) and node.name == "update_state_after_alloc"]
    if len(classes) != 1 or len(methods) != 1:
        raise ValueError("Actual qualified allocation method shape differs")
    namespace = {"selection": selection}
    exec(compile(ast.Module(body=[methods[0]], type_ignores=[]), MODULE, "exec"), namespace)
    return namespace["update_state_after_alloc"]


class AllocationBehaviorTests(unittest.TestCase):
    def fixture(self, consumer, hit=True, token_error=False, query_error=False, old=False):
        observed = []; initial = {"existing": 9}
        def has_cache(mm_hash):
            observed.append(("query", mm_hash))
            if query_error:
                raise OSError("synthetic cache lookup failure")
            return hit
        def tokens(index):
            observed.append(("tokens", index))
            if token_error:
                raise ValueError("synthetic unavailable token metadata")
            return 1600
        def event(name, mm_hash, **fields):
            observed.append(("event", name, mm_hash, fields))
        selection = SimpleNamespace(canonical=runtime_hook.canonical, cache_event=event)
        if old:
            source = WORKSPACE / "private/frozen-code"
            adapter = source_module(source / "harness/runtime_adapter.py", "r1_allocation_regression")
        else:
            source = REVISION; adapter = runtime_adapter
        method = actual_patched_method(adapter, source / "source", source / "harness/runtime_hook.py", selection)
        connector = SimpleNamespace(is_consumer=consumer, has_cache_item=has_cache, _mm_datas_need_loads=initial)
        request = SimpleNamespace(mm_features=[SimpleNamespace(identifier=HASH)], request_id=RAW_ID, get_num_encoder_embeds=tokens)
        return method, connector, request, observed

    def test_old_frozen_actual_producer_path_reproduces_UnboundLocalError(self):
        method, connector, request, observed = self.fixture(False, old=True)
        with self.assertRaises(UnboundLocalError): method(connector, request, 0)
        self.assertEqual(observed, [])

    def test_producer_preserves_early_return_without_query_tokens_or_event(self):
        method, connector, request, observed = self.fixture(False)
        self.assertIsNone(method(connector, request, 0))
        self.assertEqual(observed, [])
        self.assertEqual(connector._mm_datas_need_loads, {"existing": 9})

    def test_consumer_cache_miss_preserves_early_return(self):
        method, connector, request, observed = self.fixture(True, hit=False)
        self.assertIsNone(method(connector, request, 0))
        self.assertEqual(observed, [("query", HASH)])
        self.assertEqual(connector._mm_datas_need_loads, {"existing": 9})

    def test_consumer_hit_reads_tokens_once_then_records_exact_allocation(self):
        method, connector, request, observed = self.fixture(True)
        self.assertIsNone(method(connector, request, 0))
        self.assertEqual(observed, [("query", HASH), ("tokens", 0),
            ("event", "cache_allocation", HASH, {"request_id": "sel4-profile-decoder_jpeg_o64-serial-000001", "num_encoder_token": 1600})])
        self.assertEqual(connector._mm_datas_need_loads, {"existing": 9, HASH: 1600})

    def test_consumer_token_failure_adds_no_event_or_state(self):
        method, connector, request, observed = self.fixture(True, token_error=True)
        with self.assertRaises(ValueError): method(connector, request, 0)
        self.assertEqual(observed, [("query", HASH), ("tokens", 0)])
        self.assertEqual(connector._mm_datas_need_loads, {"existing": 9})

    def test_consumer_query_failure_does_not_read_tokens_or_emit(self):
        method, connector, request, observed = self.fixture(True, query_error=True)
        with self.assertRaises(OSError): method(connector, request, 0)
        self.assertEqual(observed, [("query", HASH)])
        self.assertEqual(connector._mm_datas_need_loads, {"existing": 9})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-workspace", type=Path, default=WORKSPACE)
    args = parser.parse_args(); WORKSPACE = args.baseline_workspace.resolve()
    if Path(runtime_adapter.__file__).resolve() != REVISION / "harness/runtime_adapter.py":
        raise RuntimeError("Regression must exercise r2 adapter")
    baseline = source_module(REVISION / "harness/test_selection_harness.py", "r2_existing_contract_tests")
    baseline.CODE = WORKSPACE  # read-only fixture location, not implementation import
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(baseline),
                               unittest.defaultTestLoader.loadTestsFromTestCase(AllocationBehaviorTests)])
    outcome = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if outcome.wasSuccessful() else 1)
