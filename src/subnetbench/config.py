"""Typed benchmark configuration, loaded from TOML and validated with pydantic."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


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
    min_pairs: int = Field(10, ge=2)
    min_latency_effect_ms: float = Field(
        10.0,
        ge=0,
        description="Latency differences smaller than this count as ties, even if significant.",
    )
    bootstrap_resamples: int = Field(2000, ge=100, le=100_000)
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

    @field_validator("netuids")
    @classmethod
    def _valid_netuids(cls, v: list[int]) -> list[int]:
        if any(n < 0 or n > 65535 for n in v):
            raise ValueError("netuids must be between 0 and 65535")
        return sorted(set(v))


class BenchConfig(_Strict):
    run: RunSettings = Field(default_factory=RunSettings)
    suites: list[SuiteConfig] = Field(default_factory=list)
    metagraph: MetagraphConfig = Field(default_factory=MetagraphConfig)
    output_dir: Path = Path("reports/latest")
    mode: Literal["bench", "metagraph-only"] = "bench"

    @model_validator(mode="after")
    def _unique_suites(self) -> BenchConfig:
        names = [s.name for s in self.suites]
        if len(names) != len(set(names)):
            raise ValueError("suite names must be unique")
        if self.mode == "bench" and not self.suites and not self.metagraph.enabled:
            raise ValueError("nothing to do: no suites and metagraph disabled")
        return self


def _resolve(base: Path, p: Path) -> Path:
    return p if p.is_absolute() else (base / p).resolve()


def load_config(path: Path) -> BenchConfig:
    """Load and validate a config file. Relative paths resolve against its folder."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(
            f"config file not found: {path} (run from the repository root or pass --config)"
        ) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    raw.setdefault("suites", raw.pop("suite", []))
    try:
        cfg = BenchConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    base = path.parent.resolve()
    suites = [s.model_copy(update={"tasks": _resolve(base, s.tasks)}) for s in cfg.suites]
    return cfg.model_copy(update={"suites": suites, "output_dir": _resolve(base, cfg.output_dir)})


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
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key and value and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
