"""One HTTP session for live data sources, with retries.

Water Office, GeoMet, and Open-Meteo all blip. A single 500 or a dropped
connection should not become a NO_DATA verdict. urllib3's Retry waits
exponentially between attempts (backoff_factor * 2^(n-1)).

Notification POSTs do not use this session. A retry there could double-send
an alert, and a failed send is handled by leaving alert state unsent.
"""
from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

USER_AGENT = "bc-river-water-level-notifier/1.0 (personal fishing tool)"


def _retry() -> Retry:
    return Retry(
        total=4,
        connect=4,
        read=3,
        status=4,
        backoff_factor=0.6,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "HEAD"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )


def build_session() -> requests.Session:
    sess = requests.Session()
    adapter = HTTPAdapter(max_retries=_retry())
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    sess.headers["User-Agent"] = USER_AGENT
    return sess


# Shared by the live fetchers. Tests can replace `session.get`.
session = build_session()
