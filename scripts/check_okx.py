"""ทดสอบ API key OKX Demo: balance, ticker, วาง limit ไกลราคาแล้วยกเลิก

python scripts/check_okx.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fri.broker_okx import OkxBroker
from fri.config import load_config


def main():
    cfg = load_config()
    b = OkxBroker(cfg["symbol"], cfg["live"]["margin_mode"], cfg["risk"]["max_leverage"])
    print(f"demo mode      : {b.demo}")
    print(f"contract size  : {b.contract_size} BTC")
    print(f"USDT equity    : {b.equity_usdt():,.2f}")
    last = b.ex.fetch_ticker(b.symbol)["last"]
    print(f"{b.symbol} last : {last}")
    b.setup_account()
    print(f"position       : {b.position_contracts()} contracts")
    price = last * 0.8  # ไกลราคา 20% ไม่ fill แน่นอน
    n = float(b.ex.amount_to_precision(b.symbol, b.market["limits"]["amount"]["min"] or 0.01))
    o = b.limit("buy", n, price, attach_sl=price * 0.95)
    print(f"placed test order {o['id']} buy {n} @ {price:.1f}")
    b.cancel(o["id"])
    print(f"cancelled -> status: {b.fetch(o['id'])['status']}")
    print("OK: เชื่อมต่อ OKX Demo ได้")


if __name__ == "__main__":
    main()
