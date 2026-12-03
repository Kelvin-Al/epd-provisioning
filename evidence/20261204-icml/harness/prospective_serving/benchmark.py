"""Freeze paired arrival schedules, then replay them as open-loop SSE requests."""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import random
import signal
import time

import aiohttp
from PIL import Image, __version__ as PILLOW_VERSION

AUTHORIZED_END = datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc)
DISPATCH_END = datetime(2026, 12, 4, 3, 45, tzinfo=timezone.utc)


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def load_rows(path):
    text = path.read_text(encoding="utf-8")
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and any(key in value for key in ("entity_id", "request_id", "prompt")):
        return [value]
    for key in ("requests", "samples", "cohort"):
        if key in value:
            return value[key]
    raise ValueError("Expected a JSON list or JSONL cohort")


def image_bytes(path, encoding):
    original = path.read_bytes()
    if encoding == "jpeg":
        with Image.open(io.BytesIO(original)) as image:
            buffer = io.BytesIO()
            image.convert("RGB").save(buffer, format="JPEG")
            payload = buffer.getvalue()
        return payload, "image/jpeg", sha(original)
    with Image.open(io.BytesIO(original)) as image:
        mime = Image.MIME.get(image.format)
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        raise ValueError("Unsupported preserved image format")
    return original, mime, sha(original)


def make_payload(entity, image_root, generation):
    import base64

    content = [{"type": "text", "text": entity["prompt"]}]
    for image in entity["images"]:
        path = (image_root / image["path"]).resolve()
        if not path.is_relative_to(image_root.resolve()):
            raise ValueError("Image path leaves the declared image root")
        data, mime, source_hash = image_bytes(path, entity["image_encoding"])
        if source_hash != image["source_sha256"] or sha(data) != image["sha256"]:
            raise ValueError("Image bytes changed after freeze")
        content.append({"type": "image_url", "image_url": {"url": "data:" + mime + ";base64," + base64.b64encode(data).decode()}})
    return encoded({**generation, "messages": [{"role": "user", "content": content}]})


