"""Runs suites: schedules attempts, collects observations and scores them.

Scheduling: for each repeat round, for each task in file order, every target
is called once, sequentially, in a freshly shuffled (seeded) order. Running
targets one after another avoids them competing for the local network, and
shuffling removes systematic order effects. All targets in one round see the
same task at nearly the same time, which is what makes the paired tests
meaningful.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from .adapters import Adapter, SkipTarget, build_adapter
from .config import ConfigError, RunSettings, SuiteConfig
from .http import AdapterError, Http
from .results import ANSWERED_ERROR_KINDS, ErrorKind, Observation, TargetInfo
from .tasks import MISSING, SuiteKind, Task, TaskSet, load_taskset, score, score_consensus, select

log = logging.getLogger(__name__)

# Grace period on top of the HTTP timeout before an attempt is abandoned.
_GUARD_S = 5.0

Progress = Callable[[str], None]


@dataclass
class SuiteResult:
    name: str
    kind: SuiteKind
    description: str
    repeats: int
    tasks: list[Task]
    targets: list[TargetInfo]
    observations: list[Observation] = field(default_factory=list)

    def by_target(self) -> dict[str, list[Observation]]:
        grouped: dict[str, list[Observation]] = {
            t.target_id: [] for t in self.targets if t.status == "ran"
        }
        for o in self.observations:
            grouped.setdefault(o.target_id, []).append(o)
        return grouped


def _target_info(adapter: Adapter, status: str, reason: str | None = None) -> TargetInfo:
    return TargetInfo(
        target_id=adapter.target_id,
        adapter=adapter.name,
        netuid=adapter.netuid,
        label=adapter.label,
        description=adapter.description,
        pricing_note=adapter.pricing_note,
        status=status,
        skip_reason=reason,
        extra=dict(adapter.facts),
    )


async def _attempt(
    adapter: Adapter, kind: SuiteKind, task: Task, repeat: int, timeout_s: float
) -> Observation:
    try:
        out = await asyncio.wait_for(adapter.run(kind, task), timeout_s + _GUARD_S)
    except AdapterError as exc:
        # A documented error answer (e.g. JSON-RPC error) means the service is
        # up but gave no correct result: available, quality zero.
        answered = exc.kind in ANSWERED_ERROR_KINDS
        return Observation(
            target_id=adapter.target_id,
            task_id=task.id,
            repeat=repeat,
            available=answered,
            latency_s=exc.latency_s if answered else None,
            value=None,
            score=0.0 if answered else None,
            cost_usd=0.0 if answered else None,
            error_kind=exc.kind,
            error=exc.message,
        )
    except TimeoutError:
        return Observation(
            target_id=adapter.target_id,
            task_id=task.id,
            repeat=repeat,
            available=False,
            latency_s=None,
            value=None,
            score=None,
            cost_usd=None,
            error_kind=ErrorKind.TIMEOUT,
            error=f"no answer within {timeout_s + _GUARD_S:.0f} s",
        )
    # Keep only the part of the output the expectation looks at.
    value = select(out.value, task.expect.field)
    return Observation(
        target_id=adapter.target_id,
        task_id=task.id,
        repeat=repeat,
        available=True,
        latency_s=out.latency_s,
        value=None if value is MISSING else value,
        score=None,  # filled in by _score_all
        cost_usd=out.cost_usd,
    )


def _score_all(taskset: TaskSet, observations: list[Observation]) -> list[Observation]:
    """Fill in quality scores; consensus tasks are scored per item across targets.

    Stored values are already field-selected, so expectations are applied
    without their ``field``.
    """
    expects = {t.id: t.expect.model_copy(update={"field": None}) for t in taskset.tasks}
    answered: dict[tuple[str, int], dict[str, Any]] = {}
    for o in observations:
        if o.available and o.error_kind is None:
            answered.setdefault(o.item, {})[o.target_id] = o.value
    consensus = {
        item: score_consensus(expects[item[0]], outputs)
        for item, outputs in answered.items()
        if expects[item[0]].kind == "consensus"
    }
    result: list[Observation] = []
    for o in observations:
        if not o.available or o.error_kind is not None:
            result.append(o)
            continue
        expect = expects[o.task_id]
        if expect.kind == "consensus":
            value = consensus[o.item].get(o.target_id)
        else:
            value = score(expect, o.value)
        result.append(replace(o, score=value))
    return result


async def run_suite(
    suite: SuiteConfig,
    settings: RunSettings,
    http: Http,
    progress: Progress | None = None,
) -> SuiteResult:
    taskset = load_taskset(suite.tasks)
    repeats = suite.repeats or settings.repeats
    say = progress or (lambda _msg: None)

    adapters: list[Adapter] = []
    infos: dict[str, TargetInfo] = {}
    for target in suite.targets:
        adapter = build_adapter(target.adapter, target.options, http)
        if taskset.kind not in adapter.kinds:
            raise ConfigError(
                f"suite {suite.name!r}: adapter {adapter.name!r} cannot run "
                f"{taskset.kind!r} tasks (supports {', '.join(sorted(adapter.kinds))})"
            )
        if adapter.target_id in infos:
            raise ConfigError(f"suite {suite.name!r}: duplicate target {adapter.target_id!r}")
        try:
            await adapter.prepare(taskset.kind)
        except SkipTarget as exc:
            infos[adapter.target_id] = _target_info(adapter, "skipped", str(exc))
            say(f"  skip {adapter.target_id}: {exc}")
            continue
        except AdapterError as exc:
            infos[adapter.target_id] = _target_info(
                adapter, "skipped", f"preparation failed: {exc.message}"
            )
            say(f"  skip {adapter.target_id}: preparation failed: {exc.message}")
            continue
        adapters.append(adapter)
        infos[adapter.target_id] = _target_info(adapter, "ran")

    rng = random.Random(f"{settings.seed}:{suite.name}")
    for adapter in adapters:
        for _ in range(settings.warmup):
            await _attempt(adapter, taskset.kind, taskset.tasks[0], -1, settings.timeout_s)

    observations: list[Observation] = []
    total = repeats * len(taskset.tasks) * len(adapters)
    done = 0
    for repeat in range(repeats):
        for task in taskset.tasks:
            order = adapters[:]
            rng.shuffle(order)
            for adapter in order:
                observations.append(
                    await _attempt(adapter, taskset.kind, task, repeat, settings.timeout_s)
                )
                done += 1
        say(f"  {suite.name}: round {repeat + 1}/{repeats} ({done}/{total} attempts)")

    # Refresh facts gathered while running (for example prices).
    for adapter in adapters:
        infos[adapter.target_id] = _target_info(adapter, "ran")

    return SuiteResult(
        name=suite.name,
        kind=taskset.kind,
        description=taskset.description.strip(),
        repeats=repeats,
        tasks=list(taskset.tasks),
        targets=list(infos.values()),
        observations=_score_all(taskset, observations),
    )
