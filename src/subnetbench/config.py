"""Typed benchmark configuration, loaded from TOML and validated with pydantic."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

#: Network names bittensor SDK 11 resolves (bittensor/settings.py NETWORKS).
KNOWN_NETWORKS = ("finney", "test", "archive", "devnet", "local")


class ConfigError(ValueError):
    """The configuration file is missing, unreadable or invalid."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RunSettings(_Strict):
    repeats: int = Field(8, ge=1, le=1000, description="Rounds over the task set per suite.")
    warmup: int = Field(1, ge=0, le=10, description="Unrecorded requests per target first.")
    timeout_s: float = Field(20.0, gt=0, le=300)
    seed: int = 7
    alpha: float = Field(0.05, gt=0, lt=1)
    confidence: float = Field(0.95, gt=0, lt=1)
    min_pairs: int = Field(10, ge=2, description="Fewer shared items: pair not tested.")
    min_tasks: int = Field(
        5, ge=2, description="Quality is compared per task; fewer shared tasks: not tested."
    )
    min_latency_effect_ms: float = Field(
        10.0,
        ge=0,
        description="Latency differences smaller than this count as ties, even if significant.",
    )
    bootstrap_resamples: int = Field(2000, ge=100, le=20_000)
    host_min_interval_s: float = Field(
        1.0,
        ge=0,
        le=60,
        description="Minimum gap between requests to one host (public nodes allow ~1 rps).",
    )
    user_agent: str = "subnetbench/0.1 (+https://github.com/Abhishek-B-R/hack-bittensor)"


class TargetConfig(_Strict):
    adapter: str = Field(min_length=1)
    options: dict[str, Any] = Field(default_factory=dict)


class SuiteConfig(_Strict):
    name: str = Field(min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    tasks: Path
    repeats: int | None = Field(None, ge=1, le=1000)
    targets: list[TargetConfig] = Field(min_length=1)


class MetagraphConfig(_Strict):
    enabled: bool = True
    network: str = Field("finney", min_length=1)
    netuids: list[int] = Field(default_factory=list)
    include_benchmarked: bool = Field(
        True, description="Also summarise every netuid that a benchmarked target belongs to."
    )

    @field_validator("network")
    @classmethod
    def _valid_network(cls, v: str) -> str:
        if v in KNOWN_NETWORKS:
            return v
        if v.startswith(("ws://", "wss://")):
            try:
                parts = urlsplit(v)
                _ = parts.port  # raises for a non-numeric or out-of-range port
            except ValueError as exc:
                raise ValueError(f"invalid network URL: {exc}") from exc
            if not parts.hostname:
                raise ValueError("network URL has no host")
            return v
        raise ValueError(
            f"unknown network {v!r}: use one of {', '.join(KNOWN_NETWORKS)} or a ws(s):// URL"
        )

    @field_validator("netuids")
    @classmethod
    def _valid_netuids(cls, v: list[int]) -> list[int]:
        if any(n < 0 or n > 65535 for n in v):
            raise ValueError("netuids must be between 0 and 65535")
        return sorted(set(v))


class RegistryConfig(_Strict):
    enabled: bool = Field(
        True,
        description=(
            "Check every target endpoint against the chain's services registry "
            "(read from the [metagraph] network)."
        ),
    )


class BenchConfig(_Strict):
    run: RunSettings = Field(default_factory=RunSettings)
    suites: list[SuiteConfig] = Field(default_factory=list)
    metagraph: MetagraphConfig = Field(default_factory=MetagraphConfig)
    registry: RegistryConfig = Field(default_factory=RegistryConfig)
    output_dir: Path = Path("reports/latest")
    mode: Literal["bench", "metagraph-only"] = "bench"

    @model_validator(mode="after")
    def _unique_suites(self) -> BenchConfig:
        names = [s.name for s in self.suites]
        if len(names) != len(set(names)):
            raise ValueError("suite names must be unique")
        if self.mode == "bench" and not self.suites and not self.metagraph.enabled:
            raise ValueError("nothing to do: no suites and metagraph disabled")
        if self.mode == "metagraph-only" and not (
            self.metagraph.enabled and self.metagraph.netuids
        ):
            raise ValueError("metagraph-only mode needs [metagraph] enabled with netuids")
        return self


#: Prefix of a task-set path that names a file shipped with the package, e.g.
#: ``tasks = "<bundled>/tasks/service_catalog.toml"``; the same form reports use.
BUNDLED_PREFIX = "<bundled>/"


def _resolve(base: Path, p: Path) -> Path:
    return p if p.is_absolute() else (base / p).resolve()


def _resolve_bundled(text: str, roots: Sequence[Path], where: Path) -> Path:
    rel = PurePosixPath(text.removeprefix(BUNDLED_PREFIX))
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ConfigError(f"{where}: invalid bundled path {text!r}")
    for root in roots:
        candidate = root.joinpath(*rel.parts)
        if candidate.is_file():
            return candidate.resolve()
    raise ConfigError(f"{where}: {text!r} is not a file shipped with subnetbench")


def load_config(path: Path, bundled_roots: Sequence[Path] = ()) -> BenchConfig:
    """Load and validate a config file. Relative paths resolve against its folder;
    a task-set path starting with ``<bundled>/`` resolves against ``bundled_roots``
    (the package's shipped files, then an editable install's checkout)."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(
            f"config file not found: {path} (run from the repository root or pass --config)"
        ) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    if "suite" in raw and "suites" in raw:
        raise ConfigError(f"{path}: use either [[suite]] or [[suites]], not both")
    raw.setdefault("suites", raw.pop("suite", []))
    try:
        cfg = BenchConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    base = path.parent.resolve()
    suites = []
    for s in cfg.suites:
        text = s.tasks.as_posix()
        if text.startswith(BUNDLED_PREFIX):
            tasks = _resolve_bundled(text, bundled_roots, path)
        else:
            tasks = _resolve(base, s.tasks)
        suites.append(s.model_copy(update={"tasks": tasks}))
    return cfg.model_copy(update={"suites": suites, "output_dir": _resolve(base, cfg.output_dir)})


def _dotenv_value(raw: str) -> str:
    """A quoted value is taken verbatim; an unquoted one loses a trailing `` # comment``."""
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        if end != -1:
            return raw[1:end]
    hash_at = raw.find(" #")
    return (raw[:hash_at] if hash_at != -1 else raw).strip()


def load_dotenv(path: Path = Path(".env")) -> list[str]:
    """Read ``KEY=VALUE`` lines into ``os.environ`` without overriding.

    Returns the names that were set. Values are never logged.
    """
    if not path.is_file():
        return []
    loaded: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = _dotenv_value(value.strip())
        # An exported but empty variable counts as unset.
        if key and value and not os.environ.get(key):
            os.environ[key] = value
            loaded.append(key)
    return loaded