def freeze(args):
    image_root = args.image_root.resolve()
    source = load_rows(args.cohort)
    if len(source) != args.expected_cohort:
        raise ValueError("Cohort count differs from the declared expected count")
    generation = {"model": args.model, "max_tokens": args.max_tokens, "ignore_eos": True,
                  "temperature": 0, "seed": args.generation_seed, "stream": True,
                  "stream_options": {"include_usage": True}}
    args.output.mkdir(parents=True, exist_ok=False)
    entities = []
    for index, row in enumerate(source):
        prompt = row.get("prompt", row.get("question"))
        files = row.get("image_files", row.get("images", [row.get("image_path")]))
        if not isinstance(prompt, str) or not files or any(not isinstance(x, str) for x in files):
            raise ValueError("Cohort requires prompt and image_files strings")
        images = []
        for reference in files:
            path = Path(reference)
            if not path.is_absolute():
                path = image_root / path
            path = path.resolve()
            if not path.is_relative_to(image_root):
                raise ValueError("Image path leaves the declared image root")
            data, mime, original_hash = image_bytes(path, args.image_encoding)
            images.append({"path": path.relative_to(image_root).as_posix(), "source_sha256": original_hash,
                           "sha256": sha(data), "byte_count": len(data), "mime": mime})
        entity = {"entity_id": f"entity-{index:04d}", "prompt": prompt, "prompt_sha256": sha(prompt.encode()),
                  "images": images, "image_encoding": args.image_encoding}
        entity["payload_sha256"] = sha(make_payload(entity, image_root, generation))
        entities.append(entity)
    entity_bytes = b"".join(encoded(row) + b"\n" for row in entities)
    (args.output / "entities.jsonl").write_bytes(entity_bytes)
    for seed in args.seeds:
        arrivals = random.Random(seed)
        order = random.Random(seed ^ 0x5EED)
        offsets = []
        current = 0.0
        while True:
            current += arrivals.expovariate(args.rate)
            if current >= args.duration:
                break
            offsets.append(current)
        indices = []
        while len(indices) < len(offsets):
            cycle = list(range(len(entities)))
            order.shuffle(cycle)
            indices.extend(cycle)
        requests = []
        for i, offset in enumerate(offsets):
            entity = entities[indices[i]]
            requests.append({"request_id": f"epd-{seed}-{i:06d}", "entity_id": entity["entity_id"],
                             "planned_offset_s": offset, "in_primary": args.trim <= offset < args.duration - args.trim,
                             "prompt_sha256": entity["prompt_sha256"], "image_sha256": [im["sha256"] for im in entity["images"]],
                             "payload_sha256": entity["payload_sha256"]})
        directory = args.output / f"seed-{seed}"
        directory.mkdir()
        schedule = b"".join(encoded(row) + b"\n" for row in requests)
        (directory / "requests.jsonl").write_bytes(schedule)
        manifest = {"schema_version": 1, "status": "frozen_before_serving", "seed": seed,
                    "rate_rps": args.rate, "duration_s": args.duration, "primary_start_s": args.trim,
                    "primary_end_s": args.duration - args.trim, "request_count": len(requests),
                    "cohort_count": len(entities), "cohort_source_sha256": sha(args.cohort.read_bytes()),
                    "entities_file": "../entities.jsonl", "entities_sha256": sha(entity_bytes),
                    "requests_file": "requests.jsonl", "request_schedule_sha256": sha(schedule),
                    "generation": generation, "model_revision": args.model_revision,
                    "runtime_revision": args.runtime_revision, "image_encoding": args.image_encoding,
                    "software": {"python": platform.python_version(), "pillow": PILLOW_VERSION},
                    "arrival_rng": "random.Random(seed).expovariate(rate)",
                    "cohort_order_rng": "independent Random(seed xor 0x5EED), reshuffle each cycle",
                    "reference_slo": {"ttft_ms": 2000, "tpot_ms": 50, "meaning": "operational reference, not a performance or quality victory gate"}}
        manifest_bytes = encoded(manifest) + b"\n"
        (directory / "manifest.json").write_bytes(manifest_bytes)
        (directory / "manifest.sha256").write_text(sha(manifest_bytes) + "\n")
    return {"status": "frozen_before_serving", "cohort_count": len(entities), "seeds": args.seeds}


class Journal:
    def __init__(self, path):
        self.stream = path.open("x", encoding="utf-8", newline="\n")
        self.terminals = {}

    def write(self, event):
        if event["event"] in ("result", "not_dispatched"):
            if event["request_id"] in self.terminals:
                return
            self.terminals[event["request_id"]] = event
        self.stream.write(encoded(event).decode() + "\n")

    def flush(self):
        self.stream.flush()
        os.fsync(self.stream.fileno())

    async def flush_loop(self):
        while True:
            await asyncio.sleep(.5)
            self.flush()


def terminal(request, status, error=None, **fields):
    return {"event": "not_dispatched" if status == "not_dispatched" else "result", **request,
            "status": status, "error": error, "planned_dispatch_mono_ns": None,
            "actual_dispatch_mono_ns": None, "first_token_mono_ns": None, "last_token_mono_ns": None,
            "done_mono_ns": None, "ttft_ms": None, "tpot_ms": None, "e2e_ms": None,
            "input_tokens": None, "output_tokens": None, "finish_reason": None, "http_status": None,
            "text_sha256": None, **fields}


