"""Seeded, category-stratified dev/test split (write and agree this one with Aryan).

Within each category, markets are sorted by market_id, shuffled with the seed, and the
first round(dev_fraction * n) go to dev. Same seed + same markets.csv = same split.

Outputs (in splits_dir):
  split_assignments.csv   market_id, split
  markets_dev.csv         rows of markets.csv in dev
  markets_test.csv        rows of markets.csv in test

Usage:  python scripts/split.py [--config config_data.yaml]
"""
from __future__ import annotations

import argparse
import sys

import numpy as np
import pandas as pd

import common as C


def make_split(df: pd.DataFrame, dev_fraction: float, seed: int, strat_col: str) -> pd.Series:
    rng = np.random.default_rng(seed)
    split = pd.Series("test", index=df.index)
    for _, g in df.sort_values("market_id").groupby(strat_col, sort=True):
        idx = g.index.to_numpy().copy()
        rng.shuffle(idx)
        n_dev = int(round(dev_fraction * len(idx)))
        split.loc[idx[:n_dev]] = "dev"
    return split


def sticky_split(df: pd.DataFrame, anchor: pd.DataFrame, dev_fraction: float, seed: int, strat_col: str) -> pd.Series:
    """Keep the dev/test label of every market already in the anchor split; give new markets
    labels that bring each category back to about dev_fraction dev, in seeded random order."""
    rng = np.random.default_rng(seed)
    known = dict(zip(anchor.market_id, anchor.split))
    split = df.market_id.map(known)
    for _, g in df.sort_values("market_id").groupby(strat_col, sort=True):
        new_idx = g.index[split.loc[g.index].isna()].to_numpy().copy()
        if len(new_idx) == 0:
            continue
        rng.shuffle(new_idx)
        need = int(round(dev_fraction * len(g))) - int((split.loc[g.index] == "dev").sum())
        need = max(0, min(need, len(new_idx)))
        split.loc[new_idx[:need]] = "dev"
        split.loc[new_idx[need:]] = "test"
    return split


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    out_dir, splits_dir = C.resolve_path(cfg, "out_dir"), C.resolve_path(cfg, "splits_dir")
    df = pd.read_csv(out_dir / "markets.csv")
    s = cfg["split"]
    anchor_path = C.resolve_path(cfg, "manual_dir") / "split_anchor.csv"
    if anchor_path.exists():
        anchor = pd.read_csv(anchor_path)
        df["split"] = sticky_split(df, anchor, s["dev_fraction"], cfg["seed"], s["stratify_by"])
        kept = int(df.market_id.isin(anchor.market_id).sum())
        print(f"kept the dev/test label of {kept} markets from {anchor_path.name}; labelled {len(df) - kept} new markets")
    else:
        df["split"] = make_split(df, s["dev_fraction"], cfg["seed"], s["stratify_by"])
    df[["market_id", "split"]].to_csv(splits_dir / "split_assignments.csv", index=False)
    if "published_split" in cfg["paths"]:
        df[["market_id", "split"]].to_csv(C.resolve_path(cfg, "published_split"), index=False)
    df[df.split == "dev"].drop(columns="split").to_csv(splits_dir / "markets_dev.csv", index=False)
    df[df.split == "test"].drop(columns="split").to_csv(splits_dir / "markets_test.csv", index=False)
    print(pd.crosstab(df[s["stratify_by"]], df.split, margins=True))
    print(f"\ndev {int((df.split == 'dev').sum())}  test {int((df.split == 'test').sum())}  (seed {cfg['seed']})")


if __name__ == "__main__":
    sys.exit(main())
