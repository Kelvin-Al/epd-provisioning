"""CPU-only synthetic contract tests. No service or scientific outcomes loaded."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import predictor as p
from reduce_profile import canonical_id, interval_union_ns, reduce_cell


def profile(samples=True):
    rows=[]
    for v in p.RULE["calibration_visual_tokens"]:
        g=5+v*v/10_000_000
        resources={"media_pool":2+v/10000,"processor_slot":1+v/20000,"worker_slot":g+5+v/10000,"gpu":g}
        row={"visual_tokens":v,"serial_n":24,"status":"qualified","resource_ms":resources,
             "serial_e_ms":sum(resources[r] for r in resources if r!="gpu"),
             "backlog":{"status":"qualified","completion_count":2000,"measurement_duration_s":20,"completion_rps":100}}
        if samples:
            row["samples"]=[{"request_id":f"mech3-profile-N1-1-{v}-{i}","resource_ms":dict(resources),"serial_e_ms":row["serial_e_ms"]} for i in range(24)]
        rows.append(row)
    return {"schema_version":1,"phase":"short_profile","case_id":"N1","placement":"N","pool_workers":1,
            "resources":{r:{"capacity":1} for r in rows[0]["resource_ms"]},"anchors":rows,
            "identities":{"config_sha256":"a"*64},"source_files":[{"path":"fixture","sha256":"b"*64}]}


def raw_fixture(root):
    hooks=[];native=[];ec=[]
    def write(path,data):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(data),encoding="utf-8")
    def jsonl(path,events):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("".join(json.dumps(e)+"\n" for e in events),encoding="utf-8")
    def hook(name,request,**fields):
        return {"schema":"epd-mechanism-v1","event":name,"time_ns":0,"pid":1,"tid":1,"case":"N","pool_workers":1,
                "config_sha256":"a"*64,"fixture_sha256":"b"*64,"request":request,**fields}
    for ai,v in enumerate(p.RULE["calibration_visual_tokens"]):
        start=10**12+ai*10**11;serial=[]
        for i in range(24):
            rid=f"mech3-profile-N1-1-{v}-{i:06d}";t=start+i*100_000_000;request="chatcmpl-"+rid+":0:ab12ef"
            serial.extend([{"event":"dispatch","request_id":rid,"executed_payload_sha256":"c"*64,"image_sha256":["d"*64]},
                {"event":"result","request_id":rid,"status":"success","finish_reason":"length","output_tokens":8,"usage_known":True,"done_mono_ns":t+25_000_000}])
            hooks.extend([hook("api_span",request,start_ns=t,end_ns=t+20_000_000,status="returned"),
                hook("worker_span",request,request_ids=[request],start_ns=t+5_000_000,end_ns=t+15_000_000,
                     status="completed",successful_forward_items=1,successful_forward_calls=1,failed_forward_calls=0),
                hook("physical_forward",request,request_ids=[request],items=1,start_ns=t+6_000_000,end_ns=t+12_000_000,status="completed"),
                hook("native_media",request,start_ns=t+1_000_000,end_ns=t+2_000_000,thread_cpu_ns=900_000,status="completed")])
            native.extend([{"stage":"worker","request_ids":[request],"start_ns":t+5_000_000,"end_ns":t+15_000_000,"gpu_ms":6,"pid":1,"thread":1},
                {"stage":"tokens","request_id":request,"visual_tokens":v},
                {"stage":"processor","start_ns":t+2_000_000,"end_ns":t+4_000_000,"pid":2,"thread":3},
                {"stage":"output_ready","start_ns":t+16_000_000,"end_ns":t+16_000_000,"pid":2,"thread":3}])
            ec.append({"stage":"ec_miss","request":request})
        common={"phase":"serial","concurrency":1,"requested_visual_tokens":v,"input_manifest_sha256":"e"*64,
                "source_sha256":"f"*64,"generation":{"max_tokens":8},"status":"completed","start_mono_ns":start,"end_mono_ns":start+3_000_000_000}
        write(root/f"profile-serial-{v}"/"run.json",common);jsonl(root/f"profile-serial-{v}"/"events.jsonl",serial)
        bstart=start+10_000_000_000;backlog=[]
        # Exactly 20 completions in [0,20), plus two drain completions; latter excluded.
        for i in range(22):
            rid=f"mech3-backlog-N1-1-{v}-{i:06d}"
            request="chatcmpl-"+rid+":0:ab12ef-12ab34cd";t=bstart+i*1_000_000_000
            backlog.extend([{"event":"dispatch","request_id":rid},
                {"event":"result","request_id":rid,"status":"success","usage_known":True,"finish_reason":"length","output_tokens":8,"done_mono_ns":t+25_000_000}])
            hooks.extend([hook("api_span",request,start_ns=t,end_ns=t+20_000_000,status="returned"),
                hook("worker_span",request,request_ids=[request],start_ns=t+5_000_000,end_ns=t+15_000_000,
                     status="completed",successful_forward_items=1,successful_forward_calls=1,failed_forward_calls=0),
                hook("physical_forward",request,request_ids=[request],items=1,start_ns=t+6_000_000,end_ns=t+12_000_000,status="completed")])
            native.extend([{"stage":"worker","request_ids":[request],"start_ns":t+5_000_000,"end_ns":t+15_000_000,"gpu_ms":6,"pid":1,"thread":1},
                           {"stage":"tokens","request_id":request,"visual_tokens":v}])
            ec.append({"stage":"ec_miss","request":request})
        write(root/f"profile-backlog-{v}"/"run.json",{**common,"phase":"backlog","concurrency":32,"duration_s":20,"start_mono_ns":bstart,"end_mono_ns":bstart+23_000_000_000})
        jsonl(root/f"profile-backlog-{v}"/"events.jsonl",backlog)
    jsonl(root/"traces"/"mechanism-1.jsonl",hooks);jsonl(root/"epd-profile"/"epd-1.jsonl",native);jsonl(root/"ec-audit.jsonl",ec)


class PredictorTests(unittest.TestCase):
    def setUp(self):
        self.bootstrap=patch.dict(p.RULE["bootstrap"],{"replicates":8});self.bootstrap.start()
    def tearDown(self):self.bootstrap.stop()

    def test_components_equal_independent_operational_algebra(self):
        out=p.predict_case(profile())
        self.assertEqual(out["status"],"predicted")
        self.assertAlmostEqual(out["same_basis_rate_difference_rps"],0,places=10)
        self.assertEqual(len(out["methods"]),6)
        self.assertEqual(out["uncertainty"]["methods"]["components"]["valid_replicates"],8)

    def test_direct_saturation_shared_capture(self):
        out=p.predict_case(profile())
        self.assertAlmostEqual(out["methods"]["direct_saturation"]["rate_bound_rps"],100)

    def test_uncertainty_unknown_without_raw_pairs(self):
        self.assertEqual(p.predict_case(profile(False))["uncertainty"]["status"],"unknown")

    def test_rejects_validation_phase(self):
        data=profile();data["phase"]="service"
        self.assertEqual(p.predict_case(data)["status"],"ineligible")

    def test_does_not_drop_bad_anchor(self):
        data=profile();data["anchors"][1]["status"]="ineligible"
        out=p.predict_case(data)
        self.assertEqual(out["status"],"ineligible")
        self.assertEqual(len(out["methods"]),6)

    def test_rejects_bool_and_gpu_nesting_mismatch(self):
        with self.assertRaises(ValueError):p.finite(True)
        data=profile(False);data["anchors"][0]["resource_ms"]["gpu"]=1000
        self.assertEqual(p.predict_case(data)["status"],"ineligible")

    def test_freeze_a_additive_placement_and_fixed_repeat(self):
        unit={"phase":"unit_work","repeats_per_sample":1,"samples":[{"wall_ms":2,"cpu_ms":1,"rgb_digest":"c"*64}],
              "identities":{"fixture_sha256":"b"*64,"fixture_rgb_sha256":"c"*64,"operation_source_sha256":"d"*64}}
        out=p.freeze_a(profile(),unit)
        cells={x["cell_id"]:x for x in out["predictions"]}
        repeat=out["selected_repeats"]
        self.assertEqual(len(cells),6)
        self.assertAlmostEqual(cells["p-pool1"]["resource_demands_ms"]["media_pool"]-cells["n-pool1"]["resource_demands_ms"]["media_pool"],2*repeat)
        self.assertAlmostEqual(cells["x-pool1"]["resource_demands_ms"]["worker_slot"]-cells["n-pool1"]["resource_demands_ms"]["worker_slot"],2*repeat)
        self.assertEqual(cells["x-pool1"]["resource_demands_ms"]["gpu"],cells["n-pool1"]["resource_demands_ms"]["gpu"])
        self.assertEqual(cells["p-pool4"]["resource_demands_ms"],cells["p-pool1"]["resource_demands_ms"])
        self.assertEqual(cells["p-pool4"]["resources"]["media_pool"],4)
        self.assertEqual(out["uncertainty"]["fixed_selected_repeats_not_retuned"],repeat)

    def test_write_does_not_replace_freeze(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"x.json";p.exclusive_write(path,{"a":1})
            with self.assertRaises(FileExistsError):p.exclusive_write(path,{"a":2})

    def test_interval_union_per_instance_not_global(self):
        spans=[{"pid":1,"tid":1,"start_ns":0,"end_ns":10},{"pid":1,"tid":1,"start_ns":2,"end_ns":8},
               {"pid":1,"tid":2,"start_ns":0,"end_ns":10}]
        self.assertEqual(interval_union_ns(spans),20)

    def test_anchored_proxy_and_engine_suffixes(self):
        rid="mech3-profile-serial-N1-9120401-000023"
        for value in [rid,"chatcmpl-"+rid,rid+":0:ab012f",rid+":0:ab012f-12ab34cd",rid+"-12ab34cd"]:
            self.assertEqual(canonical_id(value),rid)
        with self.assertRaises(ValueError):canonical_id(rid+":1:ab012f")
        with self.assertRaises(ValueError):canonical_id(rid+":0:ab012f/untrusted")

    def test_raw_reducer_fixed_window_excludes_drain(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);raw_fixture(root)
            (root/"service-2304").mkdir();(root/"service-2304"/"events.jsonl").write_text("not valid json")
            out=reduce_cell(root,"N1","N",1)
            self.assertEqual(len(out["anchors"]),3)
            for anchor in out["anchors"]:
                self.assertEqual(anchor["serial_n"],24)
                self.assertEqual(anchor["status"],"qualified")
                self.assertEqual(anchor["backlog"]["completion_count"],20)
                self.assertEqual(anchor["backlog"]["status"],"qualified")
                self.assertEqual(anchor["backlog"]["all_terminal_count_including_drain"],22)
                self.assertEqual(anchor["samples"][0]["resource_ms"]["worker_slot"],10)
                self.assertEqual(anchor["samples"][0]["serial_e_ms"],16)
            self.assertEqual(p.predict_case(out)["status"],"predicted")

    def test_raw_reducer_preserves_token_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);raw_fixture(root)
            path=root/"epd-profile"/"epd-1.jsonl";rows=path.read_text().splitlines()
            data=json.loads(rows[1]);data["visual_tokens"]=999;rows[1]=json.dumps(data);path.write_text("\n".join(rows)+"\n")
            out=reduce_cell(root,"N1","N",1)
            self.assertEqual(out["anchors"][0]["status"],"ineligible")
            self.assertEqual(out["anchors"][0]["serial_n"],23)
            self.assertEqual(p.predict_case(out)["status"],"ineligible")


if __name__=="__main__":unittest.main()
