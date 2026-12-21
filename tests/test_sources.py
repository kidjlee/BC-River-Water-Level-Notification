"""Water Office -> GeoMet fallback, rain-fetch logging, and HTTP retries."""
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import sources, weather
from src.http import session
from src.sources import Reading, StationData


def _reading():
    return Reading(datetime(2026, 11, 6, tzinfo=timezone.utc), 1.2, 10.0)


def test_wateroffice_error_falls_back_to_geomet(monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise TimeoutError("wateroffice dns")

    def geomet(station, hours_back=120, timeout=60):
        return StationData(station, [_reading()])

    monkeypatch.setattr(sources, "_fetch_station_wateroffice", boom)
    monkeypatch.setattr(sources, "_fetch_station_ogc", geomet)
    with caplog.at_level(logging.WARNING):
        data = sources.fetch_station("08MH001")
    assert data.source == "geomet"
    assert data.readings[0].level_m == 1.2
    assert "source_fallback" in caplog.text
    assert "08MH001" in caplog.text
    assert "wateroffice dns" in caplog.text


def test_empty_wateroffice_also_falls_back(monkeypatch, caplog):
    monkeypatch.setattr(
        sources, "_fetch_station_wateroffice",
        lambda *a, **k: StationData("08MH001"),
    )
    monkeypatch.setattr(
        sources, "_fetch_station_ogc",
        lambda station, hours_back=120, timeout=60: StationData(station, [_reading()]),
    )
    with caplog.at_level(logging.WARNING):
        data = sources.fetch_station("08MH001")
    assert data.source == "geomet"
    assert "no readings" in caplog.text


def test_wateroffice_success_does_not_call_geomet(monkeypatch):
    monkeypatch.setattr(
        sources, "_fetch_station_wateroffice",
        lambda *a, **k: StationData("08MH001", [_reading()]),
    )

    def geomet(*args, **kwargs):
        raise AssertionError("GeoMet should not be called")

    monkeypatch.setattr(sources, "_fetch_station_ogc", geomet)
    data = sources.fetch_station("08MH001")
    assert data.source == "wateroffice"


def test_rain_failure_is_logged_and_marked_unavailable(monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise OSError("open-meteo timeout")

    monkeypatch.setattr(weather.session, "get", boom)
    with caplog.at_level(logging.WARNING):
        rain = weather.fetch_rain(49.1, -121.9)
    assert rain.available is False
    assert "rain_fetch_failed" in caplog.text
    assert "49.1" in caplog.text


def test_live_session_retries_get_with_backoff():
    retry = session.get_adapter("https://api.weather.gc.ca/").max_retries
    assert retry.total >= 3
    assert retry.backoff_factor > 0
    assert "GET" in retry.allowed_methods
    assert "POST" not in retry.allowed_methods
    assert 503 in retry.status_forcelist
