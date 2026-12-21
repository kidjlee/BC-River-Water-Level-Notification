"""Dashboard HTML: health strip, Open Graph tags, escaping, and safe links."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analyze, dashboard
from src.sources import Reading, StationData

NOW = datetime(2026, 11, 6, 18, tzinfo=timezone.utc)
DEFAULTS = {"rising_rate_caution_frac_per_h": 0.03}


def _river(**extra):
    base = dict(name="Vedder", station="08MH001", metric="level", good_low=1.0,
                good_high=2.0, blown_out=3.0, region="Lower Mainland",
                species=["Coho"], dfo_waters="")
    base.update(extra)
    return base


def _data(level=1.5, source="wateroffice"):
    readings = [Reading(NOW - timedelta(minutes=5 * (48 * 12 - 1 - i)), level, 4.0)
                for i in range(48 * 12)]
    return StationData("08MH001", readings, source=source)


def _page(name="Vedder", source="wateroffice"):
    river = _river(name=name)
    data = _data(source=source)
    assessment = analyze.assess(river, data, None, DEFAULTS, now=NOW)
    return dashboard.render([(assessment, data, None)], "Nov 06, 2026 18:00 UTC", {})


def test_page_has_health_and_open_graph():
    page = _page()
    assert 'property="og:title" content="BC Salmon River Conditions"' in page
    assert 'property="og:url" content="https://kidjlee.github.io/BC-River-Water-Level-Notification/"' in page
    assert 'property="og:image"' in page
    assert 'name="description"' in page
    assert 'id="run-health"' in page
    assert 'data-ok="1"' in page
    assert 'data-nodata="0"' in page
    assert "Water Office 1" in page
    assert "Data age" in page
    assert "Last run" in page
    assert "<style>" in page and ".health" in page
    assert "function draw(" in page
    # Styles and scripts are inlined so GitHub Pages can serve one file.
    assert "dashboard.css" not in page
    assert "dashboard.js" not in page


def test_river_name_is_escaped():
    page = _page(name='A & B <script>alert(1)</script>')
    assert "<script>alert(1)</script>" not in page
    assert "A &amp; B &lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_only_http_urls_become_links():
    evil = dashboard._dfo_general({
        "general": ["barbless hooks"],
        "source": "javascript:alert(1)",
        "date_modified": "2026-04-01",
    })
    assert "javascript:" not in evil
    assert "<a " not in evil
    assert "DFO Region 2 notice" in evil

    ok = dashboard._dfo_general({
        "general": ["barbless hooks"],
        "source": "https://www.pac.dfo-mpo.gc.ca/fm-gp/rec/fresh-douce/region2-eng.html",
        "date_modified": "2026-04-01",
    })
    assert 'href="https://www.pac.dfo-mpo.gc.ca/fm-gp/rec/fresh-douce/region2-eng.html"' in ok

    quoted = dashboard._dfo_general({
        "general": ["barbless hooks"],
        "source": 'https://example.com/a?q="onclick',
        "date_modified": "2026-04-01",
    })
    assert 'href="https://example.com/a?q=&quot;onclick"' in quoted


def test_config_still_loads_when_cwd_is_not_the_repo(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    import importlib

    from src import analyze as analyze_mod
    importlib.reload(analyze_mod)
    assert analyze_mod._MONTHLY, "monthly thresholds should load via the repo path, not cwd"
    assert not (tmp_path / "config").exists()
