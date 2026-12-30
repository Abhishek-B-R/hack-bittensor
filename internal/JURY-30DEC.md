# Jury pass (2026-12-30)

Track: Developer Tools & Infrastructure. Weights re-read on the HackQuest
page on 2026-12-30, unchanged since 2026-12-24: problem relevance 10%,
practical utility and impact 25%, technical execution and reliability 25%,
originality 10%, developer experience 15%, interoperability and
extensibility 15%.

New on the page since the last pass (read 2026-12-30):

* **Checkpoint #3, "Build in Public (Social Media Showcase)"**: Dec 28 2026
  16:00 to Jan 15 2027 15:59 (UTC+8). It was in no owner document.
* **Deadline conflict.** The schedule shows the submission window ending
  "Jan 19, 2027 15:59" under "All schedules and deadlines are in UTC+8"
  (1:29 PM IST); the participation rules say "Jan 19, 2027, 11:59PM (UTC+8)"
  (9:29 PM IST). The submit-day plan had the submit step at 4 PM IST.
* Community Prizes (5 x $100 per track) "are determined by community voting
  on the platform".

## Method

Three strict judges re-scored the current `main` (commit `eb9bd88`) from a
fresh clone, independently of the 2026-12-24 scores, 0 to 10 per criterion;
total = weighted sum x 10. Each judge read the README, PITCH and ADAPTERS
docs, ran the tests, and tried the tool the way their persona would.

* **A, infra engineer.** Installs it with `pipx`, reads the code.
* **B, subnet owner.** Wants to watch their own service, daily.
* **C, tooling and DX.** Time to first useful result, docs, extension path.

## Before (current `main`, 2026-12-30)

| Criterion (weight) | A | B | C |
| --- | --- | --- | --- |
| Problem relevance (10%) | 7 | 7 | 6 |
| Practical utility (25%) | 7 | 6 | 7 |
| Technical execution (25%) | 8 | 8 | 8 |
| Originality (10%) | 7 | 7 | 7 |
| Developer experience (15%) | 6 | 6 | 6 |
| Interoperability (15%) | 7 | 7 | 7 |
| **Total / 100** | **71** | **68.5** | **70** |

Average before: **69.8**. Lower than the 73 recorded after the last pass:
these judges also counted the CI badge that still has no run, the fact that
the tool needs a clone, and the gap between the pitch's "in CI" and what
the exit codes allowed.

## Top 10 weaknesses

| # | Weakness (judge) | Criterion | Status |
| --- | --- | --- | --- |
| 1 | The pitch says subnet owners use it "in CI", but `run` only exits non-zero when nothing at all answered. A dead endpoint or a URL that drifted off chain still exits 0, so no CI job can fail on it (B) | Utility, Interop | **Fixed** |
| 2 | `pipx install git+...` then `subnetbench run` fails with "config file not found": configs and task sets live only in the clone (A, C) | DX | **Fixed** |
| 3 | Third-party adapters through the `subnetbench.adapters` entry point group exist in the code, but no doc mentions them and no test loads one, so "a subnet team can add an adapter" really means "fork the repo" (C) | Interop | **Fixed** |
| 4 | The newest evidence is six days old and no committed run shows the tool catching a real service failure; every sample has all targets up (B) | Utility | **Fixed** |
| 5 | CI badge at the top of the README has no status: commit `eb9bd88` on `main` has zero check runs (checked through the GitHub API on 2026-12-30) (A) | Execution | Owner: enable Actions |
| 6 | Only SN19's real commodity is measured; the chat suite has never run live (A, B) | Utility | Owner, optional: needs a paid key or gamma |
| 7 | Latency comes from one vantage point per run; no multi-region probe (A) | Utility | Not fixed: stated in Limitations and the roadmap; two vantage points are committed |
| 8 | Checkpoint #3 (Build in Public, closes Jan 15) is in no owner document; community prizes are voted (C) | Submission | Owner: post text drafted |
| 9 | The submit-day plan submits at 4 PM IST, after the 1:29 PM IST deadline that the page's schedule shows (all) | Submission | **Fixed** in the plan |
| 10 | Repository page has no website link and no topics, so the live report is one click further away than it needs to be (C) | DX | Owner: two settings fields |

