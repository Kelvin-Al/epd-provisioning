"""Audit the actual EPD scheduler/visual-forward event schema independently."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from audit_evidence import check, digest, verdict


def client_request_id(raw, requests):
    """Match the inspected proxy/API construction, never arbitrary substrings."""
    if not isinstance(raw, str):
        return None
    if raw in requests:
        return raw
    match = re.fullmatch(r"chatcmpl-(.+):[0-9]+:[0-9a-f]{6}(?:-[0-9a-f]{8})?", raw)
    candidate = match.group(1) if match else None
    return candidate if candidate in requests else None


def audit_cache(paths, requests, terminal_rows, start_ns, end_ns, primary_begin_ns, primary_end_ns):
    checks = []
    first_decisions = {}
    forwards = []
    malformed = unknown = 0
    sources = {}
    for index, path in enumerate(paths):
        sources[f"cache-events-{index + 1}"] = digest(path)
        with Path(path).open(encoding="utf-8-sig") as handle:
            for raw in handle:
                try:
                    event = json.loads(raw)
                    stamp, stage = event["time_ns"], event["stage"]
                    if type(stamp) is not int or stamp < 0:
                        raise ValueError
                    if not start_ns <= stamp <= end_ns:
                        continue
                    if stage == "visual_forward":
                        items = event["items"]
                        if type(items) is not int or items < 0:
                            raise ValueError
                        forwards.append((stamp, items))
                    elif stage in {"ec_hit", "ec_miss", "resident"}:
                        request, image = event["request"], event["image"]
                        if not isinstance(request, str) or type(image) is not int or image < 0:
                            raise ValueError
                        client = client_request_id(request, requests)
                        if client is None:
                            unknown += 1
                            continue
                        key = (request, image)
                        if key not in first_decisions or stamp < first_decisions[key]["time_ns"]:
                            first_decisions[key] = {"time_ns": stamp, "stage": stage, "client": client}
                    else:
                        raise ValueError
                except (KeyError, ValueError, TypeError):
                    malformed += 1
    check(checks, "server_cache_event_schema", "FAIL" if malformed else "PASS", "Actual stage/time_ns/request/image/items records are parsed; no raw identifiers are copied.", malformed_records=malformed)
    check(checks, "server_cache_request_mapping", "PASS" if unknown == 0 else "INCONCLUSIVE", "The inspected mapping anchors chatcmpl-<client ID>:<image index>:<6hex> with the optional engine -8hex suffix and must resolve to a frozen client ID.", unmapped_in_wave_decisions=unknown)
    by_client = defaultdict(list)
    for decision in first_decisions.values():
        by_client[decision["client"]].append(decision)
    totals = Counter(row["stage"] for row in first_decisions.values())
    primary_time = Counter(row["stage"] for row in first_decisions.values() if primary_begin_ns <= row["time_ns"] < primary_end_ns)
    primary_cohort = Counter(row["stage"] for row in first_decisions.values() if requests[row["client"]]["in_primary"])
    successes = [request_id for request_id, row in terminal_rows.items() if row.get("status") == "success"]
    missing_images = extra_images = 0
    for request_id in successes:
        expected = len(requests[request_id]["image_sha256"])
        observed = len(by_client[request_id])
        missing_images += max(0, expected - observed)
        extra_images += max(0, observed - expected)
    check(checks, "server_cache_success_coverage", "PASS" if successes and not missing_images and not extra_images else "INCONCLUSIVE", "Each successful request needs one initial encoder decision per frozen image; missing evidence is never upgraded to a cold result.", successful_requests=len(successes), missing_success_image_decisions=missing_images, extra_success_image_decisions=extra_images)
    first_hits = totals["ec_hit"] + totals["resident"]
    check(checks, "cold_first_decisions", "FAIL" if first_hits else "PASS" if first_decisions else "INCONCLUSIVE", "Only the first decision for each engine request/image determines cross-request reuse; later resident use within the same request is not misclassified.", ec_hits=totals["ec_hit"], resident_hits=totals["resident"], ec_misses=totals["ec_miss"])
    forward_items = sum(items for _, items in forwards)
    successful_image_count = sum(len(requests[request_id]["image_sha256"]) for request_id in successes)
    dispatched = [request_id for request_id, row in terminal_rows.items() if type(row.get("actual_dispatch_mono_ns")) is int]
    dispatched_images = sum(len(requests[request_id]["image_sha256"]) for request_id in dispatched)
    dispatched_coverage = all(len(by_client[request_id]) == len(requests[request_id]["image_sha256"]) for request_id in dispatched)
    aggregate_complete = bool(dispatched) and dispatched_coverage and not unknown and not first_hits and totals["ec_miss"] == forward_items == dispatched_images
    check(checks, "visual_work_aggregate", "PASS" if aggregate_complete else "INCONCLUSIVE", "Visual-forward events contain only aggregate items. Complete dispatched-cohort first-miss/item totals can reconcile independently of later PD failures, but cannot claim a per-request forward binding.", forward_calls=len(forwards), forwarded_items=forward_items, successful_frozen_images=successful_image_count, dispatched_frozen_images=dispatched_images, dispatched_image_decisions_complete=dispatched_coverage, first_image_decisions=len(first_decisions))
    return {"audit_verdict": verdict(checks), "checks": checks, "source_sha256": sources,
            "full_wave_first_decisions": dict(totals), "primary_time_window_first_decisions": dict(primary_time),
            "primary_arrival_cohort_first_decisions": dict(primary_cohort),
            "full_wave_visual_forward_calls": len(forwards), "full_wave_visual_items": forward_items,
            "primary_time_window_visual_forward_calls": sum(primary_begin_ns <= stamp < primary_end_ns for stamp, _ in forwards),
            "primary_time_window_visual_items": sum(items for stamp, items in forwards if primary_begin_ns <= stamp < primary_end_ns),
            "limitation": "Visual-forward events have no request ID. Their counts are aggregate evidence only; queueing/unfinished requests can prevent exact full-wave reconciliation."}
