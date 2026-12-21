# BC River Water Level Notifier

[![CI](https://github.com/kidjlee/BC-River-Water-Level-Notification/actions/workflows/ci.yml/badge.svg)](https://github.com/kidjlee/BC-River-Water-Level-Notification/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Live fishing conditions for BC salmon rivers, from public hydrometric gauges and a rain outlook. Each river gets one verdict — **GO**, **GET READY**, **MARGINAL**, **TOO LOW**, **BLOWN OUT**, or **NO DATA** — and you are notified only when a river *newly* becomes worth a trip.

**Live dashboard:** [kidjlee.github.io/BC-River-Water-Level-Notification](https://kidjlee.github.io/BC-River-Water-Level-Notification/)

This is not a safety tool. Gauges lag, thresholds are statistical, and the river in front of you wins.

## Architecture

```mermaid
flowchart LR
  subgraph sources [Data sources]
    WO[Water Office realtime CSV]
    GEO[GeoMet hydrometric-realtime]
    RAIN[Open-Meteo rain]
    DFO[DFO Region 2 notice]
  end
  WO --> FETCH[sources.py<br/>Water Office, else GeoMet]
  GEO --> FETCH
  FETCH --> ANALYZE[analyze.py<br/>zone, trend, stale-gauge gate]
  RAIN --> ANALYZE
  CAL[Monthly thresholds<br/>datum-corrected] --> ANALYZE
  ANALYZE --> STATE[Alert state<br/>Actions cache]
  ANALYZE --> DASH[dashboard.py]
  DFO --> DASH
  STATE --> NOTIFY[email / ntfy / Discord]
  DASH --> PAGES[GitHub Pages<br/>Actions artifact]
```

1. **Fetch.** Water level, discharge, and water temperature come from Environment and Climate Change Canada. [Water Office](https://wateroffice.ec.gc.ca) is the source anglers actually check. [GeoMet](https://api.weather.gc.ca/collections/hydrometric-realtime) is used only when Water Office is down or empty. Rain (past and forecast) comes from [Open-Meteo](https://open-meteo.com). No API keys.
2. **Judge.** The current value is placed against that station's thresholds for *this month*, plus the 24-hour trend. Snow- and glacier-fed rivers also get a daily low-water window. A reading older than 12 hours is shown but not judged.
3. **Notify.** Email, [ntfy.sh](https://ntfy.sh), and Discord are optional. A river already in GO does not ping again. A failed send is retried next run.
4. **Publish.** The dashboard is one self-contained `docs/index.html` (CSS and JS are authored as separate files and inlined at build time) plus the manifest and icons. GitHub Actions uploads that folder as a Pages artifact. Scheduled runs do not commit HTML to `main`.

## Engineering decisions and reliability

These are bugs and tradeoffs from running the checker against real gauges, not hypothetical ones.

- **Gauge datum shifts.** Harrison River's archive mixes an old datum (about a metre) with today's (about 6–9 m). Percentiles of the raw level series put the "good" band metres below the river you can see. `tools/datum.py` fits a level/discharge rating on the recent provisional record and re-expresses the long history in today's datum. A tidal gauge, where level and flow do not agree, is refused rather than given a fake rating.
- **Flood-preserving outlier filter.** An early filter compared each point with the median of the whole window, so a real rain spike was deleted and a blown-out creek was published at its pre-flood level. The filter now only drops a point that jumps away from *both* neighbours and returns immediately. Tolerance comes from that series' own typical step, so a quiet dam release and a flashy creek are not judged the same way. The newest reading has no right-hand neighbour, so it is dropped only when the jump is absurd versus the rest of the window.
- **Stale-gauge gate.** A gauge that stopped reporting still has a "latest" value. Treating that as current let a days-old reading send GO. Readings older than 12 hours stay visible and are verdict `NO_DATA`, so they cannot alert.
- **Multi-source fallback.** Water Office and GeoMet disagree often enough that averaging them would not match the page an angler has open. Water Office wins. GeoMet is the fallback, and the log says when that happens. Live GETs share one `requests` session with urllib3 retries and exponential backoff (Water Office, GeoMet, Open-Meteo, and the DFO scrape).
- **Alert state is not a write-ahead log of intent.** `--no-notify` (used by the regulations refresh and bootstrap) does not record verdicts, or a dashboard rebuild would swallow the next real alert. If every configured channel fails, those stations are left out of the state file and the next run tries again. A transient `NO_DATA` does not erase the last real verdict, so a gauge that blips and recovers to GO does not page twice.
- **No silent green run.** If more than half the rivers come back `NO_DATA`, the process exits 2 after writing the HTML. The Pages deploy is skipped, so a total outage does not replace the last good site.
- **The ML forecast was removed on purpose.** A per-station ridge model predicted the level change 1–3 days out and reported skill against a no-change baseline. On real rivers it was not accurate enough to show someone deciding whether to drive. The rain outlook stays, and it says "weather data could not be fetched" instead of "Forecast unavailable" when Open-Meteo fails.

## Schedule

| Workflow | When | What it publishes |
|---|---|---|
| `check.yml` | Hourly (`10 * * * *`), on push to `main`, and manual | Dashboard via Pages. Restores alert state and daily actuals from Actions cache. |
| `regulations.yml` | Daily ~06:40 Pacific | `config/regulations.json` only. A successful commit triggers `check.yml`, which redeploys the site. A failed DFO scrape keeps the previous file and does not fail the job. |
| `train.yml` | Mondays 09:00 UTC, and manual | Recalibrated thresholds, diagnostics, and the 1-year actuals file. Display name: **Calibrate thresholds**. |
| `ci.yml` | Pull requests and pushes to `main` | `ruff check` and `pytest`. |
| `bootstrap.yml`, `discover.yml`, `probe*.yml`, `audit.yml` | Manual | Maintenance. Probe and discover pass `${{ inputs.* }}` through `env:`, not straight into the shell script. |

`schedule` events only run from the default branch.

Alert state (`state/state.json`) and the rolling daily series (`data/actuals_daily.json`) are restored from Actions cache at the start of `check.yml` and saved when the run succeeds. The copies in git are the seed for a cache miss. A backfill commit is merged with the cache so older days are not thrown away. GitHub evicts caches that go unused; the hourly schedule keeps this one warm. After an eviction the seed state can cause one extra alert. That was the trade for not committing the dashboard every hour.

## Project layout

```
config/rivers.yaml              rivers, metric, thresholds, season, who to notify
config/thresholds_monthly.json  per-month zones from each station's own history
config/diagnostics.json         tidal / flat / sparse gauge flags
config/regulations.json         DFO Region 2 rules (scraped)
src/sources.py                  Water Office, then GeoMet
src/wateroffice.py              provisional CSV
src/weather.py                  Open-Meteo rain
src/http.py                     shared session + retries
src/analyze.py                  verdict, trend, best time of day, rain outlook
src/notify.py                   email / ntfy / Discord
src/state.py                    alert dedupe
src/dashboard.py                build docs/index.html
src/dashboard_assets/           CSS and JS, inlined into that HTML
src/regulations.py              which DFO windows apply today
src/main.py                     orchestrator
tools/                          discover, calibrate, datum, backfill, DFO scrape
tests/                          offline regression tests
.github/workflows/check.yml     hourly check + Pages deploy
```

## Configure rivers

Each entry in `config/rivers.yaml` needs an ECCC `station` id, `lat`/`lon` (for rain), and thresholds in the river's metric (`level` in metres, or `flow` in cms). `good_low`..`good_high` is the fishable band. Above `blown_out` is too high. `notify: true` limits pushes to those rivers when any river sets it.

Thresholds are personal. `python tools/calibrate_thresholds.py` previews percentiles of that station's salmon-season history; `--write` stores them. `--monthly` writes `config/thresholds_monthly.json`, which the live run prefers for the current month.

## Notifications

Set any of these (see `.env.example`). Leave the rest blank. With none set, a run logs the message it would have sent and still advances alert state.

| Channel | Env vars |
|---|---|
| Phone push via [ntfy.sh](https://ntfy.sh) | `NTFY_TOPIC` (optional `NTFY_SERVER`) |
| Email | `ALERT_EMAIL_TO`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` |
| Discord | `DISCORD_WEBHOOK_URL` |

In GitHub Actions, add the ones you use as repository secrets.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

pytest
ruff check

# Offline demo. Writes docs/index.html with synthetic data — do not commit that file.
DASHBOARD_OUT=/tmp/bc-rivers.html python -m src.main --demo --no-notify

# Live run. Needs network. Does not send unless a channel is set.
python -m src.main --no-notify
```

Paths resolve from the repo root, so pytest and the app work from any working directory.

## GitHub Pages

Scheduled deploys use `actions/configure-pages`, `actions/upload-pages-artifact`, and `actions/deploy-pages`. They do not commit `docs/index.html`.

**After this is merged, flip one repo setting or the new dashboard will not go live:**

Settings → Pages → Build and deployment → **Source: GitHub Actions**

Until that is set, GitHub still serves the `docs/` folder committed on `main`, and the deploy job will fail. The committed `docs/index.html` is the previous snapshot, left in place so the old setting does not 404. New runs replace the live site only through the Actions deploy.

## Data sources

- Water level, flow, and temperature: [ECCC Water Office](https://wateroffice.ec.gc.ca) and [GeoMet hydrometric-realtime](https://api.weather.gc.ca/collections/hydrometric-realtime).
- Rain: [Open-Meteo](https://open-meteo.com).
- Fishing rules shown on the dashboard: DFO Pacific Region 2 recreational notice. Always confirm on the DFO page before you fish.

## License

[MIT](LICENSE) © Jake Lee
