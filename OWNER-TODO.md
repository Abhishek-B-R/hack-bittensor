# Owner to-do

Nothing below has been done. No account was created, nothing was submitted
or posted, and no money or tokens were spent.

## 0. Urgent: Checkpoint #2 closes Dec 25 2026, 23:59 UTC+8 (Dec 25, 9:29 PM IST)

Form: https://xsxo494365r.typeform.com/to/tUCKuQgw

The form has exactly eight questions (read from the form's own definition on
2026-12-24). Paste the answers below in order. Seven are ready now; only
question 8 needs one action from you first.

**1. Your Name** (required, short text)

Abhishek B R

**2. Project Name** (required, short text)

subnetbench

**3. Your Telegram Account** (required, short text)

Your Telegram username, written as @yourhandle. (Not stored in this repo.)

**4. Your E-mail Address** (optional)

The address you use for HackQuest, so organiser mail reaches you.

**5. Project Description** (required, short text: one line, no line breaks)

subnetbench is an open-source CLI and Python library that benchmarks Bittensor subnet services: it sends the same tasks to several subnet services and reports availability, latency, cost and a quality score with confidence intervals and paired statistical tests (Wilcoxon, exact McNemar, Holm), and prints a ranking only when the data supports it. It reads the on-chain services registry with the official bittensor SDK, checks every benchmarked endpoint against what its subnet publishes there, and runs with no TAO or wallet: the working prototype benchmarks SN19's RPC gateways against the public Opentensor nodes, measures the open endpoints of six more subnets and summarises their metagraphs. Live sample report: https://subnetbench.abhishekbr.workers.dev

If the box refuses text that long, paste this shorter version instead:

subnetbench benchmarks Bittensor subnet services (latency, availability, cost, quality) with paired statistical tests and ranks them only when the data supports it. Works with no TAO or wallet. Live report: https://subnetbench.abhishekbr.workers.dev

**6. Selected Track** (required, dropdown)

Bittensor Developer Tools & Infrastructure

**7. GitHub Repository URL** (required, website)

https://github.com/Abhishek-B-R/hack-bittensor

(Checked 2026-12-24: the repository is public.)

**8. Demo/Pitch Video Link (First Draft)** (required, website)

The form will not submit without a link here, and no video exists yet. It
says "first draft", so a rough recording is enough:

1. Record the script in section 2 as a screen recording (phone or laptop is
   fine; 2 to 3 minutes; you can skip the live `subnetbench run` and just
   open the live site and the GitHub page).
2. Upload to YouTube as **Unlisted** (or Loom), and check the link opens in
   a private window.
3. Paste that link here.

Allow 30 to 45 minutes for this. Start no later than Dec 25, 8:00 PM IST.

Only if you truly cannot record in time: paste
https://github.com/Abhishek-B-R/hack-bittensor/blob/main/docs/PITCH.md
(the written pitch). The field accepts any web link, but it asks for a
video, so a pitch page is weaker; replace it with a real video in the final
submission.

After submitting, take a screenshot of the confirmation screen and keep it.

### Background on the checkpoints

Checkpoint #1 (Project Proposal, closed Dec 9) was missed. What the rules say
(HackQuest page read 2026-12-22): the checkpoints are not in the "Submission
Requirements", not in any judging criteria, and nothing says a missed one
disqualifies a team. The only stated disqualification reasons in the platform
are "Not deployed on designated ecosystem", "Does not fit any prize tracks" and
"Incomplete project". Registration and Submission both show "Live" until Jan 19
2027 15:59 UTC (23:59 UTC+8), so late entrants can still register and submit.
The page does say checkpoints "must be submitted via Typeform before their
respective deadlines", so ask the organisers (section 3) and submit
Checkpoint #2 now. Dec 25 23:59 UTC+8 is Dec 25, 9:29 PM IST.

Live site: https://subnetbench.abhishekbr.workers.dev (sample reports, no
install). Redeploy after changing `site/`, from the repo root, with the
Cloudflare profile for abhishek.br.work@gmail.com:

```bash
npx wrangler auth activate abhishek-br-work
npx wrangler whoami   # must show abhishek.br.work@gmail.com
npx wrangler deploy --name subnetbench --assets site --compatibility-date 2026-12-01
```

To refresh the site after a new sample run, copy
`reports/sample/report.{html,json}` (and `sample-india`) into `site/`; a test
fails if they drift apart.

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
service endpoints of SN64, SN23, SN28, SN53, SN91 and SN22, and summarises
their metagraphs. It reads the chain's services registry with the official
SDK: `subnetbench services` lists what each subnet publishes and which
operations need no wallet, and every run checks each benchmarked endpoint
against what its subnet publishes on chain, so a drifted URL is flagged
instead of silently measured. Paid requests are signed only for the hotkey
the chain names as the service's publisher. A chat suite
across four inference subnets (SN64, SN53, SN28, SN23) is built in and runs
when an API key or a gamma-funded hotkey is supplied. Each subnet is one
adapter file; there is a guide for writing new ones.

