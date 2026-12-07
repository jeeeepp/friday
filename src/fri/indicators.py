import math


class WilderRSI:
    """RSI แบบ incremental (Wilder smoothing) ป้อนราคาปิดทีละแท่ง"""

    def __init__(self, length: int = 14):
        self.n = length
        self.prev = None
        self.count = 0
        self.avg_gain = 0.0
        self.avg_loss = 0.0

    def update(self, close: float) -> float:
        if self.prev is None:
            self.prev = close
            return math.nan
        ch = close - self.prev
        self.prev = close
        gain, loss = max(ch, 0.0), max(-ch, 0.0)
        self.count += 1
        if self.count <= self.n:
            # ช่วงแรกใช้ค่าเฉลี่ยธรรมดา
            self.avg_gain += gain / self.n
            self.avg_loss += loss / self.n
            if self.count < self.n:
                return math.nan
        else:
            self.avg_gain = (self.avg_gain * (self.n - 1) + gain) / self.n
            self.avg_loss = (self.avg_loss * (self.n - 1) + loss) / self.n
        if self.avg_loss == 0:
            return 100.0 if self.avg_gain > 0 else 50.0
        rs = self.avg_gain / self.avg_loss
        return 100.0 - 100.0 / (1.0 + rs)


def pivot_low_at(lows: list[float], n: int) -> int | None:
    """คืน index ของ pivot low ที่เพิ่งยืนยันที่แท่งล่าสุด (คือแท่ง t-n) หรือ None"""
    t = len(lows) - 1
    i = t - n
    if i - n < 0:
        return None
    v = lows[i]
    if v < min(lows[i - n:i]) and v <= min(lows[i + 1:t + 1]):
        return i
    return None


def pivot_high_at(highs: list[float], n: int) -> int | None:
    t = len(highs) - 1
    i = t - n
    if i - n < 0:
        return None
    v = highs[i]
    if v > max(highs[i - n:i]) and v >= max(highs[i + 1:t + 1]):
        return i
    return None
