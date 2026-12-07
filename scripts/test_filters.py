"""ทดสอบ filter จาก feature ณ ตอนเข้า (ที่เห็นในไม้ของชีท) บน BTC/ETH/SOL ด้วยกฎใน config.yaml"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from fri.backtest import run_backtest
from fri.config import load_config
from fri.data import load_local
from fri.features import trade_features

FILTERS = [("ema800_dir", 0), ("ema800_dir", -0.01), ("ema800_dir", -0.02),
           ("h4_dir", -0.01), ("h4_dir", -0.02), ("ret24_dir", -0.01), ("vol_ratio", 0.6)]


def go(inst):
    cfg = load_config()
    df = load_local(inst, cfg["timeframe"])
    df = df[df.index >= "2020-01-01"]
    tr, _ = run_backtest(df, cfg)
    return inst, trade_features(tr, df)


if __name__ == "__main__":
    with ProcessPoolExecutor() as p:
        res = dict(p.map(go, ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"]))
    rows = []
    for inst, t in res.items():
        rows.append((inst[:3], "ALL", len(t), t.R.mean(), (t.R > 0).mean() * 100, 0, float("nan")))
        for f, th in FILTERS:
            sel = t[t[f] < th]
            rest = t.drop(sel.index)
            rows.append((inst[:3], f"{f}<{th}", len(sel), sel.R.mean(), (sel.R > 0).mean() * 100,
                         len(rest), rest.R.mean()))
    print(pd.DataFrame(rows, columns=["inst", "filter", "n_sel", "avgR_sel", "win_sel", "n_rest",
                                      "avgR_rest"]).round(3).to_string(index=False))
