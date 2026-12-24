# Sample report with the registry check (real run, 2026-12-24)

Produced on 2026-12-24 by `subnetbench run` with the default
`configs/bench.toml`, against the live services, from a single cloud
machine (commit `ddc9e3a`, bittensor SDK 11.3.17). Not a fixture: every
number comes from real requests made during that run.

What this run adds to the 2026-12-22 samples:

* **The services registry section.** Each benchmarked endpoint is checked
  against what its subnet publishes on chain: 7 of 9 are published
  operations (6 open, SN19's keyless tier optional, all from the subnet
  owner). SN19's EU and US East gateways are not published on chain.
* **Numbers move.** Two days earlier SN19's EU gateway was about 270 ms
  slower than the Opentensor nodes; in this run it was 14 to 18 ms faster.
  SN19's nearest gateway led the Opentensor nodes by 93 to 97 ms (it was
  about 70 ms on 2026-12-22). Still no full ranking: four latency pairs were
  not separated.

* `report.html`: the static report (open in a browser).
* `report.json`: all raw observations, summaries, verdicts, published
  prices, metagraph summaries and registry checks (schema
  `subnetbench.report/1`).

The chat suite is not in this report: it needs paid credentials.
