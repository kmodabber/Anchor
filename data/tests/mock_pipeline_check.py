"""End-to-end test of the data pipeline against a fake API (no network needed).

It replaces common.Client.get with a function that serves synthetic Polymarket and
Kalshi responses shaped like the real ones, then runs pull -> build -> split ->
data card -> validate in a temporary folder. Use it after you change any script.

Usage:  python tests/mock_pipeline_check.py
"""
from __future__ import annotations

import json
import random
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import common as C  # noqa: E402

R = random.Random(7)
T0 = pd.Timestamp("2024-09-01", tz="UTC")
PULL = pd.Timestamp("2026-11-18", tz="UTC")
TAGS = [["Politics", "Elections"], ["Economy", "Fed"], ["Sports", "NBA"], ["Crypto", "Bitcoin"],
        ["Weather"], ["Pop Culture", "Movies"], ["Tech", "AI"], ["Geopolitics"]]
SHARED_Q = [f"Will the Fed cut rates at meeting number {i}?" for i in range(6)]  # appear on both platforms


def rand_window():
    created = T0 + pd.Timedelta(days=R.uniform(0, 700))
    closed = created + pd.Timedelta(days=R.choice([1, 2, 5, 9, 15, 30, 60, 120]))
    return created, closed


# ---------------------------------------------------------------- polymarket fixtures
PM_EVENTS, PM_TOKENS = [], {}
for i in range(300):
    created, closed = rand_window()
    if closed >= PULL:
        continue
    markets = []
    for j in range(1 if i < 6 else R.choice([1, 1, 2, 3])):
        yes_wins = R.random() < 0.4
        kind = R.random()
        outcomes = ["Yes", "No"] if kind > 0.1 else ["Lakers", "Celtics"]
        prices = ["1", "0"] if yes_wins else ["0", "1"]
        if R.random() < 0.03:
            prices = ["0.5", "0.5"]
        tok = [str(10**20 + i * 10 + j), str(2 * 10**20 + i * 10 + j)]
        start_p = R.uniform(0.02, 0.98)
        PM_TOKENS[tok[0]] = (start_p, R.random() < 0.15)  # (level, empty on first call)
        word = "".join(chr(97 + int(d)) for d in f"{i}{j}")  # distinct words, so topic caps don't merge them
        q = SHARED_Q[i % 6] if i < 6 else f"Will polymarket thing {word} happen?"
        markets.append({
            "id": str(500000 + i * 10 + j), "question": q, "description": "Resolves YES if ...",
            "createdAt": created.isoformat(), "startDate": (created + pd.Timedelta(hours=1)).isoformat(),
            "endDate": closed.isoformat(), "closedTime": closed.strftime("%Y-%m-%d %H:%M:%S+00"),
            "outcomes": json.dumps(outcomes), "outcomePrices": json.dumps(prices),
            "clobTokenIds": json.dumps(tok), "volumeNum": round(10 ** R.uniform(3, 6.5), 2),
            "umaResolutionStatus": "resolved",
        })
    PM_EVENTS.append({"id": 9000 + i, "title": f"Event {i}", "slug": f"event-{i}", "category": None,
                      "negRisk": len(markets) > 1 and R.random() < 0.7,
                      "tags": [{"label": t, "slug": t.lower()} for t in R.choice(TAGS)],
                      "startDate": created.isoformat(), "markets": markets})


class _Resp:
    status_code = 422


def pm_events(params):
    import requests
    off, lim = int(params["offset"]), int(params["limit"])
    if off > 40:  # real Gamma refuses large offsets with HTTP 422
        raise requests.HTTPError("422", response=_Resp())
    vmin = float(params["volume_min"])
    lo, hi = C.to_utc(params["end_date_min"]), C.to_utc(params["end_date_max"])
    evs = [e for e in PM_EVENTS if max(float(m["volumeNum"]) for m in e["markets"]) >= vmin
           and lo <= C.to_utc(e["markets"][0]["endDate"]) < hi]
    return evs[off: off + lim]


