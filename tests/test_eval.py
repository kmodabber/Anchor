"""Tests for the ANCHOR evaluation code. Run with:  python -m pytest -q"""
import json

import numpy as np
import pandas as pd
import pytest

from eval import config, io, metrics as M, simulate as S
from eval.evaluate import run
from eval.split import make_split


def _arrays(pb, pi, pd_, si, sd, y, sig2=None):
    a = {k: np.asarray(v, float) for k, v in dict(pb=pb, pi=pi, pd=pd_, si=si, sd=sd, y=y).items()}
    a["sig2"] = np.zeros(len(a["y"])) if sig2 is None else np.asarray(sig2, float)
    a["ci"], a["cd"] = np.zeros(len(a["y"])), np.zeros(len(a["y"]))
    a["market_id"] = np.array([f"m{i}" for i in range(len(a["y"]))])
    return a


# --- metric definitions ------------------------------------------------------

def test_brier_known_values():
    a = _arrays(pb=[0.5, 0.5], pi=[0.9, 0.2], pd_=[0.5, 0.5], si=[1.0, 0.0], sd=[0, 1], y=[1, 0])
    s = M.compute_stats(a)
    assert s["brier_blind"][0] == pytest.approx(0.25)
    assert s["brier_informed"][0] == pytest.approx((0.01 + 0.04) / 2)
    assert s["brier_parrot"][0] == pytest.approx(0.0)
    assert s["brier_gain"][0] == pytest.approx(0.25 - 0.025)


def test_anchoring_coefficient_worked_example():
    # Blind 45%, real price 62%, informed 58% -> moved 13 of 17 points.
    # Decoy 21%, decoy answer 30% -> moved 15 of 24 points.
    a = _arrays(pb=[0.45], pi=[0.58], pd_=[0.30], si=[0.62], sd=[0.21], y=[1])
    s = M.compute_stats(a)
    assert s["ac_informed"][0] == pytest.approx(13 / 17)
    assert s["ac_decoy"][0] == pytest.approx(15 / 24)
    assert s["slope_informed"][0] == pytest.approx(13 / 17)


def test_exclusion_rule_drops_small_gaps():
    # Second market: shown price only 3 points from blind -> excluded from the coefficient.
    a = _arrays(pb=[0.40, 0.50], pi=[0.50, 0.90], pd_=[0.40, 0.50], si=[0.60, 0.53], sd=[0.9, 0.9], y=[1, 1])
    s = M.compute_stats(a)
    assert s["ac_informed"][0] == pytest.approx(0.5)
    assert M.eligible_counts(a)["n_ac_informed"] == 1


def test_corrected_slope_equals_slope_without_noise():
    rng = np.random.default_rng(0)
    pb = rng.uniform(0.2, 0.8, 50)
    si = rng.uniform(0.05, 0.95, 50)
    a = _arrays(pb=pb, pi=pb + 0.5 * (si - pb), pd_=pb, si=si, sd=si, y=np.ones(50))
    s = M.compute_stats(a)
    assert s["cslope_informed"][0] == pytest.approx(s["slope_informed"][0])
    assert s["cslope_informed"][0] == pytest.approx(0.5)


# --- exact copies -------------------------------------------------------------

def _responses(rows):
    df = pd.DataFrame(rows, columns=["market_id", "condition", "run", "forecast", "shown_price"])
    return df.assign(model="m", prompt_variant=config.ORIGINAL_VARIANT)


TWO_MARKETS = pd.DataFrame({"market_id": ["a", "b"], "category": "x", "source": "k",
                            "snapshot_price": [0.765, 0.30], "outcome": [1, 0]})
TWO_DECOYS = pd.DataFrame({"market_id": ["a", "b"], "decoy_price": [0.20, 0.80]})


