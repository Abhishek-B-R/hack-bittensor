# subnetbench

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

subnetbench sends the same task set to several Bittensor subnet services and
reports **availability, latency, cost and a quality score** for each, with
paired statistical tests and confidence intervals. It **refuses to print a
ranking the data does not support**. It also summarises each subnet's public
metagraph (validators, miners, emissions, incentive concentration). Output
is a static HTML report and a JSON file.

Hackathon entry for the **Developer Tools & Infrastructure** track of the
2026 Bittensor Global Hackathon ("Performance evaluation: benchmark latency,
accuracy, throughput, and cost across miners and subnets"). All code in this
repository was written during the hackathon.

## Install

Python 3.11 or newer.

```bash
pip install -e .
```

This installs the `subnetbench` command and the official `bittensor` SDK
(used for metagraph reads and btauth signing). For development, use
`pip install -e '.[dev]'`. Run it from a clone: the default configs
(`configs/`) and task sets (`tasks/`) live in the repository, not in the
installed package.

## Run

```bash
subnetbench run
```

No TAO, wallet, key or account is needed. It takes about three minutes,
prints a summary and writes `reports/latest/report.html` and
`reports/latest/report.json`. A committed example from a real run is in
[reports/sample/](reports/sample/report.html).

Other commands:

| Command | What it does |
| --- | --- |
| `subnetbench run -c configs/chat.toml` | Chat suite on SN64, SN53, SN28, SN23 (needs credentials, see below) |
| `subnetbench run -c configs/metagraph.toml` | Metagraph-only report for a list of subnets |
| `subnetbench metagraph 1 19 64` | Same, netuids on the command line |
| `subnetbench run --record DIR` / `--replay DIR` | Save every HTTP exchange, or rerun the analysis from a recording (labelled "FIXTURE REPLAY") |
| `subnetbench run --suite bittensor-rpc --repeats 4` | One suite, fewer rounds |
| `subnetbench adapters` | List adapters |
| `subnetbench render report.json` | Rebuild the HTML from a JSON report |

## What the default run measures

| Suite | Targets | Work | Quality score |
| --- | --- | --- | --- |
| `bittensor-rpc` | SN19 blockmachine (dynamic, EU, US East gateways), Opentensor public entrypoint, lite and archive nodes (baseline) | 8 read-only Subtensor JSON-RPC calls x 12 rounds | Known answers (genesis hash, block 5,000,000 hash, chain id, token symbol) and majority consensus for the runtime spec version |
| `service-catalog` | SN64 Chutes, SN23 Trishool, SN28 SayGM, SN53 engy, SN91 Ephemeris, SN22 Desearch | The `open` operation from each subnet's on-chain services document, x 12 rounds | Payload matches the documented shape; prices extracted |
| metagraph | every subnet above | Chain read | n/a: counts, emissions, Gini, top shares, effective miners |

What the sample run found (one vantage point, 2026-12-22):

* SN19's nearest gateway answered in a median 54 ms against 133 to 135 ms
  for the three Opentensor nodes, a paired difference of about 80 ms (95%
  CIs within 78 to 83 ms for each node) over 80 paired calls. Its US East
  gateway was as fast (58 ms, not separable from the nearest one); its EU
  gateway (130 ms) was not separable from the Opentensor nodes.
* SN19's nearest and US East gateways answered HTTP 429 (rate limited) on
  16 and 15 of 96 calls; the keyless tier allows 10,000 requests a month
  per caller, and this machine had already run the benchmark several times
  that day. The EU gateway and the Opentensor nodes answered every call.
  The report counts a 429 as unavailable and says so.
* SN19's keyless tier only serves the last 10,000 blocks, so it failed the
  block 5,000,000 task every time (quality 0.875 against 1.000). That is
  one task out of eight, so no quality difference is claimed: quality is
  compared per task, not per repeated call.
* No full ranking was printed for any metric: some pairs were statistically
  tied, and two Opentensor differences were real but below the 10 ms
  smallest effect of interest.
* Numbers move between runs: an earlier run the same day put SN19's
  nearest gateway at 75 ms and its EU gateway 18 ms slower than the
  Opentensor nodes. That is why the report gives intervals and why
  conclusions should rest on repeated runs.
* 24 models are listed by two or more inference subnets, with published
  prices side by side.
* Incentive is highly concentrated on most of these subnets: SN23 pays one
  miner, SN91 behaves like 2.3 equal miners, while SN22 spreads incentive
  across 244 earning miners (Gini 0.13).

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
by `btcli service show --netuid N`). The btauth path follows the SDK's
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

Each subnet is one adapter file in `src/subnetbench/adapters/`. A new
JSON-RPC, catalog or OpenAI-compatible subnet takes about 30 lines; see
[docs/ADAPTERS.md](docs/ADAPTERS.md). Task sets are TOML files in `tasks/`;
configs are TOML files in `configs/`, validated with pydantic (unknown keys
are errors).

## Project layout

```
src/subnetbench/
  adapters/      one file per subnet, plus shared bases
  stats.py       Wilcoxon, McNemar, Wilson, bootstrap, Holm
  analysis.py    summaries, pairwise tests, ranking rule
  runner.py      scheduling and scoring
  metagraph.py   chain reads and concentration metrics
  report/        JSON and HTML
  http.py        timing, error classes, pacing, record and replay
tasks/           task sets
configs/         run configurations
tests/           unit tests and recorded SN19 fixtures
reports/sample/  real sample report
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