async def send_one(session, endpoint, request, payload, journal, start_ns, timeout_s, retain_text, cutoff_ns):
    planned_ns = start_ns + round(request["planned_offset_s"] * 1e9)
    actual_payload_hash = sha(payload)
    actual = time.monotonic_ns()
    if actual >= cutoff_ns:
        journal.write(terminal(request, "not_dispatched", "dispatch_cutoff_reached",
                               planned_dispatch_mono_ns=planned_ns))
        return
    state = {"planned_dispatch_mono_ns": planned_ns, "actual_dispatch_mono_ns": actual,
             "first_token_mono_ns": None, "last_token_mono_ns": None, "finish_reason": None,
             "input_tokens": None, "output_tokens": None, "http_status": None}
    journal.write({"event": "dispatch", **request, **state, "executed_payload_sha256": actual_payload_hash})
    text = []
    done_marker = False

    def consume(data):
        nonlocal done_marker
        if data == "[DONE]":
            done_marker = True
            return
        value = json.loads(data)
        usage = value.get("usage")
        if usage:
            state["input_tokens"] = usage.get("prompt_tokens")
            state["output_tokens"] = usage.get("completion_tokens")
        for choice in value.get("choices", []):
            if choice.get("finish_reason") is not None:
                state["finish_reason"] = choice["finish_reason"]
            delta = choice.get("delta", {}).get("content")
            if isinstance(delta, str) and delta:
                now = time.monotonic_ns()
                if state["first_token_mono_ns"] is None:
                    state["first_token_mono_ns"] = now
                    journal.write({"event": "first_token", "request_id": request["request_id"], "first_token_mono_ns": now})
                state["last_token_mono_ns"] = now
                text.append(delta)

    status, error = "failed", None
    try:
        async with session.post(endpoint, data=payload, headers={"Content-Type": "application/json", "X-Request-Id": request["request_id"]},
                                timeout=aiohttp.ClientTimeout(total=timeout_s)) as response:
            state["http_status"] = response.status
            if response.status != 200:
                error = "http_non_200"
            else:
                data_lines = []
                async for line in response.content:
                    line = line.decode("utf-8").rstrip("\r\n")
                    if not line:
                        if data_lines:
                            consume("\n".join(data_lines))
                            data_lines = []
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip(" "))
                if data_lines:
                    consume("\n".join(data_lines))
                if done_marker and state["finish_reason"] in ("stop", "length"):
                    status = "success"
                elif done_marker and state["finish_reason"] is not None:
                    error = "invalid_finish_reason"
                else:
                    error = "incomplete_sse_protocol"
    except asyncio.CancelledError:
        status, error = "unfinished", "drain_or_authorization_deadline"
    except asyncio.TimeoutError:
        status, error = "timeout", "request_timeout"
    except (ValueError, UnicodeError):
        error = "invalid_sse_data"
    except aiohttp.ClientError:
        error = "transport_failure"
    except Exception:
        error = "unexpected_client_error"
    completed = time.monotonic_ns()
    generated = "".join(text)
    first = state["first_token_mono_ns"]
    count = state["output_tokens"]
    record = terminal(request, status, error, **state, done_mono_ns=completed,
                      ttft_ms=(first - actual) / 1e6 if first else None,
                      tpot_ms=(completed - first) / 1e6 / (count - 1) if first and isinstance(count, int) and count > 1 else None,
                      e2e_ms=(completed - actual) / 1e6, text_sha256=sha(generated.encode()),
                      sse_done_marker=done_marker, usage_known=type(count) is int and count >= 0 and type(state["input_tokens"]) is int and state["input_tokens"] >= 0)
    if retain_text:
        record["generated_text"] = generated
    journal.write(record)


