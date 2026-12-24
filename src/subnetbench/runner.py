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
from .http import AdapterError, Http, ReplayMismatch
from .http import scope as http_scope
from .results import ANSWERED_ERROR_KINDS, ErrorKind, Observation, TargetInfo
from .tasks import MISSING, SuiteKind, Task, TaskSet, load_taskset, score, score_consensus, select

log = logging.getLogger(__name__)

# Backstop on top of the per-request HTTP timeout (which is enforced in
# Http after pacing). Only a misbehaving adapter should ever reach it.
_GUARD_S = 5.0
_NOT_RECORDED = "not in the recording (skipped or dropped when it was recorded)"


class TargetBroken(Exception):
    """An adapter failed on the client side; the target is taken out of the run."""


def _replay_error(suite: str, target: str, exc: ReplayMismatch) -> ConfigError:
    return ConfigError(
        f"suite {suite!r}: the recording does not match this run ({target}: {exc}). "
        "Replay with the config used to record (same suites, targets, repeats and warmup)."
    )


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
    #: True when the run was cancelled (Ctrl-C) before every round finished.
    interrupted: bool = False

    def by_target(self) -> dict[str, list[Observation]]:
        grouped: dict[str, list[Observation]] = {
            t.target_id: [] for t in self.targets if t.status == "ran"
        }
        for o in self.observations:
            grouped.setdefault(o.target_id, []).append(o)
        return grouped


def _target_info(
    adapter: Adapter, kind: SuiteKind, status: str, reason: str | None = None
) -> TargetInfo:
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
        endpoints=adapter.endpoints(kind),
    )


def _failed(
    adapter: Adapter, task: Task, repeat: int, kind: ErrorKind, message: str,
    latency_s: float | None = None,
) -> Observation:  # fmt: skip
    # A documented error answer (e.g. a JSON-RPC error, or an answer without the
    # checked field) means the service is up but gave no correct result:
    # available, quality zero. Anything else is unavailable.
    answered = kind in ANSWERED_ERROR_KINDS
    return Observation(
        target_id=adapter.target_id,
        task_id=task.id,
        repeat=repeat,
        available=answered,
        latency_s=latency_s if answered else None,
        value=None,
        score=0.0 if answered else None,
        cost_usd=0.0 if answered else None,
        error_kind=kind,
        error=message,
    )


async def _attempt(
    adapter: Adapter, kind: SuiteKind, task: Task, repeat: int, guard_s: float
) -> Observation:
    """One attempt. Raises :class:`TargetBroken` for client-side failures."""
    try:
        out = await asyncio.wait_for(adapter.run(kind, task), guard_s)
    except AdapterError as exc:
        return _failed(adapter, task, repeat, exc.kind, exc.message, exc.latency_s)
    except TimeoutError:
        return _failed(
            adapter, task, repeat, ErrorKind.TIMEOUT, f"no answer within {guard_s:.0f} s"
        )
    except (ConfigError, ReplayMismatch):
        raise
    except asyncio.CancelledError as exc:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise  # the run itself is being cancelled (Ctrl-C)
        raise TargetBroken("adapter raised CancelledError") from exc
    except Exception as exc:
        # Not the service's fault (for example a wallet that cannot sign or an
        # adapter bug): never count it against the service.
        raise TargetBroken(f"{type(exc).__name__}: {exc}"[:300]) from exc
    # Keep only the part of the output the expectation looks at.
    value = select(out.value, task.expect.field)
    if value is MISSING:
        return _failed(
            adapter, task, repeat, ErrorKind.MISSING_FIELD,
            f"answer has no field {task.expect.field!r}", out.latency_s,
        )  # fmt: skip
    return Observation(
        target_id=adapter.target_id,
        task_id=task.id,
        repeat=repeat,
        available=True,
        latency_s=out.latency_s,
        value=value,
        score=None,  # filled in by _score_all
        cost_usd=out.cost_usd,
    )


def _score_all(taskset: TaskSet, observations: list[Observation]) -> list[Observation]:
    """Fill in quality scores; consensus tasks are scored per item across targets.

    Stored values are already field-selected, so expectations are applied
    without their ``field``. For consensus, targets that answered without the
    field count in the denominator but cannot vote.
    """
    expects = {t.id: t.expect.model_copy(update={"field": None}) for t in taskset.tasks}
    answered: dict[tuple[str, int], dict[str, Any]] = {}
    for o in observations:
        if o.available and o.error_kind is None:
            answered.setdefault(o.item, {})[o.target_id] = o.value
        elif o.error_kind is ErrorKind.MISSING_FIELD:
            answered.setdefault(o.item, {})[o.target_id] = MISSING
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


