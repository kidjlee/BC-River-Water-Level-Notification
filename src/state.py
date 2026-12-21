"""Tiny JSON state store so we only alert on *changes*, not every run.

Without this, a river sitting in the "GO" zone would ping you every single
run. We remember each river's last verdict and only notify when it newly
becomes alertable (or transitions between GO and GET_READY).

Two guards keep that memory honest:

* A transient NO_DATA (the fetch blipped, or the gauge was briefly empty)
  does not overwrite the last real verdict. When the gauge recovers to the
  same zone, we do not send a second alert.
* Stations passed in `unsent` are left out of the file. The next run sees no
  prior verdict and tries the alert again. Callers use this when every
  configured notification channel failed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .analyze import Assessment

_ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = Path(os.getenv("STATE_FILE", str(_ROOT / "state" / "state.json")))


def load() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save(assessments: list[Assessment], *, unsent: set[str] | None = None) -> None:
    """Write verdicts used to dedupe the next alert.

    `unsent` stations are omitted so the next run will try again.
    """
    previous = load()
    skip = unsent or set()
    data: dict[str, str] = {}
    for a in assessments:
        if a.station in skip:
            continue
        if a.verdict == "NO_DATA":
            prior = previous.get(a.station)
            if prior and prior != "NO_DATA":
                data[a.station] = prior
                continue
        data[a.station] = a.verdict
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def newly_alertable(assessments: list[Assessment], previous: dict) -> list[Assessment]:
    """Rivers to notify about: alertable now, and either weren't before or
    changed verdict (e.g. GET_READY -> GO is worth a fresh ping)."""
    out = []
    for a in assessments:
        if not a.is_alertable:
            continue
        if previous.get(a.station) != a.verdict:
            out.append(a)
    return out