def parse_utc(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("A UTC deadline must contain a timezone")
    return result.astimezone(timezone.utc)


async def replay(args):
    raw_manifest = args.manifest.read_bytes()
    manifest = json.loads(raw_manifest)
    expected = (args.manifest.parent / "manifest.sha256").read_text().strip()
    if sha(raw_manifest) != expected:
        raise ValueError("Manifest checksum mismatch")
    entities_path = args.manifest.parent / manifest["entities_file"]
    schedule_path = args.manifest.parent / manifest["requests_file"]
    if sha(entities_path.read_bytes()) != manifest["entities_sha256"] or sha(schedule_path.read_bytes()) != manifest["request_schedule_sha256"]:
        raise ValueError("Frozen entities or schedule changed")
    entities = {row["entity_id"]: row for row in load_rows(entities_path)}
    requests = load_rows(schedule_path)
    if len(requests) != manifest["request_count"] or len({r["request_id"] for r in requests}) != len(requests):
        raise ValueError("Invalid request count or duplicate stable IDs")
    # Complete preparation before the measurement clock starts.
    payloads = {key: make_payload(entity, args.image_root, manifest["generation"]) for key, entity in entities.items()}
    if any(sha(payloads[r["entity_id"]]) != r["payload_sha256"] for r in requests):
        raise ValueError("Payload differs from frozen body hash")
    deadline = parse_utc(args.deadline_utc)
    dispatch_cutoff = parse_utc(args.dispatch_cutoff_utc)
    if deadline > AUTHORIZED_END or dispatch_cutoff > DISPATCH_END or dispatch_cutoff > deadline:
        raise ValueError("Requested time limit exceeds the authorized campaign boundary")
    args.output.mkdir(parents=True, exist_ok=False)
    journal = Journal(args.output / "events.jsonl")
    flush_task = asyncio.create_task(journal.flush_loop())
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    registered = []
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
            registered.append(sig)
        except (NotImplementedError, RuntimeError):
            pass
    start_ns = time.monotonic_ns()
    start_utc = datetime.now(timezone.utc)
    deadline_ns = start_ns + max(0, round((deadline - start_utc).total_seconds() * 1e9))
    cutoff_ns = min(deadline_ns, start_ns + max(0, round((dispatch_cutoff - start_utc).total_seconds() * 1e9)), start_ns + round(manifest["duration_s"] * 1e9))
    tasks = {}
    run_config = {"schema_version": 1, "arm_label": args.arm_label, "manifest_sha256": sha(raw_manifest),
                  "request_schedule_sha256": manifest["request_schedule_sha256"], "start_mono_ns": start_ns,
                  "start_utc": start_utc.isoformat(), "deadline_utc": deadline.isoformat(), "dispatch_cutoff_utc": dispatch_cutoff.isoformat(),
                  "deadline_mono_ns": deadline_ns, "cutoff_mono_ns": cutoff_ns, "request_timeout_s": args.request_timeout,
                  "drain_limit_s": min(args.drain_seconds, 180), "software": {"python": platform.python_version(), "aiohttp": aiohttp.__version__}}
    (args.output / "run-config.json").write_bytes(encoded(run_config) + b"\n")
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0), trust_env=False) as session:
            for request in requests:
                due = start_ns + round(request["planned_offset_s"] * 1e9)
                if due >= cutoff_ns or time.monotonic_ns() >= cutoff_ns or stop.is_set():
                    break
                remaining = (due - time.monotonic_ns()) / 1e9
                if remaining > 0:
                    try:
                        await asyncio.wait_for(stop.wait(), remaining)
                        break
                    except asyncio.TimeoutError:
                        pass
                if time.monotonic_ns() >= cutoff_ns or stop.is_set():
                    break
                tasks[request["request_id"]] = asyncio.create_task(send_one(session, args.endpoint, request, payloads[request["entity_id"]], journal, start_ns, args.request_timeout, args.retain_text, cutoff_ns))
            # Wait to the planned end even if the final Poisson arrival was earlier.
            end_wait = max(0, (cutoff_ns - time.monotonic_ns()) / 1e9)
            if end_wait and not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), end_wait)
                except asyncio.TimeoutError:
                    pass
            drain_until_ns = min(deadline_ns, time.monotonic_ns() + round(min(args.drain_seconds, 180) * 1e9))
            if tasks and not stop.is_set():
                await asyncio.wait(tasks.values(), timeout=max(0, (drain_until_ns - time.monotonic_ns()) / 1e9))
            for task in tasks.values():
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)
    finally:
        for task in tasks.values():
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks.values(), return_exceptions=True)
        for request in requests:
            if request["request_id"] not in journal.terminals:
                dispatched = request["request_id"] in tasks
                journal.write(terminal(request, "unfinished" if dispatched else "not_dispatched", "interrupted_or_time_boundary",
                                       planned_dispatch_mono_ns=start_ns + round(request["planned_offset_s"] * 1e9)))
        flush_task.cancel()
        await asyncio.gather(flush_task, return_exceptions=True)
        journal.flush()
        journal.stream.close()
        for sig in registered:
            loop.remove_signal_handler(sig)
    end_ns = time.monotonic_ns()
    records = list(journal.terminals.values())
    primary = [r for r in records if r["in_primary"]]
    span = manifest["primary_end_s"] - manifest["primary_start_s"]
    completed_in_window = [r for r in records if r["status"] == "success" and r["done_mono_ns"] is not None
                           and manifest["primary_start_s"] <= (r["done_mono_ns"] - start_ns) / 1e9 < manifest["primary_end_s"]]
    compliant = lambda r: r["status"] == "success" and r.get("usage_known") is True and r["ttft_ms"] is not None and r["tpot_ms"] is not None and r["ttft_ms"] <= 2000 and r["tpot_ms"] <= 50
    observed_full = (end_ns - start_ns) / 1e9 >= manifest["primary_end_s"]
    dispatched_full = cutoff_ns >= start_ns + round(manifest["primary_end_s"] * 1e9) and all(r["actual_dispatch_mono_ns"] is not None for r in primary)
    summary = {**run_config, "end_mono_ns": end_ns, "measurement_start_mono_ns": start_ns + round(manifest["primary_start_s"] * 1e9),
               "measurement_end_mono_ns": start_ns + round(manifest["primary_end_s"] * 1e9),
               "measurement_window_fully_observed": observed_full and dispatched_full,
               "observation_reached_measurement_end": observed_full, "primary_arrivals_fully_dispatched": dispatched_full,
               "terminal_request_count": len(records),
               "status_counts": dict(Counter(r["status"] for r in records)), "primary_arrival_count": len(primary),
               "primary_arrival_status_counts": dict(Counter(r["status"] for r in primary)),
               "primary_arrival_slo_violations": sum(not compliant(r) for r in primary),
               "primary_arrival_slo_violation_fraction": sum(not compliant(r) for r in primary) / len(primary) if primary else None,
               "completion_window_count": len(completed_in_window),
               "completion_window_throughput_rps": len(completed_in_window) / span if observed_full else None,
               "primary_arrival_completed_per_window_second": sum(r["status"] == "success" for r in primary) / span,
               "reference_slo": manifest["reference_slo"], "events_sha256": sha((args.output / "events.jsonl").read_bytes())}
    (args.output / "summary.json").write_bytes(encoded(summary) + b"\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("freeze")
    p.add_argument("--cohort", type=Path, required=True)
    p.add_argument("--image-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--image-encoding", choices=("preserve", "jpeg"), required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--model-revision", required=True)
    p.add_argument("--runtime-revision", required=True)
    p.add_argument("--expected-cohort", type=int, default=720)
    p.add_argument("--rate", type=float, default=24.95)
    p.add_argument("--duration", type=float, default=480)
    p.add_argument("--trim", type=float, default=60)
    p.add_argument("--max-tokens", type=int, default=64)
    p.add_argument("--generation-seed", type=int, default=0)
    p.add_argument("--seeds", type=int, nargs="+", default=list(range(4120401, 4120407)))
    p = commands.add_parser("run")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--image-root", type=Path, required=True)
    p.add_argument("--endpoint", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--arm-label", required=True)
    p.add_argument("--deadline-utc", required=True)
    p.add_argument("--dispatch-cutoff-utc", required=True)
    p.add_argument("--request-timeout", type=float, default=180)
    p.add_argument("--drain-seconds", type=float, default=180)
    p.add_argument("--retain-text", action="store_true")
    args = parser.parse_args()
    if args.command == "freeze":
        if args.rate <= 0 or args.duration <= 2 * args.trim or args.trim < 0:
            parser.error("Invalid rate, duration, or primary-window trim")
        result = freeze(args)
    else:
        if args.request_timeout <= 0 or args.drain_seconds < 0:
            parser.error("Invalid timeout or drain")
        result = asyncio.run(replay(args))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