def _build_targets(suite: SuiteConfig, taskset: TaskSet, http: Http) -> list[Adapter]:
    adapters: list[Adapter] = []
    seen: set[str] = set()
    for target in suite.targets:
        adapter = build_adapter(target.adapter, target.options, http)
        if taskset.kind not in adapter.kinds:
            raise ConfigError(
                f"suite {suite.name!r}: adapter {adapter.name!r} cannot run "
                f"{taskset.kind!r} tasks (supports {', '.join(sorted(adapter.kinds))})"
            )
        if adapter.target_id in seen:
            raise ConfigError(f"suite {suite.name!r}: duplicate target {adapter.target_id!r}")
        seen.add(adapter.target_id)
        adapters.append(adapter)
    return adapters


def validate_suites(suites: list[SuiteConfig], http: Http) -> None:
    """Check task files, adapter names, options and kinds before any traffic.

    Raises :class:`ConfigError`. Building adapters does no I/O.
    """
    for suite in suites:
        _build_targets(suite, load_taskset(suite.tasks), http)


async def run_suite(
    suite: SuiteConfig,
    settings: RunSettings,
    http: Http,
    progress: Progress | None = None,
) -> SuiteResult:
    taskset = load_taskset(suite.tasks)
    repeats = suite.repeats or settings.repeats
    say = progress or (lambda _msg: None)
    # Backstop per attempt: the HTTP timeout (enforced after pacing) plus the
    # longest pacing wait plus slack. Adapters make one request per attempt.
    guard_s = settings.timeout_s + settings.host_min_interval_s + _GUARD_S

    adapters: list[Adapter] = []
    infos: dict[str, TargetInfo] = {}
    broken: dict[str, str] = {}
    not_recorded: set[str] = set()
    attempted: set[str] = set()

    def scope_of(adapter: Adapter) -> str:
        return f"{suite.name}/{adapter.target_id}"

    def check_unrecorded(adapter: Adapter, exc: ReplayMismatch, first: bool) -> None:
        """Accept a replay miss only for a target the recording has nothing
        for (it was dropped when recorded); anything else means the recording
        and this run have diverged."""
        replayer = http.replayer
        if first and replayer is not None and not replayer.was_recorded(scope_of(adapter), exc.url):
            return
        raise _replay_error(suite.name, adapter.target_id, exc) from exc

    async def prepare(adapter: Adapter) -> None:
        # When replaying, preparation still runs, so the requests it made when
        # recorded are consumed and the facts it gathered (prices) come back.
        # A target skipped when recorded stays skipped with the recorded reason,
        # even where replay cannot reproduce the cause (missing credentials).
        replayer = http.replayer
        recorded_skip = replayer.skip_reason(scope_of(adapter)) if replayer else None
        reason: str | None = None
        try:
            with http_scope(scope_of(adapter)):
                await adapter.prepare(taskset.kind)
        except SkipTarget as exc:
            reason = str(exc)
        except AdapterError as exc:
            reason = f"preparation failed: {exc.message}"
        except ReplayMismatch as exc:
            if recorded_skip is None:
                check_unrecorded(adapter, exc, first=True)
            reason = _NOT_RECORDED
        except ConfigError:
            raise
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise  # Ctrl-C
            reason = "preparation failed: adapter raised CancelledError"
        except Exception as exc:  # client-side failure, e.g. a wallet that will not load
            log.warning("preparing %s failed", adapter.target_id, exc_info=True)
            reason = f"preparation failed: {type(exc).__name__}: {exc}"[:300]
        if recorded_skip is not None:
            reason = recorded_skip
            assert replayer is not None
            replayer.discard(scope_of(adapter))
        if reason is None:
            adapters.append(adapter)
            infos[adapter.target_id] = _target_info(adapter, taskset.kind, "ran")
            return
        reason = http.scrub(reason)
        infos[adapter.target_id] = _target_info(adapter, taskset.kind, "skipped", reason)
        if http.recorder is not None:
            http.recorder.skipped(scope_of(adapter), reason)
        say(f"  skip {adapter.target_id}: {reason}")

    async def attempt(adapter: Adapter, task: Task, repeat: int) -> Observation | None:
        first = adapter.target_id not in attempted
        attempted.add(adapter.target_id)
        try:
            with http_scope(scope_of(adapter)):
                return await _attempt(adapter, taskset.kind, task, repeat, guard_s)
        except TargetBroken as exc:
            message = http.scrub(str(exc))
            log.warning("target %s taken out of the run: %s", adapter.target_id, message)
            broken[adapter.target_id] = message
            if http.recorder is not None:
                http.recorder.dropped(scope_of(adapter), message)
            say(f"  drop {adapter.target_id}: client-side error: {message}")
            return None
        except ReplayMismatch as exc:
            dropped = http.replayer.drop_reason(scope_of(adapter)) if http.replayer else None
            if dropped is not None:
                # Dropped at this point when recorded (a client-side error
                # that replay cannot reproduce, such as a wallet that could
                # not sign): drop it here too.
                broken[adapter.target_id] = dropped
                say(f"  drop {adapter.target_id}: client-side error: {dropped}")
                return None
            check_unrecorded(adapter, exc, first)
            not_recorded.add(adapter.target_id)
            broken[adapter.target_id] = _NOT_RECORDED
            say(f"  skip {adapter.target_id}: {_NOT_RECORDED}")
            return None

    rng = random.Random(f"{settings.seed}:{suite.name}")
    observations: list[Observation] = []
    targets = _build_targets(suite, taskset, http)
    total = repeats * len(taskset.tasks) * len(targets)
    done = 0
    interrupted = False
    try:
        for adapter in targets:
            await prepare(adapter)
        total = repeats * len(taskset.tasks) * len(adapters)
        for adapter in adapters:
            for _ in range(settings.warmup):
                if adapter.target_id not in broken:
                    warm = await attempt(adapter, taskset.tasks[0], -1)
                    # Warm-up results are not analysed, but a paid warm-up
                    # (a chat completion) still costs money: report it.
                    if warm is not None and warm.cost_usd:
                        spent = adapter.facts.get("warmup_cost_usd", 0.0) + warm.cost_usd
                        adapter.facts["warmup_cost_usd"] = spent
        for repeat in range(repeats):
            for task in taskset.tasks:
                order = adapters[:]
                rng.shuffle(order)  # shuffle all, so dropping a target keeps others' order
                for adapter in order:
                    done += 1
                    if adapter.target_id in broken:
                        continue
                    obs = await attempt(adapter, task, repeat)
                    if obs is not None:
                        observations.append(obs)
            say(f"  {suite.name}: round {repeat + 1}/{repeats} ({done}/{total} attempts)")
    except asyncio.CancelledError:
        # Ctrl-C: keep what was measured. Returning normally ends the
        # cancellation; the caller reports the partial run and exits 130.
        current = asyncio.current_task()
        if current is not None:
            current.uncancel()
        interrupted = True
        say(f"  {suite.name}: interrupted after {done}/{total} attempts")

    # Refresh facts gathered while running (for example prices). A target that
    # failed on the client side is reported as skipped and its data dropped:
    # such failures say nothing about the service.
    for adapter in targets:
        if adapter.target_id not in infos:  # interrupted before its preparation
            interrupted_info = _target_info(adapter, taskset.kind, "skipped", "run interrupted")
            infos[adapter.target_id] = interrupted_info
    for adapter in adapters:
        if adapter.target_id in not_recorded:
            infos[adapter.target_id] = _target_info(adapter, taskset.kind, "skipped", _NOT_RECORDED)
        elif adapter.target_id in broken:
            reason = f"client-side error, target dropped: {broken[adapter.target_id]}"
            infos[adapter.target_id] = _target_info(adapter, taskset.kind, "skipped", reason)
        else:
            infos[adapter.target_id] = _target_info(adapter, taskset.kind, "ran")
    observations = [o for o in observations if o.target_id not in broken]

    return SuiteResult(
        name=suite.name,
        kind=taskset.kind,
        description=taskset.description.strip(),
        repeats=repeats,
        tasks=list(taskset.tasks),
        targets=list(infos.values()),
        observations=_score_all(taskset, observations),
        interrupted=interrupted,
    )
