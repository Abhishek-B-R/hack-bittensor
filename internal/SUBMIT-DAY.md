# Final submission day: Tuesday 19 Jan 2027

**Hard deadline: Tue 19 Jan 2027, 9:29 PM IST** (23:59 UTC+8, 15:59 UTC; the
page's schedule data says `2027-01-19T15:59:00Z`). Aim to be done by
**6:00 PM IST**. Winners: Sat 23 Jan 2027, 9:29 PM IST.

Paste-ready text for every field: `OWNER-TODO.md` section 1. Video script:
section 2. Site redeploy commands: section 0. Never commit `.env` or any
wallet file.

## Before the day (by Mon 18 Jan, 9 PM IST)

- [ ] Organisers answered the Checkpoint #1 question (OWNER-TODO section 3)?
      If they asked for anything, it is done.
- [ ] GitHub Actions tab: CI enabled and the latest run on `main` is green.
      If Actions cannot be enabled, delete the badge line at the top of the
      README.
- [ ] Site redeployed so `/sample-2026-12-24/report` is live (section 0
      commands), then open all three report links from the README.
- [ ] Demo video recorded (2 to 3 min), uploaded as YouTube Unlisted, link
      opens in a private window.

## On the day (IST)

| Time | Step | Done when |
| --- | --- | --- |
| 10:00 AM | `git pull`, then `pip install -e '.[dev]'` and `pytest && ruff check src tests && mypy` | All green |
| 10:30 AM | Optional fresh sample from a cloud machine: `subnetbench run --out reports/sample-2027-01-19`. Only if you will also update the README figures and the site the same day | Report reviewed, or skipped on purpose |
| 12:00 PM | If a new sample was made: copy it into `site/`, add it to `site/index.html` and the freshness tests, redeploy, commit, push | Live link works |
| 1:00 PM | Final read of the README top section and `docs/PITCH.md` on GitHub (rendered) | No stale numbers or dates |
| 2:00 PM | Open HackQuest, project page, fill every field from section 1. Track: Developer Tools & Infrastructure. Do not claim the Build with Bittensor Subnets bonus unless the chat suite was run with real credentials and committed | All fields filled |
| 3:00 PM | Paste repository, live demo, video and pitch links; tick the pre-existing work disclosure (none) | Preview shows all links |
| 4:00 PM | **Submit.** Screenshot the confirmation | Screenshot saved |
| 4:15 PM | Open the public project page in a private window: links work, video plays | Checked |
| 6:00 PM | Buffer ends. Do not change the repository after submitting unless a link is broken | Done |
| 9:29 PM | Hard deadline | |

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
