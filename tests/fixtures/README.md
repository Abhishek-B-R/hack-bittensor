# Test fixtures

`sn19/recording.jsonl` is real traffic, recorded on 2026-12-22 from the SN19
blockmachine keyless gateway (`https://rpc.blockmachine.io`) and the
Opentensor public entrypoint, with:

```bash
subnetbench run -c tests/fixtures/sn19/config.toml --record tests/fixtures/sn19 --no-metagraph
```

Each line holds one exchange: method, URL, request body, status, content
type, response body and measured latency. Request headers are never stored.
Replaying it (`--replay tests/fixtures/sn19`) reproduces that run's numbers;
anything produced that way is labelled "FIXTURE REPLAY" in the report.

The recording predates two later format additions and is kept as it is, so
the tests also cover older recordings: response bodies are stored as text
(`body`, newer recordings store raw bytes as `body_b64`), and exchanges carry
no `scope`. Newer recordings tag every exchange with its suite and target and
mark targets skipped during preparation, so each target replays only its own
exchanges. Older ones are matched by request alone.
