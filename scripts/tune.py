"""Random search param บน in-sample หลาย instrument แล้วทดสอบ holdout เฉพาะ top N

- IS  = ก่อน 2025-01-01 ของ BTC + ETH (ใช้เลือก param)
- Holdout = BTC/ETH ตั้งแต่ 2025-01-01 และ SOL ทั้งหมด (ไม่ใช้เลือก param)
score = min(avg_R ของ BTC, ETH) ใน IS (ต้องมีเทรดอย่างน้อย MIN_TRADES ต่อตัว) → ต้องใช้ได้กับทั้งสองตัว

python scripts/tune.py --n 400 --top 10
"""
import argparse
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from fri.backtest import run_backtest
from fri.config import ROOT, load_config
from fri.data import load_local
from fri.report import summarize

SPACE = {
    "tf": ["15m", "1h"],
    "pivot_n": [2, 3, 5],
    "entry_level": [0.5, 0.618, 0.705, 0.786],
    "sl_level": [1.0, 1.1, 1.272],
    "tp2_ext": [0.618, 1.0, 1.618],
    "rsi_zone": [100, 40, 30],
    "div_min_rsi_diff": [0, 3, 6],
    "min_leg_atr": [0, 2, 4],
    "trend_ema": [0, 200, 800],
    "trend_mode": ["with", "against"],
    "choch_window": [15, 30],
    "retest_window": [24, 48, 96],
}
FIXED = {"tp_base": "b", "tp1_close_frac": 0.0, "tp1_ext": 1.0, "min_leg_pct": 0.0}
OOS = "2025-01-01"
MIN_TRADES = 40
OUT = ROOT / "results"


def run(params: dict, inst: str, part: str) -> dict:
    cfg = load_config()
    p = dict(params)
    cfg["timeframe"] = p.pop("tf")
    cfg["strategy"].update(FIXED)
    cfg["strategy"].update(p)
    df = load_local(inst, cfg["timeframe"])
    df = df[df.index >= "2020-01-01"]
    if part == "IS":
        df = df[df.index < OOS]
    elif part == "OOS":
        df = df[df.index >= OOS]
    trades, eq = run_backtest(df, cfg)
    s = summarize(trades, eq)
    yearly = trades.groupby(pd.to_datetime(trades.entry_time).dt.year).R.mean() if len(trades) else pd.Series(dtype=float)
    return {"trades": s.get("trades", 0), "avg_R": s.get("avg_R", float("nan")),
            "gross_R": s.get("gross_avg_R", float("nan")), "win": s.get("win_rate_pct", float("nan")),
            "pf": s.get("profit_factor", float("nan")), "ret": s.get("return_pct"), "dd": s.get("max_dd_pct"),
            "t": s.get("t_stat_R", float("nan")),
            "pos_years": f"{(yearly > 0).sum()}/{len(yearly)}"}


def evaluate(job):
    i, params = job
    r = {"id": i, **params}
    for inst in ["BTC-USDT-SWAP", "ETH-USDT-SWAP"]:
        res = run(params, inst, "IS")
        r.update({f"{inst[:3]}_{k}": v for k, v in res.items()})
    ok = r["BTC_trades"] >= MIN_TRADES and r["ETH_trades"] >= MIN_TRADES
    r["score"] = min(r["BTC_avg_R"], r["ETH_avg_R"]) if ok else float("-inf")
    return r


def holdout(job):
    i, params = job
    r = {"id": i, **params}
    for inst, part in [("BTC-USDT-SWAP", "OOS"), ("ETH-USDT-SWAP", "OOS"), ("SOL-USDT-SWAP", "ALL")]:
        res = run(params, inst, part)
        r.update({f"{inst[:3]}_{k}": v for k, v in res.items()})
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--space", help="JSON ไฟล์ที่ override SPACE บาง key")
    ap.add_argument("--tag", default="", help="ต่อท้ายชื่อไฟล์ผลลัพธ์")
    args = ap.parse_args()
    if args.space:
        SPACE.update(json.loads(Path(args.space).read_text()))
    rng = random.Random(args.seed)
    seen, jobs = set(), []
    while len(jobs) < args.n:
        p = {k: rng.choice(v) for k, v in SPACE.items()}
        if p["trend_ema"] == 0:
            p["trend_mode"] = "with"
        key = json.dumps(p, sort_keys=True)
        if key not in seen:
            seen.add(key)
            jobs.append((len(jobs), p))

    t0, rows = time.time(), []
    with ProcessPoolExecutor() as pool:
        futs = [pool.submit(evaluate, j) for j in jobs]
        for k, f in enumerate(as_completed(futs), 1):
            rows.append(f.result())
            if k % 25 == 0 or k == len(jobs):
                df = pd.DataFrame(rows).sort_values("score", ascending=False)
                df.to_csv(OUT / f"tune_IS{args.tag}.csv", index=False)
                b = df.iloc[0]
                print(f"[{k}/{len(jobs)} {time.time() - t0:.0f}s] best score {b.score:.3f} "
                      f"(BTC {b.BTC_avg_R:.2f}R/{b.BTC_trades}, ETH {b.ETH_avg_R:.2f}R/{b.ETH_trades})", flush=True)

    df = pd.DataFrame(rows).sort_values("score", ascending=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 50)
    cols = list(SPACE) + ["score", "BTC_trades", "BTC_avg_R", "BTC_gross_R", "BTC_pos_years",
                          "ETH_trades", "ETH_avg_R", "ETH_gross_R", "ETH_pos_years"]
    print("\n== top in-sample ==")
    print(df[cols].head(args.top).round(3).to_string(index=False))

    top = [(int(r.id), {k: getattr(r, k) for k in SPACE}) for r in df.head(args.top).itertuples()]
    with ProcessPoolExecutor() as pool:
        ho = pd.DataFrame(list(pool.map(holdout, top)))
    ho.to_csv(OUT / f"tune_holdout{args.tag}.csv", index=False)
    hcols = ["id"] + [f"{a}_{m}" for a in ["BTC", "ETH", "SOL"] for m in ["trades", "avg_R", "win", "t"]]
    print("\n== holdout (BTC/ETH 2025+, SOL ทั้งหมด) — ไม่ได้ใช้เลือก param ==")
    print(ho[hcols].round(3).to_string(index=False))
    print(f"\nทดสอบไป {len(jobs)} config — ระวัง multiple testing: ตัวที่ดีที่สุดใน IS มักดีเกินจริง")


if __name__ == "__main__":
    main()
