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

Add repository secret **CRICAPI_KEY** in GitHub Settings → Secrets and variables → Actions. Do not put the actual key in a source file. Under Actions → Sync WTC results → Run workflow, run the first sync manually. Scheduled runs are hourly (minute 17 UTC); GitHub may delay or disable schedules for inactive repositories. The updater writes only backend/data/live_results.json and never trains the model. The original datasets stay unchanged. Existing completed results are never overwritten.

For local testing, copy .env.example to .env and fill in CRICAPI_KEY, then run:

```bash
python -m unittest discover -s backend/tests -p 'test_updates.py'
python -m backend.update_results --dry-run
python -m backend.update_results
```

The updater uses at most two currentMatches pages per run. Optional variable CRICDATA_SERIES_IDS (at most two comma-separated provider series IDs) enables additional series lookups. At 24 scheduled runs that is at most 96 calls/day including both series; manual runs/retries can exceed the free quota. Use fewer series IDs or less frequent runs if needed.

**Fixture data caveat:** the existing 71 fixtures have month-only dates and hardcoded results; the historical schedule/standings have not been independently verified. Automatically match by team pair + numbered Test + scheduled month; ambiguous, rescheduled or unknown fixtures are skipped. For a verified provider match ID, edit backend/data/provider_match_ids.json with internal match ID as key and CricketData ID as value. Do not guess IDs. Correct erroneous base fixtures in both original JSON datasets and regenerate predictions as needed. No automatic over-rate penalty corrections or historical audit. Live scores are hourly snapshots, not ball-by-ball. Provider coverage, licensing and availability must be confirmed before public launch.

## Vercel (two projects from the same repository)

