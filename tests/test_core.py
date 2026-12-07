import math

import pandas as pd
import pytest

from fri.backtest import run_backtest
from fri.config import load_config
from fri.indicators import WilderRSI, pivot_high_at, pivot_low_at
from fri.risk import DailyLossGuard, position_size
from fri.strategy import Strategy

CFG = load_config()


# ---------- indicators ----------
def test_rsi_extremes():
    r = WilderRSI(14)
    vals = [r.update(100 + i) for i in range(30)]
    assert math.isnan(vals[13]) and vals[14] == 100.0
    r = WilderRSI(14)
    vals = [r.update(100 - i) for i in range(30)]
    assert vals[-1] == pytest.approx(0.0)


def test_pivot_confirmed_only_after_n_bars():
    lows = [5, 4, 3, 1, 3, 4]          # pivot ที่ idx 3, n=2 → ยืนยันที่ idx 5
    assert pivot_low_at(lows[:5], 2) is None
    assert pivot_low_at(lows, 2) == 3
    highs = [1, 2, 3, 9, 3, 2]
    assert pivot_high_at(highs, 2) == 3


# ---------- risk ----------
def test_position_size_risk_and_leverage_cap():
    r = CFG["risk"]
    qty = position_size(10_000, 50_000, 49_000, r)           # เสี่ยง 100$ / 1000$ = 0.1 BTC
    assert qty == pytest.approx(0.1)
    qty = position_size(10_000, 50_000, 49_990, r)           # SL แคบมาก → ติด max_leverage 3x
    assert qty * 50_000 <= 10_000 * r["max_leverage"] + 1e-6
    assert position_size(5, 50_000, 49_000, r) == 0.0       # เล็กกว่าขั้นต่ำ


def test_daily_guard():
    g = DailyLossGuard(0.03)
    assert g.allowed("d1", 1000)
    assert not g.allowed("d1", 969)
    assert g.allowed("d2", 969)


# ---------- synthetic bullish setup ----------
def _bars_from_closes(closes, wick=0.2):
    ts = pd.date_range("2024-01-01", periods=len(closes), freq="1h", tz="UTC")
    rows, prev = [], closes[0]
    for c in closes:
        o = prev
        rows.append((o, max(o, c) + wick, min(o, c) - wick, c))
        prev = c
    return pd.DataFrame(rows, index=ts, columns=["open", "high", "low", "close"])


def bullish_path():
    p = [140 - 0.8 * i for i in range(26)]            # warm-up RSI: ไหลลงเบาๆ ถึง 120
    p += [120 - 2 * i for i in range(1, 11)]          # ดิ่งแรง → L1 ~100 (RSI ต่ำมาก)
    p += [100 + 1.5 * i for i in range(1, 7)]         # เด้ง → lower high ~109
    p += [109 - 0.9 * i for i in range(1, 12)]        # ไหลลงช้า → L2 ~99.1 (RSI สูงกว่า)
    p += [99.1 + 1.6 * i for i in range(1, 11)]       # rally ทะลุ 109 (CHoCH) → B ~115
    p += [115 - 1.0 * i for i in range(1, 12)]        # ย่อลงผ่าน 61.8 แต่ไม่ถึง SL 78.6
    p += [104 + 1.8 * i for i in range(1, 20)]        # วิ่งขึ้นถึง TP
    return p


def _scfg(**kw):
    c = dict(CFG["strategy"])
    # กำหนดค่าชัดเจน ไม่ผูกกับ config.yaml (ซึ่งอาจถูก tuning เปลี่ยน)
    c.update(pivot_n=2, min_leg_pct=0.001, entry_level=0.618, sl_level=0.786, tp_base="entry",
             tp1_ext=1.0, tp2_ext=1.618, tp1_close_frac=0.5, rsi_len=14, div_min_bars=5,
             div_max_bars=60, choch_window=30, retest_window=48)
    c.update(kw)
    for k in ("trend_ema", "min_leg_atr", "rsi_zone", "div_min_rsi_diff", "max_leg_pct"):
        c.pop(k, None)
    return c


def test_strategy_emits_long_spec_with_fibo_levels():
    df = _bars_from_closes(bullish_path())
    st = Strategy(_scfg())
    specs = []
    for ts, o, h, l, c in df.itertuples():
        sp = st.on_bar(ts, o, h, l, c)["long"]
        if sp:
            specs.append(sp)
    assert specs, "ควรเกิด long setup"
    sp = specs[-1]
    leg = sp.b - sp.a
    assert sp.a == pytest.approx(min(df.low.iloc[45:60]))  # A = low ของ L2
    assert sp.entry == pytest.approx(sp.b - 0.618 * leg)
    assert sp.sl == pytest.approx(sp.b - 0.786 * leg)
    assert sp.tp1 == pytest.approx(sp.entry + leg)
    assert sp.tp2 == pytest.approx(sp.entry + 1.618 * leg)
    assert (sp.tp1 - sp.entry) / (sp.entry - sp.sl) > 5      # RR ~1:6 ตามชีต


def test_short_is_mirror_of_long():
    closes = bullish_path()
    mirrored = [240 - c for c in closes]
    st_l, st_s = Strategy(_scfg()), Strategy(_scfg())
    dl, ds = _bars_from_closes(closes), _bars_from_closes(mirrored)
    ls = ss = None
    for (ts, o, h, l, c), (_, o2, h2, l2, c2) in zip(dl.itertuples(), ds.itertuples()):
        ls = st_l.on_bar(ts, o, h, l, c)["long"] or ls
        ss = st_s.on_bar(ts, o2, h2, l2, c2)["short"] or ss
    assert ls and ss
    assert ss.entry == pytest.approx(240 - ls.entry)
    assert ss.sl == pytest.approx(240 - ls.sl)
    assert ss.tp2 == pytest.approx(240 - ls.tp2)


def test_no_lookahead_specs_unchanged_by_future_bars():
    df = _bars_from_closes(bullish_path())
    full = Strategy(_scfg())
    hist = [full.on_bar(ts, o, h, l, c) for ts, o, h, l, c in df.itertuples()]
    k = 40
    part = Strategy(_scfg())
    hist_k = [part.on_bar(ts, o, h, l, c) for ts, o, h, l, c in df.iloc[:k].itertuples()]
    assert hist_k == hist[:k]


def test_backtest_takes_winning_trade_on_synthetic():
    cfg = dict(CFG)
    cfg["timeframe"] = "1h"
    cfg["strategy"] = _scfg()
    trades, eq = run_backtest(_bars_from_closes(bullish_path()), cfg, initial_equity=10_000)
    assert len(trades) >= 1
    t = trades.iloc[0]
    assert t.side == "long" and t.exit_reason == "TP2"
    assert t.R > 3
    assert eq.iloc[-1] > 10_000


def test_sheet_rules_single_tp_from_b():
    """กฎตามชีท: TP เดียวที่ B + 1.0·leg ไม่มีปิดครึ่ง/เลื่อน BE"""
    cfg = dict(CFG)
    cfg["timeframe"] = "1h"
    cfg["strategy"] = _scfg(sl_level=1.1, tp_base="b", tp2_ext=1.0, tp1_close_frac=0.0)
    trades, _ = run_backtest(_bars_from_closes(bullish_path()), cfg, initial_equity=10_000)
    t = trades.iloc[0]
    leg = t.b - t.a
    assert t.tp2 == pytest.approx(t.b + leg)
    assert t.sl == pytest.approx(t.b - 1.1 * leg)
    assert t.exit_reason == "TP2" and t.R > 2.5
