# Contributions log: Evan Thomas (data)

Copy each entry into the shared contributions log Kamyar keeps. Link commits and docs.

## Week 10 (Nov 16 to 20)

- [ ] Ran API smoke test on both platforms; recorded endpoints, rate limits, terms and pull date in `data/docs/api_access.md`. (link)
- [ ] Wrote data pull scripts for Polymarket (Gamma events, CLOB price history) and Kalshi (events, historical markets, candlesticks), with cached raw responses. (commit)
- [ ] Wrote the offline build: eligibility filters, 7-day snapshot price, one market per event, cross-platform dedup, stratified downsampling. (commit)
- [ ] Wrote the seeded, category-stratified dev/test split with Aryan. (commit)
- [ ] Froze the dataset: [N] markets, tag `data-v1.0`, SHA-256 [hash]. Data card in `data/docs/data_card.md`. (commit)
- [ ] Handed the dev set to Nima for the pipeline test.
- Supported milestone: [what you helped others with at the midpoint]

## Week 11 (Nov 23 to 27)

- [ ] Ran `validate_markets.py` against the frozen data on [date]; all checks passed.
- [ ] Spot-checked [15] markets on the platform websites; [result].
- [ ] Answered data questions during the main run: [list].
- Supported milestone: [main run support]

## Week 12 (Nov 30 to Dec 4)

- [ ] Wrote the Data section and the data provenance appendix. (doc link)
- Supported milestone: [review, figures, etc.]

## Dec 5 to 7

- [ ] Reviewed the full report.
- [ ] Reran `python data/run_all.py --skip-pull` from a clean clone; output matched the frozen SHA-256.
