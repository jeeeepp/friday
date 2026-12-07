"""เทียบกฎใน config.yaml ข้าม timeframe × instrument แยก IS (<2025) / OOS (2025+)
python scripts/tf_compare.py [--tf 15m 1h 4h 1d] [--set key=value ...]
"""
import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd
import yaml

from fri.backtest import run_backtest
from fri.config import load_config
from fri.data import load_local
from fri.report import summarize

INSTS = ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"]


def job(a):
    inst, tf, part, overrides = a
    cfg = load_config()
    cfg["timeframe"] = tf
    cfg["strategy"].update(overrides)
    df = load_local(inst, tf)
    df = df[df.index >= "2020-01-01"]
    df = df[df.index < "2025-01-01"] if part == "IS" else df[df.index >= "2025-01-01"]
    tr, eq = run_backtest(df, cfg)
    s = summarize(tr, eq)
    return {"tf": tf, "inst": inst[:3], "part": part, "n": s.get("trades", 0),
            "avg_R": s.get("avg_R"), "gross_R": s.get("gross_avg_R"), "win": s.get("win_rate_pct"),
            "t": s.get("t_stat_R"), "ret": s.get("return_pct"), "dd": s.get("max_dd_pct")}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", nargs="+", default=["15m", "1h", "4h", "1d"])
    ap.add_argument("--set", nargs="*", default=[], help="override strategy เช่น pivot_n=2")
    args = ap.parse_args()
    ov = {k: yaml.safe_load(v) for k, v in (x.split("=", 1) for x in args.set)}
    jobs = [(i, tf, p, ov) for tf in args.tf for i in INSTS for p in ["IS", "OOS"]]
    with ProcessPoolExecutor() as pool:
        d = pd.DataFrame(list(pool.map(job, jobs)))
    pd.set_option("display.width", 200)
    print(d.pivot_table(index=["tf", "inst"], columns="part", values=["n", "avg_R", "gross_R", "win"],
                        sort=False).round(2).to_string())
