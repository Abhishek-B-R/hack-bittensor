# Writing an adapter

An adapter connects subnetbench to one subnet's service. Rule of thumb: one
file per subnet in `src/subnetbench/adapters/`, named `sn<netuid>_<name>.py`,
ending with `ADAPTER = YourClass`.

## 1. Find what the subnet exposes

Subnet services are published on chain. subnetbench reads them with the
bittensor SDK (`bittensor.services.discover`), no wallet needed:

```bash
subnetbench services 19 64
```

```bash
subnetbench services 64 --open --json
```

Each operation is listed with its `auth`: `open` needs nothing, `optional`
works without credentials on a free tier, `hotkey` needs btauth/1 from a
gamma-funded hotkey. `--open` keeps only what you can call for free. The
same data is available from `btcli service show --netuid 19 --json`, which
also shows the document's pricing and publisher hotkey (the btauth
receiver).

### Maybe you need no adapter

If all you want is availability and latency of an open GET endpoint, skip
the rest of this guide. The built-in `open_endpoint` adapter takes the
subnet and URL from the config:

```toml
[[suite]]
name = "my-subnet"
tasks = "<bundled>/tasks/service_catalog.toml"
targets = [
  { adapter = "open_endpoint", options = { netuid = 91, url = "https://api.cascade.industries/api/v1/pricing" } },
]
```

`subnetbench services 91 --toml` writes exactly this for every open GET
operation the subnet publishes. Options: `netuid` and `url` (https, no
`{template}` parameters, no user name or password) are required; `service`
(report name, default the host) and `variant` (short tag, default from the
path) are optional. Only GET is sent, redirects are not followed, and any
well-formed JSON answer counts as conforming, because a generic target knows
no schema. `<bundled>/` names the task sets shipped with the package, so
the config works after `pipx install` without a clone.

Write a real adapter when you need POST, a response shape check, prices or
a chat suite.

## 2. Pick a base class

| Base | Suite kind | You implement |
| --- | --- | --- |
| `_jsonrpc.JsonRpcAdapter` | `jsonrpc` | `endpoint` |
| `_catalog.CatalogAdapter` | `catalog` | `catalog_url`, `summarise(payload)` |
| `_openai.OpenAIChatAdapter` | `catalog` and `chat` | `catalog_url`, `chat_url`, `parse_prices(payload)`, optionally `api_key_env` |
| `base.Adapter` | anything | `kinds`, `run(kind, task)` |

## 3. Example: a catalog adapter

```python
"""SN99 Example: what the subnet does, and which endpoint is used.

Open: ``GET https://api.example.org/v1/models`` (link the services document).
"""

from __future__ import annotations

from typing import Any, ClassVar

from ..tasks import SuiteKind
from ._catalog import CatalogAdapter


class Example(CatalogAdapter):
    """SN99 Example model catalog."""  # first line shows in `subnetbench adapters`

    name: ClassVar[str] = "sn99_example"        # key used in config files
    netuid: ClassVar[int | None] = 99           # None for non-subnet baselines
    service: ClassVar[str] = "Example"          # label in reports
    kinds: ClassVar[frozenset[SuiteKind]] = frozenset({"catalog"})
    catalog_url: ClassVar[str] = "https://api.example.org/v1/models"

    def summarise(self, payload: Any) -> dict[str, Any]:
        models = payload.get("data", [])
        return {
            "conforms": bool(models) and all(isinstance(m.get("id"), str) for m in models),
            "models": len(models),
        }

    @property
    def pricing_note(self) -> str:
        return "Catalog is free."


ADAPTER = Example
```

Register it by adding `"sn99_example"` to `_BUILTIN` in
`adapters/__init__.py`. A separate package can instead declare an entry
point, with no change here:

```toml
[project.entry-points."subnetbench.adapters"]
sn99_example = "my_package.sn99:Example"
```

Then use it in a config:

```toml
[[suite]]
name = "service-catalog"
tasks = "../tasks/service_catalog.toml"
targets = [{ adapter = "sn99_example" }]
```

## 4. Options and variants

If one subnet has several targets (regions, nodes, models), give the adapter
a pydantic `Options` model and a `variant`. Options are validated when the
config loads, and unknown keys are errors.

```python
class ExampleOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    region: Literal["eu", "us"] = "eu"

class Example(JsonRpcAdapter):
    Options: ClassVar[type[BaseModel]] = ExampleOptions

    @property
    def variant(self) -> str | None:
        assert isinstance(self.options, ExampleOptions)
        return self.options.region   # target id becomes sn99-example.eu
```

## 5. The contract

* `run()` returns `AdapterOutput(value, latency_s, cost_usd)`. Always make
  requests through `self.http` (`request` or `get_json`): it applies pacing,
  measures latency, records and replays, and maps failures to error kinds.
* Raise `subnetbench.http.AdapterError(ErrorKind.X, message, latency)` for
  failures. Use `ErrorKind.PROTOCOL_ERROR` when the service answered in its
  documented error format (counted as available, quality 0). Transport,
  HTTP status and JSON errors are already raised by `self.http`.
* `cost_usd` is the cost of the attempt: `0.0` for free tiers, an estimate
  at list price where usage is reported, `None` if unknown (never guess). Put list prices in `self.facts` and describe
  them in `pricing_note`.
* `endpoints(kind)` lists the service operations the target calls, as
  `(method, url)`. The bases fill it in from `endpoint`, `catalog_url` and
  `chat_url`; override it if `run()` calls anything else. Every run checks
  these against the subnet's published services and reports each one as
  published (with its operation id and auth), not published, or unknown.
  A test fails if a subnet adapter declares none.
* `prepare(kind)` runs once per suite. Raise `MissingCredentials` (or
  `SkipTarget`) to skip the target with a reason. Never raise for a missing
  key inside `run()`.
* Read secrets only from environment variables, and never put them in
  `facts`, error messages or values. Recordings do not store request headers.
  Call `self.http.register_secret(value)` for any key you send, so that a
  service echoing it back is redacted (the `authorization` header is
  registered automatically).
* Do not call miners directly unless the subnet invites it: most miners only
  accept validators, and probing them is unwelcome load.

## 6. Test it with a recording

```bash
subnetbench run -c my_config.toml --record tests/fixtures/sn99 --no-metagraph
```

Then replay it in a test, as `tests/test_sn19_adapter.py` does: build an
`Http` with `Replayer(path)`, run the suite and assert on observations. Read
the recording before committing it; it contains response bodies.

## 7. Ship it as its own package (no fork needed)

An adapter does not have to live in this repository. Any installed package
can register adapters through the `subnetbench.adapters` entry point group,
each entry naming an `Adapter` subclass:

```toml
# pyproject.toml of your package, e.g. subnetbench-sn99
[project]
name = "subnetbench-sn99"
dependencies = ["subnetbench"]

[project.entry-points."subnetbench.adapters"]
sn99_example = "subnetbench_sn99:Example"
```

After `pip install subnetbench-sn99`, `subnetbench adapters` lists
`sn99_example` and any config can use `{ adapter = "sn99_example" }`. Use
the relative imports above as absolute ones
(`from subnetbench.adapters._catalog import CatalogAdapter`). Two rules,
both enforced at load time with a clear error: the entry must be an
`Adapter` subclass, and its `name` must not collide with a built-in or
another package's adapter. Covered by `tests/test_gates.py`.