## Fixes

### 1. Gates: an exit code a CI job can use

New `src/subnetbench/gates.py` and two flags on `run`, plus a `check`
command that applies the same gates to a saved `report.json`:

* `--min-availability FRACTION`: fail if any target that ran answered less
  than this fraction. The message names the target with counts
  ("availability 0.00% (0 of 12) below 95.00%: SN91 Ephemeris").
* `--fail-on-unpublished`: fail if a benchmarked endpoint is not an
  operation its subnet publishes on chain. An endpoint whose registry
  could not be read is a note, not a failure (a chain outage says nothing
  about the subnet). A report with no registry section (replay,
  `--no-registry`) fails this gate with a message saying why, instead of
  passing silently.
* Exit 3 on a failed gate, after the report is written. The README now
  documents every exit code (0, 1, 2, 3, 130, 141).
* `docs/examples/monitor-workflow.yml`: a daily GitHub Actions job that
  installs from git, runs with both gates and keeps the report as an
  artifact. Kept under `docs/` so it does not run in this repository.

### 2. Runs from any folder

`pyproject.toml` force-includes `configs/` and `tasks/` into the wheel as
`subnetbench/_bundled/`. A `configs/<name>.toml` that is not in the
current folder falls back to the bundled copy (or to the checkout of an
editable install); a local file always wins. Output then goes to
`./reports/<name>`, never next to the installed package, and report paths
show `<bundled>/tasks/...` rather than a site-packages path.

Verified: built the wheel, installed it into a fresh virtualenv, and ran
`subnetbench run --suite bittensor-rpc --repeats 2 --no-metagraph
--min-availability 0.9 --fail-on-unpublished` from an empty folder: live
requests, registry read, report in `./reports/latest`, exit 3 naming the
two unpublished SN19 gateways.

### 3. Third-party adapters, documented and tested

`docs/ADAPTERS.md` section 7 shows the `pyproject.toml` entry for an
adapter package. Three tests load adapters through a faked entry point
group: a valid one is listed and buildable, a non-Adapter is refused, and
one that reuses a built-in name is refused.

### 4. A fresh real run that caught an outage

`reports/sample-2026-12-30/` (and its copy in `site/`): the default run on
2026-12-30 from this cloud machine, 3 min 9 s, bittensor SDK 11.3.18.

* SN91 Ephemeris publishes `GET https://api.cascade.industries/api/v1/models`
  on chain as an `open` owner operation; it answered
  `HTTP 503: {"error":"Failed to fetch models"}` on all 12 calls. The other
  five open subnet endpoints answered every call.
* Registry: still 7 of 9 endpoints published; SN19's EU and US East
  gateways still are not.
* SN19's nearest and US East gateways were 93 to 97 ms faster than each
  Opentensor node, its EU gateway 13 to 15 ms faster. No full ranking.

A test pins the gate result on this report, so the example in the README
is checked in CI.

### 9. Submit-day plan

`internal/SUBMIT-DAY.md` now plans for the earlier reading of the deadline:
submit at 12:30 PM IST, everything else moved earlier, and Checkpoint #3
added to the before-the-day list. The organiser question in OWNER-TODO
section 3 now also asks which deadline is right.

## After

| Criterion (weight) | A | B | C |
| --- | --- | --- | --- |
| Problem relevance (10%) | 7 | 8 | 6 |
| Practical utility (25%) | 8 | 8 | 7 |
| Technical execution (25%) | 8 | 8 | 8 |
| Originality (10%) | 7 | 7 | 7 |
| Developer experience (15%) | 7 | 7 | 8 |
| Interoperability (15%) | 8 | 8 | 8 |
| **Total / 100** | **76.5** | **77.5** | **74.5** |

Average after: **76.2** (from 69.8).

