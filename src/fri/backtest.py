"""Backtest แบบ bar-by-bar ใช้ Strategy ตัวเดียวกับ live

ลำดับต่อแท่ง t: (1) จัดการ position/fill ด้วย spec ที่ได้ตอนปิดแท่ง t-1
(2) ส่งแท่ง t ให้ strategy → ได้ spec สำหรับแท่ง t+1
สมมติฐานแบบ conservative:
- แท่งเดียวโดนทั้ง SL และ TP → ถือว่าโดน SL ก่อน
- แท่งที่เพิ่ง fill จะนับ TP เฉพาะเมื่อราคาปิดเลย TP (high อาจเกิดก่อน fill)
- entry/TP เป็น limit (maker), SL เป็น market (taker + slippage)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .config import tf_hours
from .risk import DailyLossGuard, position_size
from .strategy import OrderSpec, Strategy


@dataclass
class Position:
    spec: OrderSpec
    entry_time: pd.Timestamp
    entry_px: float
    qty: float            # BTC ที่เหลือ
    init_qty: float
    sl: float
    risk_usd: float
    tp1_done: bool = False
    pnl: float = 0.0      # สุทธิค่าธรรมเนียม/funding
    gross: float = 0.0    # ก่อนค่าใช้จ่าย
    exits: list = field(default_factory=list)

    @property
    def sign(self) -> int:
        return 1 if self.spec.side == "long" else -1


def run_backtest(df: pd.DataFrame, cfg: dict, initial_equity: float | None = None):
    """df: index=timestamp(UTC), columns open/high/low/close
    คืน (trades DataFrame, equity Series)"""
    s_cfg, r_cfg, c_cfg = cfg["strategy"], cfg["risk"], cfg["costs"]
    equity = float(initial_equity or cfg["backtest"]["initial_equity"])
    strat = Strategy(s_cfg)
    guard = DailyLossGuard(r_cfg["daily_loss_pct"])
    funding_per_bar = c_cfg["funding_8h"] * tf_hours(cfg["timeframe"]) / 8

    specs: dict[str, OrderSpec | None] = {"long": None, "short": None}
    pos: Position | None = None
    trades, eq_curve = [], []

    def close_part(p: Position, qty: float, px: float, fee: float, reason: str, ts):
        gross = p.sign * (px - p.entry_px) * qty
        cost = px * qty * fee
        p.pnl += gross - cost
        p.gross += gross
        p.qty = round(p.qty - qty, 10)
        p.exits.append((ts, reason, px, qty))
        return gross - cost

    for ts, o, h, l, c in df[["open", "high", "low", "close"]].itertuples():
        fill_bar = False
        # ---------- fill ----------
        if pos is None and guard.allowed(ts.date(), equity):
            cands = [sp for sp in specs.values() if sp is not None]
            cands.sort(key=lambda sp: abs(o - sp.entry))   # ฝั่งที่ใกล้ราคาเปิดน่าจะโดนก่อน
            for sp in cands:
                if sp.side == "long" and l <= sp.entry:
                    px = min(o, sp.entry)
                elif sp.side == "short" and h >= sp.entry:
                    px = max(o, sp.entry)
                else:
                    continue
                qty = position_size(equity, sp.entry, sp.sl, r_cfg)
                if qty <= 0:
                    continue
                pos = Position(sp, ts, px, qty, qty, sp.sl, risk_usd=abs(sp.entry - sp.sl) * qty)
                fee = px * qty * c_cfg["maker"]
                pos.pnl -= fee
                equity -= fee
                strat.notify_filled(sp.side)
                fill_bar = True
                break

        # ---------- manage ----------
        if pos is not None:
            sp, sg = pos.spec, pos.sign
            fund = pos.entry_px * pos.qty * funding_per_bar
            pos.pnl -= fund
            equity -= fund
            sl_hit = (l <= pos.sl) if sg > 0 else (h >= pos.sl)
            if sl_hit:
                if fill_bar:
                    raw = pos.sl
                else:
                    raw = min(o, pos.sl) if sg > 0 else max(o, pos.sl)
                px = raw * (1 - sg * c_cfg["slippage_pct"])
                reason = "BE" if pos.sl == pos.entry_px else "SL"
                equity += close_part(pos, pos.qty, px, c_cfg["taker"], reason, ts)
            else:
                ref_hi = c if fill_bar else (h if sg > 0 else l)
                hit = lambda tp: (ref_hi >= tp) if sg > 0 else (ref_hi <= tp)
                if not pos.tp1_done and s_cfg["tp1_close_frac"] <= 0:
                    pos.tp1_done = True          # TP เดียวที่ tp2 ไม่เลื่อน SL
                elif not pos.tp1_done and hit(sp.tp1):
                    q = round(pos.init_qty * s_cfg["tp1_close_frac"], 10)
                    equity += close_part(pos, min(q, pos.qty), sp.tp1, c_cfg["maker"], "TP1", ts)
                    pos.tp1_done = True
                    pos.sl = pos.entry_px
                if pos.tp1_done and pos.qty > 0 and hit(sp.tp2):
                    equity += close_part(pos, pos.qty, sp.tp2, c_cfg["maker"], "TP2", ts)
            if pos.qty <= 1e-12:
                trades.append({
                    "setup_id": sp.setup_id, "side": sp.side,
                    "entry_time": pos.entry_time, "exit_time": ts,
                    "entry": pos.entry_px, "sl": sp.sl, "tp1": sp.tp1, "tp2": sp.tp2,
                    "a": sp.a, "b": sp.b,
                    "qty": pos.init_qty, "risk_usd": pos.risk_usd,
                    "pnl": pos.pnl, "R": pos.pnl / pos.risk_usd if pos.risk_usd else 0.0,
                    "gross_R": pos.gross / pos.risk_usd if pos.risk_usd else 0.0,
                    "exit_reason": pos.exits[-1][1],
                    "equity_after": equity,
                })
                pos = None

        # ---------- strategy ----------
        specs = strat.on_bar(ts, o, h, l, c)
        mtm = equity
        if pos is not None:
            mtm += pos.sign * (c - pos.entry_px) * pos.qty
        eq_curve.append((ts, mtm))

    eq = pd.Series(dict(eq_curve), name="equity")
    return pd.DataFrame(trades), eq
