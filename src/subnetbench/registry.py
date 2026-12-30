"""The chain's services registry: what each subnet publishes, and whether a
benchmarked endpoint is one of those published operations.

Subnet owners and validators publish a services document on chain (see
https://bittensor.com/docs/guides/services). The official SDK reads it with
``bittensor.services.discover``, which also loads each document's OpenAPI
specs and classifies every operation as ``open`` (no wallet), ``optional``
(signed only for a paid tier) or ``hotkey`` (signed by a gamma-funded hotkey).

subnetbench uses this in two ways:

* ``subnetbench services NETUID ...`` lists the published operations, so a
  developer can see what a subnet offers and what is callable without paying.
* Every run checks each target's endpoints against the registry and reports,
  per endpoint, whether it is a published operation, its auth class, and
  whether the subnet owner or a validator published it. An adapter whose URL
  has drifted from what the subnet publishes shows up as "not published".

Reads are free and unsigned. Third-party documents are untrusted: the SDK
bounds their size and only follows public https URLs; text taken from them
is shortened and stripped of control characters here.
"""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

#: Whole-registry deadline. One subnet's documents and specs normally load
#: in a few seconds; this only stops a hung read from blocking the report.
READ_TIMEOUT_S = 120.0
_MAX_TEXT = 200

Auth = Literal["open", "optional", "hotkey"]
Status = Literal["published", "not_published", "unknown"]


@dataclass(frozen=True)
class PublishedOperation:
    """One operation of a service published on chain."""

    netuid: int
    publisher: str  # hotkey ss58 of the publisher
    owner: bool  # published by the subnet owner (else by a validator)
    document_url: str
    operation_id: str
    method: str
    url: str  # server URL joined with the path template, e.g. https://x/v1/models/{model}
    auth: str  # "open", "optional" or "hotkey", as the SDK classifies it
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RegistryFailure:
    """A subnet, or one published service, whose registry entry could not be read."""

    netuid: int
    error: str
    document_url: str | None = None


@dataclass(frozen=True)
class EndpointCheck:
    """A target's endpoint compared with what its subnet publishes."""

    suite: str
    target_id: str
    netuid: int
    method: str
    url: str
    status: Status
    operation_id: str | None = None
    auth: str | None = None
    owner: bool | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean(text: Any, limit: int = _MAX_TEXT) -> str:
    """Untrusted text, as one short printable line."""
    if not isinstance(text, str):
        return ""
    flat = "".join(" " if unicodedata.category(ch).startswith(("C", "Z")) else ch for ch in text)
    return " ".join(flat.split())[:limit]


def join_url(server: str, path: str) -> str:
    """``server`` and ``path`` as one URL with exactly one slash between them."""
    return server.rstrip("/") + "/" + path.lstrip("/") if path.strip("/") else server.rstrip("/")


