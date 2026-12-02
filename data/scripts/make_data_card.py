"""Write docs/data_card.md from processed/filter_log.json, markets.csv and the split.

Usage:  python scripts/make_data_card.py [--config config_data.yaml]
"""
from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

import common as C


def md_table(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(v) for v in r.values) + " |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    out_dir, docs_dir, splits_dir = (C.resolve_path(cfg, k) for k in ("out_dir", "docs_dir", "splits_dir"))
    log = json.loads((out_dir / "filter_log.json").read_text())
    build = json.loads((out_dir / "build_meta.json").read_text())
    df = pd.read_csv(out_dir / "markets.csv")
    split_path = splits_dir / "split_assignments.csv"
    if split_path.exists():
        df = df.merge(pd.read_csv(split_path), on="market_id", how="left")
    b = cfg["build"]
    srcs = sorted(log["start"])

    rows = [{"step": "markets retrieved", **{s: log["start"].get(s, 0) for s in srcs}}]
    for st in log["steps"]:
        rows.append({"step": f"dropped: {st['filter']}", **{s: st["dropped"].get(s, 0) for s in srcs}})
    rows.append({"step": "final dataset", **{s: log["final"].get(s, 0) for s in srcs}})
    filt = pd.DataFrame(rows)

    by_cat = pd.crosstab(df.category, df.source, margins=True, margins_name="total").reset_index()
    out = [
        "# ANCHOR data card",
        "",
        f"Generated {C.iso(pd.Timestamp.now(tz='UTC'))} from `markets.csv` "
        f"(SHA-256 `{build['markets_csv_sha256'][:16]}...`).",
        "",
        "## Sources and pull",
        "",
    ]
    for src, meta in log["pull_meta"].items():
        out.append(f"- **{src}**: pulled {meta['pull_time_utc']}; endpoints: "
                   + ", ".join(f"`{v}`" for v in meta["endpoints"].values())
                   + f"; {meta.get('api_calls', '?')} API calls.")
        if src == "kalshi":
            smp = meta.get("sampling", {})
            if smp.get("mode") == "series":
                out.append(f"  - Series-first sampling: {smp['series_scanned']} of {smp['series_eligible']} Kalshi series "
                           f"(hourly/daily series excluded) scanned in seeded random order; at most "
                           f"{smp['max_events_per_series']} events with an eligible market taken per series, "
                           f"{meta['sampled_events']} events in total. Historical cutoff: `{meta.get('historical_cutoff')}`.")
            else:
                out.append(f"  - {meta['events_listed']} settled events listed and examined in seeded random order until "
                           f"{meta['sampled_events']} events with an eligible market were found. "
                           f"Historical cutoff: `{meta.get('historical_cutoff')}`.")
        else:
            lp = meta.get("listing_params", {})
            out.append(f"  - Top {lp.get('max_pages_per_window', '?')} pages ({lp.get('page_size')} per page) of closed events by volume "
                       f"in each {lp.get('window_days', 30)}-day window of end dates: {meta['events_listed']} events; "
                       f"{meta['eligible_events']} had an eligible market; seeded random sample of {meta['sampled_events']} events.")
    out += [
        "",
        "## Eligibility rules",
        "",
        f"- Binary Yes/No market that resolved cleanly to YES or NO.",
        f"- Its event is a single Yes/No question"
        + (", or exactly two mutually exclusive options (for example Team A wins or Team B wins)"
           if b["max_options_per_event"] >= 2 else "")
        + ". Events with three or more options (candidate lists, price ladders, score brackets) are excluded.",
        f"- Created on or after {cfg['pull']['created_on_or_after']} (earliest of the platform's creation and start timestamps).",
        f"- Resolved (trading closed) before the pull time.",
        f"- Snapshot price taken {b['snapshot_days_before_resolution']} days before resolution: the last price point at most "
        f"{b['max_price_staleness_hours']} hours before that moment. Polymarket: CLOB `/prices-history` price of the Yes token. "
        f"Kalshi: hourly candle bid/ask midpoint when the spread is at most {b['kalshi_max_spread_for_mid']}, otherwise last trade.",
        f"- Snapshot price between {b['price_min']} and {b['price_max']}.",
        *([f"- Not a price-threshold question (\"Bitcoin above $X on date\")."] if b.get("exclude_price_threshold_questions") else []),
        *([f"- Not a vague question (\"Nothing Ever Happens: ...\") and no relative date (\"by Friday\", \"this week\")."]
          if b.get("exclude_vague_questions") else []),
        f"- Not on the hand-review exclusion list (`manual/exclude_markets.csv`: questions that do not state what is being "
        f"predicted, or use relative dates such as \"by Friday\").",
        f"- Volume at least {b['min_volume']['polymarket']} USD (Polymarket) or {b['min_volume']['kalshi']} contracts (Kalshi).",
        f"- One market per event ({b['one_market_per_event']} choice, seed {cfg['seed']}).",
        f"- Cross-platform duplicates (same question, resolution within {b['dedup']['max_resolution_gap_days']} days) removed, "
        f"keeping the higher-volume copy. Auto threshold {b['dedup']['auto_remove_score']}; pairs from "
        f"{b['dedup']['review_score']} checked by hand.",
        f"- At most {b.get('max_per_series')} markets from any one Kalshi series (all soccer 'both teams score' series count as "
        f"one, and all US election races count as one), and at most {b.get('max_per_question_template')} versions of the same "
        f"question with different deadlines.",
        *([f"- Linked markets (the same event with nested deadlines or thresholds, or mutually exclusive outcomes, "
           f"listed in `manual/linked_groups.csv`): only the highest-volume market of each group is kept, and the freed "
           f"slots are refilled from the remaining eligible markets under the same caps. Recurring markets for separate "
           f"periods (monthly egg prices, each NVIDIA quarter) are separate events and are kept."]
          if (C.resolve_path(cfg, "manual_dir") / "linked_groups.csv").exists() else []),
        *([f"- Platforms kept as even as possible, each at most {float(b['max_source_fraction']):.0%} of the final dataset."]
          if b.get("max_source_fraction") else []),
        *([f"- Category share caps on the final dataset: "
           + ", ".join(f"{c} at most {float(v):.0%}" for c, v in b['max_category_fraction'].items()) + "."]
          if b.get("max_category_fraction") else []),
        f"- Downsampled to at most {b['target_markets']} markets, stratified by platform and category.",
        "",
        "## Markets dropped by each filter",
        "",
        md_table(filt),
        "",
        "## Final counts by category and platform",
        "",
        md_table(by_cat),
        "",
        "## Summary statistics",
        "",
        f"- Markets: {len(df)}. YES rate: {df.outcome.mean():.3f}.",
        f"- Snapshot price: mean {df.snapshot_price.mean():.3f}, median {df.snapshot_price.median():.3f}.",
        f"- Brier score of the snapshot price itself (parrot baseline, informed condition): "
        f"{((df.snapshot_price - df.outcome) ** 2).mean():.4f}.",
        f"- Resolution dates: {df.resolved.min()[:10]} to {df.resolved.max()[:10]}.",
    ]
    if (C.resolve_path(cfg, "manual_dir") / "split_anchor.csv").exists():
        out += ["", "The dev/test split keeps the labels of the first published split (`manual/split_anchor.csv`); "
                "markets added since then were labelled to keep each category near 30% dev."]
    if "split" in df:
        sp = pd.crosstab(df.category, df.split, margins=True, margins_name="total").reset_index()
        out += ["", f"## Dev/test split (seed {cfg['seed']}, stratified by {cfg['split']['stratify_by']})", "", md_table(sp)]
    drops_path = C.resolve_path(cfg, "published_markets").parent / "same_event_drops.csv"
    if drops_path.exists():
        d = pd.read_csv(drops_path)
        after = df[~df.market_id.isin(d.market_id)]
        out += ["", "## Same-event drops (applied after this pipeline)", "",
                f"`scripts.drop_same_event` removes the {len(d)} markets listed in `same_event_drops.csv`: markets "
                f"about the same event as another market with a different deadline, window or threshold, or with a "
                f"mutually exclusive outcome, plus questions that do not say which side YES means. Within each "
                f"group the highest-volume market is kept. The experiments use the remaining {len(after)} markets.", "",
                md_table(pd.crosstab(after.category, after.source, margins=True, margins_name="total").reset_index())]
        if "split" in after:
            out += ["", f"Split after the drops: {int((after.split == 'dev').sum())} dev, "
                        f"{int((after.split == 'test').sum())} test."]
        out += [f"", f"Politics share after the drops: {(after.category == 'politics').mean():.1%}."]
    out += [
        "",
        "## Known limitations",
        "",
        "- Category labels come from keyword matching on platform tags (Polymarket) and series categories (Kalshi).",
        "- Volume units differ: USD on Polymarket, contracts on Kalshi.",
        "- Polymarket's resolution time is the market's closed time, which can lag the end of trading.",
        "- Within-platform near-duplicates in different events are not removed.",
        "",
    ]
    path = docs_dir / "data_card.md"
    path.write_text("\n".join(out))
    if "published_data_card" in cfg["paths"]:
        C.resolve_path(cfg, "published_data_card").write_text("\n".join(out))
    print(f"wrote {path}")


if __name__ == "__main__":
    sys.exit(main())
