"""Issue7 E3 pre-GPU tail4 static recipe; original materializer unchanged.

No network/GPU/model imports. Every output is fresh and disjoint from static
inputs; physical copies avoid write-through hardlinks. Actual V remains null.
Shared exact-wire helpers originate in the immutable E2 adapter.
"""
import argparse
import base64
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import random
import shutil
import sys
sys.dont_write_bytecode = True

E2_MANIFEST_SHA="fdc40ee115ee0bc48db05e01ff8e6798e06396366de96f7435d1d9a1b7947775"
E2_ADAPTER_SHA="e24b4b6934f8da2f15cb0fe14496df45dc707110f702026b2b342733e5619d72"
MODEL_IDENTITY_SHA="d7d5799949cbdec5a75c7bbbed275a8be7e722949bdd7efb4b84a0563609aded"
PROCESSOR_METADATA_SHA="f0d9ec792ac0b8613791a0012d4f8ee040102ff23b94809cc60f7b963a692e71"
CLIENT_SHA="d1538ea1427e013c46b7c93abcae5a7e38ee4005b8ecb98cae68f21a6f91d6c4"
WIRE_SHA="7a39d316fa86b862ecfd84bb92853480da4be2b30d28638dc84fe132f1ae4f02"
TEMPLATE_SHA="a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715"
MODEL="Qwen/Qwen3.5-9B"
REVISION="c202236235762e1c871ad0ccb60c8ee5ba337b9a"
ANCHORS=((64,256,64),(256,512,64),(1024,1024,64),(4096,2048,4),(16384,4096,4))
SEED_BASE=612130100
CAL_RESERVED_REQUESTS=65536
MAX_OPEN_SCHEDULE_RECORDS=262144
HELDOUT_MAX_INFLIGHT=128
PREVIOUS_STATIC_MANIFEST_SHA="f793e4ace6174f035153bf532628ef5a867f7a5c11265dee86398454272b2758"
PREVIOUS_ADAPTER_SHA="49c5d3f9df864b823d00f66157f07f0fe4953963d04a468ca299f4c679bc57c5"
OUTPUTS=(64,192)
RATE_FACTORS={"low":0.7,"high":1.1}
OPEN_SEEDS={64:612130301,192:612130302}
GENERATION={"model":MODEL,"ignore_eos":True,"temperature":0,"seed":0,"stream":True,"stream_options":{"include_usage":True},"chat_template_kwargs":{"enable_thinking":False}}


