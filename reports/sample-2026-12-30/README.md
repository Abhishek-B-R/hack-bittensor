# Sample report with a live outage (real run, 2026-12-30)

Produced on 2026-12-30 by `subnetbench run` with the default
`configs/bench.toml`, against the live services, from a single cloud
machine (commit `eb9bd88`, bittensor SDK 11.3.18), in 3 min 9 s. Not a
fixture: every number comes from real requests made during that run.

What this run shows:

* **A published endpoint that was down.** SN91 Ephemeris publishes
  `GET https://api.cascade.industries/api/v1/models` on chain as an `open`
  operation from the subnet owner, and it answered
  `HTTP 503: {"error":"Failed to fetch models"}` on all 12 calls (0 of 12
  available). The other five open subnet endpoints answered every call.
  `subnetbench check report.json --min-availability 0.95` exits 3 and
  names it.
* **The registry result held.** Still 7 of 9 endpoints published on chain;
  SN19's EU and US East gateways are still not.
  `subnetbench check report.json --fail-on-unpublished` exits 3 and names
  both.
* **SN19 led the Opentensor nodes again.** Its nearest gateway and its US
  East gateway were 93 to 97 ms faster than each Opentensor node (95% CIs
  within 92 to 98 ms); its EU gateway was 13 to 15 ms faster. No full
  ranking: four latency pairs were not separated.

* `report.html`: the static report (open in a browser).
* `report.json`: all raw observations, summaries, verdicts, published
  prices, metagraph summaries and registry checks (schema
  `subnetbench.report/1`).

The chat suite is not in this report: it needs paid credentials.
