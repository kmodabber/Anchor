# API access record (data provenance)

This file feeds the data provenance appendix of the report. Everything is filled in
from the pull logs except the three items marked **[TODO]**.

## Polymarket

| Item | Value |
|---|---|
| Market list endpoint | `GET https://gamma-api.polymarket.com/events` with `closed=true`, nested `markets`, ordered by volume, top 10 pages (1,000 events) per 30-day window of end dates |
| Price history endpoint | `GET https://clob.polymarket.com/prices-history` with `market=<Yes token id>`, `startTs`, `endTs`, `fidelity=60` (hourly) |
| Authentication | None. Read-only market data is public |
| Access confirmed | **[TODO]** copy `run_at_utc` from `docs/api_smoke_test.json` (your smoke test on Nov 21). Result: all Polymarket checks OK |
| Rate limits | Published: 4,000 requests per 10 s for the Gamma API and 15,000 per 10 s overall; requests over the limit are throttled (delayed), not rejected. Our scripts used about 6 requests per second |
| Terms of use | **[TODO]** open polymarket.com, click "Terms of Use" in the page footer, paste the link here with today's date |
| Pull time (UTC) | 2026-11-23T18:46:32Z |
| API calls | 1,618 |
| Events listed | 23,587 closed events; 1,380 had an eligible market |
| Price definition | `p` from `/prices-history` for the Yes token: last point at or before the snapshot time, at most 48 h old |
| Resolution time used | market `closedTime` (fallback `endDate`) |
| Creation time used | earliest of market `createdAt` and `startDate` |
| Volume | `volumeNum`, in USD |

## Kalshi

| Item | Value |
|---|---|
| Base URL | `https://api.elections.kalshi.com/trade-api/v2` |
| Series list | `GET /series` (category and frequency for every series) |
| Event list | `GET /events?series_ticker=<series>&status=settled&with_nested_markets=true&min_close_ts=<2025-01-01>` for each sampled series |
| Older settled markets | `GET /historical/markets?event_ticker=...` (markets settled before the historical cutoff are not nested in `/events`) |
| Candlesticks | live: `GET /series/{series}/markets/{ticker}/candlesticks`; historical: `GET /historical/markets/{ticker}/candlesticks`; `period_interval=60` (hourly) |
| Authentication | None. Market data endpoints are public |
| Access confirmed | **[TODO]** same `run_at_utc` as above. Result: all Kalshi checks OK |
| Rate limits | Docs list 20 reads per second for the Basic tier. Our scripts self-limit to about 8 requests per second and wait and retry on HTTP 429, which happened often but never lost data |
| Terms of use | Kalshi Developer Agreement: https://kalshi.com/developer-agreement . The API docs state that using or accessing the API means agreeing to it. **[TODO]** read it and add one line here (see note below) |
| Pull time (UTC) | 2026-11-23T18:55:55Z |
| Historical cutoff at pull | `market_settled_ts` = 2026-09-24T00:00:00Z |
| API calls | 17,132 |
| Sampling | series-first: 6,000 of 16,239 series (hourly, daily and 15-minute series excluded) in seeded random order; at most 5 eligible events per series; 898 events sampled |
| Price definition | hourly candle: bid/ask midpoint when the spread is at most 0.20, else last trade, else previous trade |
| Resolution time used | market `close_time` (fallback `settlement_ts`) |
| Creation time used | earliest of `created_time` and `open_time` |
| Volume | `volume_fp`, in contracts (each pays $1) |

## Smoke test notes

- Both APIs answered without keys on the first try (Nov 21).
- Kalshi candlestick prices come as `close_dollars` strings (for example `"0.0400"`); the scripts handle both this and the older cents format.
- Kalshi series frequencies seen: one_off, custom, annual, monthly, weekly, quarterly, daily, hourly, fifteen_min.
- Polymarket's `/events` refuses offsets past about 2,000 (HTTP 422), so the pull pages by 30-day windows of end dates.
