# WTC 2025–2027 Predictor

Next.js frontend + FastAPI/NumPy backend with precomputed ML probabilities.

## Local setup (from repository root)

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

## CricketData updates

Add repository secret **CRICAPI_KEY** in GitHub Settings → Secrets and variables → Actions. Do not put the actual key in a source file. Under Actions → Sync WTC results → Run workflow, run the first sync manually. Active Test checks are scheduled at minutes 02, 17, 32 and 47 of each hour. GitHub may delay scheduled runs. The updater writes result and ID snapshots and never trains the model.

On main, the workflow reserves requests before contacting CricketData. Each reservation is a small two-day Actions artifact named wtc-budget-COUNT-TURN-RUN-ATTEMPT. Keep these artifacts for at least 24 hours. The workflow counts the last 24 hours of reservations, including manual runs and failures, with a limit of 96 requests and one run per quarter-hour slot. Separate use of the same API key, including local runs, is outside that counter. A normal active poll uses one request. Concurrent Tests alternate the shared currentMatches page with rotating individual lookups because that page can omit matches. During the five scheduled Test days or while marked live, a missing ID can trigger hourly discovery. Between matches only the hourly discovery slot is used. Discovery reserves two requests for search and validation. It tracks upcoming/live Tests and newly completed outcomes, not innings scores. The original datasets stay unchanged. Existing completed results are never overwritten.

For local testing, copy .env.example to .env and fill in CRICAPI_KEY, then run:

```bash
python -m unittest discover -s backend/tests -p 'test_updates.py'
python -m backend.update_results --dry-run
python -m backend.update_results
```

The updater uses at most two currentMatches pages per run. Optional variable CRICDATA_SERIES_IDS (at most two comma-separated provider series IDs) enables additional series lookups. At 24 scheduled runs that is at most 96 calls/day including both series; manual runs/retries can exceed the free quota. Use fewer series IDs or less frequent runs if needed.

**Fixture data caveat:** the existing 71 fixtures have month-only dates and hardcoded results; the historical schedule/standings have not been independently verified. Automatically match by team pair + numbered Test + scheduled month; ambiguous, rescheduled or unknown fixtures are skipped. For a verified provider match ID, edit backend/data/provider_match_ids.json with internal match ID as key and CricketData ID as value. Do not guess IDs. Correct erroneous base fixtures in both original JSON datasets and regenerate predictions as needed. No automatic over-rate penalty corrections or historical audit. Match status comes from periodic snapshots. Provider coverage, licensing and availability must be confirmed before public launch.

## Vercel (two projects from the same repository)

