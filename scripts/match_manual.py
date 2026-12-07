"""bot เจอ setup เดียวกับเทรดในชีทกี่ไม้ (entry ±tol, วันที่ -1..+2 วัน)"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from fri.config import ROOT, load_config
from fri.data import load_local
from fri.strategy import Strategy

TOL = 0.004


def manual():
    m = pd.read_csv(ROOT / "results/verified_manual_485437743.csv")
    m = m[m.actual.isin(["win", "lose"])].copy()
    m["dt"] = pd.to_datetime(m.dt).dt.tz_localize("Asia/Bangkok")
    m["side"] = (m.tp > m.entry).map({True: "long", False: "short"})
    return m


def bot_setups(tf, pn, overrides=None):
    cfg = load_config()["strategy"]
    cfg.update(pivot_n=pn, entry_level=0.618, sl_level=1.1, tp_base="b", tp2_ext=1.0,
               tp1_close_frac=0, min_leg_pct=0.0, **(overrides or {}))
    df = load_local("BTC-USDT-SWAP", tf)
    df = df[(df.index >= "2021-05-01") & (df.index < "2025-05-15")]
    st, rows = Strategy(cfg), []
    for ts, o, h, l, c in df[["open", "high", "low", "close"]].itertuples():
        for s in st.on_bar(ts, o, h, l, c).values():
            if s:
                rows.append((ts, s.side, s.entry, s.setup_id))
    return pd.DataFrame(rows, columns=["ts", "side", "entry", "setup_id"])


def job(args):
    tf, pn = args
    sp, m = bot_setups(tf, pn), manual()
    hit = 0
    for r in m.itertuples():
        w = sp[(sp.side == r.side) & (sp.ts >= r.dt - pd.Timedelta("1D")) & (sp.ts <= r.dt + pd.Timedelta("2D"))]
        hit += bool(((w.entry - r.entry).abs() / r.entry < TOL).any())
    return f"{tf} pivot_n={pn}: bot setups {sp.setup_id.nunique()} | matched {hit}/{len(m)}"


if __name__ == "__main__":
    jobs = [(tf, pn) for tf in ["15m", "1h", "4h"] for pn in [2, 3, 5, 8]]
    with ProcessPoolExecutor() as p:
        for line in p.map(job, jobs):
            print(line, flush=True)
