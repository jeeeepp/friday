"""ท่า "4 ทีรวย": RSI Divergence → CHoCH → Retest Fibo 61.8 → TP Fibo Extension 100/161.8

ป้อนแท่งที่ "ปิดแล้ว" ทีละแท่งผ่าน Strategy.on_bar() แล้วได้ OrderSpec ของ limit order
ที่ควรตั้งรอไว้สำหรับแท่งถัดไป (ต่อฝั่ง long/short) — ใช้ร่วมกันทั้ง backtest และ live

ฝั่ง short ใช้ engine ตัวเดียวกับ long โดยกลับด้านราคา (high' = -low, low' = -high,
close' = -close, rsi' = 100 - rsi) แล้วกลับเครื่องหมายราคาใน spec ที่ได้
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict

from .indicators import EMA, WilderATR, WilderRSI, pivot_high_at, pivot_low_at


@dataclass(frozen=True)
class OrderSpec:
    side: str          # "long" | "short"
    setup_id: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    a: float           # จุดเริ่ม leg (low ของ divergence สำหรับ long)
    b: float           # จุดปลาย leg หลัง CHoCH

    def to_dict(self) -> dict:
        return asdict(self)


IDLE, DIVERGENCE, CHOCH = "IDLE", "DIVERGENCE", "CHOCH"


class _Engine:
    """state machine ฝั่ง long บนข้อมูลที่ normalize แล้ว"""

    def __init__(self, cfg: dict, sign: int):
        self.cfg = cfg
        self.sign = sign  # +1 long, -1 short (ใช้แปลงราคากลับ)
        self.highs: list[float] = []
        self.lows: list[float] = []
        self.closes: list[float] = []
        self.rsis: list[float] = []
        self.piv_lows: list[tuple[int, float, float]] = []   # (idx, low, rsi)
        self.piv_highs: list[tuple[int, float]] = []          # (idx, high)
        self.reset()

    def reset(self):
        self.state = IDLE
        self.a = self.a_idx = self.choch_level = self.expire = None
        self.b = self.choch_t = None
        self.setup_id = None

    # ---------- per-bar ----------
    def step(self, ts, h: float, l: float, c: float, r: float, atr: float = math.nan) -> tuple | None:
        self.highs.append(h)
        self.lows.append(l)
        self.closes.append(c)
        self.rsis.append(r)
        t = len(self.closes) - 1
        n = self.cfg["pivot_n"]

        ph = pivot_high_at(self.highs, n)
        if ph is not None:
            self.piv_highs.append((ph, self.highs[ph]))
        pl = pivot_low_at(self.lows, n)
        if pl is not None and not math.isnan(self.rsis[pl]):
            self.piv_lows.append((pl, self.lows[pl], self.rsis[pl]))
            if self.state in (IDLE, DIVERGENCE):
                self._check_divergence(t, ts)

        if self.state == DIVERGENCE:
            if l < self.a:
                self.reset()
            elif c > self.choch_level:
                self._enter_choch(t)
            elif t > self.expire:
                self.reset()
        elif self.state == CHOCH:
            prev_entry = self._levels()[0]
            if l <= prev_entry:
                # ราคาแตะจุดเข้าแล้ว → setup นี้จบ (fill แล้ว หรือพลาดเพราะติดไม้อื่น)
                self.reset()
            else:
                self.b = max(self.b, h)
                if t - self.choch_t > self.cfg["retest_window"]:
                    self.reset()

        if self.state != CHOCH:
            return None
        leg = self.b - self.a
        if leg <= 0 or not (self.cfg["min_leg_pct"] <= leg / abs(self.a) <= self.cfg.get("max_leg_pct", 1.0)):
            return None
        k = self.cfg.get("min_leg_atr", 0)
        if k and not (leg >= k * atr):   # atr เป็น nan ช่วง warm-up → ไม่เข้า
            return None
        return self._levels()

    # ---------- helpers ----------
    def _check_divergence(self, t: int, ts):
        if len(self.piv_lows) < 2:
            return
        (i1, low1, r1), (i2, low2, r2) = self.piv_lows[-2], self.piv_lows[-1]
        gap = i2 - i1
        if not (self.cfg["div_min_bars"] <= gap <= self.cfg["div_max_bars"]):
            if self.state == DIVERGENCE and low2 < self.a:
                self.reset()
            return
        if not (low2 < low1 and r2 - r1 > self.cfg.get("div_min_rsi_diff", 0.0)
                and r2 < self.cfg.get("rsi_zone", 100.0)):
            if self.state == DIVERGENCE and low2 < self.a:
                self.reset()
            return
        # CHoCH level = lower high ตัวสุดท้ายระหว่าง L1 กับ L2
        between = [hv for (idx, hv) in self.piv_highs if i1 < idx < i2]
        level = between[-1] if between else max(self.highs[i1:i2 + 1])
        self.state = DIVERGENCE
        self.a, self.a_idx, self.choch_level = low2, i2, level
        self.expire = t + self.cfg["choch_window"]
        self.setup_id = f"{'L' if self.sign > 0 else 'S'}{ts}"
        # แท่งระหว่าง L2 ถึงแท่งปัจจุบัน (ยังไม่ถูกตรวจ) อาจปิดเหนือ level ไปแล้ว
        for j in range(i2 + 1, t):
            if self.closes[j] > level:
                self._enter_choch(j)
                self.b = max(self.highs[i2:t + 1])
                self.choch_t = t  # นับ retest window จากตอนที่เรารู้
                return

    def _enter_choch(self, t: int):
        self.state = CHOCH
        self.choch_t = t
        self.b = max(self.highs[self.a_idx:t + 1])

    def _levels(self) -> tuple[float, float, float, float]:
        cfg, a, b = self.cfg, self.a, self.b
        leg = b - a
        entry = b - cfg["entry_level"] * leg
        sl = b - cfg["sl_level"] * leg
        # tp_base "b": วัด extension จากจุด B (ตามชีท backtest มือ), "entry": วัดจากจุดเข้า
        base = b if cfg.get("tp_base", "entry") == "b" else entry
        tp1 = base + cfg["tp1_ext"] * leg
        tp2 = base + cfg["tp2_ext"] * leg
        return entry, sl, tp1, tp2


class Strategy:
    def __init__(self, strat_cfg: dict):
        self.cfg = strat_cfg
        self.rsi = WilderRSI(strat_cfg["rsi_len"])
        self.atr = WilderATR(14)
        n = strat_cfg.get("trend_ema", 0)
        self.ema = EMA(n) if n else None
        self.long = _Engine(strat_cfg, +1)
        self.short = _Engine(strat_cfg, -1)

    def on_bar(self, ts, o: float, h: float, l: float, c: float) -> dict[str, OrderSpec | None]:
        r = self.rsi.update(c)
        atr = self.atr.update(h, l, c)
        out: dict[str, OrderSpec | None] = {}
        lv = self.long.step(ts, h, l, c, r, atr)
        sv = self.short.step(ts, -l, -h, -c, 100.0 - r if not math.isnan(r) else r, atr)
        if self.ema is not None:
            # trend filter: "with" = เข้าตามเทรนด์ EMA ใหญ่ (กลับตัวจากการย่อ), "against" = สวน
            e = self.ema.update(c)
            up = c > e
            if self.cfg.get("trend_mode", "with") == "against":
                up = not up
            if not self.ema.ready:
                lv = sv = None
            elif up:
                sv = None
            else:
                lv = None
        out["long"] = self._spec(self.long, lv, +1)
        out["short"] = self._spec(self.short, sv, -1)
        return out

    def notify_filled(self, side: str):
        (self.long if side == "long" else self.short).reset()

    @staticmethod
    def _spec(eng: _Engine, lv, sign: int) -> OrderSpec | None:
        if lv is None:
            return None
        entry, sl, tp1, tp2 = (sign * x for x in lv)
        return OrderSpec(
            side="long" if sign > 0 else "short",
            setup_id=eng.setup_id,
            entry=entry, sl=sl, tp1=tp1, tp2=tp2,
            a=sign * eng.a, b=sign * eng.b,
        )

    def replay(self, bars) -> dict[str, OrderSpec | None]:
        """warm-up ด้วยแท่งย้อนหลัง (ts,o,h,l,c) คืน spec ล่าสุดที่ยังรออยู่
        (engine reset เองเมื่อราคาแตะ entry จึงไม่ต้องจำลอง fill)"""
        specs: dict[str, OrderSpec | None] = {"long": None, "short": None}
        for ts, o, h, l, c in bars:
            specs = self.on_bar(ts, o, h, l, c)
        return specs