1. Backend: choose the FastAPI framework, repository root (not backend/), Python 3.12. Root main.py exports the existing app and root requirements.txt includes inference-only dependencies. Set WTC_RESULTS_URL to https://raw.githubusercontent.com/Sandeep9687/wtc-ai-predictor/main/backend/data/live_results.json. Deploy and open /docs and /api/wtc-state.
2. Frontend: choose Next.js with root directory frontend. Set BACKEND_URL to your backend deployment origin (https://...vercel.app, no /api suffix). Deploy. For a public website the backend must accept the frontend rewrite requests without deployment protection blocking them.
3. Browser refreshes the website data every five minutes and after selections. API reads the GitHub result snapshot (60-second per-instance cache, falling back to last available/bundled data on fetch failure); raw GitHub caching can add delay. No database or Vercel Cron required. GitHub Actions commits persist independent of Vercel redeploys.

ML training remains local: install backend/requirements.txt if you need to regenerate predictions; see backend/data_pipeline.py and backend/ml_predictor.py. The model uses simulated training data, not independently validated historical training observations.

## Standings reconciliation — 9 December 2026

Seven previously missing November results and the Pakistan/Sri Lanka penalty deductions were reconciled to the published 8 December standings (51 completed matches, 20 remaining). Exact dates for Australia–New Zealand, South Africa–England and India–Australia were added. The June 2025 Sri Lanka–Bangladesh results were also corrected to their actual order. The original historical dataset is not fully audited match-by-match; do not rerun the old hardcoded seed script without reconciling its contents first. The API matching now allows a one-day UTC/local-date difference for numbered Tests.

Sources: https://www.icc-cricket.com/news/pakistan-sri-lanka-handed-big-wtc27-points-deduction ; https://www.icc-cricket.com/tournaments/world-test-championship/news/pakistan-secure-wtc27-series-win-over-sri-lanka ; https://www.icc-cricket.com/news/mulder-s-seven-for-seals-dominant-wtc27-win-for-south-africa ; https://www.icc-cricket.com/tournaments/world-test-championship/news/west-indies-clinch-wtc27-series-after-stalemate-in-sylhet ; https://www.icc-cricket.com/tournaments/world-test-championship/news/rain-puts-dampener-on-wtc27-final-hopes-for-new-zealand-india ; https://crictime.com/rankings/test-championship (8 Dec table); https://www.ecb.co.uk/news/4455456 ; https://www.cricket.com.au/news/4473637 ; https://www.icc-cricket.com/news/india-announce-schedule-for-blockbuster-home-season .

Series discovery runs with a two-request budget in eligible hourly slots. Set CRICDATA_SERIES_IDS if provider naming or coverage prevents discovery. To test: python -m backend.update_results --dry-run --discover-series. The log now shows the number of Tests received, not just all-format matches. Provider live coverage must still be verified with the configured key.

## AI Insights
Upcoming/live matches show the last five completed Tests recorded in the current WTC dataset (newest first), current-cycle head-to-head, and venue records from the Cricsheet men's Test sample. Ground history is not necessarily all-time coverage. City aliases are based on the scheduled venue assumptions; confirm venue changes and update aliases as needed. The historical source is [Cricsheet](https://cricsheet.org/downloads/) under ODC-BY 1.0 ([license](https://cricsheet.org/licensing/)). Missing venues/records are marked unavailable. Existing probabilities and standings logic are unchanged. No extra CricketData calls. Run locally from the root: `python -m backend.refresh_ground_records`. The Refresh Test ground records workflow refreshes the snapshot daily. Tests: `python -m unittest discover -s backend/tests -p 'test_insights.py'`.

## Qualification dashboard (preview)
The existing layout is retained: match cards and AI Insights on the left, standings on the right. The toolbar fills unselected matches with the model's most likely outcomes, resets predictions, or shares a URL. Qualification odds use the existing simulation. PCT ranges are individual exact bounds under fixed picks and no new penalties. The path explorer searches up to 16,000 sampled outcomes and returns a concrete example when found, not a proven minimum or elimination result. Match importance is available in AI Insights. No new API keys or dependencies. Test: `python -m unittest discover -s backend/tests` and from frontend `npm run build`.

### Dashboard refinements
Desktop keeps the header and controls visible, and the match schedule and analytics have independent scroll regions. Mobile keeps regular vertical page scrolling. A transparent +10 percentage-point home-win adjustment (capped at the available away-win probability) is applied at fixture load time for India, South Africa, England, Australia and New Zealand only; draw stays unchanged after normalization. This is an extra heuristic on top of the existing model, not a calibrated estimate. Change HOME_ADVANTAGE_BONUS in backend/home_advantage.py to tune it. Completed results and fixture data are untouched. All API simulation paths and Auto Predict use the same adjusted probabilities. Flag images use Flagpedia (https://flagpedia.net/download/api) and the historic West Indies cricket flag from Wikimedia Commons (https://commons.wikimedia.org/wiki/File:WestIndiesCricketFlagPre1999.svg); no emoji country-code fallback. The flag assets are external and require browser network access; team names remain visible if an image fails.


### Simple result cards
The website displays team names, date/venue, and win/loss/draw or live status only. No scorecards, historical score imports, or head-to-head section. Already completed results remain locked. CricketData updates only originally unfinished matches, with priority for known provider IDs. GitHub's scheduled workflow runs on the default branch; preview changes are tested on the feature branch. API coverage and exact fixture matching remain prerequisites for automatic updates. Run `python -m backend.update_results --dry-run --discover-series` to check the integration locally, or omit `--dry-run` to save updates.

### Completed fixture metadata
All 51 originally completed fixtures now have researched local start dates and named grounds. Match cards display abbreviated month and year (MMM YYYY, e.g. Aug 2026); exact ISO dates remain stored for provider matching and chronology. Sources: NZC's WTC archive (https://archive.nzc.nz/Events/ICC_World_Test_Championship_2025_to_2026-27.html), ICC's West Indies/Pakistan schedule (https://www.icc-cricket.com/news/pakistan-tests-locked-in-as-west-indies-confirm-home-season), Sri Lanka/India schedule (https://www.icc-cricket.com/news/india-set-for-sri-lanka-test-challenge), Bangladesh/West Indies schedule (https://www.icc-cricket.com/tournaments/world-test-championship/news/bangladesh-reveal-schedule-for-crucial-west-indies-wtc-series), PCB venue correction (https://www.pcb.com.pk/press-release-detail/second-test-match-between-pakistan-and-sri-lanka-relocated-from-lahore-to-rawalpindi.html), BCCI New Zealand series (https://www.bcci.tv/series/international/34154bc1-ebbf-4109-ba78-67cf9cf7aafa/india-in-new-zealand-9298). Existing outcomes and penalties were intentionally preserved in this metadata-only change. Known discrepancy: Bangladesh won the first Australia–Bangladesh Test and Australia won the second, whereas the original dataset reverses these results. Series aggregate standings are unaffected. See https://liveplayscore.com/cricket-live-score/world-test-championship-live-scores/results and https://dailyasianage.com/news/356949/clinical-australia-down-bangladesh-to-level-test-series. Historical model features and probabilities are not retrained by this metadata change.

### Production sync recovery — 14 December 2026
Perth's 9–13 December Australia–New Zealand Test was recorded as a draw, independently verified against the [ICC report](https://www.icc-cricket.com/tournaments/world-test-championship/news/state-of-play-as-the-icc-world-test-championship-2025-27-resumes) and [NZC scorecard](https://archive.nzc.nz/Scorecards/1446/1446820.html). The prior workflow queried two pages of global recent matches and gated targeted discovery on narrow UTC hours; actual scheduled runs were delayed and omitted this Test. The new updater prioritizes due series every run, remembers validated provider match/series IDs, checks individual matches, retries overdue fixtures for 45 days, logs unresolved matches, and caps standalone CLI runs at four requests. Series search/lookup is still subject to provider coverage and naming. The daily Cricsheet ground refresh now also recovers exact-date, exact-team completed results when available, without extra provider quota; it never replaces locked outcomes. Both writing workflows share concurrency on main. No scores or UI layout changes. Historical ground data may lag, so recovery is not guaranteed immediately after a match. The new tests mock provider responses and verify fallback form propagation. No new credentials required.

Multiple possible series names are probed in rotation; only a series containing a uniquely matching fixture is cached. The shared feed can update multiple simultaneous Tests in one request.

### Production verification — 16 December 2026
The remaining three Australia–New Zealand and three South Africa–England matches have persisted CricketData IDs and series IDs. Corrected the reversed August 2026 Australia–Bangladesh outcomes using the two ICC match reports linked in fixture metadata. Aggregate points are unchanged; recent form is corrected. Added regression coverage for two simultaneous active series, live-to-final direct lookups and subsequent recent-form changes. Browser data refreshes every five minutes; active sync is scheduled every 15 minutes but actual runner starts may be substantially delayed. Cricsheet is a separate daily fallback. No new credentials or paid services.