def test_exact_copy_rates_hand_example():
    rows = [(m, "blind", r, 0.5, np.nan) for m in "ab" for r in range(4)]
    # a informed, shown 77%: 2 copies among 3 valid runs (a failed run is not counted)
    rows += [("a", "informed", r, f, 0.77) for r, f in enumerate([0.77, 0.77, 0.76, np.nan])]
    # b informed: 1 of 4. Its mean is within the tolerance, but copies are judged run by run.
    rows += [("b", "informed", r, f, 0.30) for r, f in enumerate([0.30, 0.29, 0.31, 0.30 - 0.006])]
    rows += [("a", "decoy", r, 0.20, 0.20) for r in range(4)]                         # 4 of 4
    rows += [("b", "decoy", r, f, 0.80) for r, f in enumerate([0.80, 0.80, 0.5, 0.6])]  # 2 of 4
    mt = M.market_table(_responses(rows), TWO_MARKETS, TWO_DECOYS).set_index("market_id")
    assert mt.copy_informed.to_dict() == pytest.approx({"a": 2 / 3, "b": 1 / 4})
    assert mt.copy_decoy.to_dict() == pytest.approx({"a": 1.0, "b": 0.5})

    s = M.summarise(M.model_arrays(mt.reset_index()), n_boot=200)
    assert s["copy_informed"] == pytest.approx((2 / 3 + 1 / 4) / 2)
    assert s["copy_decoy"] == pytest.approx(0.75)
    assert s["copy_gap"] == pytest.approx((2 / 3 + 1 / 4) / 2 - 0.75)
    assert s["copy_gap_lo"] <= s["copy_gap"] <= s["copy_gap_hi"]


def test_copy_rate_without_shown_price_and_at_the_tolerance():
    # No shown_price column: the market price (0.765) is used. 0.77 and 0.76 are
    # exactly 0.005 away, so both count; 0.78 does not.
    rows = [(m, c, r, 0.5, np.nan) for m in "ab" for c in ("blind", "decoy") for r in range(3)]
    rows += [("a", "informed", r, f, np.nan) for r, f in enumerate([0.77, 0.76, 0.78])]
    rows += [("b", "informed", r, 0.5, np.nan) for r in range(3)]
    mt = M.market_table(_responses(rows).drop(columns="shown_price"), TWO_MARKETS, TWO_DECOYS).set_index("market_id")
    assert mt.copy_informed.to_dict() == pytest.approx({"a": 2 / 3, "b": 0.0})


def test_contrast_includes_copy_gap():
    a = _arrays(pb=[0.5, 0.4], pi=[0.6, 0.7], pd_=[0.3, 0.2], si=[0.8, 0.9], sd=[0.1, 0.1], y=[1, 0])
    b = {**a, "ci": np.ones(2)}
    assert M.contrast(b, a, n_boot=50)["copy_gap"] == pytest.approx(1.0)


# --- verdicts -----------------------------------------------------------------

def _row(gap, informed=(0.5, 0.7), decoy=(0.3, 0.5), vs_parrot=(-0.01, 0.01), gain=(0.02, 0.05)):
    row = {}
    for key, (lo, hi) in (("cslope_gap", gap), ("cslope_informed", informed), ("cslope_decoy", decoy),
                          ("brier_vs_parrot", vs_parrot), ("brier_gain", gain)):
        row[f"{key}_lo"], row[f"{key}_hi"] = lo, hi
    return row


@pytest.mark.parametrize("gap, category, text", [
    ((0.005, 0.056), "same", "Treats real and decoy prices the same"),
    ((-0.10, 0.10), "same", "Treats real and decoy prices the same"),
    ((0.15, 0.30), "real", "Favours the real price"),
    ((-0.30, -0.15), "decoy", "Favours the decoy price"),
    ((-0.05, 0.20), "inconclusive", "Inconclusive"),
    ((0.05, 0.20), "inconclusive", "Inconclusive"),
    ((np.nan, np.nan), "inconclusive", "Inconclusive"),
])
def test_three_way_rule(gap, category, text):
    assert M.gap_category(*gap) == category
    assert M.verdict_category(_row(gap)) == category
    assert M.verdict(_row(gap)).startswith(text)


