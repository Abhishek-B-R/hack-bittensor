# subnetbench

[![CI](https://github.com/Abhishek-B-R/hack-bittensor/actions/workflows/ci.yml/badge.svg)](https://github.com/Abhishek-B-R/hack-bittensor/actions/workflows/ci.yml)

**Which Bittensor subnet service is actually faster, cheaper or more correct,
and does the data really say so?** subnetbench sends the same task set to
several subnet services and reports availability, latency, cost and a
quality score for each, with confidence intervals and paired statistical
tests. When the data cannot support a ranking, it prints none and shows what
it can defend instead.

**Live sample report: https://subnetbench.abhishekbr.workers.dev**
(real runs, nothing to install; the same files are in [reports/](reports/))

![The subnetbench report: verdict area, subnet cards and latency distributions](docs/report-desktop.png)

## The honest finding

The same code and config, run twice on 2026-12-22 from two places, gave two
different stories. From a cloud machine, SN19's nearest gateway answered in a
median 64 ms against about 135 ms for the public Opentensor nodes, a paired
difference of about 70 ms. From a laptop in India
([second sample](reports/sample-india/report.html)) every RPC target's
median was 760 to 1001 ms, SN19 was not faster, and the only supported latency
statements were two Opentensor-faster-than-SN19 pairs. In both runs the
report declined a full ranking, and in both it showed that SN19's keyless
tier fails the block 5,000,000 query (one task in eight) while staying
"available". A benchmark that crowns a winner from one vantage point would
have been wrong in one of those runs. This one says what each run supports.

Two days later ([third sample](reports/sample-2026-12-24/report.html),
2026-12-24, cloud machine) SN19's EU gateway, about 270 ms behind the
Opentensor nodes on 2026-12-22, was 14 to 18 ms ahead of them, and the same
run checked every benchmarked endpoint against the chain's services
registry: 7 of 9 are operations their subnet publishes on chain; SN19's EU
and US East gateways are not.

On 2026-12-30 ([fourth sample](reports/sample-2026-12-30/report.html)) a
published endpoint went down: SN91's on-chain `open` operation answered
HTTP 503 on all 12 calls while the other five open subnet endpoints
answered every call. `subnetbench check report.json --min-availability 0.95`
exits 3 and names it, which is what a subnet owner's daily CI job needs
([example workflow](docs/examples/monitor-workflow.yml)).

## Two minutes, nothing to run

1. Open the [live sample report](https://subnetbench.abhishekbr.workers.dev/sample/report).
   The first screen says what the data does and does not support.
2. Scroll to "Latency distribution": every request is a dot, with the
   median and its bootstrap interval, so you see spread and not just a mean.
3. Open the [laptop-in-India report](https://subnetbench.abhishekbr.workers.dev/sample-india/report)
   and compare the two verdicts.
4. In the [2026-12-24 report](https://subnetbench.abhishekbr.workers.dev/sample-2026-12-24/report),
   open "Endpoints in the on-chain services registry".
5. In the [2026-12-30 report](https://subnetbench.abhishekbr.workers.dev/sample-2026-12-30/report),
   find SN91 at 0 of 12 available: a published endpoint that was down.
6. Skim [docs/ADAPTERS.md](docs/ADAPTERS.md): a new subnet is one small file,
   in this repository or in your own package.

## Monitor your own subnet, no Python

Any subnet that publishes an open GET operation on chain can be benchmarked
and gated with config alone:

```bash
pipx install git+https://github.com/Abhishek-B-R/hack-bittensor
subnetbench services 91 --toml > sn91.toml
subnetbench run -c sn91.toml --min-availability 0.95 --fail-on-unpublished
```

The first command reads SN91's services from the chain and writes a config
with one `open_endpoint` target per open GET operation (delete the ones you
do not want). The run measures availability and latency, checks each URL is
still published on chain, and exits 3 when a gate fails. On 2026-12-30 this
took 26 s and exited 3: SN91's `listModels` answered HTTP 503 on all 6
calls, while `getPricing` answered every call. Put the same two commands in
the [daily workflow](docs/examples/monitor-workflow.yml) to get an email
when it breaks.

## Pre-existing work

None. This repository was created for the 2026 Bittensor Global Hackathon
(Developer Tools & Infrastructure track, "Performance evaluation: benchmark
latency, accuracy, throughput, and cost across miners and subnets") and all
code in it was written during the hackathon.

---

**Fallback mode notice.** Fewer than three Bittensor subnets do real work
for free: on 2026-12-22 only **SN19** (blockmachine RPC) served its actual
commodity without payment. No subnet offers free inference; every chat or
search endpoint needs an API key or a gamma-funded hotkey (gamma costs TAO).
So out of the box subnetbench runs in its fallback configuration: it
benchmarks SN19 against the public Opentensor nodes, measures the open
(no-wallet) service endpoints of six subnets, and reads subnet economics from
the public **metagraph**. The chat benchmark across four inference subnets is
implemented and turns on when you add credentials. Details and sources:
[RESEARCH.md](RESEARCH.md).

---

subnetbench also summarises each subnet's public metagraph (validators,
miners, emissions, incentive concentration). Output is a single static HTML
report (no scripts, no external assets, light and dark, prints cleanly) and a
JSON file.

## Install

Python 3.11 or newer. From a clone:

```bash
pip install -e .
```

Or without a clone (the default configs and task sets ship in the package,
so `subnetbench run` works from any folder and writes to `./reports/latest`):

```bash
pipx install git+https://github.com/Abhishek-B-R/hack-bittensor
```

This installs the `subnetbench` command and the official `bittensor` SDK
(used for metagraph reads and btauth signing). For development, use
`pip install -e '.[dev]'`. A `configs/<name>.toml` in the current folder
always wins over the bundled copy, so you can edit the defaults freely.

## Run

```bash
subnetbench run
```

No TAO, wallet, key or account is needed. It takes about three minutes from a
cloud machine and up to roughly fifteen from a slow or distant connection
(requests to one host are spaced one second apart), prints a summary and writes `reports/latest/report.html` and
`reports/latest/report.json`. Committed examples from real runs are in
[reports/sample/](reports/sample/report.html),
[reports/sample-india/](reports/sample-india/report.html),
[reports/sample-2026-12-24/](reports/sample-2026-12-24/report.html) (the
first with the registry section) and
[reports/sample-2026-12-30/](reports/sample-2026-12-30/report.html) (SN91
down).

Other commands:

| Command | What it does |
| --- | --- |
| `subnetbench run -c configs/chat.toml` | Chat suite on SN64, SN53, SN28, SN23 (needs credentials, see below) |
| `subnetbench run -c configs/metagraph.toml` | Metagraph-only report for a list of subnets |
| `subnetbench metagraph 1 19 64` | Same, netuids on the command line |
| `subnetbench run --record DIR` / `--replay DIR` | Save every HTTP exchange, or rerun the analysis from a recording (labelled "FIXTURE REPLAY") |
| `subnetbench run --suite bittensor-rpc --repeats 4` | One suite, fewer rounds |
| `subnetbench services 19 64 [--open] [--json]` | What subnets publish in the on-chain services registry, and which operations need no wallet |
| `subnetbench services 91 --toml > sn91.toml` | A runnable config for every open GET operation those subnets publish (generic `open_endpoint` adapter) |
| `subnetbench run --no-registry` | Skip the registry check at the end of a run |
| `subnetbench run --min-availability 0.95 --fail-on-unpublished` | Same run, then exit 3 if a target answered under 95% or an endpoint is not published on chain |
| `subnetbench check report.json --max-median-latency-ms 500` | The same gates on a saved report |
| `subnetbench adapters` | List adapters (built-in and installed packages) |
| `subnetbench render report.json` | Rebuild the HTML from a JSON report |

## What the default run measures

| Suite | Targets | Work | Quality score |
| --- | --- | --- | --- |
| `bittensor-rpc` | SN19 blockmachine (dynamic, EU, US East gateways), Opentensor public entrypoint, lite and archive nodes (baseline) | 8 read-only Subtensor JSON-RPC calls x 12 rounds | Known answers (genesis hash, block 5,000,000 hash, chain id, token symbol) and majority consensus for the runtime spec version |
| `service-catalog` | SN64 Chutes, SN23 Trishool, SN28 SayGM, SN53 engy, SN91 Ephemeris, SN22 Desearch | The `open` operation from each subnet's on-chain services document, x 12 rounds | Payload matches the documented shape; prices extracted |
| metagraph | every subnet above | Chain read | n/a: counts, emissions, Gini, top shares, effective miners |
| services registry | every subnet target above | Chain read (bittensor SDK `services.discover`) | n/a: is each benchmarked endpoint an operation the subnet publishes on chain, and with what auth |

Every endpoint a subnet target calls is checked against the subnet's
on-chain services registry at the end of the run, so a hardcoded URL that
drifts from what the subnet publishes is flagged instead of silently
measured. On 2026-12-24, 7 of the 9 endpoints were published operations
(all `open`, or `optional` for SN19's keyless tier, all from the subnet
owner); the two that are not are SN19's EU and US East gateways, which
blockmachine documents on its own site but not on chain.

What the sample run found (one vantage point, 2026-12-22):

* SN19's nearest gateway answered in a median 64 ms against 134 to 136 ms
  for the three Opentensor nodes, a paired difference of about 70 ms (95%
  CIs within 68 to 73 ms for each node) over 96 paired calls. Its US East
  gateway (median 120 ms, CI 93 to 143 ms) was not separable from the
  Opentensor nodes, and its EU gateway was slow in this run (415 ms, about
  270 ms behind the Opentensor nodes).
* Every target answered every call. In an earlier run the same day, two
  SN19 gateways answered HTTP 429 (rate limited) on 15 and 16 of 96 calls;
  the report counts that as unavailable and says so.
* SN19's keyless tier only serves the last 10,000 blocks, so it failed the
  block 5,000,000 task every time (quality 0.875 against 1.000). That is
  one task out of eight, so no quality difference is claimed: quality is
  compared per task, not per repeated call.
* No full ranking was printed for any metric: some pairs were statistically
  tied, and two Opentensor differences were real but below the 10 ms
  smallest effect of interest.
* Numbers move between runs: earlier runs the same day put SN19's EU
  gateway at 130 ms, and at about 18 ms slower than the Opentensor nodes.
  That is why the report gives intervals and why conclusions should rest
  on repeated runs.
* From another vantage point the picture changes (see "The honest finding"
  above): in the [laptop-in-India run](reports/sample-india/report.html)
  the RPC medians were 760 to 1001 ms, one lite-node request timed out
  (95 of 96), and the supported latency statements were two pairs where the
  Opentensor entrypoint beat SN19's EU and US East gateways.
* 24 models are listed by two or more inference subnets, with published
  prices side by side.
* Incentive is highly concentrated on most of these subnets: SN23 pays one
  miner, SN91 behaves like 2.3 equal miners, while SN22 spreads incentive
  across 244 earning miners (Gini 0.13).

## Use it as a monitor (CI or cron)

Exit codes are a contract: `0` ran (and every gate passed), `1` nothing
answered, `2` bad config or arguments, `3` a gate failed, `130`
interrupted, `141` the output pipe closed (`| head`). Three gates exist, all literal so a failing job says which
target and which threshold:

* `--min-availability FRACTION`: every target that ran answered at least
  this fraction of its calls.
* `--max-median-latency-ms MS`: every target that answered has a median
  latency at or below `MS` (a target that never answered has no latency;
  the availability gate catches it). Latency depends on where the job
  runs, so set the threshold from a few runs on the same runner.
* `--fail-on-unpublished`: every benchmarked endpoint is an operation its
  subnet publishes in the on-chain services registry. An endpoint whose
  registry could not be read is printed as a note, not a failure, because a
  chain outage says nothing about the subnet.

The report is written before the gates run, so a failed job still has it.
[docs/examples/monitor-workflow.yml](docs/examples/monitor-workflow.yml) is a
daily GitHub Actions job that does this and keeps the report as an artifact.

## How the statistics work

* Each round sends every task once to every target, one target at a time,
  in a seeded random order. A round pairs the targets: same task, same few
  seconds. Requests to one host are spaced (default 1 s, the public nodes'
  documented limit).
* **Availability**: the service answered in its documented format. Wilson
  intervals, exact McNemar test for pairs.
* **Latency**: full request time on answered attempts after one warm-up
  request per target. Median with percentile bootstrap interval; Wilcoxon
  signed-rank test on paired differences (exact up to 50 pairs, matching
  SciPy).
* **Quality**: mean score per task. Pairs are compared per task (rounds
  averaged), because a task's expected answer is fixed and repeating it
  adds no independent evidence: exact McNemar when every task mean is 0 or
  1, Wilcoxon otherwise, at least `min_tasks` shared tasks.
* **Cost**: $0 on free tiers; for chat, an estimate from the reported token
  usage at the catalog's list price (published retail where a gateway also
  quotes a cheaper route; cache discounts and per-request fees are not
  modelled). A total is shown only when every answered attempt has a known
  cost; otherwise the report says how many it covers. A paid warm-up
  request is not analysed, but its cost is reported (`warmup_cost_usd`).
* **Ranking rule**: all pairs of a metric are Holm-adjusted together. A
  ranking is printed only if every pair differs significantly in the order
  shown, has at least `min_pairs` shared items, and, for latency, differs by
  at least `min_latency_effect_ms`. Otherwise the report says "no ranking",
  lists the unresolved pairs, and keeps the pairwise statements that are
  supported. There is no composite score.

The statistics module is dependency-free and tested against SciPy and
statsmodels reference values (`tests/test_stats.py`).

## Turn on the full chat benchmark

1. `cp .env.example .env` and fill in one of: `CHUTES_API_KEY` (SN64),
   `ENGY_API_KEY` (SN53), or a local wallet name for btauth (SN28, SN23).
2. `subnetbench run -c configs/chat.toml`. Targets without credentials are
   reported as skipped, never as failures, so a partial `.env` still works.
3. Open `reports/latest/report.html`. The chat suite adds an estimated cost per
   request (reported token usage at list price) and a per-task quality score
   for the same prompts on each subnet. The requests are billed by those
   services (an API key) or spend gamma (btauth), which costs TAO.

## Credentials for the chat suite

Copy `.env.example` to `.env` and fill in what you have. subnetbench reads
`.env` without overriding existing variables. Recordings do not store
request headers, and a key that a service echoes back in a response or an
error is replaced by `<redacted>` before anything is written.

| Subnet | Bearer API key | btauth/1 (gamma-funded hotkey) |
| --- | --- | --- |
| SN64 Chutes | `CHUTES_API_KEY` | yes |
| SN53 engy | `ENGY_API_KEY` | yes |
| SN28 SayGM | no | yes |
| SN23 Trishool | no | yes |

For btauth set `SUBNETBENCH_WALLET_NAME` (and optionally
`SUBNETBENCH_WALLET_HOTKEY`, `SUBNETBENCH_WALLET_PATH`) to a local wallet
whose hotkey has spent gamma at the service (`btcli gamma spend ...`, shown
by `btcli service show --netuid N`). Requests are signed only for the
hotkey that the chain's services registry names as the subnet owner's
publisher, and only for an endpoint that service publishes as signed;
otherwise the target is skipped, because a signature made out to a hotkey
taken from an unverified document could be replayed elsewhere. The btauth path follows the SDK's
documented `http_auth.sign` API but has not been exercised against a live
paid service, because that costs TAO. Targets without credentials are
reported as skipped, never as failures.

## Build with Bittensor Subnets track

The default run queries seven distinct subnets live (19, 22, 23, 28, 53, 64,
91), but only SN19 is used for its actual commodity; the others expose only
catalogs and status endpoints without payment. The Track 3 rubric excludes
"superficial ... or purely decorative" integrations, so **this entry does not
claim the multi-subnet bonus on the free run.** With credentials, the chat
suite plus SN19 is five functional integrations (19, 23, 28, 53, 64): the
same prompts to the same model family on three inference subnets, scored and
costed. Submit to Track 3 only after running and committing that.

## Extending

A subnet's open GET endpoint needs no adapter at all: the generic
`open_endpoint` adapter takes `netuid` and `url` from the config, and
`subnetbench services N --toml` writes those targets from the chain. For
anything more (POST, chat, shape checks, prices), each subnet is one
adapter file in `src/subnetbench/adapters/`. A new
JSON-RPC, catalog or OpenAI-compatible subnet takes about 30 lines; see
[docs/ADAPTERS.md](docs/ADAPTERS.md). A subnet team can also ship its
adapter as its own package through the `subnetbench.adapters` entry point
group, without a fork (ADAPTERS.md section 7). Task sets are TOML files in `tasks/`;
configs are TOML files in `configs/`, validated with pydantic (unknown keys
are errors).

## Project layout

```
src/subnetbench/
  adapters/      one file per subnet, open_endpoint (any subnet), shared bases
  stats.py       Wilcoxon, McNemar, Wilson, bootstrap, Holm
  analysis.py    summaries, pairwise tests, ranking rule
  runner.py      scheduling and scoring
  metagraph.py   chain reads and concentration metrics
  registry.py    on-chain services registry: discovery and endpoint checks
  gates.py       pass/fail gates for CI and cron (exit code 3)
  report/        JSON and HTML
  http.py        timing, error classes, pacing, record and replay
tasks/           task sets
configs/         run configurations
tests/           unit tests and recorded SN19 fixtures
reports/sample*/ real sample reports (see "The honest finding")
```

## Development

```bash
pip install -e '.[dev]'
```

```bash
pytest && ruff check src tests && mypy
```

## Limitations

* Latency is measured from wherever you run it. The sample is one cloud
  machine; another region will see different numbers.
* Catalog benchmarks measure the free endpoints, not the paid commodity.
* Quality scoring is automatic and deliberately narrow (known answers,
  consensus, contract shape). It is not a capability benchmark.
* Lite nodes keep only recent state (about 300 blocks), so the task set
  asks no historical state queries. Block hashes are kept by every node,
  which is why the block 5,000,000 task separates the keyless SN19 tier
  (limited to recent blocks) and not the lite node.
* Replay must use the config the recording was made with. A replay that
  asks for an exchange the recording does not have stops with an error
  instead of reporting an outage.

## License

MIT, see [LICENSE](LICENSE).
