"""Bounded source/CPU checks; no installed framework or real cache/model."""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import unittest

HERE = Path(__file__).resolve().parent
PROPOSAL = HERE.parent
NROOT = PROPOSAL.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


f = load("independent_integration_fixture", PROPOSAL / "test_integration.py")
c = load("independent_integration_contract", PROPOSAL / "internvl_epd_contract.py")


def exact_diff(source, delta):
    """Independent sequential context replay; no patch subprocess or writes."""
    old = source.splitlines(keepends=True)
    lines = delta.splitlines(keepends=True)
    if len(lines) < 3 or not lines[0].startswith(b"--- a/") or not lines[1].startswith(b"+++ b/"):
        raise ValueError("Invalid unified diff header")
    result, cursor, position = [], 0, 2
    while position < len(lines):
        header = re.fullmatch(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@\n", lines[position])
        if header is None:
            raise ValueError("Invalid unified hunk")
        start = int(header[1]) - 1
        if start < cursor:
            raise ValueError("Hunks overlap")
        result.extend(old[cursor:start])
        cursor = start
        before, after = 0, 0
        position += 1
        while position < len(lines) and not lines[position].startswith(b"@@ "):
            operation, raw = lines[position][:1], lines[position][1:]
            if operation not in (b" ", b"+", b"-"):
                raise ValueError("Unexpected diff operation")
            if operation in (b" ", b"-"):
                if cursor >= len(old) or old[cursor] != raw:
                    raise ValueError("Source context differs")
                cursor += 1
                before += 1
            if operation in (b" ", b"+"):
                result.append(raw)
                after += 1
            position += 1
        if before != int(header[2] or 1) or after != int(header[4] or 1):
            raise ValueError("Hunk line counts differ")
    return b"".join(result + old[cursor:])


class IndependentIntegrationTests(unittest.TestCase):
    def test_all_review_pins_previous_proposal_and_both_model_diff_replay(self):
        report = json.loads((PROPOSAL / "author-validation.json").read_bytes())
        for name, expected in report["source_sha256"].items():
            self.assertEqual(hashlib.sha256((PROPOSAL / name).read_bytes()).hexdigest(), expected)
        binding = json.loads((PROPOSAL / "source-bindings.json").read_bytes())
        for name, expected in binding["immutable_previous_proposal_files_sha256"].items():
            self.assertEqual(hashlib.sha256((PROPOSAL.parent / "adapter-proposal" / name).read_bytes()).hexdigest(), expected)
        sources = {"native_internvl": f.NATIVE, "proxy": f.PROXY, "single_pd_helper": f.SEED}
        target_names = {"native_internvl": "vllm/model_executor/models/internvl.py",
                        "proxy": "source/proxy/disagg_epd_proxy.py", "single_pd_helper": "e3/single_pd_profile.py"}
        for directory in ("generated-v2-2_5", "generated-v2-3"):
            preflight = json.loads((PROPOSAL / directory / "preflight.json").read_bytes())
            for key, path in sources.items():
                result = exact_diff(path.read_bytes(), (PROPOSAL / directory / (key + ".patch")).read_bytes())
                self.assertEqual(hashlib.sha256(result).hexdigest(), preflight["patched_target_sha256"][target_names[key]])
                ast.parse(result)
                if key == "native_internvl":
                    find = lambda raw: next(n for n in ast.parse(raw).body
                                            if isinstance(n, ast.ClassDef) and n.name == "InternVLChatModel")
                    self.assertEqual(ast.dump(find(result)), ast.dump(find(path.read_bytes())))

    def test_selected_model_not_header_supplies_expected_width(self):
        for model, (revision, hidden, _) in c.MODELS.items():
            seed, events = f.make_seed(hidden=hidden)
            good = c.bind_exported_seed(seed, events, model_id=model, revision=revision)
            self.assertEqual(good["expected_hidden_size"], hidden)
            wrong = 3584 if hidden == 4096 else 4096
            seed["embedding_header"]["shape"][1] = wrong
            # The old bug accepted this because expected width came from this header.
            with self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision=revision)
            seed["embedding_header"]["shape"][1] = hidden
            with self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision="0" * 40)
            seed["body_template"]["model"] = next(k for k in c.MODELS if k != model)
            with self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision=revision)
        patched = ast.parse(f.p.seed_patch(f.SEED.read_bytes()))
        call = next(n for n in ast.walk(patched) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name) and n.func.id == "bind_exported_seed")
        keywords = {n.arg: ast.unparse(n.value) for n in call.keywords}
        self.assertEqual(keywords, {"model_id": "config['settings']['model']",
                                    "revision": "config['settings']['revision']"})

    def test_all_reachable_tiles_remain_one_image_and_physical_rows_distinct(self):
        for tiles in (1, *range(3, 14)):
            row = c.normalize_observed_forward(
                forward_id=f"synthetic-{tiles}",
                members=[{"request_id": "synthetic-request", "image_index": 0, "mm_hash": "synthetic-hash"}],
                tile_counts=[tiles], pixel_values_flat_rows=tiles,
                output_shapes=[[tiles * 256, 4096]], placeholder_tokens=[tiles * 256], hidden_size=4096)
            self.assertEqual(row["demand_denominator_images"], 1)
            self.assertEqual(row["pixel_values_flat_rows"], tiles)
        with self.assertRaises(ValueError):
            c.normalize_observed_forward(
                forward_id="synthetic", members=[{"request_id": "r", "image_index": 0, "mm_hash": "h"}] * 2,
                tile_counts=[3, 13], pixel_values_flat_rows=16,
                output_shapes=[[768, 4096], [3328, 4096]], placeholder_tokens=[768, 3328], hidden_size=4096)

    def test_rehashed_forged_event_still_fails_cross_field_lineage(self):
        model = "OpenGVLab/InternVL2_5-8B"
        revision = c.MODELS[model][0]
        for case in ("cache", "index", "tokens", "body"):
            seed, events = f.make_seed()
            events = copy.deepcopy(events)
            if case == "cache":
                events["cache_save"]["mm_hash"] = "foreign-hash"
            elif case == "index":
                events["metadata"]["ec_transfer_params"]["synthetic_mm_hash"]["item_indices"] = [1]
            elif case == "tokens":
                events["actual_tokens"]["visual_tokens"] -= 1
                seed["actual_visual_tokens"] -= 1
            else:
                c.media_items(seed["body_template"])[0]["image_embeds"]["image_num_patches"] = [3]
            seed["source_event_sha256"] = {name: c.digest(event) for name, event in events.items()}
            with self.subTest(case=case), self.assertRaises(ValueError):
                c.bind_exported_seed(seed, events, model_id=model, revision=revision)


if __name__ == "__main__":
    unittest.main(verbosity=2)
