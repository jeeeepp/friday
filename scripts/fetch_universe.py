"""ดึง 4h/1d ของเหรียญหลักบน OKX (cache ใน data/) สำหรับทดสอบ TF ใหญ่แบบ pooled"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fri.data import fetch_ohlcv

COINS = ["XRP", "DOGE", "ADA", "LINK", "LTC", "BCH", "DOT", "AVAX", "TRX", "ETC", "XLM",
         "UNI", "ATOM", "FIL", "NEAR", "AAVE", "BNB", "SUI", "APT", "ARB", "OP", "INJ"]

if __name__ == "__main__":
    tfs = sys.argv[1:] or ["4h", "1d"]
    for c in COINS:
        for tf in tfs:
            try:
                df = fetch_ohlcv(f"{c}/USDT:USDT", tf, "2020-01-01")
                print(f"{c} {tf}: {len(df)} bars {df.index[0].date()} → {df.index[-1].date()}", flush=True)
            except Exception as e:
                print(f"{c} {tf}: ERROR {e}", flush=True)
