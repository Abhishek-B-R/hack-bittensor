# Second sample (real run, laptop in India)

Produced on 2026-12-22 (16:31 to 16:44 UTC) by `subnetbench run` from a fresh
clone at commit `d303bf1`, with the default `configs/bench.toml`, against the
live services, from a laptop on a consumer network in India. Same code and
config as [../sample/](../sample/), different vantage point: RPC latencies are
roughly 5 to 15 times higher, the run took 13 minutes instead of 4, and the
paired tests support different statements. Nothing was edited except the
`output_dir` label in the JSON metadata.

It is committed to show why a latency conclusion belongs to one vantage point.
