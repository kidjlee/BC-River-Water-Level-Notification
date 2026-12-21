"""Committed history and the Actions cache copy of daily actuals."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.merge_cached_actuals import main, merge


def test_merge_keeps_seed_days_and_prefers_cache_values():
    seed = {"S": {"metric": "level", "unit": "m", "series": [["2026-01-01", 1.0], ["2026-01-02", 1.1]]}}
    cached = {"S": {"metric": "level", "unit": "m", "series": [["2026-01-02", 9.9], ["2026-01-03", 1.2]]}}
    out = merge(seed, cached)
    assert out["S"]["series"] == [["2026-01-01", 1.0], ["2026-01-02", 9.9], ["2026-01-03", 1.2]]


def test_cli_leaves_dest_alone_when_seed_is_missing(tmp_path):
    dest = tmp_path / "actuals.json"
    dest.write_text('{"S": 1}')
    assert main([str(tmp_path / "missing.json"), str(dest)]) == 0
    assert json.loads(dest.read_text()) == {"S": 1}


def test_cli_writes_union(tmp_path):
    seed = tmp_path / "seed.json"
    dest = tmp_path / "dest.json"
    seed.write_text(json.dumps({"S": {"series": [["2026-01-01", 1]]}}))
    dest.write_text(json.dumps({"S": {"series": [["2026-01-02", 2]]}}))
    assert main([str(seed), str(dest)]) == 0
    series = json.loads(dest.read_text())["S"]["series"]
    assert series == [["2026-01-01", 1], ["2026-01-02", 2]]
