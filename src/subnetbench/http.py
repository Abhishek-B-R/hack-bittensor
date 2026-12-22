"""HTTP plumbing: timing, error classification, recording and replay.

Latency is measured around the full request, including reading the body
(httpx reads it before returning). In replay mode the recorded latency is
reported instead, so a replayed run reproduces the recorded statistics.

Recordings never contain request headers, so API keys and btauth signatures
are not written to disk. Request bodies and response bodies are stored, with
any credential a service echoes back replaced by ``<redacted>`` (see
:meth:`Http.scrub`). Response bodies are capped (``max_response_bytes``), and
JSON is parsed strictly: no NaN or Infinity, bounded nesting.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import contextvars
import hashlib
import json
import math
import time
import zlib
from collections import defaultdict, deque
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus, urlsplit

import httpx

from .results import ErrorKind

RECORDING_FILE = "recording.jsonl"
_MAX_ERROR_CHARS = 300
#: Default cap on a decoded response body. Real responses here are < 1 MB.
DEFAULT_MAX_RESPONSE_BYTES = 8 * 1024 * 1024
#: Deeper JSON than this is rejected; real responses nest < 10 levels.
MAX_JSON_DEPTH = 64
#: Request headers whose values are credentials and must never be stored.
SENSITIVE_HEADERS = frozenset({"authorization", "x-api-key", "api-key", "proxy-authorization"})
_REDACTED = "<redacted>"
_MIN_SECRET_CHARS = 8


class ReplayMismatch(Exception):
    """The recording has no exchange left for a request: it does not match the run.

    Deliberately not an ``httpx.HTTPError``: a replay that diverges from its
    recording is a usage error and must never be reported as a service outage.
    """

    def __init__(self, message: str, url: str):
        super().__init__(message)
        self.url = url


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


#: The suite and target an exchange belongs to ("suite/target-id"), set by
#: the runner around each adapter call. Recordings are keyed by it, so on
#: replay no target can consume another target's exchanges.
_SCOPE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "subnetbench_scope", default=None
)


@contextlib.contextmanager
def scope(name: str) -> Iterator[None]:
    """Attribute the requests made inside the block to ``name``."""
    token = _SCOPE.set(name)
    try:
        yield
    finally:
        _SCOPE.reset(token)


class Recorder:
    """Writes every exchange, including failed ones, to ``<dir>/recording.jsonl``.

    An existing recording in the directory is replaced, never appended to.
    Response bodies are stored as base64 of the raw bytes so replay is
    byte-identical whatever the charset.
    """

    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / RECORDING_FILE
        self.path.write_text("", encoding="utf-8")

    def _write(self, entry: dict[str, Any]) -> None:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def skipped(self, scope_name: str, reason: str) -> None:
        """Record that a target was skipped in preparation (replayed as such)."""
        self._write({"scope": scope_name, "skipped": reason[:_MAX_ERROR_CHARS]})

    def dropped(self, scope_name: str, reason: str) -> None:
        """Record that a target was dropped for a client-side error (replayed as such)."""
        self._write({"scope": scope_name, "dropped": reason[:_MAX_ERROR_CHARS]})

    @staticmethod
    def _base(method: str, url: str, body: bytes, elapsed_s: float) -> dict[str, Any]:
        return {
            "scope": _SCOPE.get(),
            "key": _request_key(method, url, body),
            "method": method,
            "url": url,
            "request_body": body.decode("utf-8", errors="replace") if body else None,
            "elapsed_s": elapsed_s,
        }

    def append(
        self, method: str, url: str, body: bytes, response: httpx.Response, elapsed_s: float
    ) -> None:
        entry = self._base(method, url, body, elapsed_s)
        entry.update(
            status=response.status_code,
            content_type=response.headers.get("content-type"),
            body_b64=base64.b64encode(response.content).decode("ascii"),
        )
        self._write(entry)

    def append_failure(
        self, method: str, url: str, body: bytes, failure: str, message: str, elapsed_s: float
    ) -> None:
        """Record an exchange without a usable response (timeout, transport, rejected)."""
        entry = self._base(method, url, body, elapsed_s)
        entry.update(failure=failure, message=message[:_MAX_ERROR_CHARS])
        self._write(entry)


class Replayer:
    """Serves recorded exchanges in order, per target scope and identical request.

    Recordings made before scopes were recorded (no ``scope`` field) are
    served per identical request only.
    """

    def __init__(self, source: Path):
        path = source / RECORDING_FILE if source.is_dir() else source
        if not path.is_file():
            raise FileNotFoundError(f"no recording at {path}")
        self.path = path
        self._queues: dict[tuple[str | None, str], deque[dict[str, Any]]] = defaultdict(deque)
        self._scopes: set[str] = set()
        self._skipped: dict[str, str] = {}
        self._dropped: dict[str, str] = {}
        with path.open(encoding="utf-8") as fh:
            for number, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                entry = _validated_entry(line, f"{path}:{number}")
                name = entry.get("scope")
                if name is not None:
                    self._scopes.add(name)
                if "skipped" in entry:
                    self._skipped[str(name)] = entry["skipped"]
                elif "dropped" in entry:
                    self._dropped[str(name)] = entry["dropped"]
                else:
                    self._queues[(name, entry["key"])].append(entry)
        self.scoped = bool(self._scopes)

    @property
    def remaining(self) -> int:
        """Recorded exchanges not served (non-zero means the run diverged)."""
        return sum(len(q) for q in self._queues.values())

    def remaining_in(self, suites: Collection[str]) -> int:
        """Unserved exchanges of the given suites (all of them for older recordings)."""
        if not self.scoped:
            return self.remaining
        return sum(
            len(q)
            for (name, _), q in self._queues.items()
            if name is not None and name.split("/", 1)[0] in suites
        )

    def skip_reason(self, scope_name: str) -> str | None:
        """Why the target was skipped in preparation when recorded, if it was."""
        return self._skipped.get(scope_name)

    def drop_reason(self, scope_name: str) -> str | None:
        """Why the target was dropped during attempts when recorded, if it was."""
        return self._dropped.get(scope_name)

    def discard(self, scope_name: str) -> None:
        """Forget a target's unserved exchanges (it is skipped, as when recorded)."""
        for name, key in [k for k in self._queues if k[0] == scope_name]:
            del self._queues[(name, key)]

    def was_recorded(self, scope_name: str, url: str) -> bool:
        """Whether the recording has anything for this target at all."""
        if self.scoped:
            return scope_name in self._scopes
        # Older recording: the best evidence is unused exchanges with the URL.
        return any(q and q[0]["url"] == url for q in self._queues.values())

    def has_pending(self, url: str) -> bool:
        """Whether the current target still has a recorded exchange with ``url``."""
        current = _SCOPE.get() if self.scoped else None
        return any(
            q and name == current and q[0]["url"] == url for (name, _), q in self._queues.items()
        )

    def take(self, method: str, url: str, body: bytes) -> tuple[httpx.Response, float]:
        key = _request_key(method, url, body)
        queue = self._queues.get((_SCOPE.get() if self.scoped else None, key))
        if not queue:
            raise ReplayMismatch(f"no recorded response left for {key}", url)
        entry = queue.popleft()
        elapsed = float(entry["elapsed_s"])
        failure = entry.get("failure")
        if failure == "timeout":
            raise httpx.ReadTimeout(f"replayed timeout: {entry.get('message', '')}")
        if failure in ("rejected", "too_large"):  # "too_large": older recordings
            raise ResponseRejected(str(entry.get("message", "")) or "response rejected")
        if failure is not None:
            raise httpx.ConnectError(f"replayed transport error: {entry.get('message', '')}")
        headers = {"content-type": entry["content_type"]} if entry.get("content_type") else {}
        content = entry["content"]
        response = httpx.Response(
            status_code=entry["status"],
            headers=headers,
            content=content,
            request=httpx.Request(method, url, content=body),
        )
        return response, elapsed


