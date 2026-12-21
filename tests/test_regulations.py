"""DFO date windows: plain ranges, year wrap, and open-ended rules."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import regulations as regs


def test_closed_window():
    window = [6, 1, 8, 31]
    assert regs.in_window(window, dt.date(2026, 6, 1))
    assert regs.in_window(window, dt.date(2026, 7, 15))
    assert regs.in_window(window, dt.date(2026, 8, 31))
    assert not regs.in_window(window, dt.date(2026, 5, 31))
    assert not regs.in_window(window, dt.date(2026, 9, 1))


def test_window_that_wraps_the_new_year():
    window = [9, 15, 1, 31]   # Sep 15 through Jan 31
    assert regs.in_window(window, dt.date(2026, 9, 15))
    assert regs.in_window(window, dt.date(2026, 12, 25))
    assert regs.in_window(window, dt.date(2027, 1, 31))
    assert not regs.in_window(window, dt.date(2026, 9, 14))
    assert not regs.in_window(window, dt.date(2026, 2, 1))
    assert not regs.in_window(window, dt.date(2026, 6, 1))


def test_open_ended_starts_on_its_date():
    window = [4, 1, None, None]   # Apr 1 until further notice
    assert not regs.in_window(window, dt.date(2026, 3, 31))
    assert regs.in_window(window, dt.date(2026, 4, 1))
    assert regs.in_window(window, dt.date(2026, 12, 31))


def test_missing_window_is_not_active():
    today = dt.date(2026, 7, 1)
    assert not regs.in_window(None, today)
    assert not regs.in_window([], today)
    assert not regs.in_window([None, None, None, None], today)


def test_split_active_and_closures():
    entries = [
        {"species": "Coho", "limit": "2 per day", "window": [6, 1, 8, 31]},
        {"species": "Chinook", "limit": "non-retention", "window": [1, 1, 12, 31]},
        {"species": "Chum", "limit": "no fishing", "window": [11, 1, 11, 30]},
    ]
    active, rest = regs.split_active(entries, dt.date(2026, 7, 1))
    assert [e["species"] for e in active] == ["Coho", "Chinook"]
    assert [e["species"] for e in rest] == ["Chum"]
    assert regs.is_closure(entries[1])
    assert regs.is_closure(entries[2])
    assert not regs.is_closure(entries[0])
