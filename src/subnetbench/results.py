"""Plain data types shared by the runner, the analysis and the reports."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from enum import StrEnum
from typing import Any


class ErrorKind(StrEnum):
    """Why an attempt did not produce a usable response."""

    TIMEOUT = "timeout"
    TRANSPORT = "transport"  # DNS, TLS, connection reset, proxy refusal
    RATE_LIMITED = "rate_limited"  # HTTP 429
    HTTP_4XX = "http_4xx"
    HTTP_5XX = "http_5xx"
    INVALID_RESPONSE = "invalid_response"  # not JSON, wrong envelope
    PROTOCOL_ERROR = "protocol_error"  # well-formed error answer (e.g. JSON-RPC error)
    MISSING_FIELD = "missing_field"  # answered, but without the field the task checks


# Error kinds where the service still answered in its documented format. Such
# attempts count as *available* but score zero quality.
ANSWERED_ERROR_KINDS = frozenset({ErrorKind.PROTOCOL_ERROR, ErrorKind.MISSING_FIELD})


#: Longest JSON text kept for an observed value in reports.
MAX_VALUE_CHARS = 2000


def _bounded(value: Any) -> Any:
    """The value itself, or a truncated JSON preview when it is very large."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= MAX_VALUE_CHARS:
        return value
    return {"truncated": True, "chars": len(text), "preview": text[:MAX_VALUE_CHARS]}


@dataclass(frozen=True)
class Observation:
    """One attempt of one task (one repeat) against one target."""

    target_id: str
    task_id: str
    repeat: int
    available: bool
    latency_s: float | None
    value: Any  # value extracted for scoring (JSON-serialisable), None on failure
    score: float | None  # quality in [0, 1]; None when not scorable
    cost_usd: float | None  # $0 free tier, list-price estimate, or None if unknown
    error_kind: ErrorKind | None = None
    error: str | None = None

    @property
    def item(self) -> tuple[str, int]:
        """Pairing key: the same task in the same repeat round."""
        return (self.task_id, self.repeat)

    def to_dict(self) -> dict[str, Any]:
        # Shallow on purpose: ``value`` is already plain JSON data, and a deep
        # copy (dataclasses.asdict) recurses through it.
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        data["value"] = _bounded(self.value)
        data["error_kind"] = self.error_kind.value if self.error_kind else None
        return data


@dataclass(frozen=True)
class TargetInfo:
    """Static description of a benchmark target, for reports."""

    target_id: str
    adapter: str
    netuid: int | None  # None for non-subnet baselines
    label: str
    description: str
    pricing_note: str
    status: str  # "ran" or "skipped"
    skip_reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    #: Service operations the target calls, as (method, url).
    endpoints: tuple[tuple[str, str], ...] = ()
