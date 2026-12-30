"""Any subnet's open GET endpoint, configured without writing an adapter.

Subnets publish their operations on chain; ``subnetbench services N --open``
lists them and ``subnetbench services N --toml`` turns the open GET ones into
a ready-to-run config. This adapter benchmarks one such URL: availability
and latency of the call; any well-formed JSON answer counts as conforming,
because a generic target knows no schema (write a real adapter for shape
checks, docs/ADAPTERS.md). Every run then checks the URL against the subnet's on-chain
registry like any other target, so an endpoint that the subnet stops
publishing is flagged.

Only ``GET`` is supported, on purpose: a generic target must never change
state on a service. Redirects are not followed (see :mod:`subnetbench.http`).
"""

from __future__ import annotations

from typing import Any, ClassVar
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..registry import slug
from ..tasks import SuiteKind, Task
from .base import Adapter, AdapterOutput


class OpenEndpointOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    netuid: int = Field(ge=0, le=65535, description="Subnet that publishes the endpoint.")
    url: str = Field(min_length=1, max_length=500, description="https URL called with GET.")
    service: str = Field(
        "", max_length=60, description="Name shown in reports (default: the URL's host)."
    )
    variant: str = Field(
        "",
        max_length=40,
        pattern=r"^$|^[a-z0-9][a-z0-9-]*$",
        description="Short tag that tells targets apart (default: from the URL path).",
    )

    @field_validator("url")
    @classmethod
    def _https_url(cls, v: str) -> str:
        try:
            parts = urlsplit(v)
            _ = parts.port  # raises for a non-numeric or out-of-range port
        except ValueError as exc:
            raise ValueError(f"invalid URL: {exc}") from exc
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("url must be an https:// URL with a host")
        if parts.username or parts.password:
            raise ValueError("url must not carry a user name or password")
        if "{" in v or "}" in v:
            raise ValueError("url is a path template; fill in its {parameters}")
        return v

    @field_validator("service")
    @classmethod
    def _printable(cls, v: str) -> str:
        if any(not ch.isprintable() for ch in v):
            raise ValueError("service must be printable text")
        return v.strip()


class OpenEndpoint(Adapter):
    """Any subnet's open GET endpoint, from config (no adapter code)."""

    name: ClassVar[str] = "open_endpoint"
    netuid: ClassVar[int | None] = None
    service: ClassVar[str] = "open endpoint"
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"catalog"})
    Options: ClassVar[type[BaseModel]] = OpenEndpointOptions
    generic: ClassVar[bool] = True

    @classmethod
    def specialise(cls, options: BaseModel) -> type[Adapter]:
        assert isinstance(options, OpenEndpointOptions)
        host = urlsplit(options.url).hostname or "endpoint"
        attrs = {"netuid": options.netuid, "service": options.service or host}
        return type(f"OpenEndpointSN{options.netuid}", (cls,), attrs)

    @property
    def _opts(self) -> OpenEndpointOptions:
        assert isinstance(self.options, OpenEndpointOptions)
        return self.options

    @property
    def variant(self) -> str | None:
        if self._opts.variant:
            return self._opts.variant
        return slug(urlsplit(self._opts.url).path) or "root"

    @property
    def target_id(self) -> str:
        # The netuid is part of the id: two subnets may publish the same path.
        return f"open-endpoint.sn{self._opts.netuid}.{self.variant}"

    @property
    def description(self) -> str:
        return f"Open GET {self._opts.url}, configured without an adapter."

    def endpoints(self, kind: SuiteKind) -> tuple[tuple[str, str], ...]:
        return (("GET", self._opts.url),)

    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        payload, latency = await self.http.get_json(self._opts.url)
        summary: dict[str, Any] = {"conforms": True, "type": _json_type(payload)}
        if isinstance(payload, list | dict):
            summary["size"] = len(payload)
        return AdapterOutput(summary, latency, 0.0)


def _json_type(value: Any) -> str:
    """JSON type name of a parsed value. Any well-formed JSON answer conforms:
    the generic adapter knows no schema, so shape checks need a real adapter."""
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "null"


ADAPTER = OpenEndpoint
