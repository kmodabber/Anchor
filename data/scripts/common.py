"""Shared helpers for the ANCHOR data pipeline (CS3346A Group 16).

Everything that more than one script needs lives here: config loading, a polite
HTTP client with retries, time parsing, gzip JSONL I/O, category mapping and the
metadata eligibility screen. The pull scripts and build_markets.py both call
metadata_screen() so the filters are applied the same way in both places.
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import requests
import yaml

DATA_ROOT = Path(__file__).resolve().parents[1]  # .../data
DEFAULT_CONFIG = DATA_ROOT / "config_data.yaml"
USER_AGENT = "CS3346A-ANCHOR-academic-research/1.0 (Western University course project)"


# --------------------------------------------------------------------------- config

def load_config(path: str | Path | None = None) -> dict:
    path = Path(path) if path else DEFAULT_CONFIG
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_config_path"] = str(Path(path).resolve())
    return cfg


def resolve_path(cfg: dict, key: str) -> Path:
    """Paths in the config are relative to the data/ folder unless absolute."""
    p = Path(cfg["paths"][key])
    if not p.is_absolute():
        p = DATA_ROOT / p
    p.mkdir(parents=True, exist_ok=True) if key.endswith("_dir") else p.parent.mkdir(parents=True, exist_ok=True)
    return p


# --------------------------------------------------------------------------- http

class Client:
    """Small JSON GET client: fixed minimum spacing between calls, retries with
    exponential backoff on 429 and 5xx, returns None on 404 when allowed."""

    def __init__(self, base: str, min_interval_s: float = 0.15, max_retries: int = 6, timeout: int = 30):
        self.base = base.rstrip("/")
        self.min_interval_s = min_interval_s
        self.max_retries = max_retries
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self._last = 0.0
        self.calls = 0

    def get(self, path: str, params: dict | None = None, allow_404: bool = False) -> Any:
        url = self.base + path
        delay = 1.0
        for attempt in range(self.max_retries + 1):
            wait = self.min_interval_s - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.calls += 1
            try:
                r = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as e:  # network blip
                if attempt == self.max_retries:
                    raise
                print(f"  network error ({e.__class__.__name__}), retrying in {delay:.0f}s", file=sys.stderr)
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            if r.status_code == 404 and allow_404:
                return None
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == self.max_retries:
                    r.raise_for_status()
                retry_after = r.headers.get("Retry-After")
                sleep_for = float(retry_after) if retry_after and retry_after.isdigit() else delay
                print(f"  HTTP {r.status_code} on {path}, retrying in {sleep_for:.0f}s", file=sys.stderr)
                time.sleep(sleep_for)
                delay = min(delay * 2, 60)
                continue
            r.raise_for_status()
            return r.json()
        return None


# --------------------------------------------------------------------------- time

def to_utc(x: Any) -> pd.Timestamp | None:
    """Parse ISO strings, '2025-03-04 12:00:00+00' strings, or unix seconds into a
    UTC Timestamp. Returns None for anything missing or unparseable."""
    if x is None or (isinstance(x, float) and math.isnan(x)) or x == "":
        return None
    try:
        if isinstance(x, (int, float)):
            return pd.Timestamp(int(x), unit="s", tz="UTC")
        ts = pd.Timestamp(x)
        return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    except (ValueError, TypeError):
        return None


def iso(ts: pd.Timestamp | None) -> str | None:
    return None if ts is None else ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def pull_time(cfg: dict) -> pd.Timestamp:
    fixed = cfg["pull"].get("pull_date")
    return to_utc(fixed) if fixed else pd.Timestamp.now(tz="UTC").floor("s")


# --------------------------------------------------------------------------- io

def write_jsonl_gz(path: Path, records: Iterable[dict]) -> int:
    n = 0
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl_gz(path: Path) -> list[dict]:
    if not Path(path).exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def parse_jsonish(x: Any) -> Any:
    """Gamma returns some list fields as JSON-encoded strings ('["Yes","No"]')."""
    if isinstance(x, str):
        try:
            return json.loads(x)
        except json.JSONDecodeError:
            return x
    return x


def num(x: Any) -> float | None:
    if x is None or x == "":
        return None
    try:
        v = float(x)
        return None if math.isnan(v) else v
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- categories

CATEGORY_RULES = [
    # (category, keywords matched against lowercased tag/category text)
    ("sports", ["sport", "nba", "nfl", "mlb", "nhl", "soccer", "football", "basketball", "tennis", "golf",
                "ufc", "mma", "boxing", "f1", "formula 1", "cricket", "olympic", "ncaa", "baseball", "hockey",
                "premier league", "champions league", "esports"]),
    ("weather", ["weather", "climate", "temperature", "hurricane", "rain", "snow", "storm"]),
    ("crypto", ["crypto", "bitcoin", "btc", "ethereum", "eth", "solana", "dogecoin", "token", "memecoin"]),
    ("economics", ["econom", "fed", "inflation", "cpi", "gdp", "interest rate", "jobs", "unemployment",
                   "financ", "stock", "s&p", "nasdaq", "business", "compan", "earnings", "commodit", "oil",
                   "recession", "tariff", "housing"]),
    ("politics", ["politic", "election", "congress", "senate", "president", "trump", "government",
                  "geopolitic", "world", "war", "ukraine", "israel", "middle east", "supreme court", "court",
                  "policy", "law", "mayor", "governor", "parliament", "prime minister"]),
    ("science_tech", ["tech", "ai", "science", "space", "spacex", "nasa", "openai", "apple", "google", "health",
                      "covid", "pandemic"]),
    ("culture", ["culture", "entertainment", "movie", "film", "music", "award", "oscar", "grammy", "tv",
                 "celebrit", "box office", "youtube", "tiktok", "twitter", "mention", "social"]),
]


def map_category(texts: Iterable[str | None]) -> str:
    """Map platform tags / categories to the project categories. The first rule
    that matches any text wins, so the order of CATEGORY_RULES matters."""
    joined = [t.lower() for t in texts if t]
    for cat, keys in CATEGORY_RULES:
        for t in joined:
            for k in keys:
                # keys match at the start of a word ('econom' -> 'economy', not 'ukraine' -> 'rain');
                # short keys like 'ai', 'eth', 'f1', 'tv' must match the whole word
                pattern = rf"\b{re.escape(k)}\b" if len(k) <= 3 else rf"\b{re.escape(k)}"
                if re.search(pattern, t):
                    return cat
    return "other"


# --------------------------------------------------------------------------- normalization

def normalize_market(rec: dict) -> dict:
    """Turn a raw compact record from either platform into common fields:
    created, resolved (UTC Timestamps), outcome (0/1/None), binary (bool), volume."""
    out = dict(rec)
    if rec["source"] == "polymarket":
        created_candidates = [to_utc(rec.get("created_at")), to_utc(rec.get("start_date"))]
        created_candidates = [c for c in created_candidates if c is not None]
        out["created_ts"] = min(created_candidates) if created_candidates else None
        out["resolved_ts"] = to_utc(rec.get("closed_time")) or to_utc(rec.get("end_date"))
        outcomes = rec.get("outcomes") or []
        prices = [num(p) for p in (rec.get("outcome_prices") or [])]
        binary = isinstance(outcomes, list) and [str(o).strip().lower() for o in outcomes] == ["yes", "no"]
        out["binary"] = binary
        outcome = None
        if binary and len(prices) == 2 and prices[0] is not None:
            if prices[0] >= 0.99:
                outcome = 1
            elif prices[0] <= 0.01:
                outcome = 0
        status = (rec.get("uma_status") or "").lower()
        if status and status != "resolved":
            outcome = None
        out["outcome"] = outcome
        out["volume"] = num(rec.get("volume")) or 0.0
        out["volume_unit"] = "USD"
    else:  # kalshi
        created_candidates = [to_utc(rec.get("created_time")), to_utc(rec.get("open_time"))]
        created_candidates = [c for c in created_candidates if c is not None]
        out["created_ts"] = min(created_candidates) if created_candidates else None
        out["resolved_ts"] = to_utc(rec.get("close_time")) or to_utc(rec.get("settlement_ts"))
        result = (rec.get("result") or "").lower()
        out["binary"] = (rec.get("market_type") in (None, "", "binary")) and result in ("yes", "no")
        out["outcome"] = 1 if result == "yes" else 0 if result == "no" else None
        out["volume"] = num(rec.get("volume")) or 0.0
        out["volume_unit"] = "contracts"
    return out


def event_shape_ok(n_markets: int | None, mutually_exclusive: bool | None, max_options: int) -> bool:
    """True if the market's event is a single Yes/No question (1 market), or, when
    max_options is 2, exactly two mutually exclusive options (e.g. Team A wins / Team B wins).
    Events with 3+ options (candidate lists, price ladders, score brackets) fail."""
    if n_markets is None:
        return True  # unknown: decided later by the build, which counts markets per event
    if n_markets == 1:
        return True
    return max_options >= 2 and n_markets == 2 and bool(mutually_exclusive)


def metadata_screen(m: dict, created_min: pd.Timestamp, pulled: pd.Timestamp, min_gap_days: float,
                    volume_floor: float, max_options: int = 2) -> str | None:
    """Return the name of the first metadata filter the normalized market fails,
    or None if it passes. Order matters: it is the order reported in the data card."""
    if not m.get("binary"):
        return "not_binary_yes_no"
    if not event_shape_ok(m.get("event_n_markets"), m.get("event_mutually_exclusive"), max_options):
        return "event_has_3plus_options"
    if m.get("outcome") is None:
        return "no_clean_resolution"
    if m.get("created_ts") is None or m.get("resolved_ts") is None:
        return "missing_dates"
    if m["created_ts"] < created_min:
        return "created_before_cutoff"
    if m["resolved_ts"] >= pulled:
        return "resolved_after_pull"
    if m["created_ts"] > m["resolved_ts"] - pd.Timedelta(days=min_gap_days):
        return "open_too_short_for_snapshot"
    if m.get("volume", 0) < volume_floor:
        return "below_volume_threshold"
    return None


def price_at(history: list[list[float]], when: pd.Timestamp, max_stale_h: float) -> tuple[float | None, int | None]:
    """Last price at or before `when`, if it is no older than max_stale_h hours."""
    t_snap = int(when.timestamp())
    best = None
    for t, p in history or []:
        if t <= t_snap and (best is None or t > best[0]):
            best = (int(t), float(p))
    if best is None or (t_snap - best[0]) > max_stale_h * 3600:
        return None, None
    return best[1], best[0]
