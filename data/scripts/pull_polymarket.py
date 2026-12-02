"""Pull resolved Polymarket markets and their price history around the snapshot.

Step 1  GET gamma /events?closed=true (paged) -> every closed event since the
        creation cutoff with volume above the pull floor. Raw events are saved.
Step 2  Flatten to one compact record per market and run the metadata screen.
Step 3  Seeded random sample of eligible events (up to pull.polymarket.max_events),
        and up to max_markets_per_event markets inside each. For those, fetch the
        Yes-token price history from CLOB /prices-history over [resolved-8d, resolved-2d].

Outputs (in raw_dir):
  polymarket_events_raw.jsonl.gz   full API responses, for provenance
  polymarket_markets.jsonl.gz      compact records (+ price_history for sampled ones)
  polymarket_pull_meta.json        pull time, endpoints, params, counts

Usage:  python scripts/pull_polymarket.py [--config config_data.yaml] [--max-pages N]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter

import pandas as pd
import requests

import common as C


def _page_window(gamma: C.Client, base: dict, lo: pd.Timestamp, hi: pd.Timestamp, page_size: int,
                 max_pages: int | None, depth: int = 0) -> list[dict]:
    """All closed events whose end date falls in [lo, hi). Gamma refuses large offsets
    (HTTP 422 past about 2000), so when a window hits that limit it is split in half."""
    events, offset, page = [], 0, 0
    while True:
        params = dict(base, end_date_min=C.iso(lo), end_date_max=C.iso(hi), limit=page_size, offset=offset)
        try:
            batch = gamma.get("/events", params) or []
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 422 and offset > 0:
                if hi - lo > pd.Timedelta(hours=2):
                    mid = lo + (hi - lo) / 2
                    return (_page_window(gamma, base, lo, mid, page_size, max_pages, depth + 1)
                            + _page_window(gamma, base, mid, hi, page_size, max_pages, depth + 1))
                print(f"  WARNING: offset limit inside a tiny window {C.iso(lo)}; keeping {len(events)} events")
                return events
            raise
        if isinstance(batch, dict):
            batch = batch.get("data") or batch.get("events") or []
        events.extend(batch)
        offset += len(batch)
        page += 1
        if len(batch) < page_size or (max_pages and page >= max_pages):
            return events


def list_closed_events(gamma: C.Client, cfg: dict, pulled: pd.Timestamp, max_pages: int | None) -> list[dict]:
    pc = cfg["pull"]["polymarket"]
    created_min = C.to_utc(cfg["pull"]["created_on_or_after"])
    # Highest-volume events first, and only the first few pages of each month. We need a
    # few hundred markets, not every closed event (there are hundreds of thousands).
    base = {"closed": "true", "order": "volume", "ascending": "false",
            "start_date_min": C.iso(created_min), "volume_min": pc["volume_floor_usd"]}
    pages_per_window = max_pages or pc.get("max_pages_per_window", 3)
    seen, events = set(), []
    lo = created_min
    while lo < pulled:  # monthly windows by end date; each is split further if needed
        hi = min(lo + pd.Timedelta(days=30), pulled)
        for ev in _page_window(gamma, base, lo, hi, pc["page_size"], pages_per_window):
            if ev.get("id") not in seen:
                seen.add(ev.get("id"))
                events.append(ev)
        print(f"  {C.iso(lo)[:10]} to {C.iso(hi)[:10]}: {len(events)} closed events so far")
        lo = hi
    return events


def compact_markets(events: list[dict]) -> list[dict]:
    out = []
    for ev in events:
        tags = [t.get("label") or t.get("slug") for t in (ev.get("tags") or []) if isinstance(t, dict)]
        ev_markets = ev.get("markets") or []
        ev_me = bool(ev.get("negRisk") or ev.get("enableNegRisk"))
        for m in ev_markets:
            out.append({
                "source": "polymarket",
                "market_id": f"pm_{m.get('id')}",
                "raw_id": str(m.get("id")),
                "event_id": f"pm_ev_{ev.get('id')}",
                "event_title": ev.get("title"),
                "event_slug": ev.get("slug"),
                "event_category": ev.get("category"),
                "tags": tags,
                "question": m.get("question"),
                "description": m.get("description"),
                "created_at": m.get("createdAt"),
                "start_date": m.get("startDate"),
                "end_date": m.get("endDate"),
                "closed_time": m.get("closedTime"),
                "outcomes": C.parse_jsonish(m.get("outcomes")),
                "outcome_prices": C.parse_jsonish(m.get("outcomePrices")),
                "clob_token_ids": C.parse_jsonish(m.get("clobTokenIds")),
                "volume": m.get("volumeNum", m.get("volume")),
                "uma_status": m.get("umaResolutionStatus"),
                "category_texts": [ev.get("category"), *tags],
                "event_n_markets": len(ev_markets),
                "event_mutually_exclusive": ev_me or bool(m.get("negRisk")),
            })
    return out


def fetch_price_history(clob: C.Client, token: str, start: int, end: int, fidelity: int) -> list[list[float]]:
    h = clob.get("/prices-history", {"market": token, "startTs": start, "endTs": end, "fidelity": fidelity}, allow_404=True)
    pts = (h or {}).get("history") or []
    if not pts:  # some closed markets only answer to interval=max with a coarse fidelity
        h = clob.get("/prices-history", {"market": token, "interval": "max", "fidelity": max(fidelity, 720)}, allow_404=True)
        pts = [p for p in ((h or {}).get("history") or []) if start <= int(p["t"]) <= end]
    return [[int(p["t"]), float(p["p"])] for p in pts]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--max-pages", type=int, default=None, help="limit listing pages (for a quick test)")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    pc = cfg["pull"]["polymarket"]
    raw_dir = C.resolve_path(cfg, "raw_dir")
    pulled = C.pull_time(cfg)
    created_min = C.to_utc(cfg["pull"]["created_on_or_after"])
    gamma = C.Client(pc["gamma_base"], pc["min_request_interval_s"])
    clob = C.Client(pc["clob_base"], pc["min_request_interval_s"])

    print(f"[polymarket] pull time {C.iso(pulled)}; listing closed events...")
    events = list_closed_events(gamma, cfg, pulled, args.max_pages)
    C.write_jsonl_gz(raw_dir / "polymarket_events_raw.jsonl.gz", events)
    markets = compact_markets(events)
    print(f"[polymarket] {len(events)} events, {len(markets)} markets")

    # metadata screen with the loose pull settings
    screen = Counter()
    eligible_by_event: dict[str, list[dict]] = {}
    for rec in markets:
        m = C.normalize_market(rec)
        reason = C.metadata_screen(m, created_min, pulled, cfg["pull"]["min_gap_days_prescreen"], pc["volume_floor_usd"],
                                   cfg["build"]["max_options_per_event"])
        screen[reason or "eligible"] += 1
        if reason is None:
            eligible_by_event.setdefault(rec["event_id"], []).append(rec)
    print(f"[polymarket] metadata screen: {dict(screen)}")

    # seeded sample of events, then markets within each event
    rng = random.Random(cfg["seed"])
    event_ids = sorted(eligible_by_event)
    rng.shuffle(event_ids)
    sampled_events = event_ids[: pc["max_events"]]
    w0, w1 = cfg["pull"]["price_window_days"]
    n_fetch, n_with_prices = 0, 0
    for i, eid in enumerate(sampled_events, 1):
        ms = sorted(eligible_by_event[eid], key=lambda r: r["market_id"])
        rng.shuffle(ms)
        for rec in ms[: pc["max_markets_per_event"]]:
            rec["sampled"] = True
            m = C.normalize_market(rec)
            try:
                yes_idx = [str(o).lower() for o in rec["outcomes"]].index("yes")
                token = str(rec["clob_token_ids"][yes_idx])
            except (ValueError, IndexError, TypeError):
                rec["price_history"] = []
                continue
            start = int((m["resolved_ts"] - pd.Timedelta(days=w0)).timestamp())
            end = int((m["resolved_ts"] - pd.Timedelta(days=w1)).timestamp())
            rec["price_history"] = fetch_price_history(clob, token, start, end, cfg["pull"]["price_fidelity_minutes"])
            n_fetch += 1
            n_with_prices += bool(rec["price_history"])
        if i % 50 == 0:
            print(f"  prices fetched for {i}/{len(sampled_events)} events")

    n = C.write_jsonl_gz(raw_dir / "polymarket_markets.jsonl.gz", markets)
    meta = {
        "source": "polymarket",
        "pull_time_utc": C.iso(pulled),
        "config_file": cfg["_config_path"],
        "endpoints": {
            "events": f"{pc['gamma_base']}/events",
            "price_history": f"{pc['clob_base']}/prices-history",
        },
        "listing_params": {
            "closed": True, "start_date_min": C.iso(created_min), "end_date_max": C.iso(pulled),
            "volume_min": pc["volume_floor_usd"], "page_size": pc["page_size"],
            "order": "volume desc", "window_days": 30, "max_pages_per_window": pc.get("max_pages_per_window", 3),
        },
        "events_listed": len(events),
        "markets_listed": n,
        "metadata_screen": dict(screen),
        "eligible_events": len(event_ids),
        "sampled_events": len(sampled_events),
        "price_requests": n_fetch,
        "markets_with_price_history": n_with_prices,
        "api_calls": gamma.calls + clob.calls,
    }
    (raw_dir / "polymarket_pull_meta.json").write_text(json.dumps(meta, indent=2))
    print(f"[polymarket] done: {n_with_prices}/{n_fetch} sampled markets have price history. "
          f"{gamma.calls + clob.calls} API calls.")


if __name__ == "__main__":
    sys.exit(main())