def walk(level, start, end, step=3600):
    pts, p = [], level
    for t in range(int(start), int(end) + 1, step):
        p = min(0.99, max(0.01, p + R.gauss(0, 0.01)))
        pts.append({"t": t, "p": round(p, 4)})
    return pts


def pm_prices(params):
    tok = params["market"]
    level, empty_first = PM_TOKENS.get(tok, (0.5, False))
    if "startTs" in params:
        if empty_first:
            return {"history": []}
        return {"history": walk(level, params["startTs"], params["endTs"])}
    return {"history": walk(level, PULL.timestamp() - 900 * 86400, PULL.timestamp(), step=12 * 3600)}


# ---------------------------------------------------------------- kalshi fixtures
FREQS = ["daily", "weekly", "monthly", "one_off", "custom", "hourly"]
KS_SERIES = [{"ticker": f"SER{i}", "title": f"Series {i}", "frequency": FREQS[i % 6],
              "category": ["Politics", "Economics", "Climate and Weather", "Sports", "Crypto", "Entertainment"][i % 6],
              "tags": []} for i in range(120)]
CUTOFF = pd.Timestamp("2025-09-01", tz="UTC")
KS_EVENTS, KS_HIST, KS_LEVEL = [], {}, {}
for i in range(400):
    s = KS_SERIES[i % 120]
    created, closed = rand_window()
    if closed >= PULL:
        continue
    ms = []
    for j in range(1 if i < 6 else R.choice([1, 1, 2, 2, 4])):
        t = f"KX{i}-{j}"
        KS_LEVEL[t] = R.uniform(0.02, 0.98)
        title = SHARED_Q[i % 6] if i < 6 else (f"Team{j} wins" if i % 3 == 0 else f"Kalshi question {i} bracket {j}")
        ms.append({"ticker": t, "title": title, "yes_sub_title": f"bracket {j}", "rules_primary": "If ...",
                   "market_type": "binary" if R.random() > 0.03 else "scalar",
                   "created_time": created.isoformat(), "open_time": created.isoformat(),
                   "close_time": closed.isoformat(), "settlement_ts": (closed + pd.Timedelta(hours=2)).isoformat(),
                   "result": R.choice(["yes", "no", "no"]), "volume_fp": f"{10 ** R.uniform(3, 6):.2f}"})
    if i < 6:  # duplicates resolve the same day as the Polymarket copy
        pm = PM_EVENTS[i]["markets"][0]
        for m in ms:
            m["close_time"] = pd.Timestamp(pm["endDate"]).isoformat()
            m["created_time"] = m["open_time"] = pm["createdAt"]
    ev = {"event_ticker": f"EV{i}", "series_ticker": s["ticker"], "title": f"Kalshi event {i}", "sub_title": "",
          "category": s["category"], "mutually_exclusive": R.random() < 0.7}
    if closed < CUTOFF:
        KS_HIST[ev["event_ticker"]] = ms
        ev["markets"] = []
    else:
        ev["markets"] = ms
    KS_EVENTS.append(ev)


def ks_candles(ticker, params):
    lvl = KS_LEVEL.get(ticker, 0.5)
    out = []
    for p in walk(lvl, params["start_ts"], params["end_ts"]):
        mid = p["p"]
        spread = R.choice([0.02, 0.04, 0.3])
        out.append({"end_period_ts": p["t"],
                    "yes_bid": {"close": f"{max(0.01, mid - spread / 2):.4f}"},
                    "yes_ask": {"close": f"{min(0.99, mid + spread / 2):.4f}"},
                    "price": {"close": f"{mid:.4f}" if R.random() > 0.3 else None, "previous": f"{mid:.4f}"}})
    return {"ticker": ticker, "candlesticks": out}


