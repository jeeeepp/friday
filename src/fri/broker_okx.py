"""ต่อ OKX ผ่าน ccxt — บังคับใช้ Demo Trading (sandbox) เว้นแต่ OKX_DEMO=0 อย่างชัดเจน"""
from __future__ import annotations

import os

import ccxt
from dotenv import load_dotenv

from .config import ROOT


class OkxBroker:
    def __init__(self, symbol: str, margin_mode: str = "isolated", leverage: int = 3):
        load_dotenv(ROOT / ".env")
        key, secret, pw = (os.getenv(k) for k in ("OKX_API_KEY", "OKX_SECRET", "OKX_PASSPHRASE"))
        if not (key and secret and pw):
            raise RuntimeError("ไม่พบ OKX_API_KEY / OKX_SECRET / OKX_PASSPHRASE ใน .env")
        self.demo = os.getenv("OKX_DEMO", "1") != "0"
        if not self.demo:
            raise RuntimeError("OKX_DEMO=0 (บัญชีจริง) ยังไม่รองรับในเฟสนี้")
        self.ex = ccxt.okx({
            "apiKey": key, "secret": secret, "password": pw,
            "enableRateLimit": True,
            "options": {"defaultType": "swap"},
        })
        self.ex.set_sandbox_mode(True)   # ใส่ header x-simulated-trading: 1
        self.symbol = symbol
        self.mm = margin_mode
        self.leverage = leverage
        self.ex.load_markets()
        self.market = self.ex.market(symbol)

    # ---------- setup ----------
    def setup_account(self):
        try:
            self.ex.set_position_mode(False, self.symbol)    # net (one-way) mode
        except ccxt.BaseError as e:
            print(f"set_position_mode: {e}")                 # ถ้ามี position/order ค้างจะเปลี่ยนไม่ได้
        self.ex.set_leverage(self.leverage, self.symbol, {"mgnMode": self.mm})

    # ---------- info ----------
    @property
    def contract_size(self) -> float:
        return float(self.market["contractSize"])

    def equity_usdt(self) -> float:
        bal = self.ex.fetch_balance()
        return float(bal.get("USDT", {}).get("total") or 0.0)

    def closed_candles(self, timeframe: str, limit: int = 300):
        rows = self.ex.fetch_ohlcv(self.symbol, timeframe, limit=limit)
        tf_ms = self.ex.parse_timeframe(timeframe) * 1000
        now = self.ex.milliseconds()
        return [r for r in rows if r[0] + tf_ms <= now]

    def position_contracts(self) -> float:
        """+ = long, - = short, 0 = ไม่มี"""
        for p in self.ex.fetch_positions([self.symbol]):
            n = float(p.get("contracts") or 0)
            if n:
                return n if p.get("side") == "long" else -n
        return 0.0

    # ---------- orders ----------
    def btc_to_contracts(self, qty_btc: float) -> float:
        return float(self.ex.amount_to_precision(self.symbol, qty_btc / self.contract_size))

    def _px(self, p: float) -> float:
        return float(self.ex.price_to_precision(self.symbol, p))

    def limit(self, side: str, contracts: float, price: float, reduce_only: bool = False,
              attach_sl: float | None = None) -> dict:
        params = {"tdMode": self.mm}
        if reduce_only:
            params["reduceOnly"] = True
        if attach_sl is not None:
            # SL ผูกกับออเดอร์เข้า → มีผลทันทีที่ fill ไม่มีช่วงที่ position ไม่มี stop
            params["stopLoss"] = {"triggerPrice": self._px(attach_sl), "type": "market"}
        return self.ex.create_order(self.symbol, "limit", side, contracts, self._px(price), params)

    def stop_market(self, side: str, contracts: float, trigger: float) -> dict:
        """SL แบบ conditional (algo) order, reduce-only"""
        params = {"tdMode": self.mm, "reduceOnly": True, "stopLossPrice": self._px(trigger)}
        return self.ex.create_order(self.symbol, "market", side, contracts, None, params)

    def fetch(self, order_id: str, algo: bool = False) -> dict:
        return self.ex.fetch_order(order_id, self.symbol, {"trigger": True} if algo else {})

    def cancel(self, order_id: str, algo: bool = False):
        try:
            self.ex.cancel_order(order_id, self.symbol, {"trigger": True} if algo else {})
        except ccxt.OrderNotFound:
            pass

    def cancel_all(self):
        for o in self.ex.fetch_open_orders(self.symbol):
            self.cancel(o["id"])
        for o in self.ex.fetch_open_orders(self.symbol, params={"trigger": True}):
            self.cancel(o["id"], algo=True)

    def close_position_market(self):
        n = self.position_contracts()
        if n:
            side = "sell" if n > 0 else "buy"
            self.ex.create_order(self.symbol, "market", side, abs(n), None,
                                 {"tdMode": self.mm, "reduceOnly": True})
