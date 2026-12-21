"""Entry point: check every river, update the dashboard, send alerts.

Run:
    python -m src.main                 # live run (needs internet)
    python -m src.main --demo          # offline: synthetic data
    python -m src.main --no-notify     # skip sending (dashboard only)
    python -m src.main --force-notify  # notify all alertable, ignore state

Config: config/rivers.yaml. Channels: env vars (see src/notify.py). Meant to
run on a schedule (cron / GitHub Actions).

Paths are anchored to the repo root, so the command works from any working
directory. Override them with RIVERS_CONFIG, DASHBOARD_OUT, ACTUALS_FILE,
or STATE_FILE when you do not want to touch the repo copies (tests do this).

Exit status:
    0  dashboard written, and fewer than half the rivers are NO_DATA
    1  no rivers configured
    2  majority of rivers are NO_DATA (outage). The dashboard file is still
       written, but callers should not treat the run as success or publish it.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import analyze, dashboard, notify, state
from .analyze import BC_TZ, Assessment
from .sources import StationData, fetch_station
from .weather import RainOutlook, fetch_rain

log = logging.getLogger("rivercheck")

_ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(os.getenv("RIVERS_CONFIG", str(_ROOT / "config" / "rivers.yaml")))
DASHBOARD_OUT = Path(os.getenv("DASHBOARD_OUT", str(_ROOT / "docs" / "index.html")))
ACTUALS_FILE = Path(os.getenv("ACTUALS_FILE", str(_ROOT / "data" / "actuals_daily.json")))


def _configure_logging() -> None:
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def load_config() -> dict:
    with CONFIG.open() as f:
        return yaml.safe_load(f)


def majority_no_data(assessments: list[Assessment]) -> bool:
    """True when more than half the rivers have nothing we can judge.

    One stale gauge is normal. Most of the list going NO_DATA means the
    sources are down, and a green CI check would hide that.
    """
    if not assessments:
        return False
    no_data = sum(1 for a in assessments if a.verdict == "NO_DATA")
    return no_data * 2 > len(assessments)


def check_river_live(river: dict, defaults: dict):
    try:
        data = fetch_station(river["station"], prov=river.get("prov", "BC"))
    except Exception as exc:
        log.warning(
            "level_fetch_failed river=%s station=%s error=%s",
            river["name"], river["station"], exc,
        )
        data = StationData(station=river["station"], source="error")
    rain: RainOutlook | None = None
    if river.get("lat") is not None and river.get("lon") is not None:
        rain = fetch_rain(river["lat"], river["lon"])
    return analyze.assess(river, data, rain, defaults), data, rain


def check_river_demo(river: dict, defaults: dict):
    from . import demo
    data = demo.live(river)
    rain = demo.rain_outlook(river)
    return analyze.assess(river, data, rain, defaults), data, rain


def _record_alerts(assessments: list[Assessment], to_alert: list[Assessment], sent_ok: bool) -> None:
    if to_alert and not sent_ok:
        stations = ",".join(a.station for a in to_alert)
        log.error(
            "notify_not_recorded stations=%s reason=all_channels_failed; next run will retry",
            stations,
        )
        state.save(assessments, unsent={a.station for a in to_alert})
        return
    state.save(assessments)


def main(argv=None) -> int:
    _configure_logging()
    parser = argparse.ArgumentParser(description="Check BC salmon river levels.")
    parser.add_argument("--demo", action="store_true", help="use synthetic data (offline)")
    parser.add_argument("--no-notify", action="store_true", help="don't send alerts or update alert state")
    parser.add_argument("--force-notify", action="store_true", help="alert all alertable, ignore state")
    args = parser.parse_args(argv)

    cfg = load_config()
    defaults = cfg.get("defaults", {})
    rivers = cfg.get("rivers", [])
    if not rivers:
        log.error("no rivers configured in %s", CONFIG)
        return 1

    check = check_river_demo if args.demo else check_river_live
    results = []
    for river in rivers:
        a, data, rain = check(river, defaults)
        log.info(
            "river_checked river=%s station=%s verdict=%s source=%s headline=%s",
            a.river, a.station, a.verdict, data.source, a.headline,
        )
        results.append((a, data, rain))

    assessments = [a for a, _, _ in results]
    generated = datetime.now(timezone.utc).strftime("%b %d, %Y %H:%M UTC")
    if args.demo:
        generated += " (DEMO — synthetic data)"

    # 1-year daily actuals power each river's interactive history chart.
    # We MERGE each run's live readings (daily-averaged) into the stored record,
    # so the recent stretch stays continuous and permanent — no longer at the
    # mercy of ECCC's ~weeks-late daily-mean finalization or the 30-day
    # real-time retention. The seasonal backfill seeds the older year.
    actuals = _load_json(ACTUALS_FILE)
    for a, data, _ in results:
        buckets: dict[str, list] = {}
        for ts, v in data.series(a.metric):
            buckets.setdefault(ts.astimezone(BC_TZ).date().isoformat(), []).append(v)
        if not buckets and not (actuals.get(a.station, {}).get("series")):
            continue
        entry = actuals.get(a.station) or {"metric": a.metric, "unit": a.unit, "series": []}
        merged = {d: v for d, v in entry.get("series", [])}
        for d, vs in buckets.items():
            merged[d] = round(sum(vs) / len(vs), 3)   # live daily mean wins for recent days
        # Trim by calendar date, not record count: counting records lets a
        # stale run of 2023 days pad the series to 366 and read as full
        # coverage while the last year is mostly hole.
        cutoff = (datetime.now(timezone.utc).astimezone(BC_TZ).date()
                  - timedelta(days=365)).isoformat()
        entry["series"] = sorted(
            ([d, v] for d, v in merged.items() if d >= cutoff), key=lambda x: x[0]
        )
        entry["metric"], entry["unit"] = a.metric, a.unit
        actuals[a.station] = entry
    if not args.demo:
        ACTUALS_FILE.parent.mkdir(parents=True, exist_ok=True)
        ACTUALS_FILE.write_text(json.dumps(actuals, separators=(",", ":"), sort_keys=True))

    DASHBOARD_OUT.parent.mkdir(parents=True, exist_ok=True)
    DASHBOARD_OUT.write_text(dashboard.render(results, generated, actuals))
    log.info("dashboard_written path=%s", DASHBOARD_OUT)

    if args.no_notify:
        # Regulations refresh and bootstrap call --no-notify. Saving state
        # here would record a GO we never sent, and the next real run would
        # stay quiet. Leave the alert file untouched.
        log.info("notify_skipped reason=no-notify; alert state left unchanged")
    else:
        previous = {} if args.force_notify else state.load()
        to_alert = ([a for a in assessments if a.is_alertable] if args.force_notify
                    else state.newly_alertable(assessments, previous))
        # If any river opts in with `notify: true`, only push about those rivers.
        notify_stations = {r["station"] for r in rivers if r.get("notify")}
        if notify_stations:
            to_alert = [a for a in to_alert if a.station in notify_stations]
        if to_alert:
            sent_ok = notify.send(to_alert)
            _record_alerts(assessments, to_alert, sent_ok)
        else:
            log.info("notify_skipped reason=nothing-new")
            state.save(assessments)

    no_data = sum(1 for a in assessments if a.verdict == "NO_DATA")
    log.info("run_summary total=%s no_data=%s ok=%s", len(assessments), no_data, len(assessments) - no_data)
    if not args.demo and majority_no_data(assessments):
        log.error(
            "run_failed reason=majority_no_data no_data=%s total=%s; "
            "dashboard was written but this run is not a success",
            no_data, len(assessments),
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
