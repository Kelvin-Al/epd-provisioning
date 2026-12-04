"""Local PIL feasibility observations only; no model/runtime/network/GPU.

Native proxy excludes RGB copying/tobytes/SHA when image is already RGB, unlike
the existing standalone probe routine. Resize is a named PIL proxy, not Qwen.
"""
from concurrent.futures import ThreadPoolExecutor
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import platform
from statistics import fmean,median
import sys
import time

from PIL import Image,ImageDraw,__version__ as pillow_version


def digest(data):return hashlib.sha256(data).hexdigest()


def native_proxy(raw):
    image=Image.open(io.BytesIO(raw));image.load()
    converted=image if image.mode=="RGB" else image.convert("RGB")
    return image,converted


def close_images(value):
    if isinstance(value,tuple):
        for image in {id(i):i for i in value}.values():image.close()
    elif isinstance(value,Image.Image):value.close()


def measure(function,warmups=2,repeats=8):
    values=[]
    for i in range(warmups+repeats):
        start=time.perf_counter_ns();cpu=time.thread_time_ns();result=function()
        row={"wall_ms":(time.perf_counter_ns()-start)/1e6,"thread_cpu_ms":(time.thread_time_ns()-cpu)/1e6}
        close_images(result)
        if i>=warmups:values.append(row)
    return {"n":len(values),"median_wall_ms":median(v["wall_ms"] for v in values),
            "mean_wall_ms":fmean(v["wall_ms"] for v in values),"mean_thread_cpu_ms":fmean(v["thread_cpu_ms"] for v in values),"samples":values}


def main():
    root=Path(__file__).parent;out=root/"local_cpu_observations.json"
    if out.exists():raise ValueError("refuse existing local observation overwrite")
    inputs=root/"cpu_fixtures";inputs.mkdir(exist_ok=False)
    helper=root.parent/"hook_implementation/runtime_hook.py"
    spec=importlib.util.spec_from_file_location("frozen_cpu_probe_helper",helper);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    records=[]
    for side,pattern in [(1344,"solid"),(5600,"solid"),(5600,"coarse_blocks")]:
        image=Image.new("RGB",(side,side),(96,128,160))
        if pattern=="coarse_blocks":
            draw=ImageDraw.Draw(image);block=700
            for y in range(0,side,block):
                for x in range(0,side,block):
                    draw.rectangle((x,y,x+block-1,y+block-1),fill=((x//block)*24,(y//block)*24,128))
        buffer=io.BytesIO();image.save(buffer,format="JPEG",quality=85,subsampling=2,optimize=False,progressive=False);image.close()
        raw=buffer.getvalue();name=f"{side}-{pattern}.jpg";(inputs/name).write_bytes(raw)
        with Image.open(io.BytesIO(raw)) as decoded:rgb_sha=digest(decoded.convert("RGB").tobytes())
        proxy=measure(lambda:native_proxy(raw))
        exact_probe=measure(lambda:module.decode_digest(raw,1,rgb_sha),repeats=5)
        with Image.open(io.BytesIO(raw)) as loaded:
            loaded.load()
            resize=measure(lambda:loaded.resize((1344,1344),resample=Image.Resampling.BICUBIC),repeats=5)
        encoded=base64.b64encode(raw).decode("ascii")
        payload=json.dumps({"messages":[{"role":"user","content":[{"type":"text","text":"Describe this image briefly."},{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+encoded}}]}]},separators=(",",":"))
        json_cost=measure(lambda:json.loads(payload),repeats=8)
        b64_cost=measure(lambda:base64.b64decode(encoded,validate=True),repeats=8)
        pool_results={}
        for workers in (1,4):
            def task(_):
                value=native_proxy(raw);close_images(value)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(task,range(workers)))
                start=time.perf_counter_ns();list(pool.map(task,range(16)));elapsed=(time.perf_counter_ns()-start)/1e9
            pool_results[str(workers)]={"tasks":16,"elapsed_seconds":elapsed,"tasks_per_second":16/elapsed,
                "scope":"Local native decode proxy only, includes close; neither encoder nor service capacity."}
        records.append({"side":side,"source_pixels":side*side,"pattern":pattern,"jpeg_bytes":len(raw),"json_bytes":len(payload.encode()),
            "fixture_sha256":digest(raw),"decoded_rgb_sha256":rgb_sha,"path":"cpu_fixtures/"+name,
            "decoded_rgb_bytes":side*side*3,"decoded_budget_rgba_bytes":side*side*4,
            "native_PIL_decode_proxy":proxy,"frozen_probe_decode_RGB_copy_tobytes_SHA":exact_probe,
            "PIL_BICUBIC_resize_proxy_to_1344":resize,"stdlib_JSON_parse_proxy":json_cost,"stdlib_base64_decode_proxy":b64_cost,
            "local_pool_proxy":pool_results})
    result={"scope":"PRIVATE_LOCAL_CPU_FEASIBILITY_ONLY_NOT_RUNTIME_OR_GPU_EVIDENCE","python":platform.python_version(),"pillow":pillow_version,
        "os":platform.system(),"cpu_host_identity_recorded":False,"native_proxy_limit":"PIL open/load/RGB reuse only; not qualified vLLM open_image/normalize_image/decoded-budget/context path.",
        "probe_source_sha256":digest(helper.read_bytes()),"source_sha256":digest(Path(__file__).read_bytes()),"records":records,
        "remote_operations":0,"gpu_operations":0,"main_validation_outcomes_read":False}
    with out.open("x",encoding="utf-8") as stream:json.dump(result,stream,indent=2)
    for row in records:
        print(json.dumps({"side":row["side"],"pattern":row["pattern"],"jpeg_bytes":row["jpeg_bytes"],"json_bytes":row["json_bytes"],
            "decode_proxy_ms":row["native_PIL_decode_proxy"]["median_wall_ms"],"probe_with_SHA_ms":row["frozen_probe_decode_RGB_copy_tobytes_SHA"]["median_wall_ms"],
            "resize_proxy_ms":row["PIL_BICUBIC_resize_proxy_to_1344"]["median_wall_ms"],"pool1_local_rps":row["local_pool_proxy"]["1"]["tasks_per_second"],
            "pool4_local_rps":row["local_pool_proxy"]["4"]["tasks_per_second"]}))


if __name__=="__main__":main()
