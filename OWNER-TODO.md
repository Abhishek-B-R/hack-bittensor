# Owner to-do

Nothing below has been done. No account was created, nothing was submitted
or posted, and no money or tokens were spent.

## 0. Urgent: Checkpoint #2 closes Dec 25 2026, 23:59 UTC+8

Checkpoint #2 (Working Prototype) is still open. The page says "All
hackathon checkpoints must be submitted via Typeform before their respective
deadlines". Submit it now with the repository link and the sample report:

* Form: https://xsxo494365r.typeform.com/to/tUCKuQgw
* It asks for: functional prototype or PoC, initial Bittensor integration,
  core functionality, repository and documentation. All of these exist in
  this repo; reuse the text in section 1.

Checkpoint #1 (Project Proposal, closed Dec 9) was missed. Ask the organisers
about it (section 3).

## 1. HackQuest submission fields (paste-ready)

**Project name**

subnetbench

**Track**

Developer Tools & Infrastructure

**One-line description**

Benchmark Bittensor subnet services with paired statistics, and refuse
rankings the data does not support.

**Description**

subnetbench is an open-source CLI and Python library that sends the same
task set to several Bittensor subnet services and reports availability,
latency, cost and a quality score for each, with confidence intervals and
paired statistical tests (Wilcoxon signed-rank, exact McNemar, Holm
correction). It prints a ranking only when every pair is significantly and
meaningfully different; otherwise it says so and lists the comparisons that
are supported. It also reads each subnet's public metagraph (validators,
miners, emissions, incentive concentration) and writes a static HTML report
plus JSON.

It runs with no TAO, wallet, key or account. Out of the box it benchmarks
SN19's RPC gateways against the public Opentensor nodes, measures the open
service endpoints of SN64, SN23, SN28, SN53, SN91 and SN22 found in the
on-chain services registry, and summarises their metagraphs. A chat suite
across four inference subnets (SN64, SN53, SN28, SN23) is built in and runs
when an API key or a gamma-funded hotkey is supplied. Each subnet is one
adapter file; there is a guide for writing new ones.

In the committed sample run, SN19's nearest gateway answered about 80 ms
faster than the Opentensor nodes, but its keyless tier failed every
historical-block query and was rate limited on some calls; the report shows
all of it, and declines a full ranking.

**How it uses Bittensor**

On-chain services registry (`btcli service`) to find what each subnet
exposes; official bittensor SDK for metagraph reads and btauth/1 request
signing; SN19 as an RPC commodity; open endpoints of six more subnets.

**Tech stack**

Python 3.11, bittensor SDK 11, httpx, pydantic, pytest, ruff, mypy (strict).

**GitHub repository**

https://github.com/Abhishek-B-R/hack-bittensor

(The repository must be public before submitting.)

**Setup**

`pip install -e .` then `subnetbench run`. See README.

**Demo video**

Record using the script in section 2, upload (YouTube unlisted or Loom), paste the link.

**Pitch / go-to-market summary**

Link to `docs/PITCH.md` in the repository, or paste its contents.

**Pre-existing work disclosure**

None. The repository was created for this hackathon and all code was written
during it.

**Team**

Solo (fill in your HackQuest profile).

## 2. Demo video script (about 3 minutes)

1. **0:00 Problem (20 s).** "Picking a subnet service today means trusting
   dashboards about emissions, or a benchmark with five calls and a winner.
   subnetbench measures the service itself and only ranks what the data
   supports."
2. **0:20 Install and run (30 s).** Terminal: `pip install -e .`, then
   `subnetbench run`. Point out: no TAO, no wallet, no key. While it runs,
   explain the rounds: same task to every target, shuffled order, paced to
   respect public node limits.
3. **0:50 Results in the terminal (20 s).** Medians and quality per target;
   then the line "latency: no ranking supported by the data". Say why that
   is a feature.
4. **1:10 HTML report (60 s).** Open `reports/sample/report.html`.
   * RPC table: SN19's nearest gateway about 80 ms faster than the
     Opentensor nodes, its EU gateway not separable from them, with CIs.
     Errors column: HTTP 429 from the keyless tier, counted as unavailable.
   * Correctness by task: SN19 keyless fails `historical-block-hash`
     (free tier limited to 10,000 blocks). Available, but wrong, and one
     task of eight is not enough to claim a quality difference.
   * Verdicts: expand "Unresolved pairs": EU gateway vs Opentensor not
     separable; a real but sub-10 ms difference counts as a tie.
   * Supported statements with Holm p-values.
   * Price table: 24 models offered by two or more subnets.
   * Metagraph: SN23 pays one miner, SN22 spreads incentive over 244.
5. **2:10 Extensibility (30 s).** Show `btcli service show --netuid 19`,
   then `src/subnetbench/adapters/sn19_blockmachine.py` and
   `docs/ADAPTERS.md`: one file per subnet.
6. **2:40 Reproducibility (15 s).** `pytest` passing; mention record and
   replay, and that the tests replay real SN19 traffic.
7. **2:55 Close (5 s).** "With credentials, the same harness compares chat
   inference across four subnets. MIT licensed."

## 3. Question for the organisers

Send in the hackathon Discord or the HackQuest contact channel:

> Hi, I am building subnetbench for the Developer Tools & Infrastructure
> track (repository: https://github.com/Abhishek-B-R/hack-bittensor). I
> missed Checkpoint #1 (Project Proposal, closed Dec 9) and am submitting
> Checkpoint #2 before it closes on Dec 25. Is a project that missed
> Checkpoint #1 still eligible for judging and prizes? If so, would you like
> me to send the proposal content (description, architecture, integration
> plan, roadmap) now, and where? Thank you.

## 4. Before final submission (deadline Jan 19 2027, 23:59 UTC+8)

* Make the repository public.
* Optional, for Track 3 or a stronger demo: get a Chutes or engy API key (or
  spend gamma), run `subnetbench run -c configs/chat.toml`, review the
  report, commit it as `reports/chat-sample/`, and update the README.
  Only then consider claiming the Build with Bittensor Subnets multi-subnet
  bonus.
* Re-run `subnetbench run --out reports/sample` close to the deadline if you
  want fresher numbers, and update the figures quoted in the README and in
  section 1 above.
* Record and upload the demo video; paste the link.
