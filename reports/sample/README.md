# Sample report (real run)

Produced on 2026-12-22 by `subnetbench run` from a fresh clone, with the
default `configs/bench.toml`, against the live services, from a single cloud
machine. Not a fixture: every number comes from real requests made during
that run. Latency reflects that machine's network location only.

* `report.html`: the static report (open in a browser).
* `report.json`: all raw observations, summaries, verdicts, published prices
  and metagraph summaries (schema `subnetbench.report/1`).

The chat suite is not in this report: it needs paid credentials that were not
available (see the main README).

A second real run from a different network is in
[../sample-india/](../sample-india/). The two disagree on latency, which is
the point: latency belongs to a vantage point.
