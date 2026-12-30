"""The adapter contract.

An adapter wraps one subnet's service (or one non-subnet baseline). It is
constructed from validated options, optionally prepares itself (fetching
prices, checking credentials), and then runs tasks of the suite kinds it
supports. One file per subnet lives next to this module; see docs/ADAPTERS.md.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ..http import Http
from ..tasks import SuiteKind, Task


class SkipTarget(Exception):
    """The target cannot run this suite; it is reported as skipped with the reason."""


class MissingCredentials(SkipTarget):
    """The adapter needs a key or wallet that is not configured."""


class NoOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class AdapterOutput:
    """Successful (or answered-with-error) result of one task."""

    value: Any
    latency_s: float
    cost_usd: float | None = 0.0


@dataclass
class Adapter(ABC):
    """Base class. Subclasses set the class variables and implement :meth:`run`."""

    #: Registry key used in config files, e.g. ``"sn19_blockmachine"``.
    name: ClassVar[str]
    #: Subnet id, or ``None`` for a non-subnet baseline.
    netuid: ClassVar[int | None]
    #: Human readable service name.
    service: ClassVar[str]
    #: Suite kinds this adapter can run.
    kinds: ClassVar[frozenset[SuiteKind]]
    #: Pydantic model for this adapter's ``options`` table.
    Options: ClassVar[type[BaseModel]] = NoOptions
    #: True for an adapter that serves any subnet named in its options (its
    #: class-level ``netuid`` is then ``None``; see :meth:`specialise`).
    generic: ClassVar[bool] = False

    options: BaseModel
    http: Http
    #: Facts gathered while running (for example published prices), for reports.
    facts: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def specialise(cls, options: BaseModel) -> type[Adapter]:
        """The class to instantiate for these options. A generic adapter returns
        a subclass whose ``netuid`` and ``service`` come from its options."""
        return cls

    @property
    def variant(self) -> str | None:
        """Short variant tag (region, node, model) when one subnet has several targets."""
        return None

    @property
    def target_id(self) -> str:
        base = self.name.replace("_", "-")
        return f"{base}.{self.variant}" if self.variant else base

    @property
    def label(self) -> str:
        prefix = f"SN{self.netuid} " if self.netuid is not None else ""
        suffix = f" ({self.variant})" if self.variant else ""
        return f"{prefix}{self.service}{suffix}"

    @property
    def description(self) -> str:
        return (self.__doc__ or "").strip().split("\n\n")[0].replace("\n", " ")

    @property
    def pricing_note(self) -> str:
        return ""

    def endpoints(self, kind: SuiteKind) -> tuple[tuple[str, str], ...]:
        """The service operations this target calls for a suite kind, as
        ``(method, url)``. Each run checks them against the chain's services
        registry (see :mod:`subnetbench.registry`). Helper reads such as a
        pricing page or the services document itself are not listed."""
        return ()

    async def prepare(self, kind: SuiteKind) -> None:  # noqa: B027 - optional hook
        """Called once before a suite. Raise :class:`MissingCredentials` to skip."""

    @abstractmethod
    async def run(self, kind: SuiteKind, task: Task) -> AdapterOutput:
        """Run one task. Raise :class:`subnetbench.http.AdapterError` on failure."""