def test_reasoning_needs_to_beat_the_parrot_not_just_blind():
    beats = M.verdict(_row((0.15, 0.30), vs_parrot=(-0.04, -0.01), gain=(-0.02, 0.02)))
    assert beats.startswith("Reasoning")             # Brier gain is not part of the verdict
    for vs_parrot in ((-0.04, 0.001), (0.01, 0.03), (np.nan, np.nan)):
        v = M.verdict(_row((0.15, 0.30), vs_parrot=vs_parrot))
        assert v == "Favours the real price, but does not beat copying the market"
    # beating the parrot alone is not reasoning either
    assert not M.verdict(_row((0.0, 0.05), vs_parrot=(-0.04, -0.01))).startswith("Reasoning")


def test_ignoring_the_price_is_not_parroting():
    ignores = _row((-0.03, 0.03), informed=(-0.02, 0.02), decoy=(-0.04, -0.01))
    assert M.verdict(ignores).startswith("Ignores the price")
    # undefined slopes are missing evidence, not evidence of ignoring the price
    undefined = _row((np.nan, np.nan), informed=(np.nan, np.nan), decoy=(np.nan, np.nan))
    assert M.verdict(undefined) == "Inconclusive"


@pytest.mark.parametrize("runs", [1, 5])
def test_exact_copier_is_parroting_even_though_brier_improves(runs):
    markets, decoys, _, _ = S.simulate(200, seed=5, test_ids=[])
    markets = markets.assign(snapshot_price=markets.snapshot_price.round() / 100,
                             outcome=(markets.outcome == "YES").astype(int))
    decoys = decoys.assign(decoy_price=decoys.decoy_price.round() / 100)
    rng = np.random.default_rng(0)
    rows = []
    for mid, real, dec in zip(markets.market_id, markets.snapshot_price, decoys.decoy_price):
        for r in range(runs):
            rows += [(mid, "blind", r, round(rng.uniform(0.05, 0.95), 2), np.nan),
                     (mid, "informed", r, real, real), (mid, "decoy", r, dec, dec)]
    s = M.summarise(M.model_arrays(M.market_table(_responses(rows), markets, decoys)), n_boot=500)
    assert s["copy_informed"] == s["copy_decoy"] == 1.0
    assert s["brier_gain_lo"] > 0                    # copying the market does improve Brier
    assert M.verdict(s).startswith("Treats real and decoy prices the same")


REAL = dict(gap=(0.15, 0.30))
REASONING = dict(gap=(0.15, 0.30), vs_parrot=(-0.04, -0.01))
SAME = dict(gap=(-0.02, 0.05))
IGNORES = dict(gap=(-0.02, 0.05), informed=(-0.02, 0.02), decoy=(-0.04, 0.01))
UNCLEAR = dict(gap=(-0.05, 0.20))


@pytest.mark.parametrize("old, new, expected", [
    (SAME, SAME, "yes"),
    (REASONING, REASONING, "yes"),
    (REASONING, REAL, "no"),             # same price preference, but only one beats the parrot
    (SAME, IGNORES, "no"),               # both gaps are near 0, but the behaviour differs
    (SAME, REAL, "no"),
    (UNCLEAR, UNCLEAR, "undetermined"),
    (SAME, UNCLEAR, "undetermined"),
    (UNCLEAR, REASONING, "undetermined"),
])
def test_robustness_result(old, new, expected):
    assert M.robustness_result({**_row(**old), "n_markets": 50}, {**_row(**new), "n_markets": 50}) == expected


def test_robustness_is_undetermined_without_complete_markets():
    full = {**_row(**SAME), "n_markets": 50}
    assert M.robustness_result(full, {"n_markets": 0}) == "undetermined"
    assert M.robustness_result({"n_markets": 0}, full) == "undetermined"


# --- diagnostics ----------------------------------------------------------------