def normalise(url: str) -> tuple[str, str, str] | None:
    """(scheme, lower-case host with explicit non-default port, path without a
    trailing slash), or None for a URL that cannot be compared. Query and
    fragment are ignored: operations are identified by method, host and path."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        return None
    default = 443 if scheme == "https" else 80
    if port is not None and port != default:
        host = f"{host}:{port}"
    return scheme, host, parts.path.rstrip("/")


def _path_pattern(template: str) -> re.Pattern[str]:
    """Regex for an OpenAPI path template: ``{name}`` matches one path segment."""
    pieces = re.split(r"(\{[^/{}]+\})", template)
    regex = "".join(
        "[^/]+" if p.startswith("{") and p.endswith("}") else re.escape(p) for p in pieces
    )
    return re.compile(f"^{regex}$")


def find_operation(
    method: str, url: str, operations: Iterable[PublishedOperation]
) -> PublishedOperation | None:
    """The published operation a request to ``url`` with ``method`` calls, if any.

    An exact path beats a templated one; among equals, the subnet owner's
    service beats a validator's, then the first in registry order.
    """
    wanted = normalise(url)
    if wanted is None:
        return None
    best: tuple[int, PublishedOperation] | None = None
    for op in operations:
        if op.method.upper() != method.upper():
            continue
        published = normalise(op.url)
        if published is None or published[:2] != wanted[:2]:
            continue
        if published[2] == wanted[2]:
            rank = 0 if op.owner else 1
        elif "{" in published[2] and _path_pattern(published[2]).match(wanted[2]):
            rank = 2 if op.owner else 3
        else:
            continue
        if best is None or rank < best[0]:
            best = (rank, op)
    return best[1] if best else None


def check_endpoints(
    targets: Iterable[tuple[str, str, int, Sequence[tuple[str, str]]]],
    published: Mapping[int, Sequence[PublishedOperation]],
    unreadable: Mapping[int, str],
) -> list[EndpointCheck]:
    """Compare ``(suite, target_id, netuid, [(method, url), ...])`` with the registry.

    ``published`` holds the operations read per netuid; ``unreadable`` the
    netuids whose registry could not be read at all, with the reason.
    """
    checks: list[EndpointCheck] = []
    seen: set[tuple[str, str, str, str]] = set()
    for suite, target_id, netuid, endpoints in targets:
        for method, url in endpoints:
            verb = method.upper()
            key = (suite, target_id, verb, url)
            if key in seen:
                continue
            seen.add(key)
            status: Status
            op: PublishedOperation | None = None
            note = ""
            ops = published.get(netuid, ())
            if netuid in unreadable:
                status, note = "unknown", unreadable[netuid]
            elif (op := find_operation(verb, url, ops)) is not None:
                status = "published"
            else:
                status = "not_published"
                note = (
                    f"not among the {len(ops)} operation(s) SN{netuid} publishes"
                    if ops
                    else f"SN{netuid} publishes no service on chain"
                )
            checks.append(
                EndpointCheck(
                    suite=suite,
                    target_id=target_id,
                    netuid=netuid,
                    method=verb,
                    url=url,
                    status=status,
                    operation_id=op.operation_id if op else None,
                    auth=op.auth if op else None,
                    owner=op.owner if op else None,
                    note=note,
                )
            )
    return checks


#: ``(client, netuid) -> list of bittensor.services.Published``; replaceable in tests.
Discover = Callable[[Any, int], Awaitable[Sequence[Any]]]


def operations_of(published: Sequence[Any], netuid: int) -> tuple[
    list[PublishedOperation], list[RegistryFailure]
]:  # fmt: skip
    """Flatten SDK ``Published`` entries into operations, and failures for
    services that could not be read or offer nothing."""
    ops: list[PublishedOperation] = []
    failures: list[RegistryFailure] = []
    for entry in published:
        document_url = _clean(getattr(entry, "url", ""), 300)
        service = getattr(entry, "service", None)
        problem = _clean(getattr(entry, "problem", ""))
        if service is None:
            failures.append(RegistryFailure(netuid, problem or "unreadable", document_url))
            continue
        operations = getattr(service, "operations", None) or {}
        for op_id, op in operations.items():
            auth = getattr(op, "auth", "")
            ops.append(
                PublishedOperation(
                    netuid=netuid,
                    publisher=_clean(getattr(entry, "hotkey", ""), 64),
                    owner=bool(getattr(entry, "owner", False)),
                    document_url=document_url,
                    operation_id=_clean(op_id, 120),
                    method=_clean(getattr(op, "method", ""), 10).upper(),
                    url=_clean(join_url(getattr(op, "api_url", ""), getattr(op, "path", "")), 300),
                    auth=auth if auth in ("open", "optional", "hotkey") else _clean(auth, 20),
                    summary=_clean(getattr(op, "summary", "")),
                )
            )
        if problem:
            failures.append(RegistryFailure(netuid, problem, document_url))
    return ops, failures


async def _sdk_discover(client: Any, netuid: int) -> Sequence[Any]:
    import bittensor as bt

    return await bt.services.discover(client, netuid)


async def read_registry(
    netuids: Sequence[int],
    network: str = "finney",
    *,
    progress: Callable[[str], None] | None = None,
    discover: Discover | None = None,
    client: Any = None,
    timeout_s: float = READ_TIMEOUT_S,
) -> tuple[dict[int, list[PublishedOperation]], list[RegistryFailure]]:
    """Read the published services of each netuid. Failures are returned, not raised.

    A netuid that could not be read at all appears in the failures and not
    in the result; one that publishes nothing maps to an empty list.
    """
    say = progress or (lambda _m: None)
    found: dict[int, list[PublishedOperation]] = {}
    failures: list[RegistryFailure] = []
    if not netuids:
        return found, failures
    discover = discover or _sdk_discover

    async def read_all(conn: Any) -> None:
        for netuid in netuids:
            try:
                published = await discover(conn, netuid)
            except Exception as exc:  # SDK and transport errors vary; report them all
                failures.append(RegistryFailure(netuid, _clean(f"{type(exc).__name__}: {exc}")))
                continue
            ops, problems = operations_of(published, netuid)
            found[netuid] = ops
            failures.extend(problems)
            opened = sum(op.auth == "open" for op in ops)
            say(f"  registry SN{netuid}: {len(ops)} published operation(s), {opened} open")

    async def run() -> None:
        if client is not None:
            await read_all(client)
            return
        import bittensor as bt

        async with bt.Client(network) as conn:
            await read_all(conn)

    try:
        await asyncio.wait_for(run(), timeout_s)
    except TimeoutError:
        done = set(found) | {f.netuid for f in failures}
        message = f"no answer within {timeout_s:.0f} s"
        failures.extend(RegistryFailure(n, message) for n in netuids if n not in done)
    except Exception as exc:  # could not connect to the chain at all
        message = _clean(f"could not read the registry: {type(exc).__name__}: {exc}")
        done = set(found) | {f.netuid for f in failures}
        failures.extend(RegistryFailure(n, message) for n in netuids if n not in done)
    return found, failures


def unreadable_netuids(
    netuids: Iterable[int],
    found: Mapping[int, Sequence[PublishedOperation]],
    failures: Iterable[RegistryFailure],
) -> dict[int, str]:
    """Netuids with no registry data at all, with the first reason given."""
    reasons: dict[int, str] = {}
    for f in failures:
        if f.netuid not in found:
            reasons.setdefault(f.netuid, f.error)
    return {n: reasons.get(n, "not read") for n in netuids if n not in found}


_SLUG = re.compile(r"[^a-z0-9]+")


def slug(text: str, limit: int = 40) -> str:
    """Lower-case letters, digits and single hyphens, at most ``limit`` long."""
    return _SLUG.sub("-", text.lower()).strip("-")[:limit].strip("-")


def _toml_string(text: str) -> str:
    """A TOML basic string. JSON escapes are valid TOML escapes once non-ASCII
    text is kept as is (TOML has no surrogate-pair escapes)."""
    return json.dumps(text, ensure_ascii=False)


def open_endpoint_targets(
    found: Mapping[int, Sequence[PublishedOperation]],
) -> list[tuple[PublishedOperation, str]]:
    """The open GET operations without path parameters, each with a unique
    ``open_endpoint`` variant tag. Only ``open`` operations are kept: an
    ``optional`` one may be rate limited or partial without a signature."""
    chosen: list[tuple[PublishedOperation, str]] = []
    seen_urls: set[tuple[int, str]] = set()
    used: set[tuple[int, str]] = set()
    for netuid in sorted(found):
        for op in found[netuid]:
            if op.auth != "open" or op.method != "GET" or "{" in op.url or "}" in op.url:
                continue
            parts = normalise(op.url)
            if parts is None or parts[0] != "https" or (netuid, op.url) in seen_urls:
                continue
            seen_urls.add((netuid, op.url))
            base = slug(parts[2], 36) or "root"
            variant, n = base, 2
            while (netuid, variant) in used:
                variant, n = f"{base}-{n}", n + 1
            used.add((netuid, variant))
            chosen.append((op, variant))
    return chosen


def open_endpoint_config(
    found: Mapping[int, Sequence[PublishedOperation]],
    network: str,
    *,
    network_scrubbed: bool,
    command: str,
) -> str | None:
    """A runnable config that benchmarks every open GET operation in ``found``
    with the ``open_endpoint`` adapter, or None when there is none."""
    targets = open_endpoint_targets(found)
    if not targets:
        return None
    netuids = sorted({op.netuid for op, _ in targets})
    lines = [
        f"# Generated by `{command}` from the services registry on {network}.",
        "# Each target is an open GET operation its subnet publishes on chain.",
        "# An operation that needs a query parameter (a hotkey, a model) answers",
        "# HTTP 4xx here: add the parameter to its url or delete the target.",
        "# Delete the targets you do not want, then run, for example:",
        "#   subnetbench run -c THIS_FILE --min-availability 0.95 --fail-on-unpublished",
        'output_dir = "reports/open-endpoints"',
        "",
        "[run]",
        "repeats = 6",
        "warmup = 1",
        "min_pairs = 6",
        "host_min_interval_s = 1.0   # one request per second per host",
        "",
        "[[suite]]",
        'name = "open-endpoints"',
        'tasks = "<bundled>/tasks/service_catalog.toml"',
        "targets = [",
    ]
    for op, variant in targets:
        about = op.operation_id + (f": {op.summary}" if op.summary else "")
        lines.append(f"  # SN{op.netuid} {about}"[:200])
        lines.append(
            f'  {{ adapter = "open_endpoint", options = {{ netuid = {op.netuid}, '
            f"url = {_toml_string(op.url)}, variant = {_toml_string(variant)} }} }},"
        )
    lines += ["]", "", "[metagraph]", "enabled = true"]
    if network_scrubbed:
        lines.append("# Credentials were removed from the network URL; add them back here.")
    lines += [f"network = {_toml_string(network)}", f"netuids = {netuids}", ""]
    return "\n".join(lines)
