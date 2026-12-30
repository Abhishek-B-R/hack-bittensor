# Final submission day: Tuesday 19 Jan 2027

**Deadline: Tue 19 Jan 2027. Plan for 1:29 PM IST, submit by 12:30 PM IST.**
The page disagrees with itself. Its rules text says rosters lock at "Jan 19,
2027, 11:59PM (UTC+8)" (9:29 PM IST), and on 2026-12-24 its schedule data
read `2027-01-19T15:59:00Z` (also 9:29 PM IST). But re-read on 2026-12-30,
the schedule as shown says the submission window ends "Jan 19, 2027 15:59"
under "All schedules and deadlines are in UTC+8", which would be 1:29 PM
IST. Until the organisers answer (OWNER-TODO section 3), the earlier time
is the deadline. Winners: Sat 23 Jan 2027.

Paste-ready text for every field: `OWNER-TODO.md` section 1. Video script:
section 2. Site redeploy commands: section 0. Never commit `.env` or any
wallet file.

## Before the day (by Mon 18 Jan, 9 PM IST)

- [ ] Checkpoint #3 (Build in Public) posted before Fri 15 Jan, 1:29 PM IST
      (OWNER-TODO section 0b).
- [ ] Organisers answered the Checkpoint #1 question (OWNER-TODO section 3)?
      If they asked for anything, it is done.
- [ ] GitHub Actions tab: CI enabled and the latest run on `main` is green.
      If Actions cannot be enabled, delete the badge line at the top of the
      README.
- [ ] Site redeployed so `/sample-2026-12-30/report` is live (section 0
      commands), then open all four report links from the README.
- [ ] Demo video recorded (2 to 3 min), uploaded as YouTube Unlisted, link
      opens in a private window.

## On the day (IST)

| Time | Step | Done when |
| --- | --- | --- |
| 8:30 AM | `git pull`, then `pip install -e '.[dev]'` and `pytest && ruff check src tests && mypy` | All green |
| 8:45 AM | Optional fresh sample from a cloud machine: `subnetbench run --out reports/sample-2027-01-19`. Only if you will also update the README figures and the site the same morning | Report reviewed, or skipped on purpose |
| 9:30 AM | If a new sample was made: copy it into `site/`, add it to `site/index.html` and the freshness tests, redeploy, commit, push | Live link works |
| 10:00 AM | Final read of the README top section and `docs/PITCH.md` on GitHub (rendered) | No stale numbers or dates |
| 10:30 AM | Open HackQuest, project page, fill every field from section 1. Track: Developer Tools & Infrastructure. Do not claim the Build with Bittensor Subnets bonus unless the chat suite was run with real credentials and committed | All fields filled |
| 11:30 AM | Paste repository, live demo, video and pitch links; tick the pre-existing work disclosure (none) | Preview shows all links |
| **12:30 PM** | **Submit.** Screenshot the confirmation | Screenshot saved |
| 12:45 PM | Open the public project page in a private window: links work, video plays | Checked |
| 1:29 PM | Earliest possible deadline (schedule's 15:59 UTC+8). Do not change the repository after submitting unless a link is broken | Done |
| 9:29 PM | Latest possible deadline (rules' 11:59 PM UTC+8) | |

## If something breaks

* **Site down or redeploy fails:** point the "Live demo" field to
  `https://github.com/Abhishek-B-R/hack-bittensor/tree/main/reports` and say
  in the description that the HTML reports are in `reports/`.
* **CI red:** run the same commands locally and fix; if it is a flaky
  network test, do not disable it. Note the cause in the commit message.
* **Live run fails or numbers look wrong:** keep the committed samples; they
  are dated and real. Do not edit numbers by hand.
* **HackQuest form rejects long text:** use the one-line description and
  link the README for the rest.