def _validated_entry(line: str, where: str) -> dict[str, Any]:
    """Parse and check one recording line; raise ``ValueError`` naming the line."""
    try:
        entry = json.loads(line, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{where}: not a JSON object: {exc}") from exc
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: not a JSON object")
    if entry.get("scope") is not None and not isinstance(entry["scope"], str):
        raise ValueError(f"{where}: scope must be a string")
    for marker in ("skipped", "dropped"):
        if marker in entry:
            if not isinstance(entry[marker], str) or not isinstance(entry.get("scope"), str):
                raise ValueError(f"{where}: a {marker} marker needs a scope and a reason")
            return entry
    for field in ("key", "method", "url"):
        if not isinstance(entry.get(field), str):
            raise ValueError(f"{where}: missing or invalid {field!r}")
    elapsed = entry.get("elapsed_s")
    if (
        isinstance(elapsed, bool)
        or not isinstance(elapsed, int | float)
        or not math.isfinite(elapsed)
        or elapsed < 0
    ):
        raise ValueError(f"{where}: elapsed_s must be a finite number >= 0")
    failure = entry.get("failure")
    if failure is not None:
        if failure not in ("timeout", "transport", "rejected", "too_large"):
            raise ValueError(f"{where}: unknown failure {failure!r}")
        return entry
    status = entry.get("status")
    if isinstance(status, bool) or not isinstance(status, int) or not 100 <= status <= 599:
        raise ValueError(f"{where}: status must be an HTTP status code")
    if isinstance(entry.get("body_b64"), str):
        try:
            entry["content"] = base64.b64decode(entry["body_b64"], validate=True)
        except binascii.Error as exc:
            raise ValueError(f"{where}: body_b64 is not valid base64") from exc
    elif isinstance(entry.get("body"), str):  # recordings made before raw bodies were stored
        entry["content"] = entry["body"].encode("utf-8")
    else:
        raise ValueError(f"{where}: missing response body")
    if entry.get("content_type") is not None and not isinstance(entry["content_type"], str):
        raise ValueError(f"{where}: content_type must be a string")
    return entry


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
        timeout_s: float | None = None,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
    ):
        if recorder is not None and replayer is not None:
            raise ValueError("record and replay are mutually exclusive")
        self.client = client
        self.pacer = pacer
        #: Total time allowed for one request, measured after pacing.
        self.timeout_s = timeout_s
        self.max_response_bytes = max_response_bytes
        self.recorder = recorder
        self.replayer = replayer
        self._secrets: set[str] = set()
        self._home = str(Path.home())

    def register_secret(self, value: str | None) -> None:
        """Remember a credential so :meth:`scrub` removes it from any stored text.

        The JSON-escaped and URL-encoded forms are remembered too, since a
        service may echo the key back in either.
        """
        if not value or len(value) < _MIN_SECRET_CHARS:
            return
        self._secrets.add(value)
        self._secrets.add(json.dumps(value)[1:-1])
        self._secrets.add(quote(value, safe=""))
        self._secrets.add(quote_plus(value, safe=""))

    def _register_headers(self, headers: dict[str, str]) -> None:
        # Long-lived credentials only. btauth signatures are single-use (nonce
        # bound) and registering one per request would grow without bound.
        for name, value in headers.items():
            if name.lower() in SENSITIVE_HEADERS:
                self.register_secret(value)
                # "Bearer <key>": the bare key is what a service usually echoes.
                _, _, bare = value.partition(" ")
                self.register_secret(bare)

    def scrub(self, text: str) -> str:
        """Remove known credentials and the home directory from text meant for output."""
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, _REDACTED)
        if len(self._home) > 1:
            text = text.replace(self._home, "~")
        return text

    def _scrub_bytes(self, content: bytes) -> bytes:
        for secret in sorted(self._secrets, key=len, reverse=True):
            content = content.replace(secret.encode("utf-8"), _REDACTED.encode("ascii"))
        return content

    async def _fetch(
        self, method: str, url: str, body: bytes, headers: dict[str, str]
    ) -> httpx.Response:
        """Read the response, decoding it here with a hard cap on the decoded size.

        Raw bytes are decompressed with an output limit, so a compression bomb
        cannot allocate more than ``max_response_bytes`` (httpx's own decoders
        have no limit, and stack for ``gzip, gzip``).
        """
        async with self.client.stream(method, url, content=body, headers=headers) as streamed:
            try:
                # Already read by the transport (httpx.MockTransport does this).
                content = streamed.content
            except httpx.ResponseNotRead:
                decoder = _BoundedDecoder(
                    streamed.headers.get("content-encoding", ""), self.max_response_bytes
                )
                async for chunk in streamed.aiter_raw():
                    decoder.feed(chunk)
                content = decoder.finish()
            if len(content) > self.max_response_bytes:
                raise ResponseTooLarge(self.max_response_bytes)
        # Rebuilt from the decoded bytes, like a replayed response, so both
        # paths see identical objects (no content-encoding to apply twice).
        content_type = streamed.headers.get("content-type")
        kept = {"content-type": content_type} if content_type else {}
        return httpx.Response(
            status_code=streamed.status_code,
            headers=kept,
            content=content,
            request=streamed.request,
        )

    async def _send(
        self, method: str, url: str, body: bytes, headers: dict[str, str]
    ) -> tuple[httpx.Response, float]:
        if self.replayer is not None:
            return self.replayer.take(method, url, body)
        await self.pacer.wait(url)
        start = time.perf_counter()
        try:
            call = self._fetch(method, url, body, headers)
            if self.timeout_s is None:
                response = await call
            else:
                try:
                    response = await asyncio.wait_for(call, self.timeout_s)
                except TimeoutError as exc:
                    raise httpx.TimeoutException(
                        f"no complete response within {self.timeout_s:g} s"
                    ) from exc
        except ResponseRejected as exc:
            if self.recorder is not None:
                self.recorder.append_failure(
                    method, url, body, "rejected", str(exc), time.perf_counter() - start
                )
            raise
        except httpx.HTTPError as exc:
            if self.recorder is not None:
                kind = "timeout" if isinstance(exc, httpx.TimeoutException) else "transport"
                self.recorder.append_failure(
                    method, url, body, kind, self.scrub(f"{type(exc).__name__}: {exc}"),
                    time.perf_counter() - start,
                )  # fmt: skip
            raise
        elapsed = time.perf_counter() - start
        if self._secrets:
            response = httpx.Response(
                status_code=response.status_code,
                headers=response.headers,
                content=self._scrub_bytes(response.content),
                request=response.request,
            )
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
        self._register_headers(req_headers)
        try:
            response, latency = await self._send(method.upper(), url, body, req_headers)
        except ResponseRejected as exc:
            raise AdapterError(ErrorKind.INVALID_RESPONSE, str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise AdapterError(ErrorKind.TIMEOUT, self.scrub(f"timed out: {exc!s}")) from exc
        except httpx.HTTPError as exc:
            message = self.scrub(f"{type(exc).__name__}: {exc!s}")
            raise AdapterError(ErrorKind.TRANSPORT, message) from exc
        status = response.status_code
        if status == 429:
            raise AdapterError(ErrorKind.RATE_LIMITED, "HTTP 429", latency)
        if status >= 400:
            kind = ErrorKind.HTTP_4XX if status < 500 else ErrorKind.HTTP_5XX
            text = response.text[:_MAX_ERROR_CHARS]
            raise AdapterError(kind, f"HTTP {status}: {self.scrub(text)}", latency)
        if not 200 <= status < 300:
            # Redirects are not followed; any non-2xx answer is not the service's answer.
            raise AdapterError(ErrorKind.INVALID_RESPONSE, f"unexpected HTTP {status}", latency)
        return TimedResponse(response, latency)

    async def get_json(self, url: str, headers: dict[str, str] | None = None) -> tuple[Any, float]:
        timed = await self.request("GET", url, headers=headers)
        return parse_json(timed), timed.latency_s


def encode_json(value: Any) -> bytes:
    """Compact, deterministic JSON body (stable across record and replay)."""
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")


class ResponseRejected(Exception):
    """The body was not read in full: too large, or in an unsupported encoding."""


class ResponseTooLarge(ResponseRejected):
    def __init__(self, limit: int):
        super().__init__(f"response body larger than {limit} bytes")


#: Content encodings decoded here. The client asks for these only.
ACCEPTED_ENCODINGS = "gzip, deflate"


class _BoundedDecoder:
    """Incremental gzip/deflate/identity decoder that never exceeds ``limit`` bytes."""

    def __init__(self, content_encoding: str, limit: int):
        codings = [c.strip().lower() for c in content_encoding.split(",") if c.strip()]
        codings = [c for c in codings if c != "identity"]
        if len(codings) > 1:
            raise ResponseRejected(f"unsupported stacked content-encoding {content_encoding!r}")
        self._limit = limit
        self._parts: list[bytes] = []
        self._size = 0
        self._zlib: Any = None
        self._head = b""
        self._coding = codings[0] if codings else None
        if self._coding in ("gzip", "x-gzip"):
            self._zlib = zlib.decompressobj(16 + zlib.MAX_WBITS)
        elif self._coding not in (None, "deflate"):
            raise ResponseRejected(f"unsupported content-encoding {content_encoding!r}")

    def _keep(self, data: bytes) -> None:
        self._size += len(data)
        if self._size > self._limit:
            raise ResponseTooLarge(self._limit)
        self._parts.append(data)

    def feed(self, chunk: bytes) -> None:
        if self._coding is None:
            self._keep(chunk)
            return
        if self._zlib is None:  # deflate: zlib-wrapped per RFC, often raw in practice
            self._head += chunk
            if len(self._head) < 2:
                return
            chunk, self._head = self._head, b""
            wrapped = (chunk[0] * 256 + chunk[1]) % 31 == 0 and chunk[0] & 0x0F == 8
            self._zlib = zlib.decompressobj(zlib.MAX_WBITS if wrapped else -zlib.MAX_WBITS)
        pending = chunk
        try:
            while pending:
                self._keep(self._zlib.decompress(pending, self._limit - self._size + 1))
                pending = self._zlib.unconsumed_tail
        except zlib.error as exc:
            raise httpx.DecodingError(f"bad {self._coding} body: {exc}") from exc

    def finish(self) -> bytes:
        if self._head:  # a deflate body shorter than two bytes
            raise httpx.DecodingError(f"bad {self._coding} body: truncated")
        if self._zlib is not None:
            try:
                self._keep(self._zlib.flush(self._limit - self._size + 1))
            except zlib.error as exc:
                raise httpx.DecodingError(f"bad {self._coding} body: {exc}") from exc
        return b"".join(self._parts)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):  # 1e400 parses as inf
        raise ValueError(f"number out of range: {text[:20]}")
    return value