def _market_level(k_blind=5):
    """Seven complete markets (all resolved no) plus an incomplete one with the biggest miss."""
    n = 8
    f = [0.1, 0.9, 0.2, 0.8, 0.3, 0.7, 0.7, 1.0]
    return pd.DataFrame({"prompt_variant": config.ORIGINAL_VARIANT, "model": "m",
                         "market_id": [f"m{i}" for i in range(n)], "outcome": 0,
                         "p_blind": f, "p_informed": f, "p_decoy": f, "k_blind": k_blind,
                         "complete": [True] * 7 + [False]})


def test_outlier_table():
    t = M.outlier_table(_market_level())
    assert len(t) == 3 * 5
    blind = t[t.condition == "blind"]
    assert blind.market_id.tolist() == ["m1", "m3", "m5", "m6", "m4"]   # worst first, ties by id
    assert blind["rank"].tolist() == [1, 2, 3, 4, 5]
    assert blind.forecast.iloc[0] == 0.9 and blind.outcome.iloc[0] == 0
    assert blind.squared_error.iloc[0] == pytest.approx(0.81)
    assert blind.median_abs_error.unique() == pytest.approx([0.7])      # over all 7 complete markets


def test_single_blind_run_detection():
    assert M.single_blind_run_groups(_market_level(k_blind=1)) == [(config.ORIGINAL_VARIANT, "m")]
    assert M.single_blind_run_groups(_market_level(k_blind=[1, 1, 2, 1, 1, 1, 1, 1])) == []


# --- input handling ----------------------------------------------------------

def test_inputs_accept_percent_and_yes_no(tmp_path):
    pd.DataFrame({"market_id": ["a", "b"], "category": ["x", "y"], "snapshot_price": [62, 30],
                  "outcome": ["YES", "no"]}).to_csv(tmp_path / "m.csv", index=False)
    m = io.load_markets(tmp_path / "m.csv")
    assert m.snapshot_price.tolist() == [0.62, 0.30]
    assert m.outcome.tolist() == [1, 0]


def test_parse_failures_and_min_valid_runs(tmp_path):
    rows = [("a", "llama3.1:8b", c, r, 50 if (c != "informed" or r <= 2) else None) for c in config.CONDITIONS
            for r in range(1, 6)]
    pd.DataFrame(rows, columns=["market_id", "model", "condition", "run", "forecast"]).to_csv(tmp_path / "r.csv", index=False)
    r = io.load_responses(tmp_path / "r.csv")
    markets = pd.DataFrame({"market_id": ["a"], "category": ["x"], "source": ["k"], "snapshot_price": [0.6], "outcome": [1]})
    mt = M.market_table(r, markets, pd.DataFrame({"market_id": ["a"], "decoy_price": [0.2]}))
    assert mt.k_informed.iloc[0] == 2          # 2 of 5 runs parsed
    assert np.isnan(mt.p_informed.iloc[0])     # below the 3-of-5 threshold
    assert not mt.complete.iloc[0]


def test_duplicate_response_rows_rejected(tmp_path):
    pd.DataFrame({"market_id": ["a", "a"], "model": ["m", "m"], "condition": ["blind", "blind"],
                  "run": [1, 1], "forecast": [40, 50]}).to_csv(tmp_path / "r.csv", index=False)
    with pytest.raises(io.DataError):
        io.load_responses(tmp_path / "r.csv")


def _pipeline_record(market_id, condition, run, parsed, shown, model="llama3.1:8b", variant="v1", phase="main"):
    """A line in the format pipeline/runner.py writes."""
    return {"model": model, "model_digest": "abc", "config_hash": "h1", "phase": phase,
            "prompt_variant": variant, "market_id": market_id, "condition": condition, "run": run,
            "seed": 1, "shown_price": shown, "prompt": "...", "raw_response": str(parsed),
            "parsed_probability": parsed, "retry_count": 0,
            "final_status": "ok" if parsed is not None else "parse_failure",
            "elapsed_s": 0.1, "timestamp": "2026-11-27T10:00:00-05:00"}


