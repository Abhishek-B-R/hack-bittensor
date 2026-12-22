"""Task sets and quality scoring.

A task set is a TOML file with a ``kind`` (which adapters can run it) and a
list of tasks. Each task has a free-form ``request`` (interpreted by the
adapter) and an ``expect`` block that turns the adapter's output into a
quality score in ``[0, 1]``.
"""

from __future__ import annotations

import re
import tomllib
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .config import ConfigError

SuiteKind = Literal["jsonrpc", "catalog", "chat"]

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


class Expectation(BaseModel):
    """How to score one task.

    * ``equals``: the (optionally ``field``-selected) value equals ``value``.
    * ``matches``: it is a string that fully matches the regex ``value``.
    * ``contains``: it is a string containing ``value``, case-insensitive.
    * ``number``: the first number in the string is within ``tolerance`` of ``value``.
    * ``consensus``: it equals the strict-majority value among all targets
      for the same item (no strict majority means "not scorable").
    * ``conforms``: the adapter's own contract check, read from the boolean
      ``conforms`` key of its output.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["equals", "matches", "contains", "number", "consensus", "conforms"]
    field: str | None = Field(None, description="Dotted path into the output.")
    value: Any = None
    tolerance: float = Field(0.0, ge=0)

    @model_validator(mode="after")
    def _check(self) -> Expectation:
        if self.kind in {"equals", "matches", "contains", "number"} and self.value is None:
            raise ValueError(f"expect.kind={self.kind!r} needs a value")
        if self.kind == "matches":
            try:
                re.compile(str(self.value))
            except re.error as exc:
                raise ValueError(f"invalid regex {self.value!r}: {exc}") from exc
        if self.kind == "number" and not isinstance(self.value, int | float):
            raise ValueError("expect.kind='number' needs a numeric value")
        if self.kind == "conforms" and self.field is not None:
            raise ValueError("expect.kind='conforms' reads the adapter's own flag; drop field")
        return self


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    description: str = ""
    request: dict[str, Any] = Field(default_factory=dict)
    expect: Expectation


class TaskSet(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    kind: SuiteKind
    description: str = ""
    tasks: list[Task] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> TaskSet:
        ids = [t.id for t in self.tasks]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate task ids: {', '.join(dupes)}")
        return self


def load_taskset(path: Path) -> TaskSet:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"task file not found: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    raw.setdefault("tasks", raw.pop("task", []))
    try:
        return TaskSet.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"{path}: {exc}") from exc


MISSING = object()


def select(value: Any, path: str | None) -> Any:
    """Follow a dotted path through dicts (and list indices). Missing gives a sentinel."""
    if path is None:
        return value
    current = value
    for part in path.split("."):
        if isinstance(current, Mapping) and part in current:
            current = current[part]
        elif isinstance(current, Sequence) and not isinstance(current, str) and part.isdigit():
            idx = int(part)
            if idx >= len(current):
                return MISSING
            current = current[idx]
        else:
            return MISSING
    return current


def score(expect: Expectation, output: Any) -> float | None:
    """Score one output. ``consensus`` is handled by :func:`score_consensus`."""
    if expect.kind == "consensus":
        raise ValueError("consensus expectations are scored across targets")
    if expect.kind == "conforms":
        flag = select(output, "conforms")
        return 1.0 if flag is True else 0.0
    value = select(output, expect.field)
    if value is MISSING:
        return 0.0
    if expect.kind == "equals":
        return 1.0 if _hashable(value) == _hashable(expect.value) else 0.0
    if not isinstance(value, str):
        return 0.0
    if expect.kind == "matches":
        return 1.0 if re.fullmatch(str(expect.value), value) else 0.0
    if expect.kind == "contains":
        return 1.0 if str(expect.value).casefold() in value.casefold() else 0.0
    match = _NUMBER.search(value.replace(",", ""))
    if match is None:
        return 0.0
    return 1.0 if abs(float(match.group()) - float(expect.value)) <= expect.tolerance else 0.0


class _Tag:
    """Type tags for :func:`_hashable`; instances never occur in JSON data."""

    __slots__ = ("name",)

    def __init__(self, name: str):
        self.name = name

    def __repr__(self) -> str:
        return f"<{self.name}>"


_BOOL, _OBJECT, _ARRAY = _Tag("bool"), _Tag("object"), _Tag("array")


def _hashable(value: Any) -> Any:
    """Hashable, type-strict form of JSON data.

    ``true`` never equals ``1`` (Python says it does), and an object never
    equals an array of pairs. Integers and floats with the same value are
    equal, as in JSON. Tags are private objects, so data cannot imitate them.
    """
    if isinstance(value, bool):
        return (_BOOL, value)
    if isinstance(value, dict):
        return (_OBJECT, tuple(sorted((str(k), _hashable(v)) for k, v in value.items())))
    if isinstance(value, list | tuple):
        return (_ARRAY, tuple(_hashable(v) for v in value))
    return value


def score_consensus(expect: Expectation, outputs: Mapping[str, Any]) -> dict[str, float | None]:
    """Score each target's output against the strict-majority answer.

    ``outputs`` maps target id to output for targets that answered the item.
    Outputs equal to :data:`MISSING` count in the denominator but cannot vote.
    The majority must be strict and have at least two agreeing targets;
    otherwise every score is ``None`` (the item is not scorable).
    """
    selected = {t: select(v, expect.field) for t, v in outputs.items()}
    present = {t: _hashable(v) for t, v in selected.items() if v is not MISSING}
    if not present:
        return {t: 0.0 for t in outputs}
    (winner, votes), *_ = Counter(present.values()).most_common(1)
    if votes < 2 or votes * 2 <= len(outputs):
        return {t: None for t in outputs}
    return {t: 1.0 if present.get(t, MISSING) == winner else 0.0 for t in outputs}
