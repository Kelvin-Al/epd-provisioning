"""CPU-only E3 dynamic fixture and safety tests. No actual forecast or GPU data."""
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("e3_input_adapter",HERE/"prepare_inputs.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class HelperTests(unittest.TestCase):
    def test_9B_factor_and_fixed_concurrency_targets(self):
        self.assertEqual([(v,side,c) for v,side,c in m.ANCHORS],[(64,256,64),(256,512,64),(1024,1024,64),(4096,2048,4),(16384,4096,4)])
        a,rgb,decoded=m.synthetic_image(64,256,612130100)
        b,rgb2,decoded2=m.synthetic_image(64,256,612130100)
        self.assertEqual((a,rgb,decoded),(b,rgb2,decoded2))
        with self.assertRaises(ValueError):m.synthetic_image(64,224,612130100)

    def test_poisson_frozen_stream_no_outside_offsets(self):
        a=m.poisson_offsets(3.0,612130301)
        self.assertEqual(a,m.poisson_offsets(3.0,612130301))
        self.assertTrue(all(0<=x<120_000_000_000 for x in a));self.assertEqual(a,sorted(a))
        for rate in (0,-1,float("nan"),float("inf"),True):
            with self.assertRaises(ValueError):m.poisson_offsets(rate,1)


class MaterializeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="e3-input-test-",dir=HERE)
        self.root=Path(self.tmp.name);self.static=self.root/"static";self.static.mkdir()
        image=b"\xff\xd8\xffsynthetic-only";(self.static/"images").mkdir();(self.static/"images/shared.jpg").write_bytes(image)
        entities=[]
        for tokens in m.OUTPUTS:
            for index in range(16,720):
                entities.append(m.entity(f"e3-Cold-o{tokens}-{index:04d}",f"ColdMMMU_o{tokens}","images/shared.jpg",image,None,
                                         output=tokens,prompt="Synthetic fixture only.",source_split="heldout"))
        with (self.static/"entities.jsonl").open("wb") as stream:
            for row in entities:stream.write(m.encoded(row)+b"\n")
        m.write_json(self.static/"input-plan.json",{"heldout":{"rate_factors":m.RATE_FACTORS,"max_inflight":128}})
        m.write_json(self.static/"prepared-manifest.json",{"kind":"E3_static_prepared_inventory","files":m.inventory(self.static)})
        self.static_sha=m.sha(self.static/"prepared-manifest.json")
        (self.root/"calibration.json").write_bytes(b'{"synthetic":true}\n')
        self.document={"schema_version":1,"kind":"e3_frozen_joint_rates","static_prepared_manifest_sha256":self.static_sha,
                       "source_sha256":{"calibration.json":m.sha(self.root/"calibration.json")},
                       "outputs":[{"output_tokens":64,"base_rate":1.0},{"output_tokens":192,"base_rate":.5}]}
        self.forecast=self.root/"forecast.json";m.write_json(self.forecast,self.document)
        self.client=HERE.parent/"patch/harness/client_v2.py";self.wire=HERE.parent/"patch/harness/wire_v2.py"

    def tearDown(self):self.tmp.cleanup()

    def run_materialize(self,name="runtime"):
        return m.materialize_inputs(self.static,self.static_sha,self.forecast,m.sha(self.forecast),self.root,
                                    self.client,self.wire,self.root/name)

    def test_full_four_wave_roundtrip_and_static_copy_isolation(self):
        result=self.run_materialize();runtime=self.root/"runtime"
        self.assertEqual(len(result["dynamic_manifests"]),4)
        self.assertEqual(result["scientific_verdict"],"INCONCLUSIVE")
        m.verify_inventory(runtime,result["runtime_manifest_sha256"],"runtime-inputs-manifest.json")
        self.assertEqual(m.sha(self.static/"prepared-manifest.json"),self.static_sha)
        for row in result["dynamic_manifests"]:
            d=json.loads((runtime/row["path"]).read_bytes())
            self.assertEqual((d["arrival_policy"],d["duration_s"],d["primary_start_s"],d["primary_end_s"],d["max_inflight"]),("absolute_open_loop",120,20,100,128))
            self.assertEqual(d["offered_rate_rps"],self.document["outputs"][0 if d["output_tokens"]==64 else 1]["base_rate"]*m.RATE_FACTORS[row["load_id"]])
        (runtime/"images/shared.jpg").write_bytes(b"changed runtime copy")
        self.assertNotEqual(m.sha(runtime/"images/shared.jpg"),m.sha(self.static/"images/shared.jpg"))

    def test_deterministic_schedules_and_common_source_order(self):
        self.run_materialize("runtimeA");self.run_materialize("runtimeB")
        a,b=self.root/"runtimeA",self.root/"runtimeB"
        for tokens in m.OUTPUTS:
            for load in m.RATE_FACTORS:
                relative=f"heldout/o{tokens}/{load}/schedule.jsonl"
                self.assertEqual((a/relative).read_bytes(),(b/relative).read_bytes())
        ids=[]
        for tokens in m.OUTPUTS:
            for load in m.RATE_FACTORS:
                rows=[json.loads(line) for line in (a/f"heldout/o{tokens}/{load}/schedule.jsonl").read_bytes().splitlines()]
                ids.append([row["entity_id"].rsplit("-",1)[1] for row in rows[:10]])
        self.assertTrue(all(value==ids[0] for value in ids))

    def test_wrong_forecast_static_and_source_hashes_rejected_before_output(self):
        with self.assertRaises(ValueError):
            m.materialize_inputs(self.static,self.static_sha,self.forecast,"0"*64,self.root,self.client,self.wire,self.root/"bad")
        (self.root/"calibration.json").write_bytes(b"changed")
        with self.assertRaises(ValueError):self.run_materialize("bad")
        self.assertFalse((self.root/"bad").exists())

    def test_source_escaping_alias_and_invalid_rate_contract(self):
        for mutate in (lambda d:d["outputs"].append(d["outputs"][0]),
                       lambda d:d["outputs"][0].update(base_rate=0),
                       lambda d:d.update(static_prepared_manifest_sha256="0"*64),
                       lambda d:d.update(source_sha256={"../calibration.json":"0"*64})):
            d=json.loads(json.dumps(self.document));mutate(d)
            with self.assertRaises(ValueError):m.forecast_contract(d,self.static_sha,self.root)

    def test_existing_output_and_static_containment_rejected(self):
        self.run_materialize()
        with self.assertRaises(ValueError):self.run_materialize()
        with self.assertRaises(ValueError):
            m.materialize_inputs(self.static,self.static_sha,self.forecast,m.sha(self.forecast),self.root,self.client,self.wire,self.static/"runtime")

    def test_old_unexecuted256_cap_static_graph_rejected(self):
        (self.static/"input-plan.json").write_bytes(m.encoded({"heldout":{"rate_factors":m.RATE_FACTORS,"max_inflight":256}})+b"\n")
        (self.static/"prepared-manifest.json").write_bytes(m.encoded({"kind":"E3_static_prepared_inventory","files":m.inventory(self.static)})+b"\n")
        self.static_sha=m.sha(self.static/"prepared-manifest.json")
        self.document["static_prepared_manifest_sha256"]=self.static_sha
        self.forecast.write_bytes(m.encoded(self.document)+b"\n")
        with self.assertRaises(ValueError):self.run_materialize()
        self.assertFalse((self.root/"runtime").exists())


if __name__=="__main__":unittest.main()