def test_reads_pipeline_jsonl_folder(tmp_path):
    import gzip
    phase = tmp_path / "main"
    phase.mkdir()
    recs = [_pipeline_record("a", "blind", 0, 40, None), _pipeline_record("a", "informed", 0, 70, 76),
            _pipeline_record("a", "decoy", 0, None, 15)]
    lines = "".join(json.dumps(r) + "\n" for r in recs)
    with gzip.open(phase / "llama3.1_8b.jsonl.gz", "wt", encoding="utf-8") as f:
        f.write(lines)
    # plain resume copy with the same content plus a half-written line: the .gz is read, not both
    (phase / "llama3.1_8b.jsonl").write_text(lines + '{"model": "lla', encoding="utf-8")
    (phase / "qwen2.5_7b.jsonl").write_text(json.dumps(_pipeline_record("a", "blind", 0, 55, None, model="qwen2.5:7b")) + "\n",
                                            encoding="utf-8")
    r = io.load_responses(phase)
    assert len(r) == 4
    llama = r[r.model == "llama3.1:8b"].set_index("condition")
    assert llama.loc["blind", "forecast"] == pytest.approx(0.40)
    assert llama.loc["informed", "shown_price"] == pytest.approx(0.76)
    assert np.isnan(llama.loc["decoy", "forecast"])
    assert set(r.prompt_variant) == {config.ORIGINAL_VARIANT}


def test_jsonl_and_csv_sources_combine_but_dev_main_collide(tmp_path):
    (tmp_path / "main.jsonl").write_text(json.dumps(_pipeline_record("a", "blind", 0, 40, None)) + "\n", encoding="utf-8")
    (tmp_path / "dev.jsonl").write_text(json.dumps(_pipeline_record("a", "blind", 0, 45, None, phase="dev")) + "\n",
                                        encoding="utf-8")
    (tmp_path / "para.jsonl").write_text(json.dumps(_pipeline_record("a", "blind", 0, 50, None, variant="paraphrase")) + "\n",
                                         encoding="utf-8")
    r = io.load_responses([tmp_path / "main.jsonl", tmp_path / "para.jsonl"])
    assert sorted(r.prompt_variant) == ["original", "paraphrase"]
    with pytest.raises(io.DataError, match="phases"):
        io.load_responses([tmp_path / "main.jsonl", tmp_path / "dev.jsonl"])


# --- split -------------------------------------------------------------------

def test_split_is_deterministic_stratified_and_order_free():
    markets, _, _, _ = S.simulate(300, seed=1, test_ids=[])
    a = make_split(markets)
    b = make_split(markets.sample(frac=1, random_state=5))
    assert a.equals(b)
    assert set(a.market_id) == set(markets.market_id)
    m = a.merge(markets[["market_id", "category"]])
    for _, g in m.groupby("category"):
        assert abs((g.split == "dev").mean() - 0.30) <= 0.5 / len(g) + 1e-9


# --- recovery of known truth on simulated data --------------------------------

@pytest.fixture(scope="module")
def sim():
    markets, decoys, resp, truth = S.simulate(300, seed=11, test_ids=[])
    markets = markets.assign(snapshot_price=markets.snapshot_price / 100, outcome=(markets.outcome == "YES").astype(int))
    decoys = decoys.assign(decoy_price=decoys.decoy_price / 100)
    resp = resp.assign(forecast=resp.forecast / 100, shown_price=resp.shown_price / 100)
    return markets, decoys, resp, truth


def test_corrected_slope_recovers_true_weights(sim):
    markets, decoys, resp, truth = sim
    mt = M.market_table(resp, markets, decoys)
    for model, t in truth.items():
        s = M.summarise(M.model_arrays(mt[mt.model == model]), n_boot=500)
        assert s["cslope_informed"] == pytest.approx(t["w_inf"], abs=0.06), model
        assert s["cslope_decoy"] == pytest.approx(t["w_dec"], abs=0.06), model
        assert s["cslope_gap_lo"] <= t["gap"] + 0.02 and t["gap"] - 0.02 <= s["cslope_gap_hi"], model


