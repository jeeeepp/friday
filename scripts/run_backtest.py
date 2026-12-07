"""รัน backtest ด้วยค่าใน config.yaml แยก in-sample / out-of-sample

python scripts/run_backtest.py [--inst BTC-USDT-SWAP] [--no-refresh] [--sl 1.0 1.1]
"""
import argparse
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from fri.backtest import run_backtest
from fri.config import ROOT, load_config
from fri.data import fetch_ohlcv, load_local
from fri.report import format_summary, summarize


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-refresh", action="store_true", help="ใช้ข้อมูลใน cache ไม่ดึงใหม่")
    ap.add_argument("--sl", type=float, nargs="+", default=[1.1])
    ap.add_argument("--inst", help="ใช้ข้อมูลในโฟลเดอร์ srisiam แทนการดึงจาก OKX เช่น BTC-USDT-SWAP")
    args = ap.parse_args()

    cfg = load_config()
    bt = cfg["backtest"]
    if args.inst:
        df = load_local(args.inst, cfg["timeframe"])
    else:
        df = fetch_ohlcv(cfg["symbol"], cfg["timeframe"], bt["start"], refresh=not args.no_refresh)
    df = df[df.index >= pd.Timestamp(bt["start"], tz="UTC")]
    print(f"data: {len(df)} bars  {df.index[0]} → {df.index[-1]}\n")
    oos = pd.Timestamp(bt["oos_start"], tz="UTC")
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)

    for sl in args.sl:
        c = copy.deepcopy(cfg)
        c["strategy"]["sl_level"] = sl
        # รันแยกช่วงด้วยทุนเริ่มต้นเท่ากัน เพื่อเทียบ IS/OOS ได้ตรงๆ
        for name, part in [("IS", df[df.index < oos]), ("OOS", df[df.index >= oos])]:
            if len(part) < 200:
                continue
            trades, eq = run_backtest(part, c)
            print(format_summary(f"SL {sl} | {name} {part.index[0].date()}→{part.index[-1].date()}",
                                 summarize(trades, eq)))
            tag = f"sl{sl}_{name}"
            trades.to_csv(out_dir / f"trades_{tag}.csv", index=False)
            eq.to_csv(out_dir / f"equity_{tag}.csv")
        print()
    print(f"saved trades/equity CSV → {out_dir}")


if __name__ == "__main__":
    main()
