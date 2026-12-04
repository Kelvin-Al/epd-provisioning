"""Issue-scoped CPU mechanism observer; installed only in a task overlay."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache, wraps
import hashlib
import io
import json
import os
from pathlib import Path
import threading
import time

_api_request = ContextVar("mechanism_api_request", default=None)
_batch = ContextVar("mechanism_worker_batch", default=None)


def digest(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache
def _load(pid, config_path, expected_hash, fixture_path, trace_dir):
    raw = Path(config_path).read_bytes()
    if digest(raw) != expected_hash:
        raise RuntimeError("mechanism_config_identity_mismatch")
    config = json.loads(raw)
    if config.get("schema_version") != 1 or config.get("case") not in ("N", "P", "X"):
        raise RuntimeError("mechanism_config_schema")
    if config.get("pool_workers") not in (1, 4) or config.get("request_prefix") != "mech3-":
        raise RuntimeError("mechanism_config_pool_or_prefix")
    if type(config.get("repeats")) is not int or not 1 <= config["repeats"] <= 100000:
        raise RuntimeError("mechanism_repeat_count")
    fixture = Path(fixture_path).read_bytes()
    if digest(fixture) != config["fixture_sha256"]:
        raise RuntimeError("mechanism_fixture_identity_mismatch")
    if len(config["fixture_rgb_sha256"]) != 64:
        raise RuntimeError("mechanism_rgb_identity_missing")
    directory = Path(trace_dir)
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / f"mechanism-{pid}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    return {**config, "config_sha256": expected_hash, "fixture": fixture, "fd": fd}


def state():
    if os.environ.get("EPD_MECHANISM_ROLE") != "encoder":
        return None
    keys = ["EPD_MECHANISM_CONFIG", "EPD_MECHANISM_CONFIG_SHA256", "EPD_MECHANISM_FIXTURE", "EPD_MECHANISM_TRACE_DIR"]
    if any(not os.environ.get(key) for key in keys):
        raise RuntimeError("mechanism_encoder_environment_incomplete")
    return _load(os.getpid(), *(os.environ[key] for key in keys))


def scientific(request):
    return isinstance(request, str) and request.removeprefix("chatcmpl-").startswith("mech3-")


def emit(event, **fields):
    config = state()
    if config is None:
        return
    row = {"schema": "epd-mechanism-v1", "event": event, "time_ns": time.monotonic_ns(),
           "pid": os.getpid(), "tid": threading.get_native_id(), "case": config["case"],
           "pool_workers": config["pool_workers"], "config_sha256": config["config_sha256"],
           "fixture_sha256": config["fixture_sha256"], "phase": os.environ.get("EPD_MECHANISM_PHASE", "unspecified"), **fields}
    os.write(config["fd"], (json.dumps(row, separators=(",", ":"))+"\n").encode())


def fail(reason, **fields):
    emit("guard_failure", reason=reason, **fields)
    raise RuntimeError("mechanism_guard:"+reason)


def native_pool():
    from vllm.multimodal.media.connector import global_thread_pool
    if global_thread_pool._max_workers != state()["pool_workers"]:
        fail("actual_native_pool_count_mismatch")
    return global_thread_pool


def decode_digest(jpeg, repeats, expected):
    """Same real CPU routine in P, X and standalone unit qualification."""
    from PIL import Image
    value = None
    for _ in range(repeats):
        with Image.open(io.BytesIO(jpeg)) as image:
            rgb = image.convert("RGB")
            value = digest(rgb.tobytes())
        if value != expected:
            raise RuntimeError("mechanism_decoded_rgb_digest_mismatch")
    return value


def cpu_work(request, placement, submitted_ns=None):
    config = state()
    start, cpu = time.monotonic_ns(), time.thread_time_ns()
    value, status, completed = None, "failed", None
    try:
        value = decode_digest(config["fixture"], config["repeats"], config["fixture_rgb_sha256"])
        completed, status = config["repeats"], "completed"
        return value
    finally:
        emit("cpu_work", request=request, placement=placement, submitted_ns=submitted_ns,
             resource_id="native_media_pool" if placement == "front_pool" else "logical_E_worker",
             start_ns=start, end_ns=time.monotonic_ns(), thread_cpu_ns=time.thread_time_ns()-cpu,
             repeats=config["repeats"], completed_repeats=completed, rgb_digest=value, status=status)


def api_scope(function):
    @wraps(function)
    async def wrapped(self, request, raw_request=None):
        config = state()
        if config is None:
            return await function(self, request, raw_request)
        mm = getattr(self.model_config, "multimodal_config", None)
        if not getattr(mm, "mm_encoder_only", False):
            fail("encoder_role_applied_to_nonencoder")
        header = raw_request.headers.get("x-request-id") if raw_request is not None else None
        request_id = "chatcmpl-"+header if header else None
        if scientific(request_id) and getattr(request, "stream", False):
            fail("scientific_encoder_request_must_be_nonstream", request=request_id)
        token = _api_request.set(request_id)
        start, status = time.monotonic_ns(), "failed_or_cancelled"
        try:
            result = await function(self, request, raw_request)
            status = "returned"
            return result
        finally:
            emit("api_span", request=request_id, scientific=scientific(request_id),
                 start_ns=start, end_ns=time.monotonic_ns(), status=status)
            _api_request.reset(token)
    return wrapped


async def frontend_hook(request_id, engine_input_count):
    config = state()
    if config is None:
        return
    eligible = scientific(request_id)
    emit("api_observed", request=request_id, scientific=eligible, engine_input_count=engine_input_count)
    if (eligible or scientific(_api_request.get())) and _api_request.get() != request_id:
        fail("ingress_and_engine_request_id_disagree", request=request_id)
    if not eligible:
        return
    if engine_input_count != 1:
        fail("primary_requires_one_engine_input", request=request_id)
    pool = native_pool()
    if config["case"] == "P":
        submitted = time.monotonic_ns()
        emit("work_queued", request=request_id, placement="front_pool", submitted_ns=submitted, repeats=config["repeats"])
        await asyncio.get_running_loop().run_in_executor(pool, cpu_work, request_id, "front_pool", submitted)


def submit_media(loop, pool, function, *arguments):
    """Preserve one native data-URL call while binding its ingress request ID."""
    if state() is None:
        return loop.run_in_executor(pool, function, *arguments)
    request = _api_request.get()
    if pool._max_workers != state()["pool_workers"]:
        fail("actual_native_pool_count_mismatch", request=request)
    submitted = time.monotonic_ns()
    emit("native_media_queued", request=request, scientific=scientific(request), submitted_ns=submitted,
         resource_id="native_media_pool", actual_pool_workers=pool._max_workers)
    def invoke():
        start, cpu, status = time.monotonic_ns(), time.thread_time_ns(), "failed"
        try:
            value = function(*arguments)
            status = "completed"
            return value
        finally:
            emit("native_media", request=request, scientific=scientific(request), start_ns=start,
                 end_ns=time.monotonic_ns(), thread_cpu_ns=time.thread_time_ns()-cpu, status=status,
                 submitted_ns=submitted, resource_id="native_media_pool", actual_pool_workers=pool._max_workers)
    return loop.run_in_executor(pool, invoke)


@contextmanager
def physical_forward(items):
    if state() is None:
        yield
        return
    batch = _batch.get()
    requests = batch["requests"] if batch else []
    eligible = batch["scientific"] if batch else False
    start, status = time.monotonic_ns(), "failed"
    try:
        yield
        status = "completed"
        if batch is not None:
            batch["calls"] += 1
            batch["items"] += items
    except BaseException:
        if batch is not None:
            batch["failed"] += 1
        raise
    finally:
        emit("physical_forward", request_ids=requests, scientific=eligible, items=items,
             start_ns=start, end_ns=time.monotonic_ns(), status=status)


def worker_scope(function):
    @wraps(function)
    def wrapped(self, scheduler_output, *args, **kwargs):
        config = state()
        scheduled = scheduler_output.scheduled_encoder_inputs
        if config is None or not scheduled:
            return function(self, scheduler_output, *args, **kwargs)
        requests = list(scheduled)
        eligible = any(scientific(request) for request in requests)
        if eligible and (len(requests) != 1 or len(scheduled[requests[0]]) != 1):
            fail("primary_requires_single_request_single_image", request_ids=requests)
        batch = {"requests": requests, "scientific": eligible, "calls": 0, "items": 0, "failed": 0, "aux": 0}
        token = _batch.set(batch)
        start, status = time.monotonic_ns(), "failed"
        try:
            result = function(self, scheduler_output, *args, **kwargs)
            if eligible:
                if batch["calls"] != 1 or batch["items"] != 1 or batch["failed"]:
                    fail("primary_actual_forward_contract", request_ids=requests)
                if config["case"] == "X":
                    cpu_work(requests[0], "worker")
                    batch["aux"] += 1
            status = "completed"
            return result
        finally:
            emit("worker_span", request_ids=requests, scientific=eligible, start_ns=start,
                 end_ns=time.monotonic_ns(), successful_forward_calls=batch["calls"],
                 successful_forward_items=batch["items"], failed_forward_calls=batch["failed"],
                 auxiliary_work_calls=batch["aux"], status=status)
            _batch.reset(token)
    return wrapped
