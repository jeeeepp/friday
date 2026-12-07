"""ไล่ param: เลือกจาก in-sample (ก่อน oos_start) เท่านั้น แล้วค่อยดู out-of-sample ของตัวที่ดีที่สุด

python scripts/sweep.py --tf 1h 4h 15m
"""
import argparse
import copy
import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from fri.backtest import run_backtest
from fri.config import ROOT, load_config
from fri.data import fetch_ohlcv
from fri.report import summarize

GRID = {
    "pivot_n": [3, 5],
    "entry_level": [0.618, 0.786],
    "sl_level": [1.0, 1.1, 1.272],
    "tp2_ext": [1.0, 1.618],          # วัดจาก B (tp_base=b), TP เดียว
}
FIXED = {"tp_base": "b", "tp1_close_frac": 0.0, "tp1_ext": 1.0}


def load_tf(cfg, tf: str) -> pd.DataFrame:
    if tf == "4h":
        df = fetch_ohlcv(cfg["symbol"], "1h", cfg["backtest"]["start"], refresh=False)
        return df.resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    return fetch_ohlcv(cfg["symbol"], tf, cfg["backtest"]["start"], refresh=False)


def one(job):
    tf, params, part_name = job
    cfg = load_config()
    cfg["timeframe"] = tf
    cfg["strategy"].update(FIXED)
    cfg["strategy"].update(params)
    df = load_tf(cfg, tf)
    oos = pd.Timestamp(cfg["backtest"]["oos_start"], tz="UTC")
    part = df[df.index < oos] if part_name == "IS" else df[df.index >= oos]
    trades, eq = run_backtest(part, cfg)
    s = summarize(trades, eq)
    return {"tf": tf, **params, "part": part_name,
            **{k: s.get(k) for k in ["trades", "win_rate_pct", "avg_R", "profit_factor",
                                     "return_pct", "max_dd_pct", "t_stat_R"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", nargs="+", default=["1h", "4h"])
    ap.add_argument("--top", type=int, default=5)
    args = ap.parse_args()

    combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]
    jobs = [(tf, p, "IS") for tf in args.tf for p in combos]
    print(f"testing {len(jobs)} configs on in-sample …")
    with ProcessPoolExecutor() as pool:
        res = pd.DataFrame(list(pool.map(one, jobs)))
    res = res.sort_values("avg_R", ascending=False)
    out = ROOT / "results"
    res.to_csv(out / "sweep_IS.csv", index=False)
    pd.set_option("display.width", 200)
    print(res.head(15).round(3).to_string(index=False))

    # OOS: top N ตาม avg_R ใน IS (ขั้นต่ำ 30 เทรด)
    top = res[res.trades >= 30].head(args.top)
    jobs = [(r.tf, {k: getattr(r, k) for k in GRID}, "OOS") for r in top.itertuples()]
    with ProcessPoolExecutor() as pool:
        oos = pd.DataFrame(list(pool.map(one, jobs)))
    oos.to_csv(out / "sweep_OOS.csv", index=False)
    print(f"\n== OOS ของ top {args.top} จาก IS ==")
    print(oos.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
