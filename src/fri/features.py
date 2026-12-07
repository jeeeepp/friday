"""feature ณ เวลาเข้าไม้ (ใช้ข้อมูลถึงแท่งก่อน entry เท่านั้น) สำหรับวิเคราะห์/กรอง setup"""
import numpy as np
import pandas as pd


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def _atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df.close.shift()
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def bar_features(df: pd.DataFrame) -> pd.DataFrame:
    """คำนวณ indicator ทุกแท่ง แล้ว shift 1 เพื่อให้ค่าที่ index t คือค่า ณ ปิดแท่ง t-1"""
    f = pd.DataFrame(index=df.index)
    c = df.close
    f["atr"] = _atr(df)
    f["atr_pct"] = f.atr / c
    f["rsi"] = _rsi(c)
    for n in (50, 200, 800):
        f[f"ema{n}_dist"] = c / c.ewm(span=n, adjust=False).mean() - 1
    f["ret_24"] = c.pct_change(96 if len(df) > 100000 else 24)
    f["vol_ratio"] = df.volume / df.volume.rolling(96).mean() if "volume" in df else np.nan
    f["atr_rank"] = f.atr_pct.rolling(2000, min_periods=200).rank(pct=True)
    # เทรนด์ 4h: close เทียบ EMA50 ของ 4h
    f = f.shift(1)
    # label="right" → ค่าของแท่ง 4h ใช้ได้ตั้งแต่เวลาที่แท่งนั้นปิด (กัน look-ahead)
    # แท่ง 15m ที่ index t ปิดตอน t+15m จึงใช้แท่ง 4h ที่ปิดภายใน t ได้ (ตรงกับ shift(1) ของค่าอื่น)
    h4 = c.resample("4h", label="right", closed="left").last().dropna()
    e4 = h4.ewm(span=50, adjust=False).mean()
    step = df.index[1] - df.index[0]
    f["h4_trend"] = (h4 / e4 - 1).reindex(df.index + step, method="ffill").shift(1).values
    return f


def trade_features(trades: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    bf = bar_features(df)
    t = trades.copy()
    et = pd.to_datetime(t.entry_time)
    x = bf.reindex(et).reset_index(drop=True)
    x.index = t.index
    sg = np.where(t.side == "long", 1, -1)
    t["leg_pct"] = (t.b - t.a).abs() / t.a.abs()
    t["leg_atr"] = (t.b - t.a).abs() / x.atr
    t["risk_pct"] = (t.entry - t.sl).abs() / t.entry
    t["atr_pct"] = x.atr_pct
    t["atr_rank"] = x.atr_rank
    t["rsi_dir"] = np.where(sg > 0, x.rsi, 100 - x.rsi)          # มุมมองฝั่ง long
    for n in (50, 200, 800):
        t[f"ema{n}_dir"] = sg * x[f"ema{n}_dist"]                 # >0 = อยู่ฝั่งเดียวกับทิศเทรด
    t["h4_dir"] = sg * x.h4_trend
    t["ret24_dir"] = sg * x.ret_24
    t["vol_ratio"] = x.vol_ratio
    t["hour"] = et.dt.hour
    t["setup_bars"] = (et - pd.to_datetime(t.setup_id.str[1:])).dt.total_seconds() / 3600
    return t
