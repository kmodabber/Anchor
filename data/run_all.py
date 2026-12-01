"""Run the whole data pipeline in order.

  python run_all.py                 pull both platforms, build, split, data card, validate
  python run_all.py --skip-pull     rebuild from the cached raw files (offline, used for the clean-clone check)
  python run_all.py --quick         tiny pull (3 listing pages per platform) to check everything runs
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(script, *args):
    cmd = [sys.executable, str(HERE / "scripts" / script), *args]
    print(f"\n=== {' '.join(cmd[1:])}")
    rc = subprocess.call(cmd, cwd=HERE / "scripts")
    if rc != 0 and script != "validate_markets.py":
        sys.exit(f"{script} failed with exit code {rc}")
    return rc


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config_data.yaml"))
    ap.add_argument("--skip-pull", action="store_true")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    cfg = ["--config", a.config]
    if not a.skip_pull:
        extra = ["--max-pages", "3"] if a.quick else []
        run("pull_polymarket.py", *cfg, *extra)
        run("pull_kalshi.py", *cfg, *extra)
    run("build_markets.py", *cfg)
    run("split.py", *cfg)
    run("make_data_card.py", *cfg)
    sys.exit(run("validate_markets.py", *cfg))
