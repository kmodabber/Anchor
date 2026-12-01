"""Shrink the raw market files so they fit in GitHub (100 MB per file), without changing
any result. Markets that fail the first two filters (not a Yes/No market, or from an event
with 3+ options) are removed from raw/*_markets.jsonl.gz, and how many were removed is saved
in raw/*_slim_counts.json so the filter log and data card show the same numbers as before.
The untouched originals are moved to raw/_full/ (ignored by git). Any other raw file over
90 MB is moved there too.

Run once after a pull:  python scripts/slim_raw.py   then   python run_all.py --skip-pull
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter

import common as C
from build_markets import fill_event_shape


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    raw_dir = C.resolve_path(cfg, "raw_dir")
    full_dir = raw_dir / "_full"
    full_dir.mkdir(exist_ok=True)
    max_opt = cfg["build"]["max_options_per_event"]
    for src in ("polymarket", "kalshi"):
        path = raw_dir / f"{src}_markets.jsonl.gz"
        if not path.exists():
            continue
        recs = C.read_jsonl_gz(path)
        fill_event_shape(recs, raw_dir)  # older pulls: store event shape before events are removed
        removed, kept = Counter(), []
        for rec in recs:
            m = C.normalize_market(rec)
            if not m["binary"]:
                removed["not_binary_yes_no"] += 1
            elif not C.event_shape_ok(m.get("event_n_markets"), m.get("event_mutually_exclusive"), max_opt):
                removed["event_has_3plus_options"] += 1
            else:
                kept.append(rec)
        if removed:
            if not (full_dir / path.name).exists():
                shutil.copy2(path, full_dir / path.name)
            C.write_jsonl_gz(path, kept)
        counts_path = raw_dir / f"{src}_slim_counts.json"
        prev = Counter(json.loads(counts_path.read_text())) if counts_path.exists() else Counter()
        counts_path.write_text(json.dumps(dict(prev + removed), indent=2))
        print(f"[{src}] kept {len(kept)} markets, removed {dict(removed)}")
    for f in sorted(raw_dir.glob("*.gz")):
        if f.stat().st_size > 90 * 1024 * 1024:
            shutil.move(str(f), full_dir / f.name)
            print(f"moved {f.name} ({f.stat().st_size if f.exists() else 0}) to raw/_full/ (too big for GitHub)")
    for f in sorted(raw_dir.glob("*")):
        if f.is_file():
            print(f"  {f.name:<40} {f.stat().st_size / 1e6:8.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
