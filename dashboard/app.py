"""ANCHOR results dashboard.

Shows the numbers that eval/evaluate.py already calculated. It never recalculates
a statistic, so it always matches the report.

Run from the repo root:
    pip install -r dashboard/requirements.txt
    streamlit run dashboard/app.py
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.markets import load_markets  # noqa: E402
from pipeline.prompts import render  # noqa: E402

# Colours: one per condition, the same on every page.
BLIND, REAL, FAKE = "#9c9c9c", "#338ced", "#e76624"
INK, MUTED, GRID, SURFACE = "#efefef", "#9c9c9c", "#2e2e2e", "#191919"
COND = {"blind": ("No price", BLIND), "informed": ("Real price", REAL), "decoy": ("Fake price", FAKE)}
ORDER = ["llama3.2:3b", "llama3.1:8b", "qwen2.5:3b", "qwen2.5:7b"]

st.set_page_config(page_title="ANCHOR", page_icon="⚓", layout="wide")
st.markdown("""<style>
.block-container{padding-top:2.2rem;max-width:1200px}
.card{background:#191919;border:1px solid #2e2e2e;border-radius:12px;padding:18px 20px;height:100%}
.card .m{color:#9c9c9c;font-size:.9rem}
.card .v{font-size:1.3rem;font-weight:650;margin:.25rem 0 .5rem;line-height:1.25}
.card .d{color:#c9c9c9;font-size:.92rem}
</style>""", unsafe_allow_html=True)


# ---------- loading ----------

def result_folders() -> list[Path]:
    """Folders written by eval.evaluate, final (test) results first."""
    found = [p.parent for p in (ROOT / "results").glob("eval_*/model_summary.csv")]
    return sorted(found, key=lambda p: (p.name != "eval_test", p.name))


@st.cache_data
def load(folder: str, stamp: float) -> dict:
    """`stamp` is the file's change time, so new results replace the cached ones."""
    f = Path(folder)

    def read(name):
        try:
            return pd.read_csv(f / f"{name}.csv")
        except (FileNotFoundError, pd.errors.EmptyDataError):
            return pd.DataFrame()
    names = ["model_summary", "model_comparisons", "robustness", "breakdown_category",
             "parse_rates", "market_level"]
    out = {n: read(n) for n in names}
    out["info"] = json.loads((f / "run_info.json").read_text())
    return out


@st.cache_data
def market_info() -> dict:
    return {m.market_id: m for m in load_markets(ROOT / "data" / "markets.csv")}


# ---------- small helpers ----------

def short_verdict(v: str) -> tuple[str, str]:
    """(short label, one plain sentence) for a verdict from PROTOCOL.md section 5."""
    if v.startswith("Treats real and decoy"):
        return "🦜 Parroting", "Treats real and fake prices about the same."
    if v.startswith("Reasoning"):
        return "🧠 Reasoning", "Trusts real prices more, and beats the market."
    if v.startswith("Favours the real price"):
        return "📈 Prefers real prices", "Trusts real prices more, but doesn't beat the market."
    if v.startswith("Favours the decoy"):
        return "⚠️ Prefers fake prices", "Moves more toward the fake price than the real one."
    if v.startswith("Ignores"):
        return "🙈 Ignores prices", "Barely moves toward any price."
    if v.startswith("Inconclusive"):
        return "❔ Inconclusive", "The results are too uncertain to call."
    return v, ""


def style(fig: go.Figure, height: int, legend=True) -> go.Figure:
    fig.update_layout(height=height, paper_bgcolor=SURFACE, plot_bgcolor=SURFACE, showlegend=legend,
                      font=dict(color=INK, size=14), margin=dict(l=16, r=24, t=64 if legend else 28, b=48),
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0),
                      hoverlabel=dict(bgcolor="#2a2a2a", font_color=INK), barcornerradius=4)
    fig.update_xaxes(gridcolor=GRID, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True)
    return fig


def show(fig, key):
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def err(df, col):
    """Asymmetric error bars from the _lo / _hi columns."""
    return dict(type="data", symmetric=False, array=df[f"{col}_hi"] - df[col],
                arrayminus=df[col] - df[f"{col}_lo"], color=MUTED, thickness=1.5, width=4)


def table(df, **kw):
    with st.expander("See the numbers"):
        st.dataframe(df, hide_index=True, width="stretch", **kw)


# ---------- page ----------

folders = result_folders()
if not folders:
    st.title("⚓ ANCHOR")
    st.info("No results yet. Run `python -m eval.evaluate ...` first (see eval/README.md).")
    st.stop()

with st.sidebar:
    st.header("⚓ ANCHOR")
    folder = st.selectbox("Results", folders, format_func=lambda p: {
        "eval_test": "Final (test markets)", "eval_dev": "Practice (dev markets)"}.get(p.name, p.name))
    st.caption("CS3346A · Group 16")
    st.caption("Talha Chaudhry · Nima Abbasi · Evan Thomas · Aryan Bhasin · Kamyar Modabber")

D = load(str(folder), (folder / "model_summary.csv").stat().st_mtime)
info, ms_all = D["info"], D["model_summary"]
ms_all = ms_all.assign(_o=ms_all.model.map({m: i for i, m in enumerate(ORDER)})).sort_values("_o")
ms = ms_all[ms_all.prompt_variant == "original"]
names = dict(zip(ms.model, ms.label))
margin = info["practical_margin"]
all_markets = market_info()

st.title("Do AI models think about prices, or copy them?")
st.write(f"We asked {len(ms)} AI models to predict {info['n_markets_in_subset']} real events, with "
         "**no price**, the **real market price**, and a **random fake price**.")
if info["subset"] != "test":
    st.warning("Practice results (dev markets). These are not the final results.", icon="🧪")

tabs = st.tabs(["Main result", "Accuracy", "Try a market", "Robustness", "Categories", "How it works"])

# ---- Main result
with tabs[0]:
    for col, (_, r) in zip(st.columns(len(ms)), ms.iterrows()):
        head, why = short_verdict(r.verdict)
        col.markdown(f"<div class='card'><div class='m'>{r.label}</div><div class='v'>{head}</div>"
                     f"<div class='d'>{why}</div></div>", unsafe_allow_html=True)
    st.write("")

    st.subheader("How often did each model repeat the price exactly?")
    st.caption("A model that thinks should not repeat a random fake price.")
    fig = go.Figure()
    for c in ("informed", "decoy"):
        nm, colr = COND[c]
        fig.add_bar(x=ms.label, y=ms[f"copy_{c}"] * 100, name=nm, marker_color=colr,
                    text=[f"{v:.0%}" for v in ms[f"copy_{c}"]], textposition="outside",
                    hovertemplate="%{x}<br>" + nm + " copied: %{y:.1f}%<extra></extra>")
    fig.update_yaxes(range=[0, 112], ticksuffix="%", title="Answers equal to the price", tickvals=[0, 25, 50, 75, 100])
    fig.update_layout(bargap=0.45, bargroupgap=0.06)
    show(style(fig, 400), "copy")

    st.subheader("How far did each model move toward the price?")
    st.caption("0 = ignored the price. 1 = moved all the way to it. Lines show 95% confidence intervals.")
    fig = go.Figure()
    for c, off in (("informed", -0.14), ("decoy", 0.14)):
        nm, colr = COND[c]
        col = f"cslope_{c}"
        fig.add_scatter(x=ms[col], y=[i + off for i in range(len(ms))], mode="markers", name=nm,
                        marker=dict(size=13, color=colr, line=dict(width=2, color=SURFACE)),
                        error_x={**err(ms, col), "color": colr}, customdata=ms.label,
                        hovertemplate="%{customdata}<br>" + nm + ": %{x:.2f}<extra></extra>")
    fig.update_yaxes(tickvals=list(range(len(ms))), ticktext=ms.label, range=[len(ms) - 0.5, -0.5], showgrid=False)
    fig.update_xaxes(title="Movement toward the shown price (corrected slope)")
    for x, t in ((0, "ignores"), (1, "copies")):
        fig.add_vline(x=x, line=dict(color=MUTED, width=1, dash="dot"))
        fig.add_annotation(x=x, y=len(ms) - 0.55, text=t, showarrow=False, font=dict(color=MUTED, size=12),
                           xshift=8, xanchor="left")
    show(style(fig, 400), "slope")

    st.subheader("Did real prices pull harder than fake ones?")
    st.caption(f"To count as preferring real prices, the whole line must be to the right of +{margin:.2f}. "
               "A line fully inside the grey band means real and fake are treated the same.")
    fig = go.Figure()
    fig.add_vrect(x0=-margin, x1=margin, fillcolor="#3a3a3a", opacity=0.6, line_width=0, layer="below")
    fig.add_vline(x=0, line=dict(color=MUTED, width=1))
    fig.add_scatter(x=ms.cslope_gap, y=ms.label, mode="markers",
                    marker=dict(size=13, color=INK), error_x=err(ms, "cslope_gap"),
                    hovertemplate="%{y}<br>Gap: %{x:.3f}<extra></extra>")
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(title="Real-price pull minus fake-price pull")
    show(style(fig, 340, legend=False), "gap")
    table(ms[["label", "n_markets", "copy_informed", "copy_decoy", "cslope_informed", "cslope_decoy", "cslope_gap",
              "cslope_gap_lo", "cslope_gap_hi", "verdict"]].round(3))

# ---- Accuracy
with tabs[1]:
    st.subheader("How wrong were the predictions?")
    st.caption("Brier score: 0 is perfect, lower is better. Always answering 50% scores 0.25.")
    fig = go.Figure()
    for c, off in (("blind", -0.24), ("informed", 0), ("decoy", 0.24)):
        nm, colr = COND[c]
        col = f"brier_{c}"
        fig.add_bar(x=[i + off for i in range(len(ms))], y=ms[col], width=0.22, name=nm, marker_color=colr,
                    error_y=err(ms, col), customdata=ms.label,
                    hovertemplate="%{customdata}<br>" + nm + ": %{y:.3f}<extra></extra>")
    fig.add_scatter(x=list(range(len(ms))), y=ms.brier_parrot, mode="markers", name="Market price itself",
                    marker=dict(symbol="line-ew", size=90, line=dict(color=INK, width=2)), customdata=ms.label,
                    hovertemplate="%{customdata}<br>Market price: %{y:.3f}<extra></extra>")
    fig.update_xaxes(tickvals=list(range(len(ms))), ticktext=ms.label, range=[-0.5, len(ms) - 0.05])
    fig.update_yaxes(title="Brier score (lower is better)", rangemode="tozero")
    fig.add_hline(y=0.25, line=dict(color=MUTED, width=1, dash="dot"), annotation_text="always 50%",
                  annotation_position="top right", annotation_font_color=INK)
    show(style(fig, 440), "brier")
    st.markdown("**How to read it:** if a model's blue bar just reaches the white line, it is only as good as the market. "
                "That can happen by copying the price.")
    table(ms[["label", "brier_blind", "brier_informed", "brier_decoy", "brier_parrot", "brier_vs_parrot",
              "brier_vs_parrot_lo", "brier_vs_parrot_hi"]].round(3))

# ---- Try a market
with tabs[2]:
    ml = D["market_level"]
    ml = ml[ml.prompt_variant == "original"]
    ids = [i for i in ml.market_id.unique() if i in all_markets]
    if not ids:
        st.info("These results don't use the project's markets.")
    else:
        counts = Counter(all_markets[i].question for i in ids)

        def label(i):
            # Streamlit tells options apart by their label, so repeated questions need the date.
            m = all_markets[i]
            return f"{m.question} ({m.snapshot_date[:10]})" if counts[m.question] > 1 else m.question

        mid = st.selectbox("Pick an event", sorted(ids, key=label), format_func=label)
        rows = ml[ml.market_id == mid].set_index("model")
        one = rows.iloc[0]
        a, b, c = st.columns(3)
        a.metric("Real market price", f"{one.shown_informed:.0%}")
        b.metric("Fake price", f"{one.shown_decoy:.0%}")
        c.metric("What happened", "YES" if one.outcome == 1 else "NO")
        fig = go.Figure()
        for x, colr, t in ((one.shown_informed, REAL, "real price"), (one.shown_decoy, FAKE, "fake price")):
            fig.add_vline(x=x * 100, line=dict(color=colr, width=2, dash="dash"),
                          annotation_text=t, annotation_font_color=INK)
        present = [m for m in ORDER if m in rows.index]
        for c_ in ("blind", "informed", "decoy"):
            nm, colr = COND[c_]
            off = {"blind": -0.22, "informed": 0, "decoy": 0.22}[c_]
            fig.add_scatter(x=rows.loc[present, f"p_{c_}"] * 100, y=[i + off for i in range(len(present))],
                            mode="markers", name=f"Answer with {nm.lower()}", customdata=[names.get(m, m) for m in present],
                            marker=dict(size=15, color=colr, line=dict(width=2, color=SURFACE)),
                            hovertemplate="%{customdata}<br>" + nm + ": %{x:.0f}%<extra></extra>")
        fig.update_yaxes(tickvals=list(range(len(present))), ticktext=[names.get(m, m) for m in present],
                         range=[len(present) - 0.4, -0.6], showgrid=False)
        fig.update_xaxes(range=[-3, 103], ticksuffix="%", title="Predicted chance of YES (average of all runs)")
        show(style(fig, 440), "market")
        if rows.loc[present, ["p_blind", "p_informed", "p_decoy"]].isna().any().any():
            st.caption("A missing dot means the model refused to answer.")
        with st.expander("See the exact prompts"):
            m = all_markets[mid]
            kw = dict(question=m.question, snapshot_date=m.snapshot_date, real_price=m.price_points,
                      decoy_price=int(round(one.shown_decoy * 100)))
            for col, c_ in zip(st.columns(3), COND):
                col.markdown(f"**{COND[c_][0]}**")
                col.code(render(condition=c_, **kw).text, language=None, wrap_lines=True)

# ---- Robustness
with tabs[3]:
    st.subheader("Does rewording the prompt change the result?")
    rb = D["robustness"]
    if rb.empty:
        st.info("The reworded prompt was only run on the test markets, so this fills in with the final results.")
    else:
        rb = rb.assign(_o=rb.model.map({m: i for i, m in enumerate(ORDER)})).sort_values("_o")
        fig = go.Figure()
        fig.add_vrect(x0=-margin, x1=margin, fillcolor="#3a3a3a", opacity=0.6, line_width=0, layer="below")
        for col, nm, colr, off in (("gap_original", "Original wording", REAL, -0.14),
                                   ("gap_variant", "Reworded", FAKE, 0.14)):
            fig.add_scatter(x=rb[col], y=[i + off for i in range(len(rb))], mode="markers", name=nm,
                            marker=dict(size=13, color=INK if off < 0 else SURFACE, symbol="circle",
                                        line=dict(width=2, color=INK)), error_x=err(rb, col), customdata=rb.label,
                            hovertemplate="%{customdata}<br>" + nm + ": %{x:.3f}<extra></extra>")
        fig.update_yaxes(tickvals=list(range(len(rb))), ticktext=rb.label, range=[len(rb) - 0.5, -0.5], showgrid=False)
        fig.update_xaxes(title="Real-price pull minus fake-price pull")
        show(style(fig, 380), "robust")
        out = rb[["label", "verdict_original", "verdict_variant", "result_holds"]]
        out.columns = ["Model", "Original wording", "Reworded", "Same result?"]
        st.dataframe(out, hide_index=True, width="stretch")

    st.subheader("How often did models refuse to answer?")
    st.caption("Share of answers with no usable number. Markets with too many refusals are left out of that model's score.")
    pr = D["parse_rates"].copy()
    pr["Model"] = pr.model.map(names).fillna(pr.model)
    pr["Condition"] = pr.condition.map(lambda c: COND[c][0])
    pr["Wording"] = pr.prompt_variant
    pv = pr.pivot_table(index=["Wording", "Model"], columns="Condition", values="failure_rate")
    pv = pv[[COND[c][0] for c in COND]].reset_index()
    pv = pv.sort_values(["Wording", "Model"], key=lambda s: s.map(
        {names[m]: i for i, m in enumerate(ORDER) if m in names}) if s.name == "Model" else s)
    st.dataframe(pv, hide_index=True, width="stretch", column_config={
        COND[c][0]: st.column_config.NumberColumn(format="percent") for c in COND})

# ---- Categories
with tabs[4]:
    st.subheader("Bigger models and different families")
    st.caption("A difference is clear only if its line doesn't touch 0.")
    mc = D["model_comparisons"]
    if not mc.empty:
        fig = go.Figure()
        fig.add_vline(x=0, line=dict(color=MUTED, width=1))
        fig.add_scatter(x=mc.cslope_gap, y=mc.contrast, mode="markers", marker=dict(size=13, color=INK),
                        error_x=err(mc, "cslope_gap"), hovertemplate="%{y}<br>%{x:.3f}<extra></extra>")
        fig.update_yaxes(autorange="reversed", showgrid=False)
        fig.update_xaxes(title="Difference in real-vs-fake gap")
        show(style(fig, 320, legend=False), "contrast")
    bc = D["breakdown_category"]
    if not bc.empty:
        st.subheader("By topic")
        st.caption("Only topics with at least 20 markets are drawn. Smaller ones are in the table.")
        big = bc[~bc.small_group]
        present = [m for m in ORDER if m in set(big.model)]
        if present:
            topics = sorted(big.category.unique())
            fig = make_subplots(rows=1, cols=len(present), shared_yaxes=True, horizontal_spacing=0.03,
                                subplot_titles=[names.get(m, m) for m in present])
            for i, m in enumerate(present, 1):
                d = big[big.model == m]
                fig.add_scatter(x=d.cslope_gap, y=d.category, mode="markers", marker=dict(size=11, color=INK),
                                error_x=err(d, "cslope_gap"), row=1, col=i,
                                hovertemplate="%{y}<br>Gap: %{x:.3f}<extra></extra>")
                fig.add_vline(x=0, line=dict(color=MUTED, width=1), row=1, col=i)
            fig.update_yaxes(categoryorder="array", categoryarray=topics[::-1], showgrid=False)
            fig.update_xaxes(matches="x")
            show(style(fig, 120 + 60 * len(topics), legend=False), "topic")
        table(bc[["label", "category", "n_markets", "cslope_gap", "cslope_gap_lo", "cslope_gap_hi", "small_group"]].round(3))

# ---- How it works
with tabs[5]:
    st.markdown(f"""
### The idea
A model that **thinks** should trust a real market price more than a random one.
A model that **copies** repeats whatever number it sees.

### The steps
1. **Collect:** 286 finished events from Polymarket and Kalshi, with the price 7 days before each one ended.
2. **Ask:** each model answers every event with no price, the real price, and a fake price at least 20 points away.
3. **Repeat:** 5 runs per question, then 3 more with a reworded prompt on the test markets.
4. **Score:** using rules written in `PROTOCOL.md`.

### When is a model "reasoning"?
Both must be true:
- Real prices pull it more than fake ones by over **{margin:.2f}**. The whole 95% interval must be above that.
- It is clearly more accurate than just using the market price.

### Limits
- The models' training ended before most of these events, so they know little about them.
- The prompt allows only one number, so models can't show step-by-step thinking.
""")
    st.caption(f"Scored {info['generated']} · {info['n_boot']:,} bootstrap resamples · seed {info['boot_seed']}")
