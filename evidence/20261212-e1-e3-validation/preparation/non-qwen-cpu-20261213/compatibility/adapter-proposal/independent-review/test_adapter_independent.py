"""Independent, bounded CPU/source seams. No torch/HF/model import."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PROPOSAL = HERE.parent
ROOT = PROPOSAL.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fixtures = load("independent_review_author_fixture_interfaces", PROPOSAL / "test_adapter.py")
contracts = load("independent_review_contracts", PROPOSAL / "contracts.py")
generator = load("independent_review_generator", PROPOSAL / "generate_adapter.py")


class IndependentAdapterTests(unittest.TestCase):
    def test_all_pinned_sources_and_generated_bytes_replay(self):
        report = json.loads((PROPOSAL / "author-validation.json").read_bytes())
        for name, expected in report["source_sha256"].items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), expected)
        raw = (fixtures.PRIVATE / "SIF-source/model_executor/models/internvl.py").read_bytes()
        self.assertEqual(generator.patched(raw), (PROPOSAL / "generated/internvl.py").read_bytes())
        old, new = ast.parse(raw), ast.parse(generator.patched(raw))
        model = lambda module: next(n for n in module.body
                                    if isinstance(n, ast.ClassDef) and n.name == "InternVLChatModel")
        self.assertEqual(ast.dump(model(old)), ast.dump(model(new)))

    def test_actual_scalar_collector_to_proxy_and_consumer_vector_seam(self):
        # Native batched image_num_patches is sliced to a scalar per original
        # image; actual collector uses torch.atleast_1d before JSON conversion.
        class ScalarTensor(fixtures.Tensor):
            def __init__(self, value):
                self.values, self.dtype, self.ndim, self.shape = value, "int64", 0, ()

        namespace = {"torch": types.SimpleNamespace(
            Tensor=fixtures.Tensor,
            atleast_1d=lambda value: fixtures.Tensor([value.values]) if value.ndim == 0 else value),
            "is_list_of": lambda value, kind: isinstance(value, list) and all(isinstance(x, kind) for x in value)}
        raw = (fixtures.PRIVATE / "SIF-source/distributed/ec_transfer/ec_connector/utils.py").read_bytes()
        fixtures.definitions(raw, {"collect_ec_item_metadata"}, namespace)
        parser = fixtures.proposed_parser()
        for tiles in (1, 3, 6, 10, 13):
            feature = types.SimpleNamespace(
                modality="image", identifier=f"source-hash-T{tiles}",
                data=types.SimpleNamespace(get_data=lambda: {"image_num_patches": ScalarTensor(tiles)}))
            resolver = types.SimpleNamespace(fields_for=parser.placeholder_metadata_fields)
            metadata = namespace["collect_ec_item_metadata"]([feature], resolver)
            self.assertEqual(metadata[feature.identifier]["metadata"], {"image_num_patches": [tiles]})
            returned = {0: [{"modality": "image", "mm_hash": feature.identifier,
                             "metadata": metadata[feature.identifier]["metadata"]}]}
            request = fixtures.AdapterTests.body()
            rewritten = contracts.strict_proxy_rewrite(request, returned, fixtures.proxy_function(),
                                                        actual_visual_tokens=256 * tiles)
            wire = rewritten["messages"][0]["content"][0]
            self.assertEqual(wire["type"], "image_embeds")
            self.assertEqual(wire["image_embeds"], {"image_num_patches": [tiles]})
            consumer = parser._parse_image_data({"image_num_patches": fixtures.Tensor(
                wire["image_embeds"]["image_num_patches"])})
            self.assertEqual(consumer.get_count(), 1)

    def test_logical_N_and_total_tiles_separate_and_strict_reject_precedes_rewrite(self):
        parser = fixtures.proposed_parser()
        result = parser._parse_image_data({"image_num_patches": fixtures.Tensor([3, 13])})
        self.assertEqual(result.get_count(), 2)
        for metadata, native in [({}, 768), ({0: [{"modality": "image", "mm_hash": "x",
                                                   "metadata": {"image_num_patches": [2]}}]}, 512),
                                  ({0: [{"modality": "image", "mm_hash": "x",
                                          "metadata": {"image_num_patches": [3]}}]}, 256)]:
            rewrite = mock.Mock(side_effect=AssertionError("unsafe fallback must not execute"))
            with self.assertRaises(ValueError):
                contracts.strict_proxy_rewrite(fixtures.AdapterTests.body(), metadata, rewrite,
                                                actual_visual_tokens=native)
            rewrite.assert_not_called()
        self.assertNotIn("torch", sys.modules)
        self.assertNotIn("transformers", sys.modules)
        self.assertNotIn("vllm", sys.modules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
