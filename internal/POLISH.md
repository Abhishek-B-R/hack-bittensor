# Polish pass (2026-12-24)

Track: Developer Tools & Infrastructure. Official weights (HackQuest page,
read 2026-12-24): problem relevance 10%, practical utility and impact 25%,
technical execution and reliability 25% (testing, security, error
handling), originality 10%, developer experience 15%, interoperability and
extensibility 15%. The Track 3 rule "Superficial, redundant, or purely
decorative integrations will not qualify" is written for the subnet bonus,
but a strict Track 2 judge applies the same test to "compatibility with
existing Bittensor infrastructure".

## Three strict judges, before

Each judge scored 0 to 10 per criterion; the total is the weighted sum x 10.

| Criterion (weight) | A: infra engineer | B: subnet owner | C: tooling and DX |
| --- | --- | --- | --- |
| Problem relevance (10%) | 7 | 7 | 6 |
| Practical utility (25%) | 6 | 5 | 6 |
| Technical execution (25%) | 8 | 7 | 7 |
| Originality (10%) | 7 | 6 | 7 |
| Developer experience (15%) | 6 | 6 | 5 |
| Interoperability (15%) | 6 | 5 | 6 |
| **Total / 100** | **67** | **60** | **62** |

Average before: **63**.

What they said:

* **A (infra engineer).** Statistics are careful and tested against SciPy
  values; record and replay is a real feature. But "uses the on-chain
  services registry" is not in the code: every URL is hardcoded and was
  picked by hand with `btcli`. The paid btauth path signs for a hotkey read
  from a document fetched by URL, which nothing ties to the chain. "196
  tests pass" cannot be checked without cloning: there is no CI.
* **B (subnet owner).** Only SN19 is measured for its real commodity; six
  subnets contribute a catalog fetch. That is honest (the README says so)
  but it reads as decorative unless the tool does something with the
  registry those subnets publish. If my subnet moved its endpoint, the tool
  would keep measuring the old one and never say so.
* **C (tooling and DX).** Clean install, one command, a good report, an
  adapter guide. Nothing to discover what a subnet offers without leaving
  the tool for `btcli`. No CI badge, so no quick trust signal.

## The three biggest weaknesses, and the fixes

### 1. The Bittensor integration claimed more than the code did

The README, the pitch and the form answers said the tool uses the on-chain
services registry. In the code, nothing read it: endpoints were constants,
chosen by hand. A strict judge reads that as a decorative claim.

**Fix (commit e1d84aa).** New `src/subnetbench/registry.py` reads the
registry with the official SDK (`bittensor.services.discover`, no wallet):

* `subnetbench services 19 64 [--open] [--json]` lists what each subnet
  publishes, with each operation's auth class (`open`, `optional`,
  `hotkey`) and whether the owner or a validator published it.
* Every adapter now declares `endpoints(kind)`; every run checks each
  subnet target's endpoints against the registry and reports them as
  published (operation id, auth, publisher), not published, or unknown,
  in the terminal, the JSON and a new HTML section. A test fails if a
  subnet adapter declares no endpoints.
