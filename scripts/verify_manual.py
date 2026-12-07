"""เช็คเทรดจากชีท backtest มือกับราคาจริง OKX (แท่ง 5m)

ชีทบอกแค่วันที่ของ setup ไม่ได้บอกเวลาเข้า จึงสร้าง leg ย้อนกลับจาก entry/SL:
  L = |entry - SL| / (SL_LEVEL - ENTRY_LEVEL),  B = entry + 0.618L (long),  A = B - L
แล้วนับ fill เฉพาะตอนที่ราคาทำ A → B ครบแล้วค่อยย่อกลับมาแตะ entry จากนั้นดูว่าชน TP หรือ SL ก่อน

python scripts/verify_manual.py data/manual_<gid>.csv <entry_level> [sl_level=1.1]
"""
import sys
from pathlib import Path

import ccxt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "m5"
CACHE.mkdir(parents=True, exist_ok=True)
ex = ccxt.okx({"enableRateLimit": True})
HORIZON_DAYS = 5


def load(path):
    d = pd.read_csv(path, skiprows=1).iloc[:, :9]
    d.columns = ["no", "date", "entry", "tp", "sl", "RR", "result", "note", "ref"]
    d = d.dropna(subset=["entry"]).copy()
    for c in ["entry", "tp", "sl"]:
        d[c] = pd.to_numeric(d[c].astype(str).str.replace(",", ""), errors="coerce")
    d["dt"] = pd.to_datetime(d.date, format="%d/%m/%Y", errors="coerce")
    return d


def candles(day: pd.Timestamp) -> pd.DataFrame:
    f = CACHE / f"{day.date()}.csv"
    if f.exists():
        return pd.read_csv(f, index_col=0, parse_dates=[0])
    start = int((day.tz_localize("Asia/Bangkok").tz_convert("UTC")).timestamp() * 1000)
    end = start + HORIZON_DAYS * 86400_000
    rows, since = [], start
    while since < min(end, ex.milliseconds()):
        b = ex.fetch_ohlcv("BTC/USDT:USDT", "5m", since=since, limit=100)
        if not b:
            break
        rows += b
        since = b[-1][0] + 300_000
    df = pd.DataFrame(rows, columns=["ts", "o", "h", "l", "c", "v"]).drop_duplicates("ts")
    df.index = pd.to_datetime(df.ts, unit="ms", utc=True)
    df = df[df.ts < end][["o", "h", "l", "c"]]
    df.to_csv(f)
    return df


TOL = 0.002  # ราคาต่างกันระหว่าง exchange (ชีทวัดจาก TradingView)


def check(r, df, entry_level: float, sl_level: float) -> str:
    long = r.tp > r.entry
    sg = 1 if long else -1
    L = abs(r.entry - r.sl) / (sl_level - entry_level)
    B = r.entry + sg * entry_level * L
    A = B - sg * L
    lo, hi = (df.l, df.h) if long else (-df.h, -df.l)
    a_hit = lo <= sg * A + TOL * r.entry
    if not a_hit.any():
        return "no_setup"
    df = df[a_hit.idxmax():]
    lo, hi = lo[df.index], hi[df.index]
    b_hit = hi >= sg * B - TOL * r.entry
    if not b_hit.any():
        return "no_setup"
    df = df[b_hit.idxmax():].iloc[1:]
    filled = False
    for _, b in df.iterrows():
        if not filled:
            if (long and b.l <= r.entry) or (not long and b.h >= r.entry):
                filled = True
                # แท่งที่ fill: ถ้าชน SL ด้วย นับ lose (conservative)
                if (long and b.l <= r.sl) or (not long and b.h >= r.sl):
                    return "lose"
            continue
        sl_hit = b.l <= r.sl if long else b.h >= r.sl
        tp_hit = b.h >= r.tp if long else b.l <= r.tp
        if sl_hit:
            return "lose"   # แท่งเดียวชนทั้งคู่ → lose
        if tp_hit:
            return "win"
    return "open" if filled else "no_fill"


def main(path, entry_level: float, sl_level: float):
    d = load(path)
    out = []
    for r in d.itertuples():
        if pd.isna(r.dt) or r.dt.year < 2020 or r.entry == r.sl:
            out.append("bad_date")
            continue
        out.append(check(r, candles(r.dt), entry_level, sl_level))
    d["actual"] = out
    print(pd.crosstab(d.result, d.actual, margins=True))
    v = d[d.actual.isin(["win", "lose"])]
    rr = (v.tp - v.entry).abs() / (v.entry - v.sl).abs()
    R = rr.where(v.actual == "win", -1.0)
    print(f"\nที่ fill จริง {len(v)} ไม้: win% {(v.actual == 'win').mean() * 100:.1f}  avg R {R.mean():.2f} (ก่อนค่าธรรมเนียม)")
    print("\nโน้ต vs ผลจริง:")
    print(pd.crosstab(d.note.str.strip(), d.actual))
    d.to_csv(ROOT / "results" / f"verified_{Path(path).stem}.csv", index=False)


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 1.1)