1. Backend: choose the FastAPI framework, repository root (not backend/), Python 3.12. Root main.py exports the existing app and root requirements.txt includes inference-only dependencies. Set WTC_RESULTS_URL to https://raw.githubusercontent.com/Sandeep9687/wtc-ai-predictor/main/backend/data/live_results.json. Deploy and open /docs and /api/wtc-state.
2. Frontend: choose Next.js with root directory frontend. Set BACKEND_URL to your backend deployment origin (https://...vercel.app, no /api suffix). Deploy. For a public website the backend must accept the frontend rewrite requests without deployment protection blocking them.
3. Browser refreshes the website data every five minutes and after selections. API reads the GitHub result snapshot (60-second per-instance cache, falling back to last available/bundled data on fetch failure); raw GitHub caching can add delay. No database or Vercel Cron required. GitHub Actions commits persist independent of Vercel redeploys.

ML training remains local: install backend/requirements.txt if you need to regenerate predictions; see backend/data_pipeline.py and backend/ml_predictor.py. The model uses simulated training data, not independently validated historical training observations.

## Standings reconciliation — 9 December 2026

Seven previously missing November results and the Pakistan/Sri Lanka penalty deductions were reconciled to the published 8 December standings (51 completed matches, 20 remaining). Exact dates for Australia–New Zealand, South Africa–England and India–Australia were added. The June 2025 Sri Lanka–Bangladesh results were also corrected to their actual order. The original historical dataset is not fully audited match-by-match; do not rerun the old hardcoded seed script without reconciling its contents first. The API matching now allows a one-day UTC/local-date difference for numbered Tests.

Sources: https://www.icc-cricket.com/news/pakistan-sri-lanka-handed-big-wtc27-points-deduction ; https://www.icc-cricket.com/tournaments/world-test-championship/news/pakistan-secure-wtc27-series-win-over-sri-lanka ; https://www.icc-cricket.com/news/mulder-s-seven-for-seals-dominant-wtc27-win-for-south-africa ; https://www.icc-cricket.com/tournaments/world-test-championship/news/west-indies-clinch-wtc27-series-after-stalemate-in-sylhet ; https://www.icc-cricket.com/tournaments/world-test-championship/news/rain-puts-dampener-on-wtc27-final-hopes-for-new-zealand-india ; https://crictime.com/rankings/test-championship (8 Dec table); https://www.ecb.co.uk/news/4455456 ; https://www.cricket.com.au/news/4473637 ; https://www.icc-cricket.com/news/india-announce-schedule-for-blockbuster-home-season .

Automatic series discovery is attempted on manual workflow runs and three UTC hours daily (00, 08, 16), when no explicit series IDs are configured, for one dated Test starting within seven days before or one day after the current date. It uses the documented series search and series_info endpoints and refuses ambiguous IDs. This adds up to two requests per discovery attempt (normally at most six per day). Set CRICDATA_SERIES_IDS if provider naming or coverage prevents discovery. To test: python -m backend.update_results --dry-run --discover-series. The log now shows the number of Tests received, not just all-format matches. Provider live coverage must still be verified with the configured key.

## AI Insights
Upcoming/live matches show the last five completed Tests recorded in the current WTC dataset (newest first), current-cycle head-to-head, and venue records from the Cricsheet men's Test sample. Ground history is not necessarily all-time coverage. City aliases are based on the scheduled venue assumptions; confirm venue changes and update aliases as needed. The historical source is [Cricsheet](https://cricsheet.org/downloads/) under ODC-BY 1.0 ([license](https://cricsheet.org/licensing/)). Missing venues/records are marked unavailable. Existing probabilities and standings logic are unchanged. No extra CricketData calls. Run locally from the root: `python -m backend.refresh_ground_records`. The Refresh Test ground records workflow refreshes the snapshot daily. Tests: `python -m unittest discover -s backend/tests -p 'test_insights.py'`.

## Qualification dashboard (preview)
The existing layout is retained: match cards and AI Insights on the left, standings on the right. The toolbar fills unselected matches with the model's most likely outcomes, resets predictions, or shares a URL. Qualification odds use the existing simulation. PCT ranges are individual exact bounds under fixed picks and no new penalties. The path explorer searches up to 16,000 sampled outcomes and returns a concrete example when found, not a proven minimum or elimination result. Match importance is available in AI Insights. No new API keys or dependencies. Test: `python -m unittest discover -s backend/tests` and from frontend `npm run build`.

### Dashboard refinements
Desktop keeps the header and controls visible, and the match schedule and analytics have independent scroll regions. Mobile keeps regular vertical page scrolling. A transparent +10 percentage-point home-win adjustment (capped at the available away-win probability) is applied at fixture load time for India, South Africa, England, Australia and New Zealand only; draw stays unchanged after normalization. This is an extra heuristic on top of the existing model, not a calibrated estimate. Change HOME_ADVANTAGE_BONUS in backend/home_advantage.py to tune it. Completed results and fixture data are untouched. All API simulation paths and Auto Predict use the same adjusted probabilities. Flag images use Flagpedia (https://flagpedia.net/download/api) and the historic West Indies cricket flag from Wikimedia Commons (https://commons.wikimedia.org/wiki/File:WestIndiesCricketFlagPre1999.svg); no emoji country-code fallback. The flag assets are external and require browser network access; team names remain visible if an image fails.

### Head-to-head history and scorecards
Import locally with `python -m backend.refresh_match_archive` (no CricketData calls). It reads the Scorecard identifiers and home-series headings from the published 2019–21, 2021–23 and 2023–25 WTC articles (https://en.wikipedia.org/wiki/2019%E2%80%932021_World_Test_Championship, https://en.wikipedia.org/wiki/2021%E2%80%932023_World_Test_Championship, https://en.wikipedia.org/wiki/2023%E2%80%932025_World_Test_Championship), then joins those IDs to [Cricsheet men's Test JSON](https://cricsheet.org/downloads/) (ODC-BY 1.0). It fails closed if scorecard links cannot be parsed reliably. Archive coverage is shown per cycle; absence of an archived match is not proof it never occurred. Neutral finals are not counted as home/away. Recent completed fixture scorecards are enriched only when team pair, exact date or month plus Test number, and stored result agree. Existing standings/outcomes are never overwritten. Upcoming/current fixture dates, venues and results that do not match the archive require separate verification. Live API updates now persist available innings scores and venue on completion; older completed updates may lack these fields. Innings totals are derived from delivery totals plus innings penalty runs; not a full batting/bowling card. The West Indies flag is the Cricbuzz team image (https://www.cricbuzz.com/cricket-team/west-indies/10), with historic Wikimedia fallback; review image usage rights before public deployment. The new workflow writes only to the branch that triggered it, and scheduled refreshes run on the default branch. Tests: `python -m unittest discover -s backend/tests -p 'test_match_archive.py'`.

### CricketData completed-score backfill
The updater now enriches already-completed fixtures when the verified match identity and outcome agree, using CricketData series search, series_info and match_info. It does not replace official locked outcomes on conflicting provider data; conflicts are reported. Run `python -m backend.update_results --backfill --max-requests 30` (omit --dry-run to persist). Repeated runs rotate through missing-score series using score_backfill_state.json. The preview workflow uses the existing CRICAPI_KEY secret and writes only to the preview branch. Normal hourly sync saves final scores and an additional bounded backfill is attempted at UTC hour 02. The request limit and provider quota metadata are used to cap calls, leaving a small reserve; other workflows or manual calls can still consume quota concurrently. Some historical matches may be outside the provider's coverage or have incomplete/mismatched fixture metadata. Inspect completed_with_scores and completed_missing_scores in the output, and do not guess provider IDs. A failed historical three-cycle archive import is independent of the CricketData score backfill.

### Current scorecard policy (supersedes older archive/backfill instructions)
Historical head-to-head is removed from the UI and API. The failed historical scorecard workflow and automatic historical CricketData backfill are disabled. Official ICC verified innings totals live in backend/data/icc_completed_scores.json with a per-match source URL; the snapshot is incomplete and should be extended only with verified ICC scores. Previously retrieved CricketData scores remain available and labelled as such; no invented values. Fixtures lacking scores link to the ICC results page. The hourly sync handles upcoming/live and newly completed matches; if available it saves exact date, venue and innings totals, and can look up a recently active match with a known provider ID within its request budget. Locked outcomes and penalties are preserved. Check provider coverage and ICC data usage terms before public deployment.
