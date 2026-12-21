"""Generate docs/index.html — a mobile-first, installable dashboard.

Per river: verdict, current value + trend, a level gauge, and an INTERACTIVE
1-year history chart you can scrub (touch/drag) to read the level on any day.
No forecasting — current conditions + history only. Installable as an iPhone
home-screen web app (Add to Home Screen from Safari).
"""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import regulations as regs
from .analyze import BC_TZ, VERDICT_ORDER, Assessment
from .sources import StationData

_STATUS = {
    "GO": "#2e9e5b", "GET_READY": "#c9a227", "MARGINAL": "#d97706",
    "TOO_LOW": "#2f74d0", "BLOWN_OUT": "#d64545", "NO_DATA": "#8a94a6",
}
_LABEL = {
    "GO": "GO FISH", "GET_READY": "GET READY", "MARGINAL": "MARGINAL",
    "TOO_LOW": "TOO LOW", "BLOWN_OUT": "BLOWN OUT", "NO_DATA": "NO DATA",
}
_SERIES = "#2563eb"
_ZONE = {"low": "#2f74d0", "good": "#2e9e5b", "high": "#d97706", "blown": "#d64545"}
_MON = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_ASSETS = Path(__file__).resolve().parent / "dashboard_assets"
SITE_URL = "https://kidjlee.github.io/BC-River-Water-Level-Notification/"
_SOURCE_LABEL = {
    "wateroffice": "Water Office",
    "geomet": "GeoMet",
    "demo": "demo",
    "error": "failed",
    "unknown": "unknown",
}


