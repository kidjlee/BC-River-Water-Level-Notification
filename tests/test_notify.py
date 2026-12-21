"""Notification delivery and the 'don't mark it sent if every channel failed' rule."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import analyze, notify
from src.sources import Reading, StationData

DEFAULTS = {"rising_rate_caution_frac_per_h": 0.03}
_CHANNEL_ENV = (
    "ALERT_EMAIL_TO", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
    "NTFY_TOPIC", "NTFY_SERVER", "DISCORD_WEBHOOK_URL",
)


def _clear(monkeypatch):
    for key in _CHANNEL_ENV:
        monkeypatch.delenv(key, raising=False)


def _alert():
    river = dict(name="Vedder", station="T", metric="level", good_low=1.2,
                 good_high=2.1, blown_out=2.6)
    now = datetime.now(timezone.utc)
    readings = [Reading(now - timedelta(hours=47 - i), 1.5, None) for i in range(48)]
    return analyze.assess(river, StationData("T", readings), None, DEFAULTS, now=now)


class _Resp:
    def raise_for_status(self):
        return None


class _FakeSMTP:
    sent = None

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        return None

    def login(self, user, password):
        self.user = user

    def send_message(self, msg):
        _FakeSMTP.sent = msg


def test_email_and_ntfy_are_sent(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("ALERT_EMAIL_TO", "angler@example.com")
    monkeypatch.setenv("SMTP_HOST", "smtp.example")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "angler@example.com")
    monkeypatch.setenv("SMTP_PASS", "app-password")
    monkeypatch.setenv("NTFY_TOPIC", "bc-salmon-test")
    monkeypatch.setattr(notify.smtplib, "SMTP", _FakeSMTP)
    posts = []

    def post(url, data=None, headers=None, json=None, timeout=None):
        posts.append({"url": url, "data": data, "headers": headers, "json": json})
        return _Resp()

    monkeypatch.setattr(notify.requests, "post", post)
    assert notify.send([_alert()]) is True
    assert _FakeSMTP.sent["To"] == "angler@example.com"
    body = _FakeSMTP.sent.get_payload(decode=True).decode()
    assert "Vedder" in body
    assert posts[0]["url"] == "https://ntfy.sh/bc-salmon-test"
    assert b"Vedder" in posts[0]["data"]


def test_discord_posts_json(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.example/api/webhooks/1/abc")
    posts = []

    def post(url, data=None, headers=None, json=None, timeout=None):
        posts.append((url, json))
        return _Resp()

    monkeypatch.setattr(notify.requests, "post", post)
    assert notify.send([_alert()]) is True
    assert posts[0][0].endswith("/abc")
    assert "Vedder" in posts[0][1]["content"]


def test_all_channels_failing_returns_false(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NTFY_TOPIC", "bc-salmon-test")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.example/hook")

    def post(*args, **kwargs):
        raise RuntimeError("down")

    monkeypatch.setattr(notify.requests, "post", post)
    assert notify.send([_alert()]) is False


def test_one_channel_succeeding_is_enough(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("NTFY_TOPIC", "bc-salmon-test")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.example/hook")

    def post(url, data=None, headers=None, json=None, timeout=None):
        if "discord" in url:
            raise RuntimeError("discord down")
        return _Resp()

    monkeypatch.setattr(notify.requests, "post", post)
    assert notify.send([_alert()]) is True


def test_no_channel_logs_and_counts_as_delivered(monkeypatch, caplog):
    _clear(monkeypatch)
    caplog.set_level("INFO")
    assert notify.send([_alert()]) is True
    assert "notify_no_channel" in caplog.text
