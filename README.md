# ANCHOR: Do Language Models Reason?

CS3346A Group 16 final project. Do open-weight language models reason about a
prediction-market price or simply copy it? Each model forecasts resolved
Polymarket and Kalshi questions under three conditions: no price (blind), the
real price (informed) and a random price (decoy).

Team: Talha Chaudhry, Nima Abbasi, Evan Thomas, Aryan Bhasin, Kamyar Modabber.

## Layout

| Folder | Contents | Owner |
|---|---|---|
| `config/` | `config.yaml`: every seed, model tag, temperature, run count and path | Kamyar |
| `common/` | shared helpers (config loader) | Kamyar |
| `data/` | market dataset, decoys, split, data card | Evan |
| `pipeline/` | prompts, Ollama calls, output parser, decoy generator | Nima, Kamyar |
| `eval/` | Brier, anchoring coefficient, parrot baseline, bootstrap | Aryan |
| `results/` | raw responses, tables, figures | Aryan, Kamyar |
| `dashboard/` | Streamlit dashboard that shows the results | Kamyar |
| `report/` | IEEE LaTeX source | Talha |
| `scripts/` | command-line entry points | all |
| `docs/` | contributions log, meeting notes, method notes | Kamyar, Nima |
| `fixtures/` | 10 made-up markets for testing the pipeline before the real data | Nima |

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                        # should pass before any run
```

Install [Ollama](https://ollama.com) and pull the models (full steps in `SETUP.md`).
This is only needed to run the models, not to score results or open the dashboard:

```bash
ollama pull llama3.2:3b && ollama pull llama3.1:8b
ollama pull qwen2.5:3b  && ollama pull qwen2.5:7b
python -m scripts.check_ollama                         # version + digests; copy them below
```

## Running

All commands run from the repo root.

```bash
python -m scripts.make_decoys                                   # needs data/markets.csv
python -m pipeline.cli parser-test --n 10 --fixture --dry-run   # fake model, no Ollama
python -m pipeline.cli parser-test --n 10                       # real models, dev markets only
python -m pipeline.cli parser-test --models qwen2.5:3b qwen2.5:7b   # one machine's models
python -m eval.evaluate --markets data/markets.csv --decoys data/decoys.csv \
    --responses results/raw/main --split data/split.csv --subset dev --out results/eval_dev
# final, once prompts are frozen: --subset test --out results/eval_test (details: eval/README.md, PROTOCOL.md)
```

### Dashboard

Shows the scored results in your browser. It needs no Ollama or models, because the
final results are already in `results/eval_test/`.

```bash
git checkout main
git pull
python -m pip install -r dashboard/requirements.txt
python -m streamlit run dashboard/app.py
```

- If your browser doesn't open, go to http://localhost:8501.
- If it asks for an email, press Enter. Press Ctrl+C in the terminal to stop it.
- Pick which results to see in the menu on the left. "Final (test markets)" is the reported set.
- If `python` isn't found, use `python3` (Mac) or `py` (Windows).
- If the install fails, try Python 3.13.
- Streamlit may create local `.agents` and similar tool folders. Don't commit them.

### Experiment runs (week 11)

All four models' main and paraphrase runs were done on **Talha's RTX 5070**. The
`--machine` names below only choose which models to run: `talha-5070` runs Qwen
and `aryan-4060` runs Llama. The config was fixed before the runs moved to one
computer, so the old name stayed. The manifests record the real graphics card.

```bash
python -m pipeline.cli run --phase main --machine talha-5070 --fixture --dry-run  # rehearsal first
python -m pipeline.cli run --phase main --machine talha-5070       # Qwen
python -m pipeline.cli run --phase main --machine aryan-4060       # Llama
python -m pipeline.cli run --phase paraphrase --machine talha-5070 # Qwen, test set, reworded prompt
python -m pipeline.cli run --phase paraphrase --machine aryan-4060 # Llama, test set, reworded prompt
```

| Phase | Markets | Runs | Prompt |
|---|---|---|---|
| `dev` | dev split | 2 | v1 |
| `main` | all markets | 5 | v1 |
| `paraphrase` | test split | 3 | paraphrase |

Before a real run starts, it checks that the git tree is clean, that Ollama matches
`ollama.version` in the config (must be pinned for `main` and `paraphrase`), and
that every model has a digest. It refuses to start if any check fails. It prints
the commit, config hash and digests (paste them in the group chat to compare
machines) and appends them to `results/manifests/<phase>_<machine>.jsonl`.

Run-day steps on each machine:

1. `git pull` on `main`, then confirm `git status` is clean.
2. Run the rehearsal command above.
3. Start the real run and leave the machine on. If it stops (Ctrl-C, crash,
   reboot), run the same command again: finished calls are skipped.
4. When it prints "Done", commit `results/raw/<phase>/*.jsonl.gz` and
   `results/manifests/` on a branch and open a PR.

## Reproducibility record

All main and paraphrase runs used the same computer.

| Item | Value |
|---|---|
| Pipeline commit | Runs: `61884fd` (Qwen main), `1a33b03` (Qwen paraphrase), `1884c7a` (Llama main and paraphrase). Only the paraphrase prompt was added between them; the original prompt was unchanged. Protocol frozen in `26d2c7b`; test results in `6f7b565`. |
| Ollama version | 0.40.19 |
| Python version | 3.15.0 (runs); 3.13 tested for scoring and the dashboard |
| Data pull date | 2026-11-23 (Polymarket 18:46 UTC, Kalshi 18:56 UTC) |
| Model digests | llama3.2:3b `a80c4f17acd5`, llama3.1:8b `46e0c10c039e`, qwen2.5:3b `357c53fb659c`, qwen2.5:7b `845dbda0ea48` |
| Hardware | Talha's PC: NVIDIA RTX 5070 12 GB, Windows 11 (all main and paraphrase runs) |
| Seeds | see `config/config.yaml` |

## Rules

- Change settings only in `config/config.yaml`, by commit. Never edit it locally on a run machine.
- The test set is run once, after prompts are frozen. Log any rerun and the reason in `docs/MEETINGS.md`.
- Commit your own work from your own account. Contribution history is part of the grade.
