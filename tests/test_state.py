"""Alert state: --no-notify must not consume an alert, and a NO_DATA blip must not re-arm one."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analyze, notify, state
from src import main as river_main
from src.sources import Reading, StationData

DEFAULTS = {"rising_rate_caution_frac_per_h": 0.03}
RIVER = {
    "name": "Test", "station": "S1", "metric": "level",
    "good_low": 1.0, "good_high": 2.0, "blown_out": 3.0, "notify": True,
}
NOW = datetime(2026, 11, 6, 18, tzinfo=timezone.utc)


def _series(level=1.5, hours=48):
    readings = [
        Reading(NOW - timedelta(hours=hours - 1 - i), level, None)
        for i in range(hours)
    ]
    return StationData("S1", readings, source="wateroffice")


def _go():
    return analyze.assess(RIVER, _series(), None, DEFAULTS, now=NOW)


def _nodata():
    return analyze.assess(RIVER, StationData("S1", source="error"), None, DEFAULTS, now=NOW)


def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(state, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(river_main, "DASHBOARD_OUT", tmp_path / "index.html")
    monkeypatch.setattr(river_main, "ACTUALS_FILE", tmp_path / "actuals.json")
    for key in ("ALERT_EMAIL_TO", "SMTP_HOST", "NTFY_TOPIC", "DISCORD_WEBHOOK_URL"):
        monkeypatch.delenv(key, raising=False)


def test_nodata_keeps_last_verdict_so_recovery_does_not_realert(tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path)
    go = _go()
    state.save([go])
    state.save([_nodata()])
    assert state.load()["S1"] == "GO"
    assert state.newly_alertable([go], state.load()) == []
    # A real change (still too low, but rising into range) is still alertable.
    rising = [
        Reading(NOW - timedelta(hours=47 - i), 0.2 + 0.015 * i, None)
        for i in range(48)
    ]
    ready = analyze.assess(RIVER, StationData("S1", rising), None, DEFAULTS, now=NOW)
    assert ready.verdict == "GET_READY"
    assert state.newly_alertable([ready], state.load()) == [ready]


def test_no_notify_leaves_state_file_untouched(tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path)
    state_file = tmp_path / "state.json"
    original = '{\n  "S1": "TOO_LOW"\n}\n'
    state_file.write_text(original)
    monkeypatch.setattr(river_main, "load_config", lambda: {"defaults": DEFAULTS, "rivers": [RIVER]})

    def fake(river, defaults):
        data = _series()
        return analyze.assess(river, data, None, defaults, now=NOW), data, None

    monkeypatch.setattr(river_main, "check_river_demo", fake)
    assert river_main.main(["--demo", "--no-notify"]) == 0
    assert state_file.read_text() == original
    page = (tmp_path / "index.html").read_text()
    assert 'property="og:title"' in page
    assert 'id="run-health"' in page


def test_failed_send_is_retried_on_the_next_run(tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path)
    monkeypatch.setenv("NTFY_TOPIC", "bc-salmon-test")
    monkeypatch.setattr(river_main, "load_config", lambda: {"defaults": DEFAULTS, "rivers": [RIVER]})
    data = _series()

    def fake(river, defaults):
        return analyze.assess(river, data, None, defaults, now=NOW), data, None

    monkeypatch.setattr(river_main, "check_river_live", fake)

    def boom(*args, **kwargs):
        raise RuntimeError("ntfy down")

    monkeypatch.setattr(notify.requests, "post", boom)
    assert river_main.main([]) == 0
    assert "S1" not in state.load()

    calls = {"n": 0}

    class Resp:
        def raise_for_status(self):
            return None

    def ok(*args, **kwargs):
        calls["n"] += 1
        return Resp()

    monkeypatch.setattr(notify.requests, "post", ok)
    assert river_main.main([]) == 0
    assert calls["n"] == 1
    assert state.load()["S1"] == "GO"
    assert river_main.main([]) == 0
    assert calls["n"] == 1


def test_majority_no_data_is_a_failed_run(tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path)
    rivers = []
    for i in range(3):
        rivers.append(dict(RIVER, name=f"R{i}", station=f"S{i}"))
    monkeypatch.setattr(river_main, "load_config", lambda: {"defaults": DEFAULTS, "rivers": rivers})

    def fake(river, defaults):
        data = StationData(river["station"], source="error")
        return analyze.assess(river, data, None, defaults, now=NOW), data, None

    monkeypatch.setattr(river_main, "check_river_live", fake)
    assert river_main.main([]) == 2
    page = (tmp_path / "index.html").read_text()
    assert 'data-nodata="3"' in page
    assert "degraded" in page


def test_one_missing_river_does_not_fail_the_run(tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path)
    good = dict(RIVER, station="OK")
    bad = dict(RIVER, name="Gap", station="GAP")
    monkeypatch.setattr(river_main, "load_config", lambda: {"defaults": DEFAULTS, "rivers": [good, bad]})

    def fake(river, defaults):
        if river["station"] == "GAP":
            data = StationData("GAP", source="error")
        else:
            data = _series()
            data.station = river["station"]
        return analyze.assess(river, data, None, defaults, now=NOW), data, None

    monkeypatch.setattr(river_main, "check_river_live", fake)
    assert river_main.main([]) == 0
