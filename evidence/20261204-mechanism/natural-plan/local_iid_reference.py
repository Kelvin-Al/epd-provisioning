"""CPU-only reference matching the source-level main RGB/JPEG generator family."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import numpy as np
from PIL import Image
from local_cpu_check import native_proxy,measure


def main():
    root=Path(__file__).parent;output=root/"local_iid_reference.json"
    if output.exists():raise ValueError("refuse overwrite")
    seed=912040000+2304*10
    pixels=np.random.default_rng(seed).integers(0,256,(1344,1344,3),dtype=np.uint8)
    image=Image.fromarray(pixels);buffer=io.BytesIO();image.save(buffer,format="JPEG",quality=85);image.close()
    raw=buffer.getvalue();path=root/"cpu_fixtures/1344-iid-main-family.jpg"
    with path.open("xb") as stream:stream.write(raw)
    helper=root.parent/"hook_implementation/runtime_hook.py"
    spec=importlib.util.spec_from_file_location("frozen_cpu_probe_helper",helper);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with Image.open(io.BytesIO(raw)) as loaded:rgb=hashlib.sha256(loaded.convert("RGB").tobytes()).hexdigest()
    result={"scope":"LOCAL_CPU_GENERATOR_FAMILY_REFERENCE_ONLY_NOT_REBUILD_OR_REMOTE_CAPACITY","source_pixels":1344**2,"seed":seed,
            "jpeg_bytes":len(raw),"fixture_sha256":hashlib.sha256(raw).hexdigest(),"native_PIL_decode_proxy":measure(lambda:native_proxy(raw)),
            "frozen_probe_decode_RGB_copy_tobytes_SHA":measure(lambda:module.decode_digest(raw,1,rgb),repeats=5),
            "source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),"no_main_outcomes_read":True}
    with output.open("x",encoding="utf-8") as stream:json.dump(result,stream,indent=2)
    print(json.dumps({"jpeg_bytes":len(raw),"decode_proxy_ms":result["native_PIL_decode_proxy"]["median_wall_ms"],
                      "probe_with_SHA_ms":result["frozen_probe_decode_RGB_copy_tobytes_SHA"]["median_wall_ms"]}))


if __name__=="__main__":main()