def json_depth_exceeds(value: Any, limit: int) -> bool:
    """True when containers nest deeper than ``limit`` (iterative, no recursion)."""
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if isinstance(item, dict | list):
            if depth > limit:
                return True
            children = item.values() if isinstance(item, dict) else item
            stack.extend((child, depth + 1) for child in children)
    return False


def parse_json(timed: TimedResponse) -> Any:
    """Strict JSON: no NaN/Infinity, nesting at most :data:`MAX_JSON_DEPTH`."""
    try:
        # Bytes, not text: JSON must be UTF-8 (RFC 8259), so bad bytes are invalid.
        value = json.loads(
            timed.response.content, parse_constant=_reject_constant, parse_float=_finite_float
        )
    except (ValueError, RecursionError) as exc:  # RecursionError: absurdly deep nesting
        snippet = timed.response.text[:80].replace("\n", " ")
        raise AdapterError(
            ErrorKind.INVALID_RESPONSE, f"response is not JSON: {snippet!r}", timed.latency_s
        ) from exc
    if json_depth_exceeds(value, MAX_JSON_DEPTH):
        raise AdapterError(
            ErrorKind.INVALID_RESPONSE,
            f"response JSON nests deeper than {MAX_JSON_DEPTH} levels",
            timed.latency_s,
        )
    return value


def build_client(*, timeout_s: float, user_agent: str) -> httpx.AsyncClient:
    """Client that honours the usual proxy and CA environment variables."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s),
        headers={
            "user-agent": user_agent,
            "accept": "application/json",
            "accept-encoding": ACCEPTED_ENCODINGS,
        },
        follow_redirects=False,
    )
