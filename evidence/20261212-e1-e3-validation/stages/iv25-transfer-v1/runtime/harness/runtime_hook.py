"""Selection observer: shared light counters; optional diagnostic wall spans.

No auxiliary work and no CUDA timing in this module. Native CUDA events are
enabled only by the separately recorded VLLM_EPD_PROFILE_DIR in timing-on runs.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache, wraps
from concurrent.futures import ThreadPoolExecutor
import asyncio
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import threading
import time

_api_request = ContextVar("selection_api_request", default=None)
_batch = ContextVar("selection_encoder_batch", default=None)
_forward = ContextVar("selection_encoder_forward", default=None)
_pd_spec = ContextVar("selection_PD_request_spec", default=None)
_ID = re.compile(r"((?:sel4|warm4|probe4)-[A-Za-z0-9_.-]+-[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?")
_work_ids = itertools.count()


def canonical(value):
    if not isinstance(value, str):
        return None
    match = _ID.fullmatch(value.removeprefix("chatcmpl-"))
    return match[1] if match else None


def _write(config, event, **fields):
    row = {"schema": "epd-selection-batching-v1", "event": event, "time_ns": time.monotonic_ns(),
           "pid": os.getpid(), "tid": threading.get_native_id(), "role": config["role"], "instance": config["instance"],
           "config_id": config["config_id"], "deployment_id": config["deployment_id"], "mode": config["mode"],
           "pool_workers": config["pool_workers"], "config_sha256": config["config_sha256"], **fields}
    payload = (json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if os.write(config["fd"], payload) != len(payload):
        raise RuntimeError("selection_partial_audit_write")


@lru_cache
def _load(pid, path, expected, trace_dir):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise RuntimeError("selection_config_identity_mismatch")
    config = json.loads(raw)
    if (config.get("schema_version") != 1 or config.get("role") not in ("encoder", "pd")
            or type(config.get("instance")) is not int or config["instance"] < 1
            or config.get("mode") not in ("off", "on") or config.get("request_prefix") != "sel4-"
            or config.get("pool_workers") not in (1, 4) or config.get("auxiliary_work_calls") != 0
            or type(config.get("encoder_max_seqs")) is not int or config["encoder_max_seqs"] not in (1, 4)):
        raise RuntimeError("selection_config_contract")
    directory = Path(trace_dir)
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / f"selection-{pid}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    state = {**config, "fd": fd, "config_sha256": expected}
    hook_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    _write(state, "runtime_ready", source_sha256=hook_sha, hook_source_sha256=hook_sha,
           timing_heavy=config["mode"] == "on", auxiliary_work_calls=0,
           native_profile_enabled=bool(os.environ.get("VLLM_EPD_PROFILE_DIR")),
           effective_logical_cpu_ids=sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None)
    return state


def state():
    path = os.environ.get("EPD_SELECTION_CONFIG")
    if not path:
        return None
    expected = os.environ.get("EPD_SELECTION_CONFIG_SHA256")
    trace_dir = os.environ.get("EPD_SELECTION_TRACE_DIR")
    if not expected or not trace_dir:
        raise RuntimeError("selection_environment_incomplete")
    return _load(os.getpid(), path, expected, trace_dir)


def light_enabled():
    return bool(os.environ.get("EPD_SELECTION_CONFIG"))


def emit(event, **fields):
    config = state()
    if config is not None:
        _write(config, event, **fields)


def fail(reason, **fields):
    emit("guard_failure", reason=reason, **fields)
    raise RuntimeError("selection_guard:" + reason)


def scientific(value):
    key = canonical(value)
    return key is not None and key.startswith("sel4-")


def api_scope(function):
    @wraps(function)
    async def wrapped(self, request, raw_request=None):
        config = state()
        if config is None:
            return await function(self, request, raw_request)
        encoder = bool(getattr(getattr(self.model_config, "multimodal_config", None), "mm_encoder_only", False))
        if encoder != (config["role"] == "encoder"):
            fail("model_and_declared_role_disagree")
        header = raw_request.headers.get("x-request-id") if raw_request is not None else None
        raw_id = "chatcmpl-" + header if header else None
        key = canonical(raw_id)
        if config["role"] == "pd":
            internvl_PD_request(request, key)
        gate = clone_gate(config)
        if gate and not (key and key.startswith("sel4-pdiso-")):
            fail("non_PD_isolation_request_during_clone_gate", request_id=key)
        if header and header.startswith(("sel4-", "warm4-", "probe4-")) and key is None:
            fail("unrecognized_request_identity", raw_request_id=raw_id)
        if encoder and scientific(raw_id) and getattr(request, "stream", False):
            fail("encoder_primary_must_be_nonstream", request_id=key)
        pd_token = None
        if gate:
            spec = pd_request_spec(key, gate, config)
            raw_body = await raw_request.body()
            if hashlib.sha256(raw_body).hexdigest() != spec["payload_sha256"]:
                fail("PD_metadata_only_wire_identity", request_id=key)
            pd_token = _pd_spec.set(spec)
        token = _api_request.set(raw_id)
        start = time.monotonic_ns() if config["mode"] == "on" else None
        emit("api_started", request_id=key, raw_request_id=raw_id)
        finished = False
        def finish(status):
            nonlocal finished
            if finished:
                return
            finished = True
            emit("api_finished", request_id=key, raw_request_id=raw_id, status=status)
            if start is not None:
                emit("api_span", request_id=key, request=raw_id, raw_request_id=raw_id,
                     start_ns=start, end_ns=time.monotonic_ns(), status=status)
        try:
            result = await function(self, request, raw_request)
            if encoder and config["mode"] == "on":
                parameters = getattr(result, "ec_transfer_params", None)
                if parameters is None and isinstance(result, dict):
                    parameters = result.get("ec_transfer_params")
                emit("encoder_metadata", request_id=key, raw_request_id=raw_id,
                     ec_transfer_params=parameters, scope="Calibration E response metadata, no source-image bytes")
            if hasattr(result, "__aiter__"):
                async def stream():
                    status = "failed_or_cancelled"
                    try:
                        async for item in result:
                            yield item
                        status = "returned"
                    finally:
                        finish(status)
                return stream()
            finish("returned")
            return result
        except BaseException:
            finish("failed_or_cancelled")
            raise
        finally:
            _api_request.reset(token)
            if pd_token is not None:
                _pd_spec.reset(pd_token)
    return wrapped


async def frontend_hook(request_id, engine_input_count, engine_inputs=None, lora_request=None):
    config = state()
    if config is None:
        return
    key = canonical(request_id)
    if scientific(request_id) and canonical(_api_request.get()) != key:
        fail("ingress_and_engine_request_disagree", request_id=key)
    if scientific(request_id) and engine_input_count != 1:
        fail("one_engine_input_required", request_id=key)
    if config["role"] == "encoder":
        from vllm.multimodal.media.connector import global_thread_pool
        if global_thread_pool._max_workers != config["pool_workers"]:
            fail("native_media_pool_count_disagrees", request_id=key)
    if clone_gate(config):
        if lora_request is not None:
            fail("PD_clone_requires_no_LoRA", request_id=key)
        bind_pd_hashes(key, engine_inputs)
    emit("frontend_observed", request_id=key, raw_request_id=request_id, engine_input_count=engine_input_count)


def native_event(stage, start_ns, end_ns, **fields):
    config = state()
    if config is None or stage != "tokens":
        return
    raw = fields.get("request_id")
    emit("actual_tokens" if config["role"] == "encoder" else "pd_prompt_metadata",
         request_id=canonical(raw), raw_request_id=raw, visual_tokens=fields.get("visual_tokens"))


def submit_media(loop, pool, function, *arguments):
    config = state()
    if config is None:
        return loop.run_in_executor(pool, function, *arguments)
    raw = _api_request.get()
    work_id = f"{os.getpid()}-{next(_work_ids)}"
    submitted = time.monotonic_ns() if config["mode"] == "on" else None
    emit("media_submitted", work_id=work_id, request_id=canonical(raw), raw_request_id=raw)
    if submitted is not None:
        emit("native_media_queued", request_id=canonical(raw), request=raw, raw_request_id=raw,
             submitted_ns=submitted, actual_pool_workers=pool._max_workers)
    def invoke():
        emit("media_started", work_id=work_id, request_id=canonical(raw), raw_request_id=raw)
        start = time.monotonic_ns() if submitted is not None else None
        cpu = time.thread_time_ns() if submitted is not None else None
        status = "failed"
        try:
            result = function(*arguments)
            status = "completed"
            return result
        finally:
            emit("media_finished", work_id=work_id, request_id=canonical(raw), raw_request_id=raw, status=status)
            if start is not None:
                emit("native_media", request_id=canonical(raw), request=raw, raw_request_id=raw, submitted_ns=submitted,
                     start_ns=start, end_ns=time.monotonic_ns(), thread_cpu_ns=time.thread_time_ns() - cpu,
                     status=status, actual_pool_workers=pool._max_workers,
                     resource_id=f"media:{config['instance']}:{os.getpid()}", capacity=pool._max_workers)
    try:
        future = pool.submit(invoke)
    except BaseException:
        emit("media_cancelled", work_id=work_id, request_id=canonical(raw))
        raise
    future.add_done_callback(lambda item: emit("media_cancelled", work_id=work_id,
                                              request_id=canonical(raw)) if item.cancelled() else None)
    return asyncio.wrap_future(future, loop=loop)


class TrackedExecutor(ThreadPoolExecutor):
    def submit(self, function, *args, **kwargs):
        if state() is None:
            return super().submit(function, *args, **kwargs)
        work_id = f"{os.getpid()}-{next(_work_ids)}"
        raw = _api_request.get()
        emit("processor_submitted", work_id=work_id, request_id=canonical(raw))
        def invoke():
            emit("processor_started", work_id=work_id, request_id=canonical(raw))
            start = time.monotonic_ns() if state()["mode"] == "on" else None
            cpu = time.thread_time_ns() if start is not None else None
            status = "failed"
            try:
                result = function(*args, **kwargs)
                status = "completed"
                return result
            finally:
                emit("processor_finished", work_id=work_id, request_id=canonical(raw), status=status)
                if start is not None:
                    emit("native_processor", work_id=work_id, request_id=canonical(raw), start_ns=start,
                         end_ns=time.monotonic_ns(), thread_cpu_ns=time.thread_time_ns()-cpu,
                         resource_id=f"processor:{state()['instance']}:{os.getpid()}", capacity=1, status=status)
        try:
            future = super().submit(invoke)
        except BaseException:
            emit("processor_cancelled", work_id=work_id, request_id=canonical(raw))
            raise
        future.add_done_callback(lambda item: emit("processor_cancelled", work_id=work_id,
                                                  request_id=canonical(raw)) if item.cancelled() else None)
        return future


def tracked_executor(max_workers):
    return TrackedExecutor(max_workers=max_workers)


def native_worker_scope(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        if state() is None:
            return function(*args, **kwargs)
        internvl_resolved_scheduler(args[0])
        work_id = f"{os.getpid()}-{next(_work_ids)}"
        emit("native_worker_started", work_id=work_id)
        status = "failed"
        try:
            result = function(*args, **kwargs)
            status = "returned"
            return result
        finally:
            emit("native_worker_finished", work_id=work_id, status=status,
                 scope="Python worker call completion; not a CUDA-ready timestamp")
    return wrapped


def batch_identity():
    batch = _batch.get()
    return {"batch_id": batch["batch_id"]} if batch is not None else {}


def forward_identity():
    context = _forward.get()
    return dict(context) if context is not None else {}


def encoder_feature(raw_id, image_index, mm_hash, modality, actual_visual_tokens):
    batch = _batch.get()
    if batch is None:
        return
    if raw_id not in batch["scheduled"] or image_index not in batch["scheduled"][raw_id]:
        fail("feature_not_scheduled")
    member = {"request_id": canonical(raw_id), "raw_request_id": raw_id, "image_index": image_index,
              "mm_hash": mm_hash, "modality": modality, "actual_visual_tokens": actual_visual_tokens}
    key = (raw_id, image_index)
    if (key in batch["features"] or not isinstance(mm_hash, str) or not mm_hash
            or type(actual_visual_tokens) is not int or actual_visual_tokens <= 0):
        fail("duplicate_or_invalid_encoder_feature")
    batch["features"][key] = member


def encoder_item_prepared(raw_id, image_index):
    batch = _batch.get()
    if batch is not None:
        key = (raw_id, image_index)
        if key not in batch["features"] or key in batch["prepared_keys"]:
            fail("prepared_feature_lineage")
        batch["prepared_keys"].append(key)


def encoder_groups_begin(mm_kwargs, order):
    batch = _batch.get()
    if batch is None:
        return
    if batch["groups_begun"] or sorted(order) != list(range(len(mm_kwargs))) or len(mm_kwargs) != len(batch["prepared_keys"]):
        fail("encoder_group_input_count_or_order")
    members = [batch["features"][key] for key in batch["prepared_keys"]]
    if len({member["mm_hash"] for member in members}) != len(members):
        fail("cold_request_hash_collision")
    if any(member["modality"] != kwargs[0] for member, kwargs in zip(members, mm_kwargs)):
        fail("encoder_group_modality_lineage")
    batch["ordered"] = [members[index] for index in order]
    batch["groups_begun"] = True


@contextmanager
def forward_members(items, modality):
    batch = _batch.get()
    if batch is None:
        yield
        return
    if type(items) is not int or items <= 0 or not batch["groups_begun"]:
        fail("invalid_physical_group")
    start = batch["cursor"]
    members = batch["ordered"][start:start+items]
    if len(members) != items or any(member["modality"] != modality for member in members):
        fail("physical_group_membership")
    batch["cursor"] += items
    forward_id = f"{batch['batch_id']}-f{batch['next_forward']}"
    batch["next_forward"] += 1
    token = _forward.set({"batch_id": batch["batch_id"], "forward_id": forward_id, "call_id": forward_id,
                          "members": members, "modality": modality})
    try:
        yield
    finally:
        _forward.reset(token)


def encoder_groups_complete():
    batch = _batch.get()
    if batch is not None and batch["cursor"] != len(batch["prepared_keys"]):
        fail("physical_group_unconsumed_items")


@contextmanager
def physical_forward(items):
    config = state()
    if config is None:
        yield
        return
    batch = _batch.get()
    identity = forward_identity()
    members = identity.get("members", [])
    raw_ids = [member["raw_request_id"] for member in members]
    if batch is not None and (len(members) != items or not identity):
        fail("physical_forward_missing_exact_membership")
    start = time.monotonic_ns() if config["mode"] == "on" else None
    status = "failed"
    try:
        yield
        status = "completed"
        if batch is not None:
            batch["calls"] += 1
            batch["items"] += items
            batch["encoded"].extend((member["raw_request_id"], member["image_index"]) for member in members)
    except BaseException:
        if batch is not None:
            batch["failed"] += 1
        raise
    finally:
        span = {"start_ns": start, "end_ns": time.monotonic_ns()} if start is not None else {}
        emit("physical_forward", request_ids=[canonical(value) for value in raw_ids], raw_request_ids=raw_ids,
             items=items, status=status, resource_id=f"encoder-worker:{config['instance']}:{os.getpid()}",
             **identity, **span)


def worker_scope(function):
    @wraps(function)
    def wrapped(self, scheduler_output, *args, **kwargs):
        config = state()
        scheduled = scheduler_output.scheduled_encoder_inputs
        if config is None or not scheduled:
            return function(self, scheduler_output, *args, **kwargs)
        raw_ids = list(scheduled)
        if any(scientific(value) for value in raw_ids):
            if len(raw_ids) > config["encoder_max_seqs"] or any(len(indices) != 1 for indices in scheduled.values()):
                fail("one_image_per_request_or_encoder_sequence_cap", raw_request_ids=raw_ids)
            keys = [canonical(value) for value in raw_ids]
            if any(value is None for value in keys) or len(set(keys)) != len(keys):
                fail("worker_canonical_request_collision")
        batch_id = f"{os.getpid()}-b{next(_work_ids)}"
        batch = {"batch_id": batch_id, "requests": raw_ids, "scheduled": scheduled, "calls": 0, "items": 0,
                 "failed": 0, "features": {}, "prepared_keys": [], "encoded": [], "ordered": [],
                 "cursor": 0, "groups_begun": False, "next_forward": 0}
        token = _batch.set(batch)
        start = time.monotonic_ns() if config["mode"] == "on" else None
        work_id = f"{os.getpid()}-{next(_work_ids)}"
        emit("encoder_worker_started", work_id=work_id, batch_id=batch_id,
             request_ids=[canonical(value) for value in raw_ids])
        status = "failed"
        try:
            result = function(self, scheduler_output, *args, **kwargs)
            if any(scientific(value) for value in raw_ids):
                expected = {(raw, index) for raw, indices in scheduled.items() for index in indices}
                if (batch["failed"] or len(batch["encoded"]) != len(expected) or set(batch["encoded"]) != expected
                        or batch["cursor"] != len(expected)):
                    fail("actual_forward_exactly_once_item_contract", raw_request_ids=raw_ids)
            status = "completed"
            return result
        finally:
            span = {"start_ns": start, "end_ns": time.monotonic_ns()} if start is not None else {}
            emit("worker_span" if start is not None else "worker_complete", work_id=work_id,
                 batch_id=batch_id, resource_id=f"encoder-worker:{config['instance']}:{os.getpid()}", capacity=1,
                 request_ids=[canonical(value) for value in raw_ids], raw_request_ids=raw_ids,
                 successful_forward_calls=batch["calls"], successful_forward_items=batch["items"],
                 failed_forward_calls=batch["failed"], auxiliary_work_calls=0, status=status, **span)
            _batch.reset(token)
    return wrapped


def cache_event(event, mm_hash, filename=None, **extra):
    config = state()
    if config is None:
        return
    fields = {"mm_hash": mm_hash, **extra}
    batch = _batch.get()
    if batch is not None:
        members = [member for member in batch["features"].values() if member["mm_hash"] == mm_hash]
        if members:
            fields["members"] = members
            fields["batch_id"] = batch["batch_id"]
            if len(members) == 1:
                fields["request_id"] = members[0]["request_id"]
    if filename:
        path = Path(filename).resolve()
        base = Path(config["cache_dir"]).resolve()
        if not path.is_relative_to(base):
            fail("EC_file_escaped_owned_cache")
        fields["cache_file"] = path.relative_to(base).as_posix()
        stat = path.stat()
        fields.update(embedding_bytes=stat.st_size, inode=stat.st_ino, device=stat.st_dev)
    emit(event, **fields)


def cache_decision(stage, **fields):
    if stage not in ("ec_miss", "ec_hit", "resident") or state() is None:
        return
    raw = fields.get("request")
    emit("cache_decision", stage=stage, request_id=canonical(raw), raw_request_id=raw, image=fields.get("image"))


def placeholder_tokens(item):
    mask = item.is_embed
    if mask is None:
        value = item.length
    else:
        if getattr(getattr(mask, "device", None), "type", None) != "cpu":
            fail("visual_token_mask_not_CPU_metadata")
        value = int(mask.sum().item())
    if type(value) is not int or value <= 0:
        fail("invalid_actual_visual_token_metadata")
    return value


def pd_request_spec(request_id, gate, config):
    prefix = gate["request_prefixes"][str(config["instance"])]
    match = re.fullmatch(re.escape(prefix) + r"([0-9]{6})", request_id or "")
    if match is None or int(match[1]) >= gate["max_requests_per_instance"]:
        fail("PD_request_outside_frozen_generator", request_id=request_id)
    index = int(match[1])
    order = gate["entity_order_by_instance"][str(config["instance"])]
    entity_id = order[index % len(order)]
    seed = gate["seeds"][entity_id]
    body = json.loads(json.dumps(seed["body_template"]))
    items = [item for msg in body["messages"] for item in msg.get("content", []) if isinstance(item, dict) and item.get("type") == "image_embeds"]
    if len(items) != 1:
        fail("PD_template_not_one_metadata_only_image")
    items[0]["uuid"] = hashlib.sha256(("selection_PD:" + request_id).encode()).hexdigest()
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {**seed, "entity_id": entity_id, "request_id": request_id,
            "payload_sha256": hashlib.sha256(payload).hexdigest()}


def bind_pd_hashes(request_id, engine_inputs):
    config = state(); gate = clone_gate(config); spec = _pd_spec.get()
    if spec is None or spec["request_id"] != request_id or not isinstance(engine_inputs, list) or len(engine_inputs) != 1:
        fail("PD_rendered_input_identity", request_id=request_id)
    engine_input = engine_inputs[0]
    hashes = engine_input.get("mm_hashes", {}).get("image", [])
    placeholders = engine_input.get("mm_placeholders", {}).get("image", [])
    if len(hashes) != 1 or len(placeholders) != 1 or placeholder_tokens(placeholders[0]) != spec["actual_visual_tokens"]:
        fail("PD_rendered_hash_or_visual_tokens", request_id=request_id)
    mm_hash = hashes[0]
    if not isinstance(mm_hash, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,192}", mm_hash) is None:
        fail("PD_rendered_hash_format")
    base = Path(config["cache_dir"]).resolve()
    directory = (base / gate["mapping_dir"]).resolve()
    if not directory.is_relative_to(base):
        fail("PD_mapping_directory_escaped")
    directory.mkdir(parents=True, exist_ok=True)
    route = {key: spec[key] for key in ("source_embedding_file", "source_embedding_sha256", "source_embedding_bytes", "actual_visual_tokens", "entity_id", "request_id", "payload_sha256")}
    raw = json.dumps(route, sort_keys=True, separators=(",", ":")).encode()
    path = directory / (mm_hash + ".json")
    try:
        with path.open("xb") as stream:
            stream.write(raw)
    except FileExistsError:
        if path.read_bytes() != raw:
            fail("PD_actual_hash_reused_for_distinct_request", request_id=request_id)
    emit("pd_rendered_hash_binding", request_id=request_id, mm_hash=mm_hash,
         entity_id=spec["entity_id"], actual_visual_tokens=spec["actual_visual_tokens"],
         payload_sha256=spec["payload_sha256"], no_LoRA=True, raw_media_fallback=False)


def clone_gate(config=None):
    config = config or state()
    path = config.get("pd_clone_gate") if config else None
    if not path or not Path(path).exists():
        return None
    gate = json.loads(Path(path).read_bytes())
    if not gate.get("enabled"):
        return None
    if config["role"] != "pd" or not config.get("calibration_only"):
        fail("PD_clone_gate_outside_calibration")
    return gate


@lru_cache
def verified_seed(filename, expected_sha256, expected_bytes):
    path = Path(filename)
    if path.is_symlink() or not path.is_file() or path.stat().st_size != expected_bytes:
        raise RuntimeError("PD_seed_file_identity")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_sha256:
        raise RuntimeError("PD_seed_file_SHA_mismatch")
    return path.stat()


def ensure_pd_clone(mm_hash, filename):
    config = state()
    gate = clone_gate(config)
    if gate is None:
        return
    base = Path(config["cache_dir"]).resolve()
    mapping_dir = (base / gate["mapping_dir"]).resolve()
    if not mapping_dir.is_relative_to(base) or not isinstance(mm_hash, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,192}", mm_hash) is None:
        fail("PD_actual_hash_mapping_contract")
    route = json.loads((mapping_dir / (mm_hash + ".json")).read_bytes())
    source = (base / route["source_embedding_file"]).resolve()
    target = Path(filename).resolve()
    if not source.is_relative_to(base) or not target.is_relative_to(base) or source == target:
        fail("PD_clone_path_contract")
    original = verified_seed(str(source), route["source_embedding_sha256"], route["source_embedding_bytes"])
    target.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        os.link(source, target)
        created = True
    except FileExistsError:
        pass
    observed = target.stat()
    if (observed.st_dev, observed.st_ino, observed.st_size) != (original.st_dev, original.st_ino, original.st_size):
        fail("PD_clone_existing_file_not_same_verified_inode")
    emit("pd_embedding_clone", mm_hash=mm_hash, cache_file=target.relative_to(base).as_posix(),
         source_embedding_sha256=route["source_embedding_sha256"], source_entity_id=route["entity_id"],
         request_id=route["request_id"], same_verified_inode=True,
         embedding_bytes=observed.st_size, created=created,
         scope="Calibration-only runtime-derived hash; hardlink metadata cost included")


"""Main runtime: only tensor host metadata, no tensor transfer or file hash per request."""

_iv_original_load = _load
@lru_cache
def _load(pid,path,expected,trace_dir):
    config=_iv_original_load(pid,path,expected,trace_dir)
    import sys
    runtime_root=Path(os.environ['IV_TRANSFER_RUNTIME_VLLM']).resolve()
    selected=('vllm.model_executor.models.internvl','vllm.epd_selection','vllm.distributed.ec_transfer.ec_connector.example_connector','vllm.entrypoints.openai.chat_completion.serving')
    modules=[];custom=[]
    for name,module in list(sys.modules.items()):
        file=getattr(module,'__file__',None)
        if not file or not str(file).endswith('.py') or not Path(file).is_file():continue
        if name in selected:
            modules.append({'module':name,'sha256':hashlib.sha256(Path(file).read_bytes()).hexdigest(),'in_task_runtime':Path(file).resolve().is_relative_to(runtime_root)})
        elif name.startswith('transformers_modules.'):
            custom.append({'module':name,'sha256':hashlib.sha256(Path(file).read_bytes()).hexdigest(),'in_owned_modules_cache':Path(file).resolve().is_relative_to(Path(os.environ['HF_MODULES_CACHE']).resolve())})
    _write(config,'internvl_module_resolution',modules=modules,custom_sources=custom,
           scope='Once per process; source hashes are not recomputed per request')
    return config

@lru_cache
def _iv_native_source_sha():
    import sys
    file=getattr(sys.modules.get('vllm.model_executor.models.internvl'),'__file__',None)
    return hashlib.sha256(Path(file).read_bytes()).hexdigest() if file else None

_iv_scheduler_seen=set()
def internvl_resolved_scheduler(worker):
    config=state()
    if config is None or os.getpid() in _iv_scheduler_seen:return
    value=getattr(getattr(worker,'scheduler_config',None),'max_num_seqs',None)
    expected=1 if config['role']=='encoder' else 128
    if type(value) is not int or value!=expected:fail('InternVL_actual_scheduler_max_num_seqs')
    emit('internvl_scheduler_config',resolved_max_num_seqs=value,
         source='Actual GPUWorker.scheduler_config.max_num_seqs; once per worker PID')
    _iv_scheduler_seen.add(os.getpid())

def internvl_PD_request(request,key):
    from internvl_epd_contract import media_items,tile_count
    body=request.model_dump(mode='json') if hasattr(request,'model_dump') else request
    media=media_items(body)
    if len(media)!=1 or media[0].get('type')!='image_embeds':fail('InternVL_PD_received_raw_media',request_id=key)
    t=tile_count(media[0].get('image_embeds'))
    emit('internvl_PD_received_metadata',request_id=key,media_types=['image_embeds'],metadata_tile_count=t,metadata_V=256*t,
         scope='Actual API metadata declaration; actual native placeholder/tensor observations are separate')

def internvl_vision_started(pixel_values):
    config=state()
    if config is None:return
    if config['role']=='pd':
        status_file=Path(config['deployment_root'])/'status.json'
        if status_file.is_file() and json.loads(status_file.read_bytes()).get('execution')=='ready':
            fail('InternVL_PD_vision_after_actual_ready')
    emit('internvl_vision_started',pixel_values_rows=int(pixel_values.shape[0]),**forward_identity())

def internvl_tensor_observed(pixel_values,counts,outputs):
    config=state()
    if config is None:return
    identity=forward_identity();members=identity.get('members') or []
    if not members:
        emit('internvl_unattributed_vision',tile_rows=int(pixel_values.shape[0]),output_shape=list(outputs.shape));return
    if config['role']!='encoder' or len(members)!=1 or len(counts)!=1:fail('InternVL_B1_one_original_image_required')
    # All values below are Tensor.shape host metadata. Do not read a GPU scalar.
    t=int(pixel_values.shape[0]);shape=list(map(int,outputs.shape))
    if shape!=[t,256,4096]:fail('InternVL_actual_tile_embedding_shape')
    from internvl_epd_contract import normalize_observed_forward
    normalized=normalize_observed_forward(forward_id=identity['forward_id'],members=[{k:m[k] for k in ('request_id','image_index','mm_hash')} for m in members],
        tile_counts=[t],pixel_values_flat_rows=t,output_shapes=[[t*256,4096]],placeholder_tokens=[members[0]['actual_visual_tokens']],hidden_size=4096)
    emit('internvl_tensor_observed',**identity,actual_tile_counts=[t],pixel_values_rows=t,raw_embedding_shape=shape,logical_image_count=1,
         normalized=normalized,native_model_source_sha256=_iv_native_source_sha(),
         scope='Actual input/projected tensor shapes and native placeholder metadata; no Tensor.cpu/item/tolist or embedding byte copies')

def internvl_cache_shape(operation,mm_hash,tensor):
    config=state()
    if config is None:return
    shape=list(map(int,tensor.shape));dtype=str(tensor.dtype)
    if len(shape)!=2 or shape[1]!=4096 or shape[0]<=0 or dtype!='torch.bfloat16':fail('InternVL_actual_EC_tensor_shape_dtype')
    batch=_batch.get();members=[]
    if batch is not None:members=[m for m in batch['features'].values() if m['mm_hash']==mm_hash]
    fields={'operation':operation,'mm_hash':mm_hash,'tensor_shape':shape,'dtype':'BF16','members':members,
            'shape_source':'Actual EC tensor metadata, not file header or requested geometry','device_type':str(tensor.device.type)}
    if len(members)==1:fields['request_id']=members[0]['request_id']
    emit('internvl_cache_shape',**fields)