* Live result 2026-12-24: 7 of 9 endpoints are published operations (6
  `open`, SN19's keyless tier `optional`, all from the subnet owner). The
  two that are not are SN19's EU and US East gateways, which blockmachine
  documents on its site but not on chain. That is a real finding the tool
  now surfaces by itself.
* The SDK floor moved from 11.3.5 to 11.3.8, the first release with
  `services.discover` (checked by downloading 11.3.5 to 11.3.16).
* 25 new tests (matching rules, statuses, timeouts, untrusted text, CLI,
  HTML escaping), all offline.

### 2. Nothing verifiable from the repository page

The test suite, lint and strict typing existed but only ran on a laptop.

**Fix (commit 198e29a).** `.github/workflows/ci.yml` runs pytest, ruff
check, ruff format check, mypy strict and a CLI smoke test (render the
committed sample and compare it byte for byte) on Python 3.11 and 3.13,
with a badge at the top of the README. Verified locally on Python 3.11 with
the oldest allowed SDK (11.3.8) and on 3.13 with 11.3.17. Dev tool versions
are bounded so a new ruff release cannot turn CI red on its own.

Open point: GitHub had started no run after seven pushes over about an
hour, which points to Actions being disabled for the repository or account;
its settings cannot be read from here. The owner must open the Actions tab
once (OWNER-TODO section 4, SUBMIT-DAY). Until then the badge shows no
status, so the CI half of this fix is not yet visible to judges.

### 3. The paid signing path trusted an unverified hotkey

For btauth (gamma-funded hotkey), the receiver hotkey came from the first
publisher in a services document fetched from a hardcoded URL. The SDK's
own documentation says a document read by URL "can name any hotkey, and a
request signed for that hotkey could be passed on to its real service".

**Fix (commit fed9907).** The receiver now comes from the subnet owner's
service in the on-chain registry (`bittensor.services.load`), and the chat
endpoint must be one of that service's operations published as signed
(`hotkey` or `optional`). Otherwise the target is skipped and nothing is
signed. Six new tests cover the happy path and every refusal (endpoint not
published, wrong host, published as open, no hotkey, chain unreachable).
Live check: all four chat subnets (SN64, SN23, SN28, SN53) resolve to their
owner hotkeys, and a foreign URL is refused. The hardcoded
`services_document_url` constants were removed.

## Also shipped in this pass

* A third real sample (`reports/sample-2026-12-24/`), the first with the
  registry section, linked from the README and `site/` (live after the
  owner redeploys).
* The registry result is a line in the report's "Key findings", next to
  the owner's redesign merged from `main` the same day.
* Five bug-hunt rounds, seven fixes (one security): `internal/BUGHUNT.md`.

## After

| Criterion (weight) | A | B | C |
| --- | --- | --- | --- |
| Problem relevance (10%) | 7 | 7 | 6 |
| Practical utility (25%) | 7 | 6 | 7 |
| Technical execution (25%) | 9 | 8 | 8 |
| Originality (10%) | 7 | 7 | 7 |
| Developer experience (15%) | 6 | 6 | 7 |
| Interoperability (15%) | 8 | 8 | 8 |
| **Total / 100** | **75** | **71** | **73** |

Average after: **73** (from 63).

Why not higher: the free run still measures only one subnet's real
commodity (no subnet offers free inference), latency comes from one vantage
point, and the chat suite has never run live because that costs money.
Those are stated in the README, and the only fix for the first and third
is a funded run (OWNER-TODO section 4).

## Claims checked against the code

| Claim | Where | Result |
| --- | --- | --- |
| Statistics module is dependency-free | README | True: `math`, `random`, `statistics` only |
| Wilcoxon exact up to 50 pairs, matching SciPy | README | True: `_WILCOXON_EXACT_MAX_N = 50`; reference values from SciPy 1.18.1 hard-coded in `tests/test_stats.py` |
| Wilson, exact McNemar, Holm | README, form | True: `stats.py`, `analysis.py` |
| HTML has no scripts or external assets, prints cleanly | README | True: no `<script>`, no external URLs, `@media print` present |
| Recordings never store request headers; echoed keys redacted | README | True: `http.py` |
| Requests to one host spaced 1 s apart | README | True: `host_min_interval_s = 1.0` |
| "Uses the on-chain services registry" | README, form, OWNER-TODO | Was false at runtime; true after fix 1. Form text was reworded within the first hour |
| Default run "about four minutes" from a cloud machine | README | Fresh clone measured 3 min 2 s; reworded to about three |
| Live site and sample links | README, form | All return 200 (checked 2026-12-24) |
| Pre-existing work: none | README, form | Consistent with git history (first commit in the hackathon window) |
| Track 3 bonus not claimed on the free run | README | Kept; still correct |

## Fresh-clone check

`git clone` into an empty folder, new virtualenv, `pip install -e '.[dev]'`,
`subnetbench run`: install clean, run finished in 3 min 2 s with exit 0,
every target answered, reports written. Repeated after the fixes on Python
3.11 with SDK 11.3.8: tests, ruff and mypy pass.
