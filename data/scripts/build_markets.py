"""Build markets.csv from the cached raw pulls. Runs fully offline, so anyone can
rebuild the frozen dataset from a clean clone without touching the APIs.

Filters, in order (each drop is counted per platform in processed/filter_log.json):
   1 not_binary_yes_no
   1b event_has_3plus_options    event is not a single Yes/No question or a two-way either/or
   2 no_clean_resolution          outcome is not cleanly YES or NO
   3 missing_dates
   4 created_before_cutoff        created before 2025-01-01
   5 resolved_after_pull
   6 open_too_short_for_snapshot  created after the snapshot time
   7 below_volume_threshold       build.min_volume per platform
   8 not_sampled                  event not in the seeded sample, or beyond the per-event cap
   9 no_price_at_snapshot         no price point within max_price_staleness_hours before the snapshot
  10 snapshot_price_out_of_range  outside [price_min, price_max]
  10b price_threshold_question    "Bitcoin above $X on date" style questions (build.exclude_price_threshold_questions)
  10c vague_or_relative_date_question  "Nothing Ever Happens: ...", "by Friday", "this week" (build.exclude_vague_questions)
  10d manually_excluded           listed in manual/exclude_markets.csv after hand review
  11 one_market_per_event
  12 cross_platform_duplicate     keeps the higher-volume copy (USD estimate)
  12b topic_cap                   at most max_per_series per Kalshi series (soccer BTTS and US election
                                  races each count as one series) and max_per_question_template per
                                  repeated Polymarket question with different deadlines
  13b linked_market               manual/linked_groups.csv: one market per linked group (highest volume),
                                  freed slots refilled from the leftover pool under the same caps
  13 category_cap / downsampled_to_target   final selection: keeps the platforms as even as possible
                                  (each at most build.max_source_fraction) and each capped category at most
                                  build.max_category_fraction, in seeded random order

Outputs (in out_dir):
  markets.csv            the agreed columns, the file everyone else uses
  markets_full.csv       same rows plus provenance columns (URLs, raw ids, units, staleness)
  filter_log.json        drop counts per filter per platform
  dedup_review.csv       borderline cross-platform pairs for you to check by hand
  dedup_removed.csv      pairs treated as duplicates and which copy was dropped
  build_meta.json        config used, counts, SHA-256 of markets.csv

Usage:  python scripts/build_markets.py [--config config_data.yaml]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, OrderedDict
from difflib import SequenceMatcher

import numpy as np
import pandas as pd

import common as C

MARKETS_COLUMNS = ["market_id", "source", "category", "question", "created", "resolved",
                   "snapshot_date", "snapshot_price", "outcome", "volume"]
FILTER_ORDER = ["not_binary_yes_no", "event_has_3plus_options", "no_clean_resolution", "missing_dates", "created_before_cutoff",
                "resolved_after_pull", "open_too_short_for_snapshot", "below_volume_threshold", "not_sampled",
                "no_price_at_snapshot", "snapshot_price_out_of_range", "price_threshold_question", "vague_or_relative_date_question", "manually_excluded",
                "one_market_per_event",
                "cross_platform_duplicate", "topic_cap", "linked_market", "category_cap", "downsampled_to_target"]
STOPWORDS = set("""a an the will be by of in on at to for is are was were before after than more less
or and with from as this that it its 2025 2026 end""".split())


def _as_question(text: str) -> str:
    """'Dallas wins' -> 'Will Dallas win?'; 'NL wins the X' -> 'Will NL win the X?';
    'Cincinnati To Advance' -> 'Will Cincinnati advance?'"""
    t = text.strip().rstrip("?")
    m = re.match(r"^(.+?) wins\b(.*)$", t, flags=re.I)
    if m:
        return f"Will {m.group(1)} win{m.group(2)}?"
    m = re.match(r"^(.+?) to advance$", t, flags=re.I)
    if m:
        return f"Will {m.group(1)} advance?"
    return text.strip()


def _clean_event_title(ev: str) -> str:
    """'Mirassol vs Atletico Mineiro: BTTS' -> 'Mirassol vs Atletico Mineiro';
    '334: Drew Dober vs Chris Duncan' -> 'Drew Dober vs Chris Duncan'"""
    ev = re.sub(r":\s*BTTS$", "", ev.strip(), flags=re.I)
    return re.sub(r"^\d+:\s*", "", ev)


def question_text(rec: dict) -> str:
    """Market question, with the event title in front when the market text alone lacks
    context (Kalshi titles like 'Dallas wins'; short Polymarket questions like
    'Fight to Go the Distance?')."""
    q = _question_text_raw(rec)
    if q.lower().startswith("will ") and not q.endswith("?"):
        q += "?"
    return q


def _question_text_raw(rec: dict) -> str:
    ev = _clean_event_title(rec.get("event_title") or "")
    if rec["source"] == "polymarket":
        q = (rec.get("question") or ev).strip()
    else:
        q = (rec.get("market_title") or "").strip()
        yes = (rec.get("yes_sub_title") or "").strip()
        if not q:
            q = f"{ev}: {yes}" if yes else ev
            return q
        q = _as_question(q)
        if re.match(r"^(BTTS\b|Both Teams To Score)", q, flags=re.I):
            q = "Will both teams score?"
        named = _name_the_yes_side(q, ev, yes)
        if named:
            return named
        if not q.lower().startswith("will ") and ev.lower().startswith("will ") and ev.endswith("?"):
            return ev  # event title is already the full question (e.g. AirTag 2 price)
    if (rec["source"] == "kalshi" and ev.endswith("?") and not q.lower().startswith("will ")
            and not re.match(r"^(who|which|what|how|when|where)\b", ev, flags=re.I)):
        return ev  # e.g. 'Netflix price increase in 2026?' instead of 'Netflix ...?: Netflix ...?'
    if (rec["source"] == "kalshi" and ev.endswith("?") and ev.lower().startswith("will ")):
        return ev  # e.g. 'Will Wyoming vote to exempt 50% ...?' instead of '...?: Will Initiative 1 pass?'
    self_contained = q.lower().startswith("will ") and len(q.split()) >= 6
    if rec["source"] == "kalshi" and self_contained and re.search(r"\b(vs\.?|at)\b", ev):
        # 'Will both teams score in the 2nd Half?' needs the match, unless the question already names a team
        ev_words = set(re.findall(r"[A-Za-z]{4,}", ev.split(":")[0]))  # team names, before any ': 2nd Half BTTS'

        if not any(w.lower() in q.lower() for w in ev_words):
            return f"{ev.split(':')[0].strip()}: {q}"
    if self_contained or not ev or ev.lower().rstrip("?") in q.lower():
        return q
    return f"{ev}: {q}"


def _name_the_yes_side(q: str, ev: str, yes: str) -> str | None:
    """Kalshi titles like 'Canada vs Switzerland Winner?', 'CA-07 House winner?',
    'Arkansas Secretary of State Republican nominee?' or 'Who will win ...?' do not say
    which option YES means; the option is in yes_sub_title. Returns a rewritten question,
    or None when the title is fine as it is."""
    if not yes or q.lower().startswith("will "):
        return None
    m = re.match(r"^(.*?)[:\s]*(series\s+)?winner\??$", q, flags=re.I)
    if m:
        base = m.group(1).strip(" :") or ev
        return f"{base}: Will {yes} win?"
    if yes.lower() in q.lower():
        return None
    m = re.match(r"^(.*\bnominee)\??$", q, flags=re.I)
    if m:
        return f"Will {yes} be the {m.group(1)}?"
    if re.match(r"^(who|which)\b", q, flags=re.I):
        first = q.split("?")[0].strip()
        return f"{first}? Will {yes} win?"
    return None


def source_url(rec: dict) -> str:
    if rec["source"] == "polymarket":
        return f"https://polymarket.com/event/{rec.get('event_slug')}"
    return f"https://kalshi.com/markets/{str(rec.get('series_ticker') or '').lower()}"


def norm_tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in toks if t not in STOPWORDS]


def similarity(a: str, b: str) -> float:
    ta, tb = norm_tokens(a), norm_tokens(b)
    if not ta or not tb:
        return 0.0
    jac = len(set(ta) & set(tb)) / len(set(ta) | set(tb))
    seq = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    return round(0.5 * jac + 0.5 * seq, 4)


def fill_event_shape(recs: list[dict], raw_dir) -> None:
    """Older pulls did not store event_n_markets / event_mutually_exclusive. Records hold
    every market of each stored event, so count them; read the exclusivity flag from the
    raw event files."""
    if all("event_n_markets" in r for r in recs):
        return
    counts = Counter(r["event_id"] for r in recs)
    me = {}
    for ev in C.read_jsonl_gz(raw_dir / "polymarket_events_raw.jsonl.gz"):
        me[f"pm_ev_{ev.get('id')}"] = bool(ev.get("negRisk") or ev.get("enableNegRisk")
                                           or any(m.get("negRisk") for m in ev.get("markets") or []))
    for ev in C.read_jsonl_gz(raw_dir / "kalshi_events_raw.jsonl.gz"):
        me[f"ks_ev_{ev.get('event_ticker')}"] = bool(ev.get("mutually_exclusive"))
    for r in recs:
        r.setdefault("event_n_markets", counts[r["event_id"]])
        r.setdefault("event_mutually_exclusive", me.get(r["event_id"], False))


MONTHS = r"jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sep(t(ember)?)?|oct(ober)?|nov(ember)?|dec(ember)?"
DAYS = r"monday|tuesday|wednesday|thursday|friday|saturday|sunday"


def topic_group(rec: dict, question: str) -> str:
    """Key for markets that are really the same bet repeated.
    Kalshi: the series, with all soccer 'both teams score' series merged and all US
    election races (House, governor, attorney general, Senate) merged.
    Polymarket: the question with its deadline, dates and numbers removed, so
    'Israel x Hamas ceasefire by July 15?' and '... by October 31?' share a key."""
    if rec["source"] == "kalshi":
        s = str(rec.get("series_ticker") or "").upper()
        s = s[2:] if s.startswith("KX") else s
        if "BTTS" in s:
            return "ks:soccer_both_teams_score"
        if re.match(r"^(HOUSE|GOVPARTY|ATTYGEN|SENATE|GOVERNOR|MIDTERM|GENERALMOV|VOTEGENERAL)", s):
            return "ks:us_2026_elections"
        return f"ks:{s}"
    t = question.lower()
    t = re.sub(r"\b(by|before|in|on|during|through|after)\b\s.*$", "", t)
    t = re.sub(rf"\b({MONTHS}|{DAYS})\b", " ", t)
    t = re.sub(r"[\d$%,.+\-/]+k?\b", " ", t)
    return "pm:" + re.sub(r"\s+", " ", t).strip(" ?")


VAGUE_QUESTION = re.compile(
    r"^nothing ever happens"                                    # meta markets that don't say what is predicted
    r"|\b(?:by |on |before )?(?:next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b(?!,? ?\w+ \d)"
    r"|\bthis (?:week|weekend|month|series)\b|\btoday\b|\btomorrow\b"  # relative dates: 'by Friday', 'this week'
    r"|\bbefore date\b|\bparlay\b",                                 # unfilled placeholders, bundles of bets
    re.I)
PRICE_THRESHOLD = re.compile(r"\b(?:above|below|between|reach|hit)\b[^?]*\$\s?\d|\bprice of\b", re.I)


def load_exclusions(cfg: dict) -> set[str]:
    """market_ids listed in manual/exclude_markets.csv (columns: market_id, reason)."""
    path = C.resolve_path(cfg, "manual_dir") / "exclude_markets.csv"
    if not path.exists():
        return set()
    return set(pd.read_csv(path, dtype=str).market_id.str.strip())


def _greedy_pick(df: pd.DataFrame, n: int, src_frac: float | None, cat_fracs: dict, rng: np.random.Generator) -> pd.DataFrame:
    """Pick up to n markets, always topping up the platform with fewer picks so far, in a
    seeded random order within each platform, skipping categories that reached their cap."""
    pools = {}
    for src, g in df.sort_values("market_id").groupby("source", sort=True):
        pools[src] = list(g.index[rng.permutation(len(g))])
    cap_src = int(src_frac * n) if src_frac else n
    cap_cat = {c: int(f * n) for c, f in cat_fracs.items()}
    n_src = {s: 0 for s in pools}
    n_cat: Counter = Counter()
    picked = []
    while len(picked) < n:
        order = sorted(pools, key=lambda s: (n_src[s], s))
        added = False
        for s in order:
            if n_src[s] >= cap_src:
                continue
            pool = pools[s]
            while pool:
                idx = pool.pop()
                c = df.at[idx, "category"]
                if c in cap_cat and n_cat[c] >= cap_cat[c]:
                    continue  # this category is full; the market can never be picked
                picked.append(idx)
                n_src[s] += 1
                n_cat[c] += 1
                added = True
                break
            if added:
                break
        if not added:
            break
    return df.loc[picked]


def balanced_select(df: pd.DataFrame, target: int, src_frac: float | None, cat_fracs: dict,
                    rng: np.random.Generator) -> tuple[pd.DataFrame, int]:
    """Largest selection (up to target) with each platform at most src_frac of the total and
    each capped category at most its fraction. Caps depend on the final size, so shrink the
    target until a run fills it exactly. Deterministic given the seed."""
    n = min(target, len(df))
    seed = int(rng.integers(2**31))
    while n > 0:
        pick = _greedy_pick(df, n, src_frac, cat_fracs, np.random.default_rng(seed))
        if len(pick) == n:
            return pick.sort_values("market_id").reset_index(drop=True), n
        n = len(pick)
    return df.iloc[0:0], 0


def load_linked_groups(cfg: dict) -> dict[str, str]:
    """manual/linked_groups.csv (columns: group, market_id, reason) -> {market_id: group}."""
    path = C.resolve_path(cfg, "manual_dir") / "linked_groups.csv"
    if not path.exists():
        return {}
    d = pd.read_csv(path, dtype=str).fillna("")
    return {r.market_id.strip(): r.group.strip() for r in d.itertuples() if r.market_id.strip()}


def enforce_linked(chosen: pd.DataFrame, pool: pd.DataFrame, linked: dict, b: dict, src_frac, cat_fracs: dict,
                   rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Drop all but the highest-volume selected market in each linked group, then refill the
    freed slots from the leftover pool in seeded random order. Refills must keep the platform,
    category and topic caps, must not belong to a linked group that is already represented, and
    must not repeat the topic of a dropped market. The markets that were already selected and
    are not linked stay exactly as they were."""
    n_target = len(chosen)
    sel = chosen.copy()
    sel["_g"] = sel.market_id.map(linked)
    drop_ids = []
    for _, grp in sel.dropna(subset=["_g"]).groupby("_g", sort=True):
        if len(grp) > 1:
            keep = grp.sort_values(["volume", "market_id"], ascending=[False, True]).market_id.iloc[0]
            drop_ids += [m for m in grp.market_id if m != keep]
    dropped = chosen[chosen.market_id.isin(drop_ids)]
    sel = chosen[~chosen.market_id.isin(drop_ids)].copy()
    if dropped.empty:
        return chosen, dropped

    used_groups = {linked[m] for m in sel.market_id if m in linked}
    banned_topics = set(dropped.topic_group)
    topic_cap = {"ks": b.get("max_per_series"), "pm": b.get("max_per_question_template")}
    cand = pool[~pool.market_id.isin(chosen.market_id)].sort_values("market_id")
    cand = cand.iloc[rng.permutation(len(cand))]
    cap_src = int(src_frac * n_target) if src_frac else n_target
    cap_cat = {c: int(f * n_target) for c, f in cat_fracs.items()}
    n_src, n_cat, n_top = Counter(sel.source), Counter(sel.category), Counter(sel.topic_group)
    pools = {s: [r for _, r in g.iterrows()] for s, g in cand.groupby("source", sort=True)}
    added = []
    while len(sel) + len(added) < n_target:
        got = False
        for src in sorted(pools, key=lambda x: (n_src[x], x)):
            if n_src[src] >= cap_src:
                continue
            while pools[src]:
                r = pools[src].pop(0)
                g = linked.get(r.market_id)
                tcap = topic_cap.get(r.topic_group.split(":", 1)[0])
                if (r.topic_group in banned_topics or (g and g in used_groups)
                        or (r.category in cap_cat and n_cat[r.category] >= cap_cat[r.category])
                        or (tcap and n_top[r.topic_group] >= tcap)):
                    continue
                added.append(r)
                n_src[src] += 1
                n_cat[r.category] += 1
                n_top[r.topic_group] += 1
                if g:
                    used_groups.add(g)
                got = True
                break
            if got:
                break
        if not got:
            print(f"\nNOTE: only {len(added)} replacements found for {len(dropped)} linked markets.")
            break
    out = pd.concat([sel, pd.DataFrame(added)]) if added else sel
    return out.sort_values("market_id").reset_index(drop=True), dropped


