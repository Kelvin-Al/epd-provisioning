"""CPU-only reachability and source-interface checks; no model/runtime import."""
import ast
import importlib.util
import io
import json
from pathlib import Path
import random
import tempfile
import unittest

from PIL import Image

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("anchor_builder", HERE / "prepare_anchors.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


def inspected_reference(record):
    """Execute only the small inspected geometry/PIL function excerpts.

    This does not import an HF module or execute any downloaded top-level code.
    Reject I/O, imports, arbitrary attributes and unexpected calls before compile.
    """
    source = "\n".join(record["functions"].values())
    module = ast.parse(source)
    if not all(isinstance(n, ast.FunctionDef) for n in module.body):
        raise ValueError("Reference contains non-function top-level code")
    names = set(record["functions"])
    allowed_calls = names | {"abs", "float", "set", "sorted", "range", "len"}
    allowed_attributes = {"size", "resize", "crop", "append", "Image"}
    for node in ast.walk(module):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.With,
                             ast.Try, ast.Global, ast.Nonlocal, ast.AsyncFunctionDef)):
            raise ValueError("Unexpected reference construct")
        if isinstance(node, ast.Attribute) and node.attr not in allowed_attributes:
            raise ValueError("Unexpected reference attribute")
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id not in allowed_calls:
                raise ValueError("Unexpected reference call")
            if not isinstance(node.func, (ast.Name, ast.Attribute)):
                raise ValueError("Unexpected indirect reference call")
    namespace = {"Image": Image, "__builtins__":
                 {"abs": abs, "float": float, "set": set, "sorted": sorted, "range": range,
                  "len": len, "list": list, "tuple": tuple, "int": int,
                  "bool": bool, "AssertionError": AssertionError}}
    exec(compile(module, "inspected_primary_source_functions", "exec"), namespace)
    return namespace


class AnchorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads((HERE / "source-snapshot.json").read_bytes())
        cls.references = json.loads((HERE / "reference-functions.json").read_bytes())["references"]

    def test_reachable_calibration_and_heldout(self):
        for _, _, total, grid, _ in a.ANCHORS:
            with self.subTest(total=total):
                d = a.describe(grid[0] * 448, grid[1] * 448)
                self.assertEqual(d["cpu_expected_tile_count"], total)
                self.assertEqual((d["grid_columns"], d["grid_rows"]), grid)
                self.assertEqual(d["cpu_expected_visual_tokens"], total * 256)
                self.assertIsNone(d["actual_visual_tokens"])
                self.assertEqual(d["request_count"], 1)

    def test_default_total_two_is_unreachable(self):
        totals = {1 if x * y == 1 else x * y + 1 for x, y in a.target_ratios()}
        self.assertEqual(totals, {1, *range(3, 14)})
        self.assertNotIn(2, totals)

    def test_thumbnail_exactly_one_for_multigrid(self):
        single = a.preprocess_pil(Image.new("RGB", (448, 448)))
        triple = a.preprocess_pil(Image.new("RGB", (896, 448)))
        self.assertEqual((len(single), len(triple)), (1, 3))
        self.assertTrue(all(tile.size == (448, 448) for tile in triple))

    def test_area_tie_break_changes_square_grid(self):
        self.assertEqual(a.choose_grid(448, 448), (1, 1))
        self.assertEqual(a.choose_grid(896, 896), (2, 2))
        self.assertEqual(a.choose_grid(1344, 1344), (3, 3))

    def test_changed_runtime_policy_rejected(self):
        for key, value in [("use_thumbnail", False), ("max_dynamic_patch", 13),
                           ("image_size", 224), ("patch_size", 16)]:
            policy = {**a.POLICY, key: value}
            with self.subTest(key=key), self.assertRaises(ValueError):
                a.describe(448, 448, policy)

    def test_invalid_dimensions_rejected(self):
        for size in [(0, 1), (-1, 1), (True, 448), (448.0, 448)]:
            with self.subTest(size=size), self.assertRaises(ValueError):
                a.describe(*size)

    def test_source_models_and_text_family_are_distinct(self):
        models = {r["model_id"]: r for r in self.source["models"]}
        self.assertEqual(models["OpenGVLab/InternVL2_5-8B"]["language_configuration"]["architectures"],
                         ["InternLM2ForCausalLM"])
        self.assertEqual(models["OpenGVLab/InternVL3-8B"]["language_configuration"]["architectures"],
                         ["Qwen2ForCausalLM"])
        for record in models.values():
            self.assertEqual(len(record["revision"]), 40)
            self.assertEqual(len(record["config_raw_sha256"]), 64)
            self.assertEqual(record["selected_configuration"]["use_thumbnail"], True)

    def test_actual_source_pil_crop_bytes_match(self):
        # Both official model cards plus the official vLLM processor.
        for record in self.references:
            ref = inspected_reference(record)
            for _, _, _, grid, seed in a.ANCHORS:
                size = (grid[0] * 448, grid[1] * 448)
                image = Image.frombytes("RGB", size, random.Random(seed).randbytes(size[0] * size[1] * 3))
                if "dynamic_preprocess" in ref:
                    tiles = ref["dynamic_preprocess"](image, min_num=1, max_num=12,
                                                      image_size=448, use_thumbnail=True)
                else:
                    tiles = ref["dynamic_preprocess_internvl"](
                        image, target_ratios=ref["get_internvl_target_ratios"](1, 12),
                        image_size=448, use_thumbnail=True)
                self.assertEqual([a.sha(t.tobytes()) for t in tiles],
                                 [a.sha(t.tobytes()) for t in a.preprocess_pil(image)])

    def test_500_vllm_reference_geometry_cases(self):
        record = next(r for r in self.references if r["owner"] == "vllm-project/vllm")
        ref = inspected_reference(record)
        rng = random.Random(13129999)
        ratios = ref["get_internvl_target_ratios"](1, 12)
        for _ in range(500):
            width, height = rng.randrange(1, 7001), rng.randrange(1, 7001)
            total, w, h = ref["calculate_internvl_targets"](
                orig_width=width, orig_height=height, target_ratios=ratios,
                image_size=448, use_thumbnail=True)
            ours = a.describe(width, height)
            self.assertEqual((total, w, h), (ours["cpu_expected_tile_count"],
                             ours["grid_columns"] * 448, ours["grid_rows"] * 448))

    def test_reference_top_level_io_is_not_executable(self):
        bad = {"functions": {"bad": "import os\n"}}
        with self.assertRaises(ValueError):
            inspected_reference(bad)

    def test_generated_jpeg_hashes_split_and_fresh_output(self):
        with tempfile.TemporaryDirectory(dir=HERE, prefix="cpu-fixture-") as tmp:
            output = Path(tmp) / "anchors"
            manifest = a.build(output, HERE / "source-snapshot.json")
            self.assertEqual(len(manifest["anchors"]), 7)
            all_hashes, split_hashes = set(), {}
            for row in manifest["anchors"]:
                image_raw = (output / row["image_path"]).read_bytes()
                self.assertEqual(a.sha(image_raw), row["image_sha256"])
                self.assertEqual(len(image_raw), row["image_bytes"])
                with Image.open(io.BytesIO(image_raw)) as image:
                    self.assertEqual(image.size, (row["width"], row["height"]))
                self.assertIsNone(row["actual_tile_count"])
                self.assertEqual(len(row["cpu_tile_rgb_sha256"]), row["cpu_expected_tile_count"])
                all_hashes.add(row["image_sha256"])
                split_hashes.setdefault(row["split"], set()).add(row["image_sha256"])
            self.assertEqual(len(all_hashes), 7)
            self.assertFalse(split_hashes["calibration"] &
                             (split_hashes["heldout_interpolation"] | split_hashes["heldout_support_extrapolation"]))
            with self.assertRaises(ValueError):
                a.build(output, HERE / "source-snapshot.json")
            raw = (output / "manifest.json").read_text()
            self.assertNotIn("C:/", raw)
            self.assertNotIn("C:\\", raw)
            self.assertNotIn("/mnt/", raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