What moved: B now has a daily monitor with a real outage as its example
(utility, relevance); C installs with one command and finds the plugin
path documented (DX, interop); A sees an exit-code contract and tests for
it. Technical execution stays at 8 because the CI badge still shows no
run: enabling Actions (weakness 5) is worth about a point there from every
judge. The ceiling after that is a funded chat run (weakness 6).

## Checks

* `pytest`: 250 passed (was 228). `ruff check`, `ruff format --check` and
  `mypy` strict clean, on Python 3.13 with bittensor SDK 11.3.18.
* No em or en dashes in any changed or new file.
* Live site on 2026-12-30: `/`, `/sample/report`, `/sample-india/report`
  and `/sample-2026-12-24/report` answer 200; `/sample-2026-12-30/report`
  answers 404 until the owner redeploys.
* No credentials were used. The new sample needed none.

---

# Second pass, fresh judges (2026-12-30, later the same day)

Rules re-read on the HackQuest page the same afternoon: Track 2 weights
unchanged (10 / 25 / 25 / 10 / 15 / 15). Schedule unchanged: Checkpoint #3
Dec 28 16:00 to Jan 15 15:59, submission ends Jan 19 2027 15:59, with "All
schedules and deadlines are in UTC+8"; the rules text still says "Jan 19,
2027, 11:59PM (UTC+8)". Track 2 community prizes: 5 x $100, "determined by
community voting on the platform".

## Method

Three new judges, none of whom saw the scores above, scored `main` at commit
`c394858` from a fresh clone (Python 3.13, `pip install -e '.[dev]'`, 250
tests pass, ruff and mypy strict clean). Same scale: 0 to 10 per criterion,
total = weighted sum x 10.

* **D, owner of a subnet that is not built in.** Wants to watch their own
  published endpoint daily, without writing Python.
* **E, first-time user.** Measures time from the README to a useful
  answer, with `pipx` and no clone.
* **F, reliability reviewer.** Reads the gate and exit-code contract and
  asks what a monitor would miss.

## Before (commit `c394858`)

| Criterion (weight) | D | E | F |
| --- | --- | --- | --- |
| Problem relevance (10%) | 7 | 7 | 7 |
| Practical utility (25%) | 6 | 7 | 7 |
| Technical execution (25%) | 8 | 8 | 8 |
| Originality (10%) | 7 | 7 | 7 |
| Developer experience (15%) | 6 | 7 | 7 |
| Interoperability (15%) | 6 | 7 | 7 |
| **Total / 100** | **66.5** | **72.5** | **72.5** |

Average before: **70.5**. D scores lowest: the monitor story in the README
only works for the eight subnets that already have an adapter.

## Remaining weaknesses

| # | Weakness (judge) | Criterion | Status |
| --- | --- | --- | --- |
| 1 | Benchmarking any subnet that is not built in needs a Python adapter, even for a plain open GET endpoint the subnet already publishes on chain. "Monitor your subnet daily" is really "monitor one of these eight" (D) | Interop, Utility | **Fixed** (`ec41f61`) |
| 2 | The example monitor workflow says "commit a config" for your own targets, but nothing produces one, and a `pipx` user has no `tasks/` folder for a config to point at (D, E) | DX | **Fixed** (`ec41f61`) |
| 3 | The gates cover availability and registry drift but not latency: a service that answers every call at 5 s passes every gate (F) | Utility | **Fixed** (`b2becfc`) |
| 4 | The monitor quick start is far down a 344-line README; a subnet owner reads two screens before finding it (E) | DX | **Fixed** (`ec41f61`) |
| 5 | CI badge still has no run on `main` (all) | Execution | Owner: enable Actions |
| 6 | Not on PyPI, so the install line is `pipx install git+https://...` (E) | DX | Owner, optional: publishing is the owner's call |
| 7 | Chat suite never run live; only SN19's real commodity measured (D, F) | Utility | Owner, optional: needs a paid key or gamma |
| 8 | `/sample-2026-12-30/report` still 404 on the live site (E) | DX | Owner: redeploy |
| 9 | One vantage point per run (F) | Utility | Not fixed: stated in Limitations |