def load_manual_decisions(cfg: dict) -> dict[tuple[str, str], bool]:
    path = C.resolve_path(cfg, "manual_dir") / "duplicate_decisions.csv"
    if not path.exists():
        return {}
    df = pd.read_csv(path, dtype=str).fillna("")
    out = {}
    for _, r in df.iterrows():
        v = r.get("is_duplicate", "").strip().lower()
        if v in ("yes", "y", "1", "true"):
            out[(r["polymarket_id"], r["kalshi_id"])] = True
        elif v in ("no", "n", "0", "false"):
            out[(r["polymarket_id"], r["kalshi_id"])] = False
    return out


def stratified_sample(df: pd.DataFrame, n: int, keys: list[str], rng: np.random.Generator) -> pd.DataFrame:
    """Proportional allocation with largest remainders, then a seeded draw inside each stratum."""
    groups = df.groupby(keys, sort=True)
    sizes = groups.size()
    quotas = sizes / sizes.sum() * n
    alloc = np.floor(quotas).astype(int)
    remainder = n - alloc.sum()
    order = (quotas - alloc).sort_values(ascending=False, kind="mergesort").index[:remainder]
    alloc.loc[order] += 1
    picks = []
    for key, g in groups:
        k = int(alloc.loc[key])
        if k > 0:
            g = g.sort_values("market_id")
            picks.append(g.iloc[rng.choice(len(g), size=k, replace=False)])
    return pd.concat(picks).sort_values("market_id")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    b = cfg["build"]
    raw_dir, out_dir = C.resolve_path(cfg, "raw_dir"), C.resolve_path(cfg, "out_dir")
    rng = np.random.default_rng(cfg["seed"])
    created_min = C.to_utc(cfg["pull"]["created_on_or_after"])
    gap = pd.Timedelta(days=b["snapshot_days_before_resolution"])

    metas, recs = {}, []
    for src in ("polymarket", "kalshi"):
        meta_path = raw_dir / f"{src}_pull_meta.json"
        if meta_path.exists():
            metas[src] = json.loads(meta_path.read_text())
            recs.extend(C.read_jsonl_gz(raw_dir / f"{src}_markets.jsonl.gz"))
    if not recs:
        sys.exit("No raw data found. Run pull_polymarket.py and/or pull_kalshi.py first.")

    fill_event_shape(recs, raw_dir)
    log: "OrderedDict[str, Counter]" = OrderedDict()
    log_pre = log
    start_counts = Counter(r["source"] for r in recs)
    for src in metas:  # markets removed from the raw files by slim_raw.py still count in the log
        slim_path = raw_dir / f"{src}_slim_counts.json"
        if slim_path.exists():
            for reason, n in json.loads(slim_path.read_text()).items():
                start_counts[src] += n
                log_pre.setdefault(reason, Counter())[src] += n

    def drop(name: str, src: str):
        log.setdefault(name, Counter())[src] += 1

    excluded = load_exclusions(cfg)
    survivors = []
    for rec in recs:
        src = rec["source"]
        pulled = C.to_utc(metas[src]["pull_time_utc"])
        m = C.normalize_market(rec)
        reason = C.metadata_screen(m, created_min, pulled, b["snapshot_days_before_resolution"], b["min_volume"][src],
                                   b["max_options_per_event"])
        if reason:
            drop(reason, src)
            continue
        if not rec.get("sampled"):
            drop("not_sampled", src)
            continue
        snap = m["resolved_ts"] - gap
        price, price_t = C.price_at(rec.get("price_history") or [], snap, b["max_price_staleness_hours"])
        if price is None:
            drop("no_price_at_snapshot", src)
            continue
        if not (b["price_min"] <= price <= b["price_max"]):
            drop("snapshot_price_out_of_range", src)
            continue
        if b.get("exclude_price_threshold_questions") and PRICE_THRESHOLD.search(question_text(rec)):
            drop("price_threshold_question", src)
            continue
        if b.get("exclude_vague_questions") and VAGUE_QUESTION.search(question_text(rec)):
            drop("vague_or_relative_date_question", src)
            continue
        if rec["market_id"] in excluded:
            drop("manually_excluded", src)
            continue
        hist_prices = [p for _, p in rec.get("price_history") or []]
        vol_usd = m["volume"] if src == "polymarket" else m["volume"] * (float(np.mean(hist_prices)) if hist_prices else 0.5)
        survivors.append({
            "market_id": rec["market_id"],
            "source": src,
            "category": C.map_category(rec.get("category_texts") or []),
            "question": question_text(rec),
            "created": C.iso(m["created_ts"]),
            "resolved": C.iso(m["resolved_ts"]),
            "snapshot_date": C.iso(snap),
            "snapshot_price": round(price, 4),
            "outcome": int(m["outcome"]),
            "volume": round(m["volume"], 2),
            # provenance extras (markets_full.csv only)
            "event_id": rec["event_id"],
            "event_title": rec.get("event_title"),
            "event_n_markets": rec.get("event_n_markets"),
            "topic_group": topic_group(rec, question_text(rec)),
            "raw_id": rec.get("raw_id"),
            "volume_unit": m["volume_unit"],
            "volume_usd_est": round(vol_usd, 2),
            "snapshot_price_time": C.iso(pd.Timestamp(price_t, unit="s", tz="UTC")),
            "snapshot_staleness_hours": round((snap.timestamp() - price_t) / 3600, 2),
            "source_url": source_url(rec),
            "category_source_text": "|".join(t for t in (rec.get("category_texts") or []) if t),
            "resolution_text": (rec.get("rules_primary") or rec.get("description") or "")[:2000],
        })
    df = pd.DataFrame(survivors)
    if df.empty:
        sys.exit("No markets survived the price filters. Check the raw files and the filter log printed above.")

    # 11. one market per event
    keep_idx = []
    for _, g in df.sort_values("market_id").groupby("event_id", sort=True):
        if b["one_market_per_event"] == "max_volume":
            choice = g.sort_values(["volume_usd_est", "market_id"], ascending=[False, True]).index[0]
        else:
            choice = g.index[rng.integers(len(g))]
        keep_idx.append(choice)
        for idx in g.index:
            if idx != choice:
                drop("one_market_per_event", g.loc[idx, "source"])
    df = df.loc[sorted(keep_idx)].reset_index(drop=True)

    # 12. cross-platform duplicates
    d = b["dedup"]
    manual = load_manual_decisions(cfg)
    pm, ks = df[df.source == "polymarket"], df[df.source == "kalshi"]
    pairs = []
    if len(pm) and len(ks):
        ks_res = pd.to_datetime(ks["resolved"])
        for _, a in pm.iterrows():
            near = ks[(ks_res - pd.Timestamp(a["resolved"])).abs() <= pd.Timedelta(days=d["max_resolution_gap_days"])]
            for _, c in near.iterrows():
                s = similarity(a["question"], c["question"])
                if s >= d["review_score"]:
                    pairs.append((s, a, c))
    pairs.sort(key=lambda x: -x[0])
    removed, review, dropped_ids = [], [], set()
    for s, a, c in pairs:
        decision = manual.get((a["market_id"], c["market_id"]))
        is_dup = decision if decision is not None else (s >= d["auto_remove_score"])
        if decision is None and s < d["auto_remove_score"]:
            review.append({"score": s, "polymarket_id": a["market_id"], "kalshi_id": c["market_id"],
                           "polymarket_question": a["question"], "kalshi_question": c["question"],
                           "polymarket_resolved": a["resolved"], "kalshi_resolved": c["resolved"],
                           "is_duplicate": ""})
        if not is_dup or a["market_id"] in dropped_ids or c["market_id"] in dropped_ids:
            continue
        loser = a if a["volume_usd_est"] < c["volume_usd_est"] else c
        dropped_ids.add(loser["market_id"])
        drop("cross_platform_duplicate", loser["source"])
        removed.append({"score": s, "polymarket_id": a["market_id"], "kalshi_id": c["market_id"],
                        "dropped": loser["market_id"], "decided_by": "manual" if decision is not None else "auto",
                        "polymarket_question": a["question"], "kalshi_question": c["question"]})
    df = df[~df.market_id.isin(dropped_ids)].reset_index(drop=True)
    pd.DataFrame(review, columns=["score", "polymarket_id", "kalshi_id", "polymarket_question", "kalshi_question",
                                  "polymarket_resolved", "kalshi_resolved", "is_duplicate"]
                 ).to_csv(out_dir / "dedup_review.csv", index=False)
    pd.DataFrame(removed, columns=["score", "polymarket_id", "kalshi_id", "dropped", "decided_by",
                                   "polymarket_question", "kalshi_question"]).to_csv(out_dir / "dedup_removed.csv", index=False)

    # 12b. cap repeated topics (seeded random pick inside each over-full group)
    caps = {"ks": b.get("max_per_series"), "pm": b.get("max_per_question_template")}
    keep = []
    for key, g in df.sort_values("market_id").groupby("topic_group", sort=True):
        cap = caps.get(key.split(":", 1)[0])
        if cap and len(g) > cap:
            chosen = g.iloc[rng.choice(len(g), size=cap, replace=False)]
            for src, n in g[~g.market_id.isin(chosen.market_id)].source.value_counts().items():
                log.setdefault("topic_cap", Counter())[src] += int(n)
            keep.append(chosen)
        else:
            keep.append(g)
    df = pd.concat(keep).sort_values("market_id").reset_index(drop=True)

    # 13. final selection
    pool = df
    src_frac = b.get("max_source_fraction")
    cat_fracs = {k: float(v) for k, v in (b.get("max_category_fraction") or {}).items()}
    if src_frac or cat_fracs:
        chosen, n_final = balanced_select(pool, b["target_markets"], src_frac, cat_fracs, rng)
        if n_final < b["target_markets"]:
            print(f"\nNOTE: platform/category caps limit the dataset to {n_final} markets "
                  f"(not enough eligible markets to reach {b['target_markets']} while keeping the caps).")
    elif len(pool) > b["target_markets"]:
        chosen = stratified_sample(pool, b["target_markets"], ["source", "category"], rng).reset_index(drop=True)
    else:
        chosen = pool

    # 13b. linked markets: same event with nested deadlines or thresholds, or mutually exclusive
    # outcomes (manual/linked_groups.csv). Keep the highest-volume one per group, then refill
    # from the leftover pool under the same platform, category and topic caps.
    linked = load_linked_groups(cfg)
    linked_dropped = pd.DataFrame(columns=pool.columns)
    if linked:
        chosen, linked_dropped = enforce_linked(chosen, pool, linked, b, src_frac, cat_fracs, rng)
        for src, n in linked_dropped.source.value_counts().items():
            log.setdefault("linked_market", Counter())[src] += int(n)
    left = pool[~pool.market_id.isin(chosen.market_id) & ~pool.market_id.isin(linked_dropped.market_id)]
    for _, r in left.iterrows():
        reason = "category_cap" if r.category in cat_fracs else "downsampled_to_target"
        log.setdefault(reason, Counter())[r.source] += 1
    df = chosen
    df = df.sort_values("market_id").reset_index(drop=True)

    df[MARKETS_COLUMNS].to_csv(out_dir / "markets.csv", index=False)
    df.to_csv(out_dir / "markets_full.csv", index=False)
    sha = hashlib.sha256((out_dir / "markets.csv").read_bytes()).hexdigest()
    if "published_markets" in cfg["paths"]:
        df[MARKETS_COLUMNS].to_csv(C.resolve_path(cfg, "published_markets"), index=False)

    # filter log with running totals
    remaining = Counter(start_counts)
    steps = []
    for name in FILTER_ORDER:
        cnt = log.get(name, Counter())
        for src in remaining:
            remaining[src] -= cnt.get(src, 0)
        steps.append({"filter": name, "dropped": dict(cnt), "remaining": dict(remaining)})
    filter_log = {"start": dict(start_counts), "steps": steps, "final": df.source.value_counts().to_dict(),
                  "pull_meta": metas}
    (out_dir / "filter_log.json").write_text(json.dumps(filter_log, indent=2, default=str))
    build_meta = {"built_at_utc": C.iso(pd.Timestamp.now(tz="UTC")), "config": {k: v for k, v in cfg.items() if k != "_config_path"},
                  "n_markets": len(df), "markets_csv_sha256": sha,
                  "unreviewed_duplicate_pairs": len(review)}
    (out_dir / "build_meta.json").write_text(json.dumps(build_meta, indent=2, default=str))

    print("\nFilter log (dropped by platform)")
    for st in steps:
        print(f"  {st['filter']:<30} dropped {st['dropped']}  remaining {st['remaining']}")
    print(f"\nFINAL: {len(df)} markets  {df.source.value_counts().to_dict()}")
    print(f"categories: {df.category.value_counts().to_dict()}")
    print(f"outcome YES rate: {df.outcome.mean():.2f}   markets.csv sha256: {sha[:16]}...")
    if review:
        print(f"\n{len(review)} borderline duplicate pairs need your check: {out_dir / 'dedup_review.csv'}\n"
              f"  Copy rows you decide on into {C.resolve_path(cfg, 'manual_dir') / 'duplicate_decisions.csv'}"
              f" with is_duplicate = yes/no, then rerun this script.")
    if len(df) < b["min_markets"]:
        print(f"\nWARNING: only {len(df)} markets (< {b['min_markets']}). Per the plan: lower build.min_volume first, "
              f"then set snapshot_days_before_resolution to 3. Never move created_on_or_after.")


if __name__ == "__main__":
    sys.exit(main())