def fake_get(self, path, params=None, allow_404=False):
    params = params or {}
    self.calls += 1
    if "gamma" in self.base and path == "/events":
        return pm_events(params)
    if "clob" in self.base and path == "/prices-history":
        return pm_prices(params)
    if path == "/historical/cutoff":
        return {"market_settled_ts": CUTOFF.isoformat()}
    if path == "/series":
        return {"series": KS_SERIES, "cursor": ""}
    if path == "/events" and params.get("series_ticker"):
        return {"events": [e for e in KS_EVENTS if e["series_ticker"] == params["series_ticker"]], "cursor": ""}
    if path == "/events":
        start = int(params.get("cursor") or 0)
        lim = int(params["limit"])
        nxt = start + lim
        return {"events": KS_EVENTS[start:nxt], "cursor": str(nxt) if nxt < len(KS_EVENTS) else ""}
    if path == "/historical/markets":
        return {"markets": KS_HIST.get(params["event_ticker"], []), "cursor": ""}
    if path.endswith("/candlesticks"):
        ticker = path.split("/markets/")[1].split("/")[0]
        if path.startswith("/series/") and ticker.split("-")[0][2:].isdigit() and int(ticker.split("-")[0][2:]) % 5 == 0:
            return None  # simulate live endpoint 404 -> fallback to historical
        return ks_candles(ticker, params)
    raise AssertionError(f"unexpected call {self.base}{path} {params}")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="anchor_mock_"))
    cfg = yaml.safe_load((HERE.parent / "config_data.yaml").read_text())
    cfg["pull"]["pull_date"] = PULL.isoformat()
    cfg["pull"]["polymarket"]["min_request_interval_s"] = 0
    cfg["pull"]["kalshi"]["min_request_interval_s"] = 0
    cfg["pull"]["polymarket"]["page_size"] = 20
    cfg["pull"]["polymarket"]["max_events"] = 150
    cfg["pull"]["kalshi"]["max_events"] = 150
    cfg["build"]["target_markets"] = 120
    cfg["build"]["min_markets"] = 60
    for k in cfg["paths"]:
        cfg["paths"][k] = str(tmp / cfg["paths"][k])
    cfg_path = tmp / "config_test.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg))
    C.Client.get = fake_get

    import build_markets, make_data_card, pull_kalshi, pull_polymarket, split, validate_markets  # noqa: E401
    pull_polymarket.main(["--config", str(cfg_path)])
    pull_kalshi.main(["--config", str(cfg_path)])
    build_markets.main(["--config", str(cfg_path)])

    # mimic a hand review of borderline duplicate pairs, then rebuild
    review = pd.read_csv(Path(cfg["paths"]["out_dir"]) / "dedup_review.csv")
    if len(review):
        review["is_duplicate"] = "no"
        review[["polymarket_id", "kalshi_id", "is_duplicate"]].to_csv(
            Path(cfg["paths"]["manual_dir"]) / "duplicate_decisions.csv", index=False)
        build_markets.main(["--config", str(cfg_path)])
    split.main(["--config", str(cfg_path)])
    make_data_card.main(["--config", str(cfg_path)])
    rc = validate_markets.main(["--config", str(cfg_path), "--latest-training-cutoff", "2024-09-30", "--spot-check", "3"])

    df = pd.read_csv(Path(cfg["paths"]["out_dir"]) / "markets.csv")
    removed = pd.read_csv(Path(cfg["paths"]["out_dir"]) / "dedup_removed.csv")
    assert rc == 0, "validation failed"
    # planted duplicates can be filtered out earlier by random prices, so also check the matcher directly
    assert build_markets.similarity(SHARED_Q[1], SHARED_Q[1]) >= 0.9
    assert build_markets.similarity(SHARED_Q[1], "Will Bitcoin be above $90K on March 3?") < 0.6
    assert not df.question.str.contains("Lakers").any()
    full = pd.read_csv(Path(cfg["paths"]["out_dir"]) / "markets_full.csv")
    assert (full.event_n_markets <= 2).all(), "3+ option events leaked through"
    assert not df.question.str.endswith(" wins").any(), "unrewritten 'X wins' question"
    # older raw files without event shape fields must give the same result
    import gzip, json as _json
    raw = Path(cfg["paths"]["raw_dir"])
    for f in ("polymarket_markets.jsonl.gz", "kalshi_markets.jsonl.gz"):
        rows = C.read_jsonl_gz(raw / f)
        for r in rows:
            r.pop("event_n_markets", None); r.pop("event_mutually_exclusive", None)
        C.write_jsonl_gz(raw / f, rows)
    build_markets.main(["--config", str(cfg_path)])
    df_old = pd.read_csv(Path(cfg["paths"]["out_dir"]) / "markets.csv")
    assert df_old.equals(df), "rebuild from old-format raw files differs"
    # determinism: rebuild gives an identical file
    before = (Path(cfg["paths"]["out_dir"]) / "markets.csv").read_bytes()
    build_markets.main(["--config", str(cfg_path)])
    assert before == (Path(cfg["paths"]["out_dir"]) / "markets.csv").read_bytes(), "build is not deterministic"
    # linked groups: link two selected markets of the same platform, keep the split, rebuild
    out, man, spl = (Path(cfg["paths"][k]) for k in ("out_dir", "manual_dir", "splits_dir"))
    split.main(["--config", str(cfg_path)])
    first = pd.read_csv(out / "markets.csv")
    first_split = pd.read_csv(spl / "split_assignments.csv")
    first_split.to_csv(man / "split_anchor.csv", index=False)
    pair = first[first.source == "polymarket"].sort_values("volume").market_id.head(2).tolist()
    pd.DataFrame({"group": ["g1", "g1"], "market_id": pair, "reason": ["test", "test"]}).to_csv(
        man / "linked_groups.csv", index=False)
    build_markets.main(["--config", str(cfg_path)])
    split.main(["--config", str(cfg_path)])
    second = pd.read_csv(out / "markets.csv")
    assert len(second) == len(first), (len(second), len(first))
    assert second.source.value_counts().to_dict() == first.source.value_counts().to_dict()
    assert pair[1] in set(second.market_id) and pair[0] not in set(second.market_id), "should keep higher volume"
    assert len(set(first.market_id) - set(second.market_id)) == 1, "only the linked market should change"
    s2 = pd.read_csv(spl / "split_assignments.csv").merge(first_split, on="market_id", suffixes=("", "_old"))
    assert (s2.split == s2.split_old).all(), "existing dev/test labels must not change"
    assert validate_markets.main(["--config", str(cfg_path)]) == 0
    # slimming the raw files must not change anything
    import slim_raw
    before_csv = (out / "markets.csv").read_bytes()
    before_log = json.loads((out / "filter_log.json").read_text())
    slim_raw.main(["--config", str(cfg_path)])
    build_markets.main(["--config", str(cfg_path)])
    assert (out / "markets.csv").read_bytes() == before_csv, "slim changed markets.csv"
    after_log = json.loads((out / "filter_log.json").read_text())
    assert after_log["start"] == before_log["start"] and after_log["steps"] == before_log["steps"], "slim changed the log"
    # the group's drop_same_event step: drop 3 markets from data/markets.csv and data/split.csv
    pub_m, pub_s = Path(cfg["paths"]["published_markets"]), Path(cfg["paths"]["published_split"])
    for f in (man / "linked_groups.csv", man / "split_anchor.csv"):
        f.unlink()
    build_markets.main(["--config", str(cfg_path)])
    split.main(["--config", str(cfg_path)])
    m = pd.read_csv(pub_m)
    gone = m.market_id.iloc[:3].tolist()
    pd.DataFrame({"market_id": gone, "kept_market_id": m.market_id.iloc[3:6].tolist(), "reason": ["test"] * 3}).to_csv(
        pub_m.parent / "same_event_drops.csv", index=False)
    m[~m.market_id.isin(gone)].to_csv(pub_m, index=False)
    sp = pd.read_csv(pub_s)
    sp[~sp.market_id.isin(gone)].to_csv(pub_s, index=False)
    make_data_card.main(["--config", str(cfg_path)])
    assert "Same-event drops" in (Path(cfg["paths"]["docs_dir"]) / "data_card.md").read_text()
    assert validate_markets.main(["--config", str(cfg_path)]) == 0, "validation must accept the group's drops"
    print(f"\nMOCK TEST PASSED ({len(df)} markets, {len(removed)} duplicates removed). Output in {tmp}")
    return tmp


if __name__ == "__main__":
    main()
