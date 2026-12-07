import math


def position_size(equity: float, entry: float, sl: float, risk_cfg: dict) -> float:
    """จำนวน BTC ที่เสี่ยง risk_pct ของ equity ถ้าโดน SL, จำกัดด้วย max_leverage
    และปัดลงตามขั้นของสัญญา คืน 0 ถ้าเล็กกว่าขั้นต่ำ"""
    dist = abs(entry - sl)
    if dist <= 0 or equity <= 0:
        return 0.0
    qty = equity * risk_cfg["risk_pct"] / dist
    qty = min(qty, equity * risk_cfg["max_leverage"] / entry)
    step = risk_cfg["contract_size"] * risk_cfg["lot_step"]
    qty = math.floor(qty / step + 1e-9) * step
    return round(qty, 10) if qty >= step else 0.0


def to_contracts(qty_btc: float, risk_cfg: dict) -> float:
    return round(qty_btc / risk_cfg["contract_size"], 8)


class DailyLossGuard:
    """หยุดเปิดไม้ใหม่เมื่อ equity ลดลงเกิน daily_loss_pct จากต้นวัน (UTC)"""

    def __init__(self, daily_loss_pct: float):
        self.limit = daily_loss_pct
        self.day = None
        self.start_equity = None

    def allowed(self, day, equity: float) -> bool:
        if day != self.day:
            self.day, self.start_equity = day, equity
        return equity > self.start_equity * (1 - self.limit)