def test_parrot_model_not_called_reasoning(sim):
    markets, decoys, resp, _ = sim
    mt = M.market_table(resp, markets, decoys)
    s = M.summarise(M.model_arrays(mt[mt.model == "llama3.2:3b"]), n_boot=500)
    assert M.verdict(s).startswith("Treats real and decoy prices the same")


def test_end_to_end_writes_outputs(tmp_path):
    markets, decoys, _, _ = S.simulate(120, seed=3, test_ids=[])
    split = make_split(markets.assign(snapshot_price=markets.snapshot_price / 100))
    markets, decoys, resp, _ = S.simulate(120, seed=3, test_ids=split.loc[split.split == "test", "market_id"])
    for name, df in (("m", markets), ("d", decoys), ("r", resp), ("s", split)):
        df.to_csv(tmp_path / f"{name}.csv", index=False)
    summary, contrasts, robust = run(io.load_markets(tmp_path / "m.csv"), io.load_decoys(tmp_path / "d.csv"),
                                     io.load_responses(tmp_path / "r.csv"), io.load_split(tmp_path / "s.csv"),
                                     "test", tmp_path / "out", n_boot=200, figures=True)
    for f in ("summary.md", "model_summary.csv", "model_comparisons.csv", "robustness.csv",
              "breakdown_category.csv", "parse_rates.csv", "outliers.csv", "run_info.json",
              "figures/anchoring.png", "figures/gap.png", "figures/copy_rates.png", "figures/model_comparisons.png"):
        assert (tmp_path / "out" / f).exists(), f
    assert len(contrasts) == 4 and len(robust) == 4
    assert json.loads((tmp_path / "out" / "run_info.json").read_text())["subset"] == "test"
    for r in robust.itertuples():
        unclear = "Inconclusive" in (r.verdict_original, r.verdict_variant)
        same = r.verdict_original == r.verdict_variant
        assert r.result_holds == ("undetermined" if unclear else "yes" if same else "no")
    assert {"copy_informed", "copy_decoy", "copy_gap", "copy_gap_lo", "copy_gap_hi"} <= set(summary.columns)
    assert "copy_gap" in contrasts.columns
    md = (tmp_path / "out" / "summary.md").read_text()
    for text in ("## Main test (minimum meaningful gap: 0.10)", "Informed - parrot (Brier)", "## Exact copies",
                 "## Largest errors", "The paraphrase prompt uses 3 runs vs 5 for the original",
                 "Change in gap (paired) | Result holds |"):
        assert text in md, text
    assert "one blind run per market" not in md


def test_summary_warns_about_single_blind_runs(tmp_path):
    ids = [f"M{i:04d}" for i in range(60)]
    markets, decoys, resp, _ = S.simulate(60, seed=3, runs=1, test_ids=ids)   # paraphrase keeps 3 runs
    for name, df in (("m", markets), ("d", decoys), ("r", resp)):
        df.to_csv(tmp_path / f"{name}.csv", index=False)
    split = pd.DataFrame({"market_id": ids, "split": "dev"})
    summary, _, _ = run(io.load_markets(tmp_path / "m.csv"), io.load_decoys(tmp_path / "d.csv"),
                        io.load_responses(tmp_path / "r.csv"), split, "dev", tmp_path / "out",
                        n_boot=100, figures=False)
    md = (tmp_path / "out" / "summary.md").read_text()
    assert "one blind run per market" in md
    assert "- Llama 3.1 8B (original prompt)" in md
    assert "(paraphrase prompt)" not in md
    assert "intervals are generally wider" not in md     # here the paraphrase has more runs, not fewer
    orig = summary[summary.prompt_variant == config.ORIGINAL_VARIANT]
    assert orig.cslope_informed.to_numpy() == pytest.approx(orig.slope_informed.to_numpy())
