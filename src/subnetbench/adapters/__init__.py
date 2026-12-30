"""Adapter registry.

Built-in adapters are listed in ``_BUILTIN``. Third-party packages can add
adapters through the ``subnetbench.adapters`` entry point group, each entry
pointing at an :class:`Adapter` subclass.
"""

from __future__ import annotations

import importlib
from importlib.metadata import entry_points
from typing import Any

from pydantic import ValidationError

from ..config import ConfigError
from ..http import Http
from .base import Adapter, AdapterOutput, MissingCredentials, SkipTarget

__all__ = [
    "Adapter",
    "AdapterOutput",
    "MissingCredentials",
    "SkipTarget",
    "build_adapter",
    "registry",
]

_BUILTIN = (
    "open_endpoint",
    "opentensor_public",
    "sn19_blockmachine",
    "sn22_desearch",
    "sn23_trishool",
    "sn28_saygm",
    "sn53_engy",
    "sn64_chutes",
    "sn91_ephemeris",
)


def registry() -> dict[str, type[Adapter]]:
    """All available adapter classes keyed by their config name."""
    found: dict[str, type[Adapter]] = {}
    for module_name in _BUILTIN:
        module = importlib.import_module(f"{__name__}.{module_name}")
        cls = module.ADAPTER
        if cls.name in found:
            raise ConfigError(f"adapter name {cls.name!r} is registered twice")
        found[cls.name] = cls
    for ep in entry_points(group="subnetbench.adapters"):
        cls = ep.load()
        if not (isinstance(cls, type) and issubclass(cls, Adapter)):
            raise ConfigError(f"entry point {ep.name!r} is not an Adapter subclass")
        if cls.name in found:
            raise ConfigError(f"adapter name {cls.name!r} is registered twice")
        found[cls.name] = cls
    return found


def build_adapter(name: str, options: dict[str, Any], http: Http) -> Adapter:
    adapters = registry()
    cls = adapters.get(name)
    if cls is None:
        known = ", ".join(sorted(adapters))
        raise ConfigError(f"unknown adapter {name!r}; known adapters: {known}")
    try:
        parsed = cls.Options.model_validate(options)
    except ValidationError as exc:
        raise ConfigError(f"invalid options for adapter {name!r}: {exc}") from exc
    return cls.specialise(parsed)(options=parsed, http=http)
