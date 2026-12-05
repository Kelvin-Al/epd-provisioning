"""ASGI lifecycle/byte counters; does not read, hash, parse or copy request bodies."""
import hashlib
import json
import os
from pathlib import Path
import threading
import time


class Observer:
    def __init__(self, app):
        self.app = app
        self.path = Path(os.environ["EPD_SELECTION_PROXY_CONFIG"])
        raw = self.path.read_bytes()
        self.config = json.loads(raw)
        self.config_sha = hashlib.sha256(raw).hexdigest()
        if self.config_sha != os.environ["EPD_SELECTION_PROXY_CONFIG_SHA256"]:
            raise RuntimeError("Proxy observer config identity mismatch")
        self.fd = os.open(os.environ["EPD_SELECTION_PROXY_LOG"], os.O_APPEND | os.O_WRONLY | os.O_CREAT, 0o600)
        self.emit("proxy_runtime_ready", observer_source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())

    def emit(self, event, **fields):
        row = {"schema": "epd-selection-proxy-v1", "event": event, "time_ns": time.monotonic_ns(),
               "pid": os.getpid(), "tid": threading.get_native_id(), "config_id": self.config["config_id"],
               "deployment_id": self.config["deployment_id"], "config_sha256": self.config_sha, **fields}
        payload = (json.dumps(row, separators=(",", ":")) + "\n").encode()
        if os.write(self.fd, payload) != len(payload):
            raise RuntimeError("Partial proxy counter write")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") != "/v1/chat/completions":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        request_id = headers.get(b"x-request-id", b"").decode("ascii", errors="strict")
        expected = headers.get(b"content-length")
        declared_bytes = int(expected) if expected is not None else None
        received, sent, status = 0, 0, None
        self.emit("proxy_started", request_id=request_id, declared_body_bytes=declared_bytes)
        async def counted_receive():
            nonlocal received
            item = await receive()
            if item["type"] == "http.request":
                received += len(item.get("body", b""))
            return item
        async def counted_send(item):
            nonlocal sent, status
            if item["type"] == "http.response.start":
                status = item["status"]
            if item["type"] == "http.response.body":
                sent += len(item.get("body", b""))
            return await send(item)
        outcome = "failed_or_cancelled"
        try:
            result = await self.app(scope, counted_receive, counted_send)
            outcome = "returned"
            return result
        finally:
            self.emit("proxy_finished", request_id=request_id, received_body_bytes=received,
                      response_body_bytes=sent, http_status=status, status=outcome)


def attach(app):
    app.add_middleware(Observer)
