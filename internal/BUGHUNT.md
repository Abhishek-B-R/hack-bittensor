# Bug hunt (2026-12-24)

Five rounds, each with one focus. Every fix has a test unless noted.
Baseline before the rounds: 196 tests, ruff and mypy strict clean.
After: 228 tests, ruff, ruff format and mypy strict clean on Python 3.11
(SDK 11.3.8) and 3.13 (SDK 11.3.17).

## Round 1: the new registry code

Focus: `src/subnetbench/registry.py` and `subnetbench services` against
odd chain data, slow services and cancellation.

| Check | Result |
| --- | --- |
| A hung document or spec fetch | The SDK fetches in threads but shuts their sockets on cancel, so the 120 s overall deadline holds. Test: `test_read_registry_times_out_without_hanging` |
| No chain reachable | Every netuid reported as a failure, exit 1, no traceback. Test: `test_read_registry_without_a_chain_reports_every_subnet` |
| One validator's document unreadable while the owner's works | Owner's operations kept, the broken one listed as a problem. Test: `test_operations_of_flattens_and_cleans_untrusted_text` |
| Control characters and newlines in third-party operation ids, auth, errors | Stripped and shortened before they reach the terminal or report. Same test |
| Path templates (`/models/{model}`) | Match one segment only; template text is escaped, not treated as a regex. Tests: `test_template_*` |
| Same endpoint published by owner and a validator | Owner wins; exact path beats template. Test: `test_exact_beats_template_and_owner_beats_validator` |
| **Bug:** `subnetbench services 0 1 999` printed nothing at all for subnets without services | Fixed: prints "SN0: publishes no service on chain" (or "no operation without a wallet" with `--open`). Test: `test_services_command_names_subnets_without_services` |
| Duplicate netuids (`services 19 19 19`) | Read once (deduplicated by the config validator) |

## Round 2: CLI and report consistency

Focus: how the new section interacts with suites, skips, replay and old
reports.

| Check | Result |
| --- | --- |
| **Bug:** targets skipped for missing credentials were registry-checked, while the report says "benchmarked endpoints"; a chat run with no credentials still did chain reads | Fixed: only targets that ran are checked; no read at all when none ran. Test: `test_registry_section_checks_only_targets_that_ran` |
| Replay | Never touches the chain; adds a note. Test: `test_replay_omits_registry_with_a_note` |
| `--no-registry` | No chain read. Test: `test_no_registry_flag_skips_the_read` |
| Old `report.json` files without a `registry` key | Render unchanged (the committed 2026-12-22 samples are re-rendered byte for byte in a test) |
| Ctrl-C during the registry read | Caught like the metagraph read: suites kept, exit 130 |
| Existing CLI tests would have read the live chain once the registry check was on by default | Their configs now set `[registry] enabled = false`; the suite stays offline |

## Round 3: security

Focus: credentials, signing, untrusted output.

| Check | Result |
| --- | --- |
| **Bug (security):** btauth requests were signed for a receiver hotkey read from a services document fetched from a hardcoded URL; nothing tied that hotkey to the chain | Fixed: the receiver is the subnet owner's hotkey from the on-chain registry, and only for an endpoint that service publishes as signed. Six tests: `test_btauth_*` |
| Network URL with user, password, path key and query token (`services --network wss://user:pw@.../key?token=...`) | None of it appears in text or JSON output (checked by hand with a fake URL; the metagraph path already had a test) |
| XSS in the new HTML section | Every value escaped. Test: `test_registry_section_escapes_untrusted_text` |
| btauth signature headers not registered as secrets | Left as is on purpose: they are single-use and nonce bound, and the code says why |
| Secrets committed | `git grep` for key and private-key patterns: only a dummy value in a test |
| Third-party documents can name any URL | The SDK only follows public https URLs and bounds document size; subnetbench adds nothing that fetches them |

## Round 4: claims in the README against the data

Focus: every figure the README quotes, recomputed from the committed
`report.json` files.

| Claim | Data |
| --- | --- |
| SN19 nearest gateway 64 ms vs 134 to 136 ms for the Opentensor nodes; paired difference about 70 ms, CIs within 68 to 73 ms | 64 ms [63, 67]; 134, 135, 136 ms; paired 70 to 72 ms, CIs 68 to 73 |
| US East 120 ms, CI 93 to 143; EU 415 ms, about 270 ms behind | 120 [93, 143]; 415; 268 to 282 ms behind |
| Quality 0.875 vs 1.000 | Same |
| 24 models listed by two or more subnets | 24 rows |
| SN23 pays one miner; SN91 2.3 effective miners; SN22 244 earning, Gini 0.13 | Same |
| India: medians 760 to 1001 ms, lite 95 of 96, two supported statements (entrypoint beats EU and US East) | Same |

No discrepancy. One wording fix elsewhere: the default run takes about three
minutes from a cloud machine (measured 3 min 2 s on a fresh clone), not four.

## Round 5: every documented command, run as written

| Command | Result |
| --- | --- |
| `pip install -e .` then `subnetbench run` (fresh clone) | Exit 0, 3 min 2 s, all targets answered |
| `subnetbench run -c configs/chat.toml` with no credentials | Exit 0, every target skipped with the variable to set |
| **Bug:** that run printed "latency: no ranking supported by the data" for a suite where nothing ran | Fixed: prints "nothing measured: no target ran"; when targets ran, each metric now prints its own reason ("No ranking: 6 of 15 pairs do not support the order ...") as the HTML already did. Demo script updated to match |
| `subnetbench adapters` | Lists all eight |
| `subnetbench services 19 22 --open` on SDK 11.3.8 and 11.3.17 | Correct |
| `subnetbench render reports/sample/report.json` | Byte-identical to the committed file (also run in CI) |
| **Minor:** `services` printed the auth legend after a total failure | Now only when something was read |
| **Bug (final fresh clone):** `subnetbench services 64 --open \| head -4` ended in a BrokenPipeError traceback | Fixed for every command: stops quietly with exit 141, like other Unix tools. Test: `test_closed_output_pipe_ends_quietly`, which fails without the fix |
| SDK floor: README allowed `bittensor>=11.3.5`, which has no `bittensor.services` | Raised to 11.3.8 after checking every release from 11.3.5 to 11.3.16 |
