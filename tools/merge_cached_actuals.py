"""Union committed daily actuals into the Actions-cache copy.

The hourly check keeps `data/actuals_daily.json` in Actions cache so it does
not commit the file every run. A bootstrap or backfill commit can still add
older days the cache has never seen. This merge keeps those days and lets the
cache win when both copies have the same date (the cache is the newer live
reading).

Usage (workflow):
    python tools/merge_cached_actuals.py <seed.json> <dest.json>

If the seed file is missing, dest is left untouched.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _series_map(entry: dict) -> dict:
    out = {}
    for pair in entry.get("series") or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            out[pair[0]] = pair[1]
    return out


def merge(seed: dict, cached: dict) -> dict:
    """Return station records with the union of daily points.

    `cached` overwrites `seed` for a date that exists in both.
    """
    if not isinstance(seed, dict):
        seed = {}
    if not isinstance(cached, dict):
        cached = {}
    merged: dict = {}
    for key in set(seed) | set(cached):
        base = seed.get(key) if isinstance(seed.get(key), dict) else {}
        newer = cached.get(key) if isinstance(cached.get(key), dict) else {}
        series = _series_map(base)
        series.update(_series_map(newer))
        if not series and not base and not newer:
            continue
        entry = dict(base)
        entry.update({k: v for k, v in newer.items() if k != "series"})
        entry["series"] = [list(pair) for pair in sorted(series.items())]
        merged[key] = entry
    return merged


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: merge_cached_actuals.py <seed.json> <dest.json>", file=sys.stderr)
        return 2
    seed_path, dest_path = Path(args[0]), Path(args[1])
    if not seed_path.exists():
        print(f"no seed at {seed_path}; leaving {dest_path} as-is")
        return 0
    seed = json.loads(seed_path.read_text())
    cached = json.loads(dest_path.read_text()) if dest_path.exists() else {}
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(json.dumps(merge(seed, cached), separators=(",", ":"), sort_keys=True))
    print(f"merged {seed_path} into {dest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
