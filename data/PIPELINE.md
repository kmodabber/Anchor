# How the market dataset is built (owner: Evan)

The files other people use (`markets.csv`, `split.csv`, `DATA_CARD.md`, `decoys.csv`,
`same_event_drops.csv`) are described in `README.md`. This file explains how `markets.csv` and
`split.csv` are produced from the Polymarket and Kalshi APIs, before the group's
`scripts.drop_same_event` and `scripts.make_decoys` steps.

## How the dataset is built

Everything is reproducible from the cached API responses in `raw/`:

```bash
pip install -r data/requirements-data.txt
cd data
python run_all.py --skip-pull     # rebuilds the 300-market markets.csv, split.csv and DATA_CARD.md offline
```

`python run_all.py` (without `--skip-pull`) pulls fresh data from the Polymarket and Kalshi APIs. Only do this if the group agrees to change the dataset, because a new pull changes the markets.

| File or folder | What it is |
|---|---|
| `config_data.yaml` | every setting and the seed; values marked LOCK were agreed by the group |
| `scripts/` | pull, build, split, data card and validation scripts |
| `raw/` | cached API responses (gzipped) and pull metadata |
| `processed/` | `markets_full.csv` (same rows plus provenance columns such as `source_url`), filter log, dedup files, `build_meta.json` with the SHA-256 of `markets.csv` |
| `splits/` | `markets_dev.csv` and `markets_test.csv` for convenience |
| `manual/exclude_markets.csv` | questions removed by hand review, with reasons |
| `docs/` | API access record, report draft for the Data section, contributions log |
| `tests/mock_pipeline_check.py` | end-to-end test against a fake API |

Hand-made decisions live in `manual/`: `exclude_markets.csv` (vague questions),
`duplicate_decisions.csv` (cross-platform duplicates), `split_anchor.csv` (the first published split; existing dev/test labels never change).

The raw Polymarket and Kalshi files are slimmed with `python scripts/slim_raw.py` so they fit in
GitHub; this drops only markets that fail the first two filters and records how many, so the
rebuild and the data card are unchanged.

After a rebuild, run the group's steps from the repo root: `python -m scripts.drop_same_event`,
then `python -m scripts.make_decoys`.

To check the data: `python scripts/validate_markets.py` (all checks should PASS; it accounts for
the markets in `same_event_drops.csv`).
