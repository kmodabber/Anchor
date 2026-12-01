"""Pull settled Kalshi markets and their price history around the snapshot.

Kalshi splits data into live and historical tiers. Markets that settled before
GET /historical/cutoff -> market_settled_ts are missing from the nested markets of
GET /events and have to be fetched from GET /historical/markets?event_ticker=...

Step 1  GET /historical/cutoff and GET /series (series -> category, frequency).
Step 2  GET /events?status=settled&with_nested_markets=true&min_close_ts=<cutoff date>
        (paged). Events whose series frequency is in exclude_series_frequencies are
        skipped (hourly/daily markets can't have a 7-day snapshot).
Step 3  Shuffle events with the seed and walk them in that order. For each event, get
        its markets (nested, or the historical endpoint when nested is empty), run the
        metadata screen, and fetch hourly candlesticks over [resolved-8d, resolved-2d]
        for up to max_markets_per_event eligible markets. Stop after max_events events
        with at least one eligible market.

Outputs (in raw_dir):
  kalshi_series_raw.jsonl.gz, kalshi_events_raw.jsonl.gz   provenance
  kalshi_markets.jsonl.gz                                  compact records of examined events
  kalshi_pull_meta.json

Usage:  python scripts/pull_kalshi.py [--config config_data.yaml] [--max-pages N]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter

import pandas as pd

import common as C


def get_all_series(k: C.Client) -> list[dict]:
    out, cursor = [], None
    for _ in range(500):
        params = {"cursor": cursor} if cursor else None
        r = k.get("/series", params) or {}
        out.extend(r.get("series") or [])
        cursor = r.get("cursor")
        if not cursor:
            break
    return out


def list_settled_events(k: C.Client, cfg: dict, created_min: pd.Timestamp, max_pages: int) -> list[dict]:
    kc = cfg["pull"]["kalshi"]
    events, cursor = [], None
    for page in range(1, max_pages + 1):
        params = {
            "status": "settled",
            "with_nested_markets": "true",
            "min_close_ts": int(created_min.timestamp()),
            "limit": kc["page_size"],
        }
        if cursor:
            params["cursor"] = cursor
        r = k.get("/events", params) or {}
        events.extend(r.get("events") or [])
        cursor = r.get("cursor")
        if page % 25 == 0:
            print(f"  listed {len(events)} settled events...")
        if not cursor:
            break
    return events


def compact_market(m: dict, ev: dict, series: dict, historical: bool) -> dict:
    return {
        "source": "kalshi",
        "market_id": f"ks_{m.get('ticker')}",
        "raw_id": m.get("ticker"),
        "event_id": f"ks_ev_{ev.get('event_ticker')}",
        "event_title": ev.get("title"),
        "event_sub_title": ev.get("sub_title"),
        "series_ticker": ev.get("series_ticker"),
        "series_title": series.get("title"),
        "series_category": series.get("category"),
        "series_frequency": series.get("frequency"),
        "market_title": m.get("title"),
        "yes_sub_title": m.get("yes_sub_title"),
        "rules_primary": m.get("rules_primary"),
        "market_type": m.get("market_type"),
        "created_time": m.get("created_time"),
        "open_time": m.get("open_time"),
        "close_time": m.get("close_time"),
        "settlement_ts": m.get("settlement_ts"),
        "result": m.get("result"),
        "volume": m.get("volume_fp", m.get("volume")),
        "historical": historical,
        "category_texts": [series.get("category"), ev.get("category"), *(series.get("tags") or [])],
    }


def _ohlc(obj: dict | None, key: str = "close") -> float | None:
    if not isinstance(obj, dict):
        return None
    v = C.num(obj.get(key, obj.get(f"{key}_dollars")))
    if v is not None and v > 1.0:  # older API versions returned cents
        v = v / 100.0
    return v


def candle_price(c: dict, max_spread: float) -> float | None:
    """Bid/ask midpoint when the spread is tight, otherwise last trade, otherwise previous trade."""
    bid, ask = _ohlc(c.get("yes_bid")), _ohlc(c.get("yes_ask"))
    if bid is not None and ask is not None and 0 < bid <= ask < 1 and (ask - bid) <= max_spread:
        return round((bid + ask) / 2, 4)
    trade = _ohlc(c.get("price"))
    if trade is None:
        trade = _ohlc(c.get("price"), "previous")
    return trade


def fetch_candles(k: C.Client, rec: dict, start: int, end: int, cfg: dict) -> list[list[float]]:
    params = {"start_ts": start, "end_ts": end, "period_interval": 60}
    r = None
    if not rec["historical"]:
        r = k.get(f"/series/{rec['series_ticker']}/markets/{rec['raw_id']}/candlesticks", params, allow_404=True)
    if not r or not r.get("candlesticks"):
        r = k.get(f"/historical/markets/{rec['raw_id']}/candlesticks", params, allow_404=True)
    pts = []
    for c in (r or {}).get("candlesticks") or []:
        p = candle_price(c, cfg["build"]["kalshi_max_spread_for_mid"])
        if p is not None:
            pts.append([int(c["end_period_ts"]), p])
    return pts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--max-pages", type=int, default=None, help="limit event listing pages (for a quick test)")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    kc = cfg["pull"]["kalshi"]
    raw_dir = C.resolve_path(cfg, "raw_dir")
    pulled = C.pull_time(cfg)
    created_min = C.to_utc(cfg["pull"]["created_on_or_after"])
    k = C.Client(kc["base"], kc["min_request_interval_s"])

    cutoff = k.get("/historical/cutoff") or {}
    print(f"[kalshi] pull time {C.iso(pulled)}; historical cutoff {cutoff}")
    try:
        series_list = get_all_series(k)
    except Exception as e:  # noqa: BLE001 - fall back to event-level category, no frequency skipping
        print(f"[kalshi] WARNING: GET /series failed ({e}); continuing without series metadata")
        series_list = []
    C.write_jsonl_gz(raw_dir / "kalshi_series_raw.jsonl.gz", series_list)
    series = {s.get("ticker"): s for s in series_list}
    print(f"[kalshi] {len(series)} series; frequencies: {dict(Counter(s.get('frequency') for s in series_list))}")

    excluded_freq = {str(f).lower() for f in kc["exclude_series_frequencies"]}
    rng = random.Random(cfg["seed"])
    w0, w1 = cfg["pull"]["price_window_days"]
    records, screen = [], Counter()
    st = Counter()  # examined, sampled, historical_lookups, price_requests, with_prices

    def process_event(ev: dict) -> bool:
        """Screen one event's markets; fetch candles for up to max_markets_per_event eligible
        ones. Returns True if the event had an eligible market (counts toward the sample)."""
        st["examined"] += 1
        s = series.get(ev.get("series_ticker"), {})
        raw_markets, historical = ev.get("markets") or [], False
        if not raw_markets:
            r = k.get("/historical/markets", {"event_ticker": ev.get("event_ticker"), "limit": 1000}) or {}
            raw_markets, historical = r.get("markets") or [], True
            st["historical_lookups"] += 1
        recs = [compact_market(m, ev, s, historical) for m in raw_markets]
        for rec in recs:
            rec["event_n_markets"] = len(raw_markets)
            rec["event_mutually_exclusive"] = bool(ev.get("mutually_exclusive"))
        records.extend(recs)
        eligible = []
        for rec in recs:
            m = C.normalize_market(rec)
            reason = C.metadata_screen(m, created_min, pulled, cfg["pull"]["min_gap_days_prescreen"],
                                       kc["volume_floor_contracts"], cfg["build"]["max_options_per_event"])
            screen[reason or "eligible"] += 1
            if reason is None:
                eligible.append((rec, m))
        if not eligible:
            return False
        eligible.sort(key=lambda x: x[0]["market_id"])
        rng.shuffle(eligible)
        for rec, m in eligible[: kc["max_markets_per_event"]]:
            rec["sampled"] = True
            start = int((m["resolved_ts"] - pd.Timedelta(days=w0)).timestamp())
            end = int((m["resolved_ts"] - pd.Timedelta(days=w1)).timestamp())
            rec["price_history"] = fetch_candles(k, rec, start, end, cfg)
            st["price_requests"] += 1
            st["with_prices"] += bool(rec["price_history"])
        st["sampled"] += 1
        if st["sampled"] % 50 == 0:
            print(f"  sampled {st['sampled']}/{kc['max_events']} eligible events ({st['examined']} examined)")
        return True

    mode = kc.get("listing_mode", "series")
    events_seen = []
    if mode == "series":
        # Series-first sampling: random series, at most max_events_per_series events from each,
        # so one series (e.g. college football) cannot fill the whole sample.
        pool = sorted((t for t, sr in series.items()
                       if str(sr.get("frequency", "")).lower() not in excluded_freq), key=str)
        rng.shuffle(pool)
        scanned = 0
        for tkr in pool[: kc.get("max_series_to_scan", 5000)]:
            if st["sampled"] >= kc["max_events"]:
                break
            scanned += 1
            r = k.get("/events", {"series_ticker": tkr, "status": "settled", "with_nested_markets": "true",
                                  "min_close_ts": int(created_min.timestamp()), "limit": kc["page_size"]}) or {}
            evs = sorted(r.get("events") or [], key=lambda e: e.get("event_ticker", ""))
            events_seen.extend(evs)
            rng.shuffle(evs)
            got = 0
            for ev in evs[: kc.get("max_examined_per_series", 15)]:
                if got >= kc.get("max_events_per_series", 5) or st["sampled"] >= kc["max_events"]:
                    break
                got += process_event(ev)
            if scanned % 250 == 0:
                print(f"  scanned {scanned} series, {st['sampled']} eligible events sampled")
        listing_info = {"mode": "series", "series_eligible": len(pool), "series_scanned": scanned,
                        "max_events_per_series": kc.get("max_events_per_series", 5),
                        "max_examined_per_series": kc.get("max_examined_per_series", 15)}
    else:
        events_seen = list_settled_events(k, cfg, created_min, args.max_pages or kc["max_event_pages"])
        kept = [e for e in events_seen
                if str(series.get(e.get("series_ticker"), {}).get("frequency", "")).lower() not in excluded_freq]
        print(f"[kalshi] {len(events_seen)} settled events listed; {len(events_seen) - len(kept)} skipped by series frequency")
        kept.sort(key=lambda e: e.get("event_ticker", ""))
        rng.shuffle(kept)
        for ev in kept:
            if st["sampled"] >= kc["max_events"]:
                break
            process_event(ev)
        listing_info = {"mode": "events", "events_skipped_series_frequency": len(events_seen) - len(kept)}
    C.write_jsonl_gz(raw_dir / "kalshi_events_raw.jsonl.gz", events_seen)
    examined, sampled = st["examined"], st["sampled"]
    historical_lookups, n_fetch, n_with_prices = st["historical_lookups"], st["price_requests"], st["with_prices"]

    n = C.write_jsonl_gz(raw_dir / "kalshi_markets.jsonl.gz", records)
    meta = {
        "source": "kalshi",
        "pull_time_utc": C.iso(pulled),
        "config_file": cfg["_config_path"],
        "historical_cutoff": cutoff,
        "endpoints": {
            "events": f"{kc['base']}/events",
            "historical_markets": f"{kc['base']}/historical/markets",
            "series": f"{kc['base']}/series",
            "candlesticks_live": f"{kc['base']}/series/{{series}}/markets/{{ticker}}/candlesticks",
            "candlesticks_historical": f"{kc['base']}/historical/markets/{{ticker}}/candlesticks",
        },
        "listing_params": {"status": "settled", "with_nested_markets": True,
                           "min_close_ts": C.iso(created_min), "page_size": kc["page_size"]},
        "sampling": listing_info,
        "events_listed": len(events_seen),
        "events_examined": examined,
        "historical_market_lookups": historical_lookups,
        "markets_examined": n,
        "metadata_screen": dict(screen),
        "sampled_events": sampled,
        "price_requests": n_fetch,
        "markets_with_price_history": n_with_prices,
        "api_calls": k.calls,
    }
    (raw_dir / "kalshi_pull_meta.json").write_text(json.dumps(meta, indent=2))
    print(f"[kalshi] done: {n_with_prices}/{n_fetch} sampled markets have price history. {k.calls} API calls.")


if __name__ == "__main__":
    sys.exit(main())