def _safe_http_url(url: str) -> str | None:
    """Allow only http(s) URLs in hrefs. Reject javascript: and other schemes."""
    raw = (url or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    if parts.scheme in ("http", "https") and parts.netloc:
        return raw
    return None


def _age_phrase(seconds: float) -> str:
    if seconds < 0:
        return "just now"
    minutes = seconds / 60
    if minutes < 60:
        return f"{int(minutes)}m"
    if minutes < 48 * 60:
        return f"{int(minutes / 60)}h"
    return f"{int(minutes / 1440)}d"


def _fmt(v: float, unit: str) -> str:
    return f"{v:.3f} m" if unit == "m" else f"{v:,.0f} cms"


def _short(v: float, unit: str) -> str:
    if unit == "cms":
        return f"{v/1000:.1f}k" if abs(v) >= 1000 else f"{v:.0f}"
    return f"{v:.2f}"


def _rel_time(updated: str | None, now: datetime) -> str:
    if not updated:
        return ""
    try:
        dt = datetime.fromisoformat(updated).astimezone(timezone.utc)
    except ValueError:
        return updated
    mins = (now - dt).total_seconds() / 60
    if mins < 0:
        return "just now"
    if mins < 60:
        return f"{int(mins)}m ago"
    if mins < 48 * 60:
        return f"{int(mins/60)}h ago"
    return f"{int(mins/1440)}d ago"


def _gauge(a: Assessment) -> str:
    if a.value is None:
        return ""
    gl, gh, bl = a.good_low, a.good_high, a.blown_out
    lo, hi = min(gl, a.value), max(bl, a.value)
    pad = (hi - lo) * 0.12 or 1.0
    lo, hi = lo - pad, hi + pad
    span = (hi - lo) or 1.0

    def pct(v: float) -> float:
        return max(0.0, min(100.0, (v - lo) / span * 100))
    segs = [(lo, gl, _ZONE["low"]), (gl, gh, _ZONE["good"]), (gh, bl, _ZONE["high"]), (bl, hi, _ZONE["blown"])]
    bars = "".join(f'<div style="position:absolute;left:{pct(s):.1f}%;width:{pct(e)-pct(s):.1f}%;top:0;bottom:0;'
                   f'background:{c};opacity:.55"></div>' for s, e, c in segs if e > s)
    return (f'<div class="gauge">{bars}<div class="gmark" style="left:{pct(a.value):.1f}%"></div></div>'
            f'<div class="glabels"><span>low</span><span>good</span><span>high</span><span>blown</span></div>')


def _history_chart(a: Assessment, series: list, data: StationData | None = None) -> str:
    """Emit raw daily data + a 7d/30d/1yr toggle; JS draws & handles scrubbing.

    Bridges ECCC's daily-mean lag (finalized ~weeks late) with the live
    real-time readings, so the recent 7d/30d windows show current days.
    """
    pts = [[d, round(v, 3)] for d, v in (series or []) if v is not None]
    last_daily = pts[-1][0] if pts else "0000-00-00"
    # append recent days derived from the live feed (daily mean), after the daily series
    if data is not None:
        buckets: dict[str, list] = {}
        for ts, v in data.series(a.metric):
            buckets.setdefault(ts.astimezone(BC_TZ).date().isoformat(), []).append(v)
        for d in sorted(buckets):
            if d > last_daily:
                pts.append([d, round(sum(buckets[d]) / len(buckets[d]), 3)])
    today = datetime.now(timezone.utc).astimezone(BC_TZ).date().isoformat()
    if a.value is not None and (not pts or pts[-1][0] != today):
        pts = pts + [[today, round(a.value, 3)]]
    if len(pts) < 5:
        return '<div class="chart-empty">history is still building…</div>'
    return (f'<div class="chartwrap" data-gl="{a.good_low}" data-gh="{a.good_high}" '
            f'data-unit="{a.unit}" data-series=\'{json.dumps(pts)}\'>'
            f'<div class="rangebtns">'
            f'<button type="button" data-r="7">7d</button>'
            f'<button type="button" data-r="30" class="on">30d</button>'
            f'<button type="button" data-r="366">1&nbsp;yr</button></div>'
            f'<svg class="ichart" role="img" aria-label="daily {a.metric} history, scrub to read a day"></svg>'
            f'<div class="tip" hidden></div><div class="crange"></div></div>')


def _tags(a: Assessment) -> str:
    sp = "".join(f'<span class="tag">{html.escape(s)}</span>' for s in (a.species or [])[:5])
    off = "" if a.in_season else '<span class="tag off">off-season</span>'
    return f'<div class="tags">{off}{sp}</div>' if (sp or off) else ""


def _readings(a: Assessment, now: datetime) -> str:
    """Both raw gauge readings, laid out the way Water Office reports them.

    The verdict rides on one metric, but anglers cross-check the station page,
    which always lists level and discharge together. A station that publishes
    only one of the two shows "—" rather than being silently dropped.
    """
    lvl = f"{a.level_m:.3f} m" if a.level_m is not None else "—"
    dis = f"{a.discharge_cms:,.3f} m³/s" if a.discharge_cms is not None else "—"
    # Only some gauges carry a thermometer (8 of 18 here); say so rather than
    # leaving a blank that reads like a fault.
    if a.water_temp_c is not None:
        temp = f"{a.water_temp_c:.1f} °C"
        d = a.temp_change_24h
        tnote = (f'<span class="rsub">{"+" if d > 0 else ""}{d:.1f} °C / 24 h</span>'
                 if d is not None and abs(d) >= 0.1 else
                 '<span class="rsub">steady</span>' if d is not None else "")
    else:
        temp, tnote = "—", '<span class="rsub">no sensor at this gauge</span>'
    stamp = a.level_at or a.discharge_at
    when = f'<div class="rwhen">as of {html.escape(_rel_time(stamp, now))}</div>' if stamp else ""
    return (
        '<div class="readings">'
        f'<div class="r"><span class="rk">Most Recent Water Level</span>'
        f'<span class="rv">{lvl}</span></div>'
        f'<div class="r"><span class="rk">Most Recent Discharge</span>'
        f'<span class="rv">{dis}</span></div>'
        f'<div class="r"><span class="rk">Water Temperature</span>'
        f'<span class="rv">{temp}</span>{tnote}</div>'
        f"</div>{when}"
    )


def _rules(a: Assessment, all_regs: dict, today) -> str:
    """DFO's rules for this river, with today's in force pulled to the top.

    A river with no entry on the Region 2 page renders nothing — plenty of our
    gauges sit outside that region (Cowichan, Skeena) or simply aren't listed,
    and inventing a rule for them would be worse than staying quiet.
    """
    entries = regs.for_river(all_regs, a.dfo_waters)
    if not entries:
        return ""
    active, rest = regs.split_active(entries, today)

    def row(e, live):
        shut = regs.is_closure(e)
        cls = "rule" + (" on" if live else "") + (" shut" if shut and live else "")
        return (f'<div class="{cls}"><span class="rsp">{html.escape(e["species"])}</span>'
                f'<span class="rdt">{html.escape(e["dates"])}</span>'
                f'<span class="rlm">{html.escape(e["limit"])}</span></div>')

    now_html = "".join(row(e, True) for e in active) or \
        '<div class="rule"><span class="rsp">—</span><span class="rlm">nothing open today</span></div>'
    later = "".join(row(e, False) for e in rest)
    later_html = (f'<details class="rmore"><summary>rest of the year '
                  f'({len(rest)})</summary>{later}</details>') if rest else ""

    areas = [e["area"] for e in entries if e.get("area")]
    area = ""
    if areas:
        seen = list(dict.fromkeys(areas))
        area = (f'<div class="rarea">Applies to: {html.escape(" / ".join(seen))}</div>')
    return (f'<div class="rules"><div class="ruleshead">DFO rules — in force today</div>'
            f'{now_html}{later_html}{area}</div>')


def _card(a: Assessment, now: datetime, actuals: dict | None, data: StationData | None = None,
          all_regs: dict | None = None) -> str:
    color = _STATUS.get(a.verdict, "#8a94a6")
    arrow = {"rising": "↑", "falling": "↓", "steady": "→", "unknown": "·"}[a.trend]
    val = _fmt(a.value, a.unit) if a.value is not None else "—"
    rel = _rel_time(a.updated, now)
    basis = f'<div class="gbasis">zones: {html.escape(a.threshold_basis)}</div>' if a.threshold_basis else ""
    warn = (f'<p class="warn">⚠️ {a.gauge_quality} gauge — {html.escape(a.gauge_note)}. '
            f'Treat with caution.</p>') if a.gauge_quality not in ("OK", "") else ""
    if a.reach_note:
        warn += f'<p class="warn">📍 {html.escape(a.reach_note)}</p>'
    best = f'<p class="best">🕐 {html.escape(a.best_time)}</p>' if a.best_time else ""
    readings = _readings(a, now)
    rules = _rules(a, all_regs or {}, now.astimezone(BC_TZ).date())
    series = (actuals or {}).get("series", [])
    chart = _history_chart(a, series, data)
    dim = "" if a.in_season else " dim"
    return f"""
    <article class="card{dim}" style="--accent:{color}">
      <header><h3>{html.escape(a.river)}</h3><span class="badge">{a.emoji} {_LABEL.get(a.verdict, a.verdict)}</span></header>
      <div class="topline"><span class="num">{val}</span><span class="trend">{arrow} {a.trend}</span>
        <span class="asof">{html.escape(rel)}</span></div>
      {_gauge(a)}{basis}
      {readings}
      {chart}
      <p class="headline">{html.escape(a.headline)}</p>
      {warn}
      <p class="outlook">{html.escape(a.outlook)}</p>
      {best}
      {rules}
      {_tags(a)}
      <footer><span>{html.escape(a.region)}</span><span>Station {html.escape(a.station)}</span></footer>
    </article>"""


def _dfo_general(all_regs: dict) -> str:
    """Region-wide limits, collapsed. These bind everywhere in Region 2, so they
    belong once at page level rather than repeated on all eighteen cards."""
    rules = all_regs.get("general") or []
    if not rules:
        return ""
    items = "".join(f"<li>{html.escape(r)}</li>" for r in rules)
    safe = _safe_http_url(all_regs.get("source", ""))
    when = html.escape(all_regs.get("date_modified") or "unknown")
    if safe:
        source_html = f'<a href="{html.escape(safe, quote=True)}">DFO Region 2 notice</a>'
    else:
        source_html = "DFO Region 2 notice"
    return (f'<details class="dfo"><summary>Region 2 rules that apply everywhere</summary>'
            f'<ul>{items}</ul>'
            f'<div class="src">Source: {source_html} · '
            f'page last modified {when}. Always confirm before you fish.</div></details>')


def _hero(assessments: list[Assessment]) -> str:
    rank = {v: i for i, v in enumerate(VERDICT_ORDER)}
    live = [a for a in assessments if a.verdict != "NO_DATA"]
    if not live:
        return '<div class="hero none"><b>No live data right now.</b> Check back shortly.</div>'
    best = sorted(live, key=lambda a: (rank.get(a.verdict, 99), 0 if a.in_season else 1,
                                       0 if a.trend == "falling" else 1))[0]
    if best.verdict in ("GO", "GET_READY"):
        return (f'<div class="hero" style="--h:{_STATUS[best.verdict]}">'
                f'<span class="htag">{best.emoji} BEST BET</span><b>{html.escape(best.river)}</b> — '
                f'{html.escape(best.headline)}'
                f'{("<br><span class=hbest>🕐 "+html.escape(best.best_time)+"</span>") if best.best_time else ""}</div>')
    return (f'<div class="hero none">Nothing is prime right now. Closest: '
            f'<b>{html.escape(best.river)}</b> ({_LABEL[best.verdict]}) — {html.escape(best.headline)}</div>')


def _summary(assessments: list[Assessment]) -> str:
    counts = {}
    for a in assessments:
        counts[a.verdict] = counts.get(a.verdict, 0) + 1
    tiles = "".join(f'<div class="tile" style="--c:{_STATUS[v]}"><span class="tn">{counts[v]}</span>'
                    f'<span class="tl">{_LABEL[v]}</span></div>' for v in VERDICT_ORDER if counts.get(v))
    return f'<div class="tiles">{tiles}</div>'


def _run_health(results, generated: str, now: datetime) -> str:
    """A strip the page can show even when individual cards are NO_DATA."""
    assessments = [a for a, _, _ in results]
    total = len(assessments)
    no_data = sum(1 for a in assessments if a.verdict == "NO_DATA")
    ok = total - no_data
    counts: dict[str, int] = {}
    for _, data, _ in results:
        key = getattr(data, "source", "") or "unknown"
        counts[key] = counts.get(key, 0) + 1
    source_txt = " · ".join(
        f"{_SOURCE_LABEL.get(key, key)} {counts[key]}" for key in sorted(counts)
    ) or "—"
    ages = []
    for a in assessments:
        if not a.updated:
            continue
        try:
            dt = datetime.fromisoformat(a.updated).astimezone(timezone.utc)
        except ValueError:
            continue
        ages.append((now - dt).total_seconds())
    if ages:
        age_txt = f"freshest {_age_phrase(min(ages))} · oldest {_age_phrase(max(ages))}"
    else:
        age_txt = "no timestamps"
    cls = "health degraded" if total and no_data * 2 > total else "health"
    return (
        f'<section class="{cls}" id="run-health" data-ok="{ok}" data-nodata="{no_data}" '
        f'data-total="{total}">'
        f'<div class="hstat"><span class="hk">Last run</span>'
        f'<span class="hv">{html.escape(generated)}</span></div>'
        f'<div class="hstat"><span class="hk">Rivers reporting</span>'
        f'<span class="hv">{ok} / {total}</span></div>'
        f'<div class="hstat"><span class="hk">No data</span>'
        f'<span class="hv">{no_data}</span></div>'
        f'<div class="hstat"><span class="hk">Sources</span>'
        f'<span class="hv">{html.escape(source_txt)}</span></div>'
        f'<div class="hstat"><span class="hk">Data age</span>'
        f'<span class="hv">{html.escape(age_txt)}</span></div>'
        f"</section>"
    )


def _page_assets() -> tuple[str, str]:
    css = (_ASSETS / "dashboard.css").read_text()
    js = (_ASSETS / "dashboard.js").read_text()
    return css, js


def render(results, generated: str, actuals: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    actuals = actuals or {}
    rank = {v: i for i, v in enumerate(VERDICT_ORDER)}
    all_regs = regs.load()
    assessments = [a for a, _, _ in results]
    ok = sum(1 for a in assessments if a.verdict != "NO_DATA")
    total = len(assessments)
    description = (
        f"{ok} of {total} rivers reporting. Live BC salmon river levels — "
        "GO, get ready, or blown out. Not a safety guarantee."
    )

    regions: dict[str, list] = {}
    for a, d, _ in results:
        regions.setdefault(a.region or "Other", []).append((a, d))
    ordered = sorted(regions.items(),
                     key=lambda kv: (min(rank.get(a.verdict, 99) for a, _ in kv[1]), kv[0]))
    sections = []
    for region, items in ordered:
        items.sort(key=lambda t: rank.get(t[0].verdict, 99))
        cards = "\n".join(_card(a, now, actuals.get(a.station), d, all_regs) for a, d in items)
        sections.append(f'<section><h2 class="region">{html.escape(region)}</h2><div class="grid">{cards}</div></section>')

    css, js = _page_assets()
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta http-equiv="refresh" content="1800">
<title>BC Salmon River Conditions</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<meta property="og:title" content="BC Salmon River Conditions">
<meta property="og:description" content="{html.escape(description, quote=True)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{SITE_URL}">
<meta property="og:image" content="{SITE_URL}icon-512.png">
<meta name="twitter:card" content="summary">
<link rel="manifest" href="manifest.json">
<meta name="theme-color" content="#0d1017">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="BC Salmon">
<link rel="apple-touch-icon" href="icon-180.png">
<style>
{css}
</style>
</head>
<body>
<div class="wrap">
  <h1>🎣 BC Salmon River Conditions</h1>
  <p class="sub">Live level/flow + 1-year history. Updated {html.escape(generated)}.
     Scrub any chart to read a day. Add to Home Screen for an app. Not a safety guarantee.</p>
  {_run_health(results, generated, now)}
  {_hero(assessments)}
  {_dfo_general(all_regs)}
  {_summary(assessments)}
  {"".join(sections)}
  <p class="foot">Water: Environment and Climate Change Canada (wateroffice.ec.gc.ca). Rain: Open-Meteo.
     Thresholds calibrated per month from each station's history.</p>
</div>
<script>
{js}
</script>
</body>
</html>"""
