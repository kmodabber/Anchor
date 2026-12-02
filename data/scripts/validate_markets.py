"""Check the frozen dataset. Use it before the freeze, during the week 11 runs
(your "data checks" job), and from a clean clone in the final review.

Exit code 0 = all checks passed, 1 = something failed.

Usage:
  python scripts/validate_markets.py
  python scripts/validate_markets.py --latest-training-cutoff 2024-06-30   # after Nima confirms model cards
  python scripts/validate_markets.py --spot-check 15                       # print random markets to verify by hand
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys

import pandas as pd

import common as C
from build_markets import MARKETS_COLUMNS


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--latest-training-cutoff", help="latest training-data cutoff among the 4 models, YYYY-MM-DD")
    ap.add_argument("--spot-check", type=int, default=0)
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    b = cfg["build"]
    out_dir, splits_dir = C.resolve_path(cfg, "out_dir"), C.resolve_path(cfg, "splits_dir")
    df = pd.read_csv(out_dir / "markets.csv")
    full = pd.read_csv(out_dir / "markets_full.csv")
    log = json.loads((out_dir / "filter_log.json").read_text())
    build = json.loads((out_dir / "build_meta.json").read_text())
    results = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    created, resolved, snap = (pd.to_datetime(df[c], utc=True) for c in ("created", "resolved", "snapshot_date"))
    created_min = C.to_utc(cfg["pull"]["created_on_or_after"])
    pull_times = {s: C.to_utc(m["pull_time_utc"]) for s, m in log["pull_meta"].items()}
    pulled = df.source.map(pull_times)

    check("columns are exactly the agreed schema", list(df.columns) == MARKETS_COLUMNS, str(list(df.columns)))
    check("no missing values", not df.isna().any().any(), str(df.isna().sum()[df.isna().sum() > 0].to_dict()))
    check("market_id unique", df.market_id.is_unique)
    check("source is polymarket or kalshi", df.source.isin(["polymarket", "kalshi"]).all())
    check(f"created on/after {cfg['pull']['created_on_or_after']}", (created >= created_min).all(),
          f"{int((created < created_min).sum())} violations")
    check("resolved before pull time", (resolved < pd.to_datetime(pulled, utc=True)).all(),
          f"{int((resolved >= pd.to_datetime(pulled, utc=True)).sum())} violations")
    gap = (resolved - snap).dt.total_seconds() / 86400
    check(f"snapshot is {b['snapshot_days_before_resolution']} days before resolution",
          (gap.sub(b["snapshot_days_before_resolution"]).abs() < 1 / 1440).all())
    check("snapshot after creation", (snap >= created).all(), f"{int((snap < created).sum())} violations")
    check(f"snapshot price in [{b['price_min']}, {b['price_max']}]",
          df.snapshot_price.between(b["price_min"], b["price_max"]).all())
    check("outcome is 0 or 1", df.outcome.isin([0, 1]).all())
    vmin = df.source.map(b["min_volume"])
    check("volume at or above threshold", (df.volume >= vmin).all(), f"{int((df.volume < vmin).sum())} violations")
    if "event_n_markets" in full:
        check(f"every event has at most {b['max_options_per_event']} options",
              (full.event_n_markets <= b["max_options_per_event"]).all(),
              f"{int((full.event_n_markets > b['max_options_per_event']).sum())} violations")
    from build_markets import load_exclusions, PRICE_THRESHOLD, VAGUE_QUESTION
    if b.get("exclude_vague_questions"):
        check("no vague or relative-date questions", not df.question.str.contains(VAGUE_QUESTION).any(),
              f"{int(df.question.str.contains(VAGUE_QUESTION).sum())} present")
    excl = load_exclusions(cfg)
    check("no hand-excluded markets", not df.market_id.isin(excl).any(), f"{int(df.market_id.isin(excl).sum())} present")
    if b.get("exclude_price_threshold_questions"):
        check("no price-threshold questions", not df.question.str.contains(PRICE_THRESHOLD).any(),
              f"{int(df.question.str.contains(PRICE_THRESHOLD).sum())} present")
    if "topic_group" in full:
        sizes = full.groupby("topic_group").size()
        cap_of = sizes.index.str.split(":").str[0].map({"ks": b.get("max_per_series"), "pm": b.get("max_per_question_template")})
        over = sizes[sizes > cap_of.fillna(10**9).values]
        check("topic caps respected", over.empty, ", ".join(f"{k}={v}" for k, v in over.items()))
    if b.get("max_source_fraction"):
        top = df.source.value_counts(normalize=True).max()
        check(f"each platform at most {float(b['max_source_fraction']):.0%}", top <= float(b["max_source_fraction"]) + 1e-9,
              df.source.value_counts().to_dict())
    for c, f in (b.get("max_category_fraction") or {}).items():
        share = (df.category == c).mean()
        check(f"{c} at most {float(f):.0%} of markets", share <= float(f) + 1e-9, f"{share:.1%}")
    from build_markets import load_linked_groups
    lg = load_linked_groups(cfg)
    if lg:
        groups = df.market_id.map(lg).dropna()
        check("at most one market per linked group", groups.is_unique,
              ", ".join(groups[groups.duplicated(keep=False)].unique()))
    check("one market per event", full.event_id.is_unique, f"{int(full.event_id.duplicated().sum())} repeated events")
    check("markets.csv unchanged since build (SHA-256)",
          hashlib.sha256((out_dir / "markets.csv").read_bytes()).hexdigest() == build["markets_csv_sha256"])
    check(f"at least {b['min_markets']} markets", len(df) >= b["min_markets"], f"{len(df)} markets")
    check("no unreviewed duplicate pairs", build.get("unreviewed_duplicate_pairs", 0) == 0,
          f"{build.get('unreviewed_duplicate_pairs')} pairs in dedup_review.csv")
    if args.latest_training_cutoff:
        lt = C.to_utc(args.latest_training_cutoff)
        check("creation cutoff is after every model's training cutoff", created_min > lt,
              f"created_on_or_after {C.iso(created_min)} vs latest training cutoff {C.iso(lt)}")
    # data/markets.csv and data/split.csv are the build output minus the markets listed in
    # data/same_event_drops.csv (applied afterwards by the group's scripts.drop_same_event).
    drops_path = C.resolve_path(cfg, "published_markets").parent / "same_event_drops.csv"
    drops = set(pd.read_csv(drops_path).market_id) if drops_path.exists() else set()
    if "published_markets" in cfg["paths"]:
        pub = C.resolve_path(cfg, "published_markets")
        if pub.exists():
            p = pd.read_csv(pub)
            def _same(a, b):
                return (len(a) == len(b) and list(a.columns) == list(b.columns)
                        and a.sort_values("market_id").reset_index(drop=True).astype(str)
                        .equals(b.sort_values("market_id").reset_index(drop=True).astype(str)))
            after = _same(p, df[~df.market_id.isin(drops)].reset_index(drop=True))
            before = _same(p, df)
            state = "drops applied" if after and drops else "before drops" if before else "MISMATCH"
            check(f"data/markets.csv matches the build ({state}, {len(drops)} drops listed)", after or before,
                  f"{len(p)} rows; build has {len(df)}")
        else:
            check("data/markets.csv exists", False)
    if "published_split" in cfg["paths"] and (splits_dir / "split_assignments.csv").exists():
        pub = C.resolve_path(cfg, "published_split")
        if pub.exists():
            p = pd.read_csv(pub).sort_values("market_id").reset_index(drop=True)
            e_all = pd.read_csv(splits_dir / "split_assignments.csv").sort_values("market_id").reset_index(drop=True)
            e = e_all[~e_all.market_id.isin(drops)].reset_index(drop=True)
            check("data/split.csv matches the split (before or after drops)", p.equals(e) or p.equals(e_all),
                  f"{len(p)} rows")
    sp = splits_dir / "split_assignments.csv"
    if sp.exists():
        s = pd.read_csv(sp)
        check("split covers every market exactly once",
              s.market_id.is_unique and set(s.market_id) == set(df.market_id))
        frac = (s.split == "dev").mean()
        check(f"dev fraction near {cfg['split']['dev_fraction']}", abs(frac - cfg["split"]["dev_fraction"]) < 0.03,
              f"dev fraction {frac:.3f}")
    else:
        check("split file exists", False, "run scripts/split.py")

    width = max(len(r[0]) for r in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {'' if ok else detail}")
    n_fail = sum(not ok for _, ok, _ in results)
    print(f"\n{len(results) - n_fail}/{len(results)} checks passed")

    if args.spot_check:
        print(f"\nSpot check: open each URL and confirm question, outcome and rough price {cfg['build']['snapshot_days_before_resolution']} days before close.")
        sample = full.sample(n=min(args.spot_check, len(full)), random_state=cfg["seed"])
        for _, r in sample.iterrows():
            print(f"\n- {r.market_id} [{r.source}, {r.category}]  {r.question}\n"
                  f"  resolved {r.resolved[:10]}  snapshot {r.snapshot_date[:10]} price {r.snapshot_price}  "
                  f"outcome {'YES' if r.outcome else 'NO'}\n  {r.source_url}")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
