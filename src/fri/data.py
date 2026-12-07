"""ดึง OHLCV ย้อนหลังจาก OKX (public, ไม่ต้องใช้ key) แล้ว cache เป็น CSV"""
from __future__ import annotations

import time
from pathlib import Path

import ccxt
import pandas as pd

from .config import ROOT


def _cache_path(symbol: str, timeframe: str) -> Path:
    name = symbol.replace("/", "-").replace(":", "_")
    return ROOT / "data" / f"{name}_{timeframe}.csv"


def _to_df(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df.drop_duplicates("ts").set_index("ts").sort_index()


def fetch_ohlcv(symbol: str, timeframe: str, since: str, refresh: bool = True) -> pd.DataFrame:
    """โหลดจาก cache แล้วดึงส่วนที่ขาดต่อจนถึงปัจจุบัน คืนเฉพาะแท่งที่ปิดแล้ว"""
    path = _cache_path(symbol, timeframe)
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(path, index_col="ts", parse_dates=["ts"]) if path.exists() else None
    if df is not None and not refresh:
        return df

    ex = ccxt.okx({"enableRateLimit": True})
    tf_ms = ex.parse_timeframe(timeframe) * 1000
    since_ms = (int(df.index[-1].timestamp() * 1000) + tf_ms if df is not None
                else ex.parse8601(f"{since}T00:00:00Z"))
    rows, now = [], ex.milliseconds()
    while since_ms < now - tf_ms:
        batch = None
        for attempt in range(5):
            try:
                batch = ex.fetch_ohlcv(symbol, timeframe, since=since_ms, limit=100)
                break
            except (ccxt.NetworkError, ccxt.ExchangeNotAvailable) as e:
                print(f"retry {attempt + 1}: {e}")
                time.sleep(2 * (attempt + 1))
        if not batch:
            # ยังไม่มีข้อมูลช่วงนี้ (ก่อนสัญญาเปิด) → ข้ามไปข้างหน้า
            since_ms += tf_ms * 100
            continue
        rows.extend(batch)
        since_ms = batch[-1][0] + tf_ms
        if len(rows) % 5000 < 100:
            print(f"  fetched up to {pd.to_datetime(batch[-1][0], unit='ms', utc=True)}")

    if rows:
        new = _to_df(rows)
        df = new if df is None else pd.concat([df, new])
        df = df[~df.index.duplicated(keep="last")].sort_index()
    # ตัดแท่งที่ยังไม่ปิด
    df = df[df.index + pd.Timedelta(milliseconds=tf_ms) <= pd.Timestamp.now(tz="UTC")]
    df.to_csv(path)
    return df


LOCAL_DIR = Path("/mnt/c/Users/ziwak/Documents/srisiam/data/clean/okx/candles")
_TF_NAME = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H", "1d": "1D"}
_mem: dict = {}


def load_local(inst: str, timeframe: str, data_dir: str | Path | None = None) -> pd.DataFrame:
    """อ่าน candle ที่ดาวน์โหลดไว้แล้วในโฟลเดอร์ srisiam (เช่น inst='BTC-USDT-SWAP', timeframe='1h')"""
    key = (inst, timeframe, str(data_dir))
    if key in _mem:
        return _mem[key]
    f = Path(data_dir or LOCAL_DIR) / f"{inst}_{_TF_NAME[timeframe]}.csv"
    df = pd.read_csv(f, usecols=["ts", "open", "high", "low", "close", "vol", "confirm"])
    df = df[df.confirm == 1].drop(columns="confirm").rename(columns={"vol": "volume"})
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df = df.drop_duplicates("ts").set_index("ts").sort_index()
    _mem[key] = df
    return df