def encoded(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def sha(path):
    return digest(Path(path).read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def body(entity, raw):
    require(raw.startswith(b"\xff\xd8\xff"), "JPEG signature required")
    require(digest(raw) == entity["image_sha256"], "image SHA mismatch")
    return encoded({**entity["generation"], "messages": [{"role": "user", "content": [
        {"type": "text", "text": entity["prompt"]},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")}},
    ]}]})


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(encoded(value) + b"\n")


def sequence(entity_ids, seed, count):
    rng = random.Random(seed ^ 0x5EED)
    result = []
    while len(result) < count:
        batch = list(entity_ids)
        rng.shuffle(batch)
        result.extend(batch)
    return result[:count]


def safe_relative(root, name):
    require(isinstance(name, str) and "\\" not in name and ":" not in name, "safe relative path required")
    path = Path(name)
    require(not path.is_absolute() and ".." not in path.parts, "unsafe inventory path")
    target = root / path
    require(target.resolve().is_relative_to(root.resolve()), "source path escaped input root")
    current = target
    while current != root:
        require(not current.is_symlink(), "source aliases/symlinks prohibited")
        current = current.parent
    return target


def client_compatibility(client_source, wire_source, output, manifests):
    prior_wire = sys.modules.get("wire_v2")
    spec = importlib.util.spec_from_file_location("wire_v2", wire_source)
    wire = importlib.util.module_from_spec(spec); spec.loader.exec_module(wire)
    sys.modules["wire_v2"] = wire
    try:
        spec = importlib.util.spec_from_file_location("e2_frozen_selection_client", client_source)
        client = importlib.util.module_from_spec(spec); spec.loader.exec_module(client)
        checked = []
        for row in manifests:
            manifest, requests, payloads, identities = client.prepare_inputs(output, output / row["path"])
            require(len(requests) == row["request_count"], "client schedule count differs")
            checked.append({"manifest": row["path"], "requests": len(requests), "unique_entities": len(payloads),
                            "preloaded_wire_bytes": sum(map(len, payloads.values())), "source_sha256": identities, "status": "PASS"})
        return checked
    finally:
        if prior_wire is None:
            del sys.modules["wire_v2"]
        else:
            sys.modules["wire_v2"] = prior_wire


def finite_positive(value):
    return type(value) in (int,float) and math.isfinite(value) and value > 0


def valid_sha(value):
    return isinstance(value,str) and len(value)==64 and all(c in "0123456789abcdef" for c in value)


def inventory(root, manifest_name="prepared-manifest.json"):
    return [{"path":p.relative_to(root).as_posix(),"bytes":p.stat().st_size,"sha256":sha(p)}
            for p in sorted(root.rglob("*")) if p.is_file() and p.relative_to(root).as_posix()!=manifest_name]


def verify_inventory(root, expected, manifest_name="prepared-manifest.json"):
    manifest=root/manifest_name
    require(manifest.is_file() and not manifest.is_symlink() and sha(manifest)==expected,"input manifest changed")
    rows=json.loads(manifest.read_bytes())["files"]; seen=set()
    for row in rows:
        require(row["path"] not in seen,"duplicate inventory member");seen.add(row["path"])
        path=safe_relative(root,row["path"])
        require(path.is_file() and path.stat().st_size==row["bytes"] and sha(path)==row["sha256"],"input inventory leaf changed")
    observed={p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.relative_to(root).as_posix()!=manifest_name}
    require(observed==seen,"unlisted/missing input leaf")
    require(not any(p.is_symlink() for p in root.rglob("*")),"input symlinks prohibited")
    return rows


def fresh_output(output, *inputs):
    require(not output.exists(),"output must be fresh, never overwritten")
    resolved=output.resolve()
    for source in inputs:
        source=Path(source).resolve()
        require(not resolved.is_relative_to(source) and not source.is_relative_to(resolved),"output/input trees must be disjoint")


def synthetic_image(target_v, side, seed):
    import numpy as np
    from PIL import Image
    require(side%32==0 and (side//32)**2==target_v,"9B patch16/merge2 target recipe differs")
    rgb=np.random.Generator(np.random.PCG64(seed)).integers(0,256,size=(side,side,3),dtype=np.uint8)
    source_rgb_sha=digest(rgb.tobytes());image=Image.fromarray(rgb);buffer=io.BytesIO()
    image.save(buffer,format="JPEG",quality=85,subsampling=2,progressive=False,optimize=False)
    raw=buffer.getvalue()
    with Image.open(io.BytesIO(raw)) as decoded:
        decoded_sha=digest(decoded.convert("RGB").tobytes())
    return raw,source_rgb_sha,decoded_sha


def entity(entity_id, workload, relative, raw, target, output=8, prompt="Describe this image briefly.", **extra):
    row={"entity_id":entity_id,"workload_id":workload,"image_relative_path":relative,
         "image_mime_type":"image/jpeg","image_sha256":digest(raw),"image_bytes":len(raw),
         "prompt":prompt,"prompt_sha256":digest(prompt.encode()),"generation":{**GENERATION,"max_tokens":output},
         "requested_visual_tokens":target,"expected_visual_tokens_from_header_only":target,
         "actual_visual_tokens":None,"actual_V_scope":"Header target only; processor/default policy and native request-bound tokens must be qualified separately.",**extra}
    payload=body(row,raw);row.update(payload_sha256=digest(payload),payload_bytes=len(payload))
    return row


def manifest_document(entities_sha, workload, phase, schedule_file, schedule_sha, policy, duration, primary, maximum, block, drain):
    return {"schema_version":1,"workload_id":workload,"block":block,"load_id":phase,"phase":phase,
            "arrival_policy":policy,"duration_s":duration,"primary_start_s":primary[0],"primary_end_s":primary[1],
            "max_inflight":maximum,"recommended_drain_s":drain,"entities_file":"entities.jsonl","entities_sha256":entities_sha,
            "schedule_file":schedule_file,"schedule_sha256":schedule_sha,
            "slo":{"ttft_ms":2000,"tpot_ms":50,"scope":"Descriptive reference; no prediction/gain/equivalence gate is implied."}}


def phase(output, entities_sha, entity_map, relative, workload, name, order, count, seed,
          policy, duration, primary, maximum, block, drain=30):
    relative=Path(relative);directory=output/relative;directory.mkdir(parents=True,exist_ok=True)
    prefix="sel4-e3-"+"-".join(relative.parts);schedule=directory/"schedule.jsonl"
    chosen=sequence(order,seed,count)
    with schedule.open("xb") as stream:
        for index,key in enumerate(chosen):
            stream.write(encoded({"index":index,"request_id":f"{prefix}-{index:06d}","entity_id":key,
                                  "offset_ns":0,"payload_sha256":entity_map[key]["payload_sha256"]})+b"\n")
    document=manifest_document(entities_sha,workload,name,(relative/"schedule.jsonl").as_posix(),sha(schedule),
                              policy,duration,primary,maximum,block,drain)
    write_json(directory/"manifest.json",document)
    return {"path":(relative/"manifest.json").as_posix(),"sha256":sha(directory/"manifest.json"),
            "request_count":count,"entity_count":len(set(order)),"workload_id":workload,"phase":name,
            "duration_s":duration,"primary_interval_s":list(primary),"max_inflight":maximum,"request_namespace":prefix}


def check_model_metadata(model_path, processor_path):
    require(sha(model_path)==MODEL_IDENTITY_SHA and sha(processor_path)==PROCESSOR_METADATA_SHA,"9B metadata identity changed")
    model=json.loads(model_path.read_bytes());processor=json.loads(processor_path.read_bytes())["preprocessor_config.json"]
    require(model["model_repository"]==MODEL and model["model_revision"]==REVISION,"wrong 9B model/revision")
    require(model["actual_bytes_hashed"]==19329393661,"9B inventory scope differs")
    leaves={row["path"]:row for row in model["model_manifest"]}
    require(leaves["chat_template.jinja"]["sha256"]==TEMPLATE_SHA,"9B template source identity differs")
    require(processor["processor_class"]=="Qwen3VLProcessor" and processor["image_processor_type"]=="Qwen2VLImageProcessorFast"
            and processor["patch_size"]==16 and processor["merge_size"]==2
            and processor["size"]=={"shortest_edge":65536,"longest_edge":16777216},"unsupported processor defaults")
    return model,processor


def prepare(e2_prepared,e2_adapter_source,model_identity,processor_metadata,client_source,wire_source,output):
    import numpy as np
    import PIL
    e2_prepared,e2_adapter_source,model_identity,processor_metadata,client_source,wire_source,output=map(Path,
        (e2_prepared,e2_adapter_source,model_identity,processor_metadata,client_source,wire_source,output))
    fresh_output(output,e2_prepared)
    require(output.resolve()!=Path(__file__).resolve().parent,"output must not replace source directory")
    require(sha(e2_adapter_source)==E2_ADAPTER_SHA,"copied E2 helper origin changed")
    require(sha(client_source)==CLIENT_SHA and sha(wire_source)==WIRE_SHA,"client/wire source changed")
    check_model_metadata(model_identity,processor_metadata)
    verify_inventory(e2_prepared,E2_MANIFEST_SHA)
    source_rows=[json.loads(line) for line in (e2_prepared/"entities.jsonl").read_bytes().splitlines()]
    real=[row for row in source_rows if row["workload_id"]=="cold_mmmu_o64"]
    require(len(real)==720 and [r["entity_id"] for r in real]==[f"mmmu-{i:04d}" for i in range(720)],"ordered original720 real entities required")
    require(all(row["source_split"]==("PD_calibration" if i<16 else "heldout") for i,row in enumerate(real)),"E2 real source split changed")
    require(not ({r["image_sha256"] for r in real[:16]}&{r["image_sha256"] for r in real[16:]}),"PD/heldout real JPEG overlap")
    output.mkdir(parents=True,exist_ok=False);entities=[];calibration=[];phases=[]
    for ordinal,(target_v,side,concurrency) in enumerate(ANCHORS):
        seed=SEED_BASE+ordinal*1000;raw,rgb,decoded=synthetic_image(target_v,side,seed)
        relative=f"images/calibration/V{target_v}.jpg";target=output/relative;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as stream:stream.write(raw)
        row=entity(f"e3-cal-V{target_v}","e3_calibration_o8",relative,raw,target_v,
                   source_split="calibration",synthetic_seed=seed,source_RGB_sha256=rgb,decoded_JPEG_RGB_sha256=decoded,
                   width=side,height=side,processor_factor=32)
        entities.append(row);calibration.append({"target_V":target_v,"side":side,"entity_id":row["entity_id"],"backlog_concurrency":concurrency,"actual_V":None})
    for index,old in enumerate(real):
        source=safe_relative(e2_prepared,old["image_relative_path"]);raw=source.read_bytes()
        require(digest(raw)==old["image_sha256"] and len(raw)==old["image_bytes"],"source wire JPEG changed")
        require(digest(old["prompt"].encode())==old["prompt_sha256"],"source prompt changed")
        relative=f"images/ColdMMMU/{index:04d}.jpg";target=output/relative;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as stream:stream.write(raw)
        for tokens in OUTPUTS:
            row=entity(f"e3-Cold-o{tokens}-{index:04d}",f"ColdMMMU_o{tokens}",relative,raw,None,output=tokens,prompt=old["prompt"],
                       source_split=old["source_split"],source_entity_id=old["source_entity_id"],E2_source_entity_id=old["entity_id"],
                       E2_source_payload_sha256=old["payload_sha256"])
            entities.append(row)
    entity_map={r["entity_id"]:r for r in entities};require(len(entity_map)==len(entities),"duplicate E3 entity ID")
    with (output/"entities.jsonl").open("xb") as stream:
        for row in entities:stream.write(encoded(row)+b"\n")
    entities_sha=sha(output/"entities.jsonl")
    for ordinal,row in enumerate(calibration):
        row["phases"]={}
        for name,count,policy,duration,primary,concurrency in (
                ("warm",12,"serial",240,(0,240),1),("serial",24,"serial",240,(0,240),1),
                ("backlog",CAL_RESERVED_REQUESTS,"closed_loop",40,(5,35),row["backlog_concurrency"])):
            item=phase(output,entities_sha,entity_map,f"calibration/shared/V{row['target_V']}/{name}","e3_calibration_o8",name,
                       [row["entity_id"]],count,612131000+ordinal*100+{"warm":1,"serial":2,"backlog":3}[name],policy,duration,
                       primary,concurrency,f"calibration/V{row['target_V']}")
            phases.append(item);row["phases"][name]=item["path"]
    pd_seeds=[];templates=[]
    for tokens in OUTPUTS:
        ids=[f"e3-Cold-o{tokens}-{i:04d}" for i in range(16)]
        item=phase(output,entities_sha,entity_map,f"pd_calibration/o{tokens}/seeds",f"ColdMMMU_o{tokens}","pd_seed",ids,16,
                   612130201,"serial",240,(0,240),1,"PD_calibration")
        phases.append(item);pd_seeds.append(item)
        for load in RATE_FACTORS:
            relative=f"heldout/o{tokens}/{load}"
            template=manifest_document(entities_sha,f"ColdMMMU_o{tokens}",load,relative+"/schedule.jsonl",None,
                                       "absolute_open_loop",120,(20,100),HELDOUT_MAX_INFLIGHT,"heldout1",30)
            template.update(execution_ready=False,materialization_required=True,output_tokens=tokens,base_rate=None,
                            rate_factor=RATE_FACTORS[load],offered_rate_rps=None)
            path=f"heldout/templates/o{tokens}/{load}/manifest.template.json";write_json(output/path,template);templates.append(path)
    split={"schema_version":1,"PD_calibration_source_ids":[r["source_entity_id"] for r in real[:16]],
           "heldout_source_ids":[r["source_entity_id"] for r in real[16:]],"PD_calibration_JPEG_sha256":[r["image_sha256"] for r in real[:16]],
           "heldout_JPEG_sha256":[r["image_sha256"] for r in real[16:]],"source_ID_overlap":False,"JPEG_SHA_overlap":False,
           "real_PD_calibration_entities":16,"real_heldout_entities":704,"heldout_unique_image_SHA":len({r['image_sha256'] for r in real[16:]}),
           "output_variants_same_input_catalogue":True,"output_change_scope":"Only max_tokens64/192 changes between 9B output variants; common thinking=false request flag, prompt/image/model/generation seed are identical.",
           "historical_real_source_scope":"E2/E1-exposed existing images, not a new blind dataset. Duplicate source rows retain equal catalogue entity weights."}
    write_json(output/"train-heldout-split.json",split)
    for source,name in ((model_identity,"model-identity.json"),(processor_metadata,"processor-metadata.json")):
        target=output/"identity"/name;target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as stream:stream.write(source.read_bytes())
        require(sha(target)==sha(source),"copied metadata bytes changed")
    plan={"schema_version":1,"kind":"E3_static_inputs_needing_forecast_materialization","calibration":calibration,"PD_seed_manifests":pd_seeds,
          "heldout_templates":templates,"new_deployment_warmup_manifest":"calibration/shared/V64/warm/manifest.json",
          "runtime_proposal":{"model":MODEL,"revision":REVISION,"max_model_len":32768,"mm_processor_kwargs":{},"PD_gpu_memory_utilization":0.85,"PD_explicit_KV_cache_bytes":None,"PD_chunk_tokens":4096,"PD_max_num_seqs":128,"PD_no_async_scheduling":True,"enforce_eager":True,"default_image_policy":{"processor":"Qwen3VLProcessor/Qwen2VLImageProcessorFast","patch_size":16,"merge_size":2,"minimum_pixels":65536,"maximum_pixels":16777216}},
          "heldout":{"placements":["1e3pd","2e2pd","3e1pd"],"outputs":list(OUTPUTS),"loads":list(RATE_FACTORS),"wave_count":12,"fresh_deployments":3,"replicates":1,
                     "duration_s":120,"primary_interval_s":[20,100],"max_inflight":HELDOUT_MAX_INFLIGHT,"rate_factors":RATE_FACTORS,
                     "source_entities_per_output":704,"rate_rule":"Each output uses its own frozen joint-best base_rate; no heldout refit. Binary64 multiplier0.7/1.1, no extra rounding.",
                     "entity_order_seed":612130303,"arrival_seeds":OPEN_SEEDS,"common_input_moments":"Same equal-weight704 source entity catalogue across outputs and splits; first-N source entity order shared. Realized offered counts may differ with rate."},
          "no_frozen_arrival_schedule_yet":True,"templates_are_not_client_runnable":True,
          "thinking_policy":{"request_chat_template_kwargs":{"enable_thinking":False},"template_source_SHA":TEMPLATE_SHA,"rendered_prompt_and_server_execution":"Not established by input generation; root must qualify separately."},
          "actual_visual_tokens":"All null until qualified processor/native request-bound evidence; header-target formula is not actual truth."}
    write_json(output/"input-plan.json",plan)
    write_json(output/"pre-freeze-cap-amendment.json",{"schema_version":1,"scope":"Pre-freeze E3 heldout inflight cap revision, before any E3 GPU measurement",
        "previous_static_manifest_sha256":PREVIOUS_STATIC_MANIFEST_SHA,"previous_adapter_source_sha256":PREVIOUS_ADAPTER_SHA,
        "previous_max_inflight":256,"selected_max_inflight":HELDOUT_MAX_INFLIGHT,
        "unchanged":"All images, prompts, generation fields, seeds, cal concurrency, arrival algorithm/rate factors, total/primary clocks and model/default processor policy. Only heldout cap and source/metadata carriers differ.",
        "previous_candidate":"Unexecuted CPU-only v1 is preserved separately; it is not the active static input.","E3_GPU_measurement_before_revision":False,"scientific_verdict":"INCONCLUSIVE"})
    write_json(output/"materialization-contract.json",{"schema_version":1,"kind":"E3_materializer_interface",
        "function":"materialize_inputs(static_inputs,static_manifest_sha256,forecast,forecast_sha256,forecast_source_root,client_source,wire_source,output)",
        "CLI":"prepare_inputs.py materialize --static-inputs STATIC --static-manifest-sha256 STATIC_SHA --forecast FORECAST_JSON --forecast-sha256 FORECAST_SHA --forecast-source-root SOURCE_ROOT --client-source CLIENT --wire-source WIRE --output FRESH_RUNTIME",
        "forecast_shape":{"schema_version":1,"kind":"e3_frozen_joint_rates","static_prepared_manifest_sha256":"STATIC_SHA","source_sha256":{"safe/campaign/relative/source.json":"SHA256"},"outputs":[{"output_tokens":64,"base_rate":"positive finite joint-best capacity"},{"output_tokens":192,"base_rate":"positive finite joint-best capacity"}]},
        "verification":"Every source_sha256 path must be relative to explicit forecast_source_root and match the actual regular file before/after materialization. Duplicate/missing output or nonpositive/nonfinite rate fails with no schedule fallback.",
        "copied_static_manifest_name":"prepared-manifest.json (original static inventory, not the complete runtime inventory)",
        "complete_runtime_inventory_name":"runtime-inputs-manifest.json","heldout_client_manifests":"heldout/o{64,192}/{low,high}/manifest.json",
        "placement_reuse":"Each output/load manifest is replayed unchanged in all3 fresh placements. Output/load request namespaces are distinct; fresh per-placement caches are mandatory.",
        "publication_and_review_ack":"External prerequisite before any heldout GPU run; input materialization does not itself assert token/publication approval or scientific PASS."})
    checked=client_compatibility(client_source,wire_source,output,phases)
    write_json(output/"client-compatibility.json",{"schema_version":1,"scope":"17 static serial/closed-loop manifests through unchanged9B generation client.prepare_inputs; no endpoint/run/GPU","manifests":checked,"templates_checked_separately_not_executed":4,"scientific_verdict":"INCONCLUSIVE"})
    write_json(output/"provenance.json",{"schema_version":1,"adapter_source_sha256":sha(__file__),"copied_wire_helper_origin":{"artifact":"E2/prepare_inputs.py","sha256":E2_ADAPTER_SHA},
        "external_source_sha256":{"E2_prepared_manifest":E2_MANIFEST_SHA,"model_identity":MODEL_IDENTITY_SHA,"processor_metadata":PROCESSOR_METADATA_SHA,"client_v2":CLIENT_SHA,"wire_v2":WIRE_SHA},
        "synthetic_generator":{"algorithm":"NumPy Generator(PCG64(seed)).integers(0,256,(side,side,3),dtype=uint8)","numpy":np.__version__,"pillow":PIL.__version__,"JPEG":{"quality":85,"subsampling":2,"progressive":False,"optimize":False},"seed_formula":"612130100+anchor_ordinal*1000","source_RGB_and_decoded_JPEG_RGB_SHA_recorded":True},
        "default_processor_policy":"9B patch16 merge2 default min/max retained; mmkwargs empty. Never reuse 3B merge28/min784 policy.",
        "real_images":"Exact E2 wire JPEG and original prompt copied; no reencoding. First16 PD calibration, last704 heldout, both output variants share input catalogue.",
        "thinking":"Explicit enable_thinking=false request policy; template source branch identity known, but runtime/rendered prompt behavior remains unverified here.",
        "reserved_calibration_backlog_slots":CAL_RESERVED_REQUESTS,
        "reserved_tail":"Pre-GPU calibration reserve65536, no throughput guarantee; early exhaustion retains incomplete clock INCONCLUSIVE. No result-dependent C64/C4, clock, dynamic cap128 or arrival-policy changes.",
        "scientific_verdict":"INCONCLUSIVE"})
    write_json(output/"prepared-manifest.json",{"schema_version":1,"kind":"E3_static_prepared_inventory","files":inventory(output)})
    return {"prepared_manifest_sha256":sha(output/"prepared-manifest.json"),"static_client_manifests":len(checked),"heldout_templates":len(templates),
            "physical_image_files":len(list((output/"images").rglob('*.jpg'))),"inventory_files_excluding_manifest":len(inventory(output)),"entities":len(entities)}


def poisson_offsets(rate,seed,duration=120):
    require(finite_positive(rate),"positive finite forecast rate required")
    rng=random.Random(seed);time_s=0.0;result=[]
    while True:
        time_s+=rng.expovariate(rate)
        if time_s>=duration:break
        offset=round(time_s*1_000_000_000)
        if offset>=duration*1_000_000_000:break
        require(len(result)<MAX_OPEN_SCHEDULE_RECORDS,"entire materialization rejected by fixed schedule-size safety bound; no truncated schedule")
        result.append(offset)
    return result


def forecast_contract(document,static_sha,source_root):
    require(document.get("schema_version")==1 and document.get("kind")=="e3_frozen_joint_rates","explicit E3 frozen rate forecast required")
    require(document.get("static_prepared_manifest_sha256")==static_sha,"forecast belongs to different static inputs")
    sources=document.get("source_sha256")
    require(isinstance(sources,dict) and sources,"forecast source inventory required")
    for relative,expected in sources.items():
        require(valid_sha(expected),"forecast source SHA required")
        path=safe_relative(source_root,relative)
        require(path.is_file() and sha(path)==expected,"forecast source changed")
    rates={}
    for row in document.get("outputs",[]):
        output=row.get("output_tokens")
        require(type(output) is int and output in OUTPUTS and output not in rates and finite_positive(row.get("base_rate")),"exact two positive output-specific base rates required")
        rates[output]=row["base_rate"]
    require(set(rates)==set(OUTPUTS),"both64/192 rates required; no fallback/imputation")
    return rates,sources


def materialize_inputs(static_inputs,static_manifest_sha256,forecast,forecast_sha256,forecast_source_root,client_source,wire_source,output):
    static_inputs,forecast,forecast_source_root,client_source,wire_source,output=map(Path,
        (static_inputs,forecast,forecast_source_root,client_source,wire_source,output))
    fresh_output(output,static_inputs,forecast)
    require(valid_sha(static_manifest_sha256) and valid_sha(forecast_sha256),"explicit static/forecast identity pins required")
    require(sha(forecast)==forecast_sha256 and not forecast.is_symlink(),"forecast SHA changed")
    require(sha(client_source)==CLIENT_SHA and sha(wire_source)==WIRE_SHA,"frozen client/wire changed")
    static_rows=verify_inventory(static_inputs,static_manifest_sha256)
    require(json.loads((static_inputs/"prepared-manifest.json").read_bytes()).get("kind")=="E3_static_prepared_inventory","wrong static input kind")
    document=json.loads(forecast.read_bytes());rates,sources=forecast_contract(document,static_manifest_sha256,forecast_source_root)
    plan=json.loads((static_inputs/"input-plan.json").read_bytes());require(plan["heldout"]["rate_factors"]==RATE_FACTORS,"static rate rule differs")
    require(plan["heldout"].get("max_inflight")==HELDOUT_MAX_INFLIGHT,"only selected heldout max_inflight128 is supported; unexecuted256 candidate is not active")
    entities=[json.loads(line) for line in (static_inputs/"entities.jsonl").read_bytes().splitlines()];entity_map={r["entity_id"]:r for r in entities}
    generated=[]
    for tokens in OUTPUTS:
        ids=[f"e3-Cold-o{tokens}-{i:04d}" for i in range(16,720)]
        for load,factor in RATE_FACTORS.items():
            rate=rates[tokens]*factor
            require(finite_positive(rate),"scaled rate must remain positive finite")
            offsets=poisson_offsets(rate,OPEN_SEEDS[tokens])
            order=sequence(ids,612130303,len(offsets))
            generated.append((tokens,load,rate,offsets,order))
    output.mkdir(parents=True,exist_ok=False)
    # Physical copies only; never update a shared hardlink to a static file.
    for row in [*static_rows,{"path":"prepared-manifest.json","bytes":(static_inputs/"prepared-manifest.json").stat().st_size,"sha256":static_manifest_sha256}]:
        source=safe_relative(static_inputs,row["path"]);target=output/row["path"];target.parent.mkdir(parents=True,exist_ok=True)
        with source.open("rb") as original,target.open("xb") as stream:shutil.copyfileobj(original,stream)
        require(sha(target)==row["sha256"],"copied static leaf changed")
    materialized=[]
    for tokens,load,rate,offsets,order in generated:
        relative=Path(f"heldout/o{tokens}/{load}");directory=output/relative;directory.mkdir(parents=True,exist_ok=True)
        prefix=f"sel4-e3-heldout-o{tokens}-{load}";schedule=directory/"schedule.jsonl"
        with schedule.open("xb") as stream:
            for index,(offset,key) in enumerate(zip(offsets,order)):
                stream.write(encoded({"index":index,"request_id":f"{prefix}-{index:06d}","entity_id":key,"offset_ns":offset,
                                      "payload_sha256":entity_map[key]["payload_sha256"]})+b"\n")
        manifest=manifest_document(sha(output/"entities.jsonl"),f"ColdMMMU_o{tokens}",load,(relative/"schedule.jsonl").as_posix(),sha(schedule),"absolute_open_loop",120,(20,100),HELDOUT_MAX_INFLIGHT,"heldout1",30)
        manifest.update(output_tokens=tokens,base_rate=rates[tokens],rate_factor=RATE_FACTORS[load],offered_rate_rps=rate,
                        forecast_sha256=forecast_sha256,static_prepared_manifest_sha256=static_manifest_sha256,execution_ready=True)
        write_json(directory/"manifest.json",manifest)
        materialized.append({"path":(relative/"manifest.json").as_posix(),"request_count":len(offsets),"output_tokens":tokens,"load_id":load,
                             "rate_rps":rate,"arrival_seed":OPEN_SEEDS[tokens],"entity_order_seed":612130303,
                             "schedule_sha256":sha(schedule),"shared_by":["1e3pd","2e2pd","3e1pd"]})
    checked=client_compatibility(client_source,wire_source,output,materialized)
    require(sha(forecast)==forecast_sha256,"forecast changed during materialization")
    forecast_contract(document,static_manifest_sha256,forecast_source_root);verify_inventory(static_inputs,static_manifest_sha256)
    write_json(output/"dynamic-client-compatibility.json",{"schema_version":1,"scope":"Four materialized120s open-arrival manifests validated by unchanged client.prepare_inputs; no endpoint/run/GPU","manifests":checked,"scientific_verdict":"INCONCLUSIVE"})
    write_json(output/"materialization.json",{"schema_version":1,"kind":"E3_frozen_forecast_dynamic_inputs","adapter_source_sha256":sha(__file__),
        "static_prepared_manifest_sha256":static_manifest_sha256,"forecast_sha256":forecast_sha256,"forecast_source_sha256":sources,
        "base_rates_by_output":{str(k):v for k,v in rates.items()},"rate_factors":RATE_FACTORS,"rate_rounding":"No additional rounding; binary64 multiplication is stored exactly in JSON repr.",
        "Poisson_algorithm":"random.Random(output_seed).expovariate(rate); sum from0 strictly below120; round offsets once to integer nanoseconds; never resample/shift/crop by observed outcomes.",
        "common_randomness":"Low/high use the same output-specific exponential RNG stream scaled by rate; all placements replay exact shared files. All outputs/loads use same source-entity permutation seed, catalogue moments fixed independently of arrivals.",
        "max_schedule_records_safety_bound":MAX_OPEN_SCHEDULE_RECORDS,"safety_bound_behavior":"Reject whole materialization, never truncate and claim fullwindow.",
        "physical_copy_not_hardlink":True,"static_inputs_verified_unchanged_after":True,"manifests":materialized,
        "public_freeze_scope":"These schedules/manifests must be published/reviewed and immutable before heldout. This tool does not establish publication/token approval, prediction validity or runtime readiness.",
        "scientific_verdict":"INCONCLUSIVE"})
    write_json(output/"runtime-inputs-manifest.json",{"schema_version":1,"kind":"E3_materialized_runtime_inventory","static_prepared_manifest_sha256":static_manifest_sha256,"forecast_sha256":forecast_sha256,
               "files":inventory(output,"runtime-inputs-manifest.json")})
    return {"runtime_manifest":"runtime-inputs-manifest.json","runtime_manifest_sha256":sha(output/"runtime-inputs-manifest.json"),"dynamic_manifests":materialized,
            "scientific_verdict":"INCONCLUSIVE"}


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest="command",required=True)
    prepare_parser=sub.add_parser("prepare")
    for name in ("e2-prepared","e2-adapter-source","model-identity","processor-metadata","client-source","wire-source","output"):
        prepare_parser.add_argument("--"+name,type=Path,required=True)
    dynamic_parser=sub.add_parser("materialize")
    for name in ("static-inputs","forecast","forecast-source-root","client-source","wire-source","output"):
        dynamic_parser.add_argument("--"+name,type=Path,required=True)
    for name in ("static-manifest-sha256","forecast-sha256"):
        dynamic_parser.add_argument("--"+name,required=True)
    args=parser.parse_args()
    if args.command=="prepare":
        result=prepare(args.e2_prepared,args.e2_adapter_source,args.model_identity,args.processor_metadata,args.client_source,args.wire_source,args.output)
    else:
        result=materialize_inputs(args.static_inputs,args.static_manifest_sha256,args.forecast,args.forecast_sha256,args.forecast_source_root,args.client_source,args.wire_source,args.output)
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":
    main()
