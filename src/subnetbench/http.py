"""HTTP plumbing: timing, error classification, recording and replay.

Latency is measured around the full request, including reading the body
(httpx reads it before returning). In replay mode the recorded latency is
reported instead, so a replayed run reproduces the recorded statistics.

Recordings never contain request headers, so API keys and btauth signatures
are not written to disk. Request bodies and response bodies are stored.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from .results import ErrorKind

RECORDING_FILE = "recording.jsonl"
_MAX_ERROR_CHARS = 300


class AdapterError(Exception):
    """An attempt failed in a classified way."""

    def __init__(self, kind: ErrorKind, message: str, latency_s: float | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message[:_MAX_ERROR_CHARS]
        self.latency_s = latency_s


def _request_key(method: str, url: str, body: bytes) -> str:
    digest = hashlib.sha256(body).hexdigest()[:16] if body else "-"
    return f"{method.upper()} {url} {digest}"


class Recorder:
    """Appends every exchange to ``<dir>/recording.jsonl``."""

    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / RECORDING_FILE

    def append(
        self, method: str, url: str, body: bytes, response: httpx.Response, elapsed_s: float
    ) -> None:
        entry = {
            "key": _request_key(method, url, body),
            "method": method,
            "url": url,
            "request_body": body.decode("utf-8", errors="replace") if body else None,
            "status": response.status_code,
            "content_type": response.headers.get("content-type"),
            "body": response.text,
            "elapsed_s": elapsed_s,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")


class Replayer:
    """Serves recorded exchanges in order, per identical request."""

    def __init__(self, source: Path):
        path = source / RECORDING_FILE if source.is_dir() else source
        if not path.is_file():
            raise FileNotFoundError(f"no recording at {path}")
        self.path = path
        self._queues: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    entry = json.loads(line)
                    self._queues[entry["key"]].append(entry)

    def take(self, method: str, url: str, body: bytes) -> tuple[httpx.Response, float]:
        key = _request_key(method, url, body)
        queue = self._queues.get(key)
        if not queue:
            raise httpx.ConnectError(f"replay: no recorded response left for {key}")
        entry = queue.popleft()
        headers = {"content-type": entry["content_type"]} if entry.get("content_type") else {}
        response = httpx.Response(
            status_code=entry["status"],
            headers=headers,
            content=entry["body"].encode("utf-8"),
            request=httpx.Request(method, url, content=body),
        )
        return response, float(entry["elapsed_s"])


@dataclass(frozen=True)
class TimedResponse:
    response: httpx.Response
    latency_s: float


class HostPacer:
    """Keeps at least ``interval_s`` between request starts to the same host."""

    def __init__(self, interval_s: float, *, enabled: bool = True):
        self._interval = interval_s
        self._enabled = enabled and interval_s > 0
        self._last: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def wait(self, url: str) -> None:
        if not self._enabled:
            return
        host = urlsplit(url).netloc
        async with self._locks[host]:
            now = time.monotonic()
            delay = self._last.get(host, -1e9) + self._interval - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._last[host] = time.monotonic()


class Http:
    """Shared client used by adapters: pacing, timing, recording and errors."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        pacer: HostPacer,
        *,
        recorder: Recorder | None = None,
        replayer: Replayer | None = None,
    ):
        if recorder is not None and replayer is not None:
            raise ValueError("record and replay are mutually exclusive")
        self.client = client
        self.pacer = pacer
        self.recorder = recorder
        self.replayer = replayer

    async def _send(
        self, method: str, url: str, body: bytes, headers: dict[str, str]
    ) -> tuple[httpx.Response, float]:
        if self.replayer is not None:
            return self.replayer.take(method, url, body)
        await self.pacer.wait(url)
        start = time.perf_counter()
        response = await self.client.request(method, url, content=body, headers=headers)
        elapsed = time.perf_counter() - start
        if self.recorder is not None:
            self.recorder.append(method, url, body, response, elapsed)
        return response, elapsed

    async def request(
        self,
        method: str,
        url: str,
        *,
        json_body: Any = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> TimedResponse:
        """Send a request; raise :class:`AdapterError` for transport or HTTP errors."""
        if json_body is not None and content is not None:
            raise ValueError("pass json_body or content, not both")
        body = content or b""
        req_headers = dict(headers or {})
        if json_body is not None:
            body = encode_json(json_body)
            req_headers.setdefault("content-type", "application/json")
        try:
            response, latency = await self._send(method.upper(), url, body, req_headers)
        except httpx.TimeoutException as exc:
            raise AdapterError(ErrorKind.TIMEOUT, f"timed out: {exc!s}") from exc
        except httpx.HTTPError as exc:
            raise AdapterError(ErrorKind.TRANSPORT, f"{type(exc).__name__}: {exc!s}") from exc
        status = response.status_code
        if status == 429:
            raise AdapterError(ErrorKind.RATE_LIMITED, "HTTP 429", latency)
        if 400 <= status < 500:
            raise AdapterError(ErrorKind.HTTP_4XX, f"HTTP {status}: {response.text}", latency)
        if status >= 500:
            raise AdapterError(ErrorKind.HTTP_5XX, f"HTTP {status}: {response.text}", latency)
        return TimedResponse(response, latency)

    async def get_json(self, url: str, headers: dict[str, str] | None = None) -> tuple[Any, float]:
        timed = await self.request("GET", url, headers=headers)
        return parse_json(timed), timed.latency_s


def encode_json(value: Any) -> bytes:
    """Compact, deterministic JSON body (stable across record and replay)."""
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")


def parse_json(timed: TimedResponse) -> Any:
    try:
        return timed.response.json()
    except ValueError as exc:
        snippet = timed.response.text[:80].replace("\n", " ")
        raise AdapterError(
            ErrorKind.INVALID_RESPONSE, f"response is not JSON: {snippet!r}", timed.latency_s
        ) from exc


def build_client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
    """Client that honours the usual proxy and CA environment variables."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s),
        headers={"user-agent": user_agent, "accept": "application/json"},
        follow_redirects=False,
    )
