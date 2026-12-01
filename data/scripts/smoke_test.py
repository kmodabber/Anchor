"""Five-minute API check. Run this first: it confirms both APIs answer without a key,
shows the real field names, and prints the values you need to lock config settings
(Kalshi series frequencies, Polymarket tags, price-history format).

Writes docs/api_smoke_test.json. Paste the summary into docs/api_access.md.

Usage:  python scripts/smoke_test.py [--config config_data.yaml]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

import pandas as pd

import common as C


def try_call(label, fn, report):
    try:
        out = fn()
        report[label] = {"ok": True, "result": out}
        print(f"OK    {label}")
        return out
    except Exception as e:  # noqa: BLE001 - we want every failure reported
        report[label] = {"ok": False, "error": f"{e.__class__.__name__}: {e}"}
        print(f"FAIL  {label}: {e}")
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = C.load_config(args.config)
    pc, kc = cfg["pull"]["polymarket"], cfg["pull"]["kalshi"]
    gamma, clob = C.Client(pc["gamma_base"], 0.3), C.Client(pc["clob_base"], 0.3)
    k = C.Client(kc["base"], 0.3)
    report = {"run_at_utc": C.iso(pd.Timestamp.now(tz="UTC"))}

    # Polymarket
    ev = try_call("polymarket GET /events?closed=true", lambda: gamma.get("/events", {
        "closed": "true", "limit": 5, "start_date_min": "2025-01-01T00:00:00Z", "volume_min": 50000,
        "order": "volume", "ascending": "false"}), report)
    if ev:
        e0 = ev[0]
        m0 = (e0.get("markets") or [{}])[0]
        report["polymarket_event_fields"] = sorted(e0.keys())
        report["polymarket_market_fields"] = sorted(m0.keys())
        report["polymarket_example"] = {
            "event_title": e0.get("title"), "tags": [t.get("label") for t in e0.get("tags") or []],
            "question": m0.get("question"), "outcomes": m0.get("outcomes"), "outcomePrices": m0.get("outcomePrices"),
            "createdAt": m0.get("createdAt"), "startDate": m0.get("startDate"), "closedTime": m0.get("closedTime"),
            "umaResolutionStatus": m0.get("umaResolutionStatus"), "volumeNum": m0.get("volumeNum")}
        print("      example:", json.dumps(report["polymarket_example"])[:400])
        tokens = C.parse_jsonish(m0.get("clobTokenIds")) or []
        closed = C.to_utc(m0.get("closedTime")) or C.to_utc(m0.get("endDate"))
        if tokens and closed is not None:
            end = int((closed - pd.Timedelta(days=2)).timestamp())
            start = int((closed - pd.Timedelta(days=8)).timestamp())
            h = try_call("polymarket GET /prices-history (resolved market, 6-day window)", lambda: clob.get(
                "/prices-history", {"market": tokens[0], "startTs": start, "endTs": end, "fidelity": 60}), report)
            if h is not None:
                pts = h.get("history") or []
                report["polymarket_price_points_in_window"] = len(pts)
                print(f"      {len(pts)} hourly points in window; first: {pts[:2]}")

    # Kalshi
    try_call("kalshi GET /historical/cutoff", lambda: k.get("/historical/cutoff"), report)
    series = try_call("kalshi GET /series", lambda: (k.get("/series") or {}).get("series") or [], report)
    if series:
        freq = Counter(s.get("frequency") for s in series)
        cats = Counter(s.get("category") for s in series)
        report["kalshi_series_count_first_page"] = len(series)
        report["kalshi_series_frequencies"] = dict(freq)
        report["kalshi_series_categories"] = dict(cats)
    evs = try_call("kalshi GET /events?status=settled", lambda: (k.get("/events", {
        "status": "settled", "with_nested_markets": "true", "limit": 5,
        "min_close_ts": int(C.to_utc("2025-01-01").timestamp())}) or {}).get("events") or [], report)
    if evs:
        e0 = evs[0]
        ms = e0.get("markets") or []
        report["kalshi_event_fields"] = sorted(e0.keys())
        if not ms:
            r = k.get("/historical/markets", {"event_ticker": e0["event_ticker"]}) or {}
            ms = r.get("markets") or []
            report["kalshi_example_used_historical"] = True
        if ms:
            m0 = ms[0]
            report["kalshi_market_fields"] = sorted(m0.keys())
            report["kalshi_example"] = {k_: m0.get(k_) for k_ in (
                "ticker", "title", "yes_sub_title", "created_time", "open_time", "close_time", "settlement_ts",
                "result", "volume_fp", "volume", "market_type")}
            print("      example:", json.dumps(report["kalshi_example"])[:400])
            close = C.to_utc(m0.get("close_time"))
            if close is not None:
                params = {"start_ts": int((close - pd.Timedelta(days=8)).timestamp()),
                          "end_ts": int((close - pd.Timedelta(days=2)).timestamp()), "period_interval": 60}
                c = try_call("kalshi candlesticks (live, then historical)", lambda: (
                    k.get(f"/series/{e0['series_ticker']}/markets/{m0['ticker']}/candlesticks", params, allow_404=True)
                    or k.get(f"/historical/markets/{m0['ticker']}/candlesticks", params, allow_404=True)), report)
                if c:
                    cs = c.get("candlesticks") or []
                    report["kalshi_candles_in_window"] = len(cs)
                    report["kalshi_candle_example"] = cs[0] if cs else None
                    print(f"      {len(cs)} candles; first: {json.dumps(cs[0])[:300] if cs else None}")

    for key in ("polymarket GET /events?closed=true", "kalshi GET /series", "kalshi GET /events?status=settled"):
        if report.get(key, {}).get("ok"):
            report[key]["result"] = f"<{len(report[key]['result'])} items, see fields above>"
    docs = C.resolve_path(cfg, "docs_dir")
    (docs / "api_smoke_test.json").write_text(json.dumps(report, indent=2, default=str))
    if "kalshi_series_frequencies" in report:
        print(f"\nKalshi series frequencies (check exclude_series_frequencies in config): {report['kalshi_series_frequencies']}")
    print(f"\nSaved {docs / 'api_smoke_test.json'}")
    return 0 if all(v.get("ok", True) for v in report.values() if isinstance(v, dict) and "ok" in v) else 1


if __name__ == "__main__":
    sys.exit(main())