## Fixes

### 1 and 2. Any subnet's open endpoint, from config, with a generated config

* New built-in adapter `open_endpoint`
  (`src/subnetbench/adapters/open_endpoint.py`): `netuid` and `url` come
  from the config, `service` and `variant` are optional. GET only (a
  generic target must never change state), https only, no user name or
  password in the URL, no `{template}` parameters, redirects not followed.
  Any well-formed JSON answer conforms, because a generic target knows no
  schema. Target ids include the netuid (`open-endpoint.sn91.api-v1-models`),
  so two subnets publishing the same path do not collide.
* `Adapter.specialise(options)` lets a generic adapter take `netuid` and
  `service` per instance without changing the registered class;
  `subnetbench adapters` lists it as `any`.
* `subnetbench services N [N ...] --toml` prints a runnable config with one
  target per `open` GET operation without path parameters, deduplicated,
  each with its operation id and summary as a comment. Problems go to
  stderr; with nothing open it exits 1 and prints no config. A network URL
  with credentials is written without them, with a comment saying so.
  `--toml` and `--json` are mutually exclusive.
* Task paths may start with `<bundled>/` (the form reports already used):
  they resolve against the task sets shipped in the wheel, then an editable
  checkout. `..` and missing files are config errors. So a generated config
  runs after `pipx install` with no clone.
* README: a "Monitor your own subnet, no Python" section on the first
  screen after the two-minute tour. ADAPTERS.md: "Maybe you need no
  adapter". The example workflow says how to commit a generated config.

Verified live on 2026-12-30: `subnetbench services 91 --toml` read SN91's
8 published operations (5 open) and wrote 3 targets; the run took 26 s and
exited 3 because `listModels` still answered HTTP 503 (`{"error":"Failed to
fetch models"}`) on 6 of 6 calls, while `getPricing` answered every call
(median 57 ms). The third target, `getGammaBalance`, answered HTTP 400
("hotkey must be an ss58 address") because it needs a query parameter; the
generated config now says to add the parameter or delete such a target.
All three URLs were confirmed as published `open` owner operations. Also
run from a fresh virtualenv with the built wheel installed, from an empty
folder: the `<bundled>` task path resolved and the gate exited 3.

### 3. A latency gate

`--max-median-latency-ms MS` on `run` and `check`: fails when a target's
median latency is above `MS`, names the target and the value. Targets that
never answered have no latency and are left to the availability gate; a
report with no latency data at all fails the gate with a message. The flag
rejects 0, negatives, NaN, infinity and values above 600,000. Tests pin it
on the committed India sample (950 ms fails exactly SN19 dynamic at 975 ms
and US East at 1001 ms) and on the 2026-12-30 sample (SN91 has no latency).

## After (commit `b2becfc` plus docs)

| Criterion (weight) | D | E | F |
| --- | --- | --- | --- |
| Problem relevance (10%) | 7 | 7 | 7 |
| Practical utility (25%) | 8 | 7 | 8 |
| Technical execution (25%) | 8 | 8 | 8 |
| Originality (10%) | 7 | 7 | 7 |
| Developer experience (15%) | 7 | 8 | 7 |
| Interoperability (15%) | 8 | 8 | 7 |
| **Total / 100** | **76.5** | **75.5** | **75** |

Average after: **75.7** (from 70.5).

What moved: D can now monitor a subnet with no adapter, generated from the
chain (utility, interop, DX); E gets a three-command quick start on the
first screen that works after `pipx install` (DX, interop); F gets a
latency gate (utility). Technical execution stays at 8 for all three
because the CI badge still shows no run (weakness 5, owner). After that,
the remaining ceiling is a funded chat run (weakness 7).

## Checks

* `pytest`: 287 passed (was 250). `ruff check`, `ruff format --check` and
  `mypy` strict clean, Python 3.13, bittensor SDK 11.3.18.
* No em or en dashes in any changed or new file.
* No credentials used; nothing deployed, published or submitted.