In the committed sample run, SN19's nearest gateway answered about 70 ms
faster than the Opentensor nodes, but its keyless tier failed every
historical-block query and its EU gateway was several hundred ms slower; the
report shows all of it, and declines a full ranking. Two days later the EU
gateway was 14 to 18 ms faster than the Opentensor nodes, which is why the
report gives intervals and never a ranking from one run; that run also
showed that SN19's EU and US East gateways are not published on chain.

**How it uses Bittensor**

Official bittensor SDK for three chain reads (the services registry via
`bittensor.services`, every benchmarked endpoint checked against it on each
run; metagraphs; the publisher hotkey that btauth/1 requests are signed
for); SN19 used for its real commodity (Subtensor JSON-RPC); the open
endpoints of six more subnets.

**Tech stack**

Python 3.11+, bittensor SDK 11.3.8+, httpx, pydantic, pytest, ruff, mypy
(strict), GitHub Actions CI.

**GitHub repository**

https://github.com/Abhishek-B-R/hack-bittensor

(Public, checked 2026-12-24.)

**Setup**

`pip install -e .` then `subnetbench run`. See README.

**Live demo**

https://subnetbench.abhishekbr.workers.dev

**Demo video**

Record using the script in section 2, upload (YouTube unlisted or Loom), paste the link.
The rules ask only for a "demo video or live product walkthrough" and state
no length limit; keep it under three minutes.

**Pitch / go-to-market summary**

Link to `docs/PITCH.md` in the repository, or paste its contents.

**Pre-existing work disclosure**

None. The repository was created for this hackathon and all code was written
during it.

**Team**

Solo (fill in your HackQuest profile).

## 2. Demo video script (under 3 minutes)

1. **0:00 Problem (20 s).** "Picking a subnet service today means trusting
   dashboards about emissions, or a benchmark with five calls and a winner.
   subnetbench measures the service itself and only ranks what the data
   supports."
2. **0:20 Install and run (30 s).** Terminal: `pip install -e .`, then
   `subnetbench run`. Point out: no TAO, no wallet, no key. While it runs,
   explain the rounds: same task to every target, shuffled order, paced to
   respect public node limits.
3. **0:50 Results in the terminal (20 s).** Medians and quality per target;
   then a line like "latency: No ranking: 6 of 15 pairs do not support the
   order". Say why that is a feature.
4. **1:10 HTML report (60 s).** Open the live site, then the sample report
   (also `reports/sample/report.html`). Start on "What the data supports" and
   "Why there is no ranking here", then the latency distribution chart.
   * RPC table: SN19's nearest gateway about 70 ms faster than the
     Opentensor nodes, its EU gateway far slower in this run, with CIs.
   * Correctness by task: SN19 keyless fails `historical-block-hash`
     (free tier limited to 10,000 blocks). Available, but wrong, and one
     task of eight is not enough to claim a quality difference.
   * Verdicts: expand "Unresolved pairs": US East gateway vs Opentensor
     not separable; a real but sub-10 ms difference counts as a tie.
   * Supported statements with Holm p-values.
   * Price table: 24 models offered by two or more subnets.
   * Metagraph: SN23 pays one miner, SN22 spreads incentive over 244.
   * Second report (laptop in India): same code, RPC medians 760 to 1001 ms,
     SN19 not faster. "Latency belongs to a vantage point."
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

## 4. Before final submission (deadline Jan 19 2027, 23:59 UTC+8 = 9:29 PM IST)

The step-by-step plan for the day is in `internal/SUBMIT-DAY.md`.

* Redeploy the site (commands in section 0). Since 2026-12-24 the README
  links to `/sample-2026-12-24/report`, which exists in `site/` but is not
  live until you redeploy.
* Open the repository's Actions tab on GitHub. The CI workflow was pushed on
  2026-12-24 but GitHub had started no run by the end of that session. If
  Actions is disabled, enable it, then use "Run workflow" on CI once and
  check it is green. If it cannot be enabled, delete the CI badge line at the
  top of the README rather than show a badge with no status.
* Keep the repository public.
* Optional, for Track 3 or a stronger demo: get a Chutes or engy API key (or
  spend gamma), run `subnetbench run -c configs/chat.toml`, review the
  report, commit it as `reports/chat-sample/`, and update the README.
  Only then consider claiming the Build with Bittensor Subnets multi-subnet
  bonus.
* Re-run `subnetbench run --out reports/sample` close to the deadline if you
  want fresher numbers (run it from a cloud machine; from a home connection
  it takes up to 15 minutes and the latencies differ), update the figures
  quoted in the README and in section 1 above, copy the report into `site/`
  and redeploy (section 0).
* Record and upload the demo video; paste the link.
