"""ทดสอบแบบ pooled หลายเหรียญบน TF ใหญ่ — รวมทุกเทรดของทุกเหรียญแล้วดู avg R
เลือก config จาก IS (<2025) แล้วรายงาน OOS (2025+) ของทุก config เทียบกัน

python scripts/pooled.py --tf 4h [--grid]
"""
import argparse
import itertools
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from fri.backtest import run_backtest
from fri.config import ROOT, load_config
from fri.data import load_local

LOCAL = ["BTC", "ETH", "SOL"]
GRID = {"pivot_n": [2, 3, 5], "entry_level": [0.618, 0.786], "sl_level": [1.0, 1.1, 1.272],
        "tp2_ext": [1.0, 1.618]}


def universe(tf):
    coins = list(LOCAL)
    for f in sorted((ROOT / "data").glob(f"*-USDT_USDT_{tf}.csv")):
        c = f.name.split("-")[0]
        if c not in coins:
            coins.append(c)
    return coins


def load(coin, tf):
    if coin in LOCAL:
        return load_local(f"{coin}-USDT-SWAP", tf)
    return pd.read_csv(ROOT / "data" / f"{coin}-USDT_USDT_{tf}.csv", index_col="ts", parse_dates=["ts"])


def job(a):
    coin, tf, params = a
    cfg = load_config()
    cfg["timeframe"] = tf
    cfg["strategy"].update(params)
    df = load(coin, tf)
    df = df[df.index >= "2020-01-01"]
    tr, _ = run_backtest(df, cfg)
    if tr.empty:
        return pd.DataFrame()
    tr["coin"] = coin
    tr["cfg"] = str(params)
    return tr[["coin", "cfg", "side", "entry_time", "R", "gross_R"]]


def stats(g):
    n = len(g)
    t = g.R.mean() / (g.R.std(ddof=1) / math.sqrt(n)) if n > 1 and g.R.std(ddof=1) > 0 else float("nan")
    return pd.Series({"n": n, "avg_R": g.R.mean(), "gross_R": g.gross_R.mean(),
                      "win": (g.R > 0).mean() * 100, "t": t,
                      "coins+": (g.groupby("coin").R.mean() > 0).sum()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", default="4h")
    ap.add_argument("--grid", action="store_true", help="ไล่ GRID (ไม่งั้นใช้ค่าใน config.yaml)")
    args = ap.parse_args()
    combos = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())] if args.grid else [{}]
    coins = universe(args.tf)
    print(f"{args.tf}: {len(coins)} coins, {len(combos)} configs", flush=True)
    jobs = [(c, args.tf, p) for p in combos for c in coins]
    with ProcessPoolExecutor() as pool:
        tr = pd.concat(list(pool.map(job, jobs)), ignore_index=True)
    tr["entry_time"] = pd.to_datetime(tr.entry_time, utc=True)
    tr["part"] = (tr.entry_time >= pd.Timestamp("2025-01-01", tz="UTC")).map({False: "IS", True: "OOS"})
    tr.to_csv(ROOT / "results" / f"pooled_{args.tf}.csv", index=False)
    res = tr.groupby(["cfg", "part"]).apply(stats, include_groups=False).unstack("part")
    res = res.sort_values(("avg_R", "IS"), ascending=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 80)
    print(res.round(3).head(15).to_string())
    if args.grid:
        top = res.index[0]
        print(f"\nIS-best: {top}\n  OOS avg_R {res.loc[top, ('avg_R', 'OOS')]:.3f} "
              f"(rank {int(res[('avg_R', 'OOS')].rank(ascending=False)[top])}/{len(res)} ใน OOS)")
        print(f"  ค่ากลาง OOS ของทุก config: {res[('avg_R', 'OOS')].median():.3f}")
