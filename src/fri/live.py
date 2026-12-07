"""Bot forward-test บน OKX Demo — ใช้ Strategy ตัวเดียวกับ backtest

python -m fri.live            # เทรดบน demo (ต้องมี .env)
python -m fri.live --dry-run  # ใช้ข้อมูล public อย่างเดียว พิมพ์ออเดอร์ที่จะวาง ไม่ส่งจริง

วงจรต่อรอบ (ทุก poll_seconds):
1. sync: ตรวจว่า entry fill แล้วหรือยัง → วาง TP1/TP2 (SL ผูกมากับ entry แล้ว)
   TP1 fill → ยกเลิก SL เดิม วาง SL ใหม่ที่ breakeven / position หาย → ยกเลิกออเดอร์ค้าง
2. ถ้ามีแท่งใหม่ปิด → strategy.on_bar → ปรับ limit order ที่รอให้ตรงกับ spec ล่าสุด
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import ccxt
import pandas as pd

from .config import ROOT, load_config
from .journal import Journal
from .risk import DailyLossGuard, position_size
from .strategy import OrderSpec, Strategy

OPEN_SIDE = {"long": "buy", "short": "sell"}
CLOSE_SIDE = {"long": "sell", "short": "buy"}


class LiveBot:
    def __init__(self, cfg: dict, dry_run: bool = False):
        self.cfg = cfg
        self.dry = dry_run
        lc = cfg["live"]
        self.state_path = ROOT / lc["state_file"]
        self.journal = Journal(ROOT / lc["journal_db"])
        self.strategy = Strategy(cfg["strategy"])
        self.guard = DailyLossGuard(cfg["risk"]["daily_loss_pct"])
        if dry_run:
            self.broker = None
            self.public = ccxt.okx({"enableRateLimit": True})
        else:
            from .broker_okx import OkxBroker
            self.broker = OkxBroker(cfg["symbol"], lc["margin_mode"], cfg["risk"]["max_leverage"])
            self.broker.setup_account()
        self.state = self._load_state()

    # ---------- state ----------
    def _load_state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"last_bar_ts": None, "pending": {"long": None, "short": None}, "position": None}

    def _save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, indent=2, default=str), encoding="utf-8")

    # ---------- data ----------
    def _closed_candles(self, limit: int):
        if self.broker:
            return self.broker.closed_candles(self.cfg["timeframe"], limit)
        ex = self.public
        rows = ex.fetch_ohlcv(self.cfg["symbol"], self.cfg["timeframe"], limit=limit)
        tf_ms = ex.parse_timeframe(self.cfg["timeframe"]) * 1000
        return [r for r in rows if r[0] + tf_ms <= ex.milliseconds()]

    @staticmethod
    def _bar(r):
        return pd.Timestamp(r[0], unit="ms", tz="UTC"), r[1], r[2], r[3], r[4]

    def warmup(self):
        rows = self._closed_candles(self.cfg["live"]["warmup_bars"])
        specs = self.strategy.replay(self._bar(r) for r in rows)
        self.state["last_bar_ts"] = rows[-1][0]
        self.journal.log("warmup", bars=len(rows), last=self._bar(rows[-1])[0],
                         specs={k: v and v.to_dict() for k, v in specs.items()})
        self._reconcile_pending(specs)
        self._save()

    # ---------- main loop ----------
    def run(self):
        self.warmup()
        poll = self.cfg["live"]["poll_seconds"]
        while True:
            try:
                if not self.dry:
                    self.sync()
                self.on_new_bars()
                self._save()
            except ccxt.NetworkError as e:
                self.journal.log("network_error", err=str(e))
            except ccxt.BaseError as e:
                self.journal.log("exchange_error", err=str(e))
            time.sleep(poll)

    def on_new_bars(self):
        rows = [r for r in self._closed_candles(50) if r[0] > (self.state["last_bar_ts"] or 0)]
        if not rows:
            return
        specs = None
        for r in rows:
            specs = self.strategy.on_bar(*self._bar(r))
            self.state["last_bar_ts"] = r[0]
        self.journal.log("bar", ts=self._bar(rows[-1])[0], close=rows[-1][4],
                         specs={k: v and v.to_dict() for k, v in specs.items()})
        self._reconcile_pending(specs)

    # ---------- orders ----------
    def _reconcile_pending(self, specs: dict[str, OrderSpec | None]):
        if self.state["position"]:
            return
        for side in ("long", "short"):
            want, have = specs.get(side), self.state["pending"][side]
            if have and (want is None or not _same(want, have["spec"])):
                self._cancel_pending(side, "spec changed" if want else "setup ended")
                have = None
            if want and not have:
                self._place_pending(want)

    def _place_pending(self, sp: OrderSpec):
        equity = self.broker.equity_usdt() if self.broker else self.cfg["backtest"]["initial_equity"]
        if not self.guard.allowed(pd.Timestamp.now(tz="UTC").date(), equity):
            self.journal.log("daily_loss_halt", equity=equity)
            return
        qty = position_size(equity, sp.entry, sp.sl, self.cfg["risk"])
        if qty <= 0:
            self.journal.log("skip_size_zero", spec=sp.to_dict(), equity=equity)
            return
        if self.dry:
            self.journal.log("DRY_place", spec=sp.to_dict(), qty_btc=qty)
            self.state["pending"][sp.side] = {"order_id": "dry", "spec": sp.to_dict(), "contracts": qty}
            return
        n = self.broker.btc_to_contracts(qty)
        o = self.broker.limit(OPEN_SIDE[sp.side], n, sp.entry, attach_sl=sp.sl)
        self.state["pending"][sp.side] = {"order_id": o["id"], "spec": sp.to_dict(), "contracts": n}
        self.journal.log("place_entry", id=o["id"], contracts=n, spec=sp.to_dict(), equity=equity)

    def _cancel_pending(self, side: str, reason: str):
        p = self.state["pending"][side]
        if not p:
            return
        if not self.dry:
            self.broker.cancel(p["order_id"])
            o = self.broker.fetch(p["order_id"])
            if float(o.get("filled") or 0) > 0:
                # fill บางส่วนก่อนยกเลิก → ถือเป็น position
                self._open_position(side, p, float(o["filled"]), float(o.get("average") or p["spec"]["entry"]))
                return
        self.journal.log("cancel_entry", side=side, reason=reason, id=p["order_id"])
        self.state["pending"][side] = None

    def _open_position(self, side: str, p: dict, filled: float, avg: float):
        sp = p["spec"]
        self.state["pending"][side] = None
        other = "short" if side == "long" else "long"
        if self.state["pending"][other]:
            self._cancel_pending(other, "other side filled")
        b = self.broker
        half = float(b.ex.amount_to_precision(b.symbol, filled * self.cfg["strategy"]["tp1_close_frac"]))
        rest = float(b.ex.amount_to_precision(b.symbol, filled - half))
        tp1 = b.limit(CLOSE_SIDE[side], half, sp["tp1"], reduce_only=True) if half > 0 else None
        tp2 = b.limit(CLOSE_SIDE[side], rest, sp["tp2"], reduce_only=True)
        self.state["position"] = {
            "side": side, "spec": sp, "contracts": filled, "entry_px": avg,
            "tp1_id": tp1 and tp1["id"], "tp2_id": tp2["id"], "be_sl_id": None,
            "tp1_done": tp1 is None, "opened": str(pd.Timestamp.now(tz="UTC")),
        }
        self.strategy.notify_filled(side)
        self.journal.log("filled", side=side, contracts=filled, avg=avg, spec=sp)

    def sync(self):
        b = self.broker
        for side in ("long", "short"):
            p = self.state["pending"][side]
            if not p or self.state["position"]:
                continue
            o = b.fetch(p["order_id"])
            if o["status"] == "closed":
                self._open_position(side, p, float(o["filled"]), float(o.get("average") or p["spec"]["entry"]))
            elif o["status"] in ("canceled", "rejected", "expired"):
                if float(o.get("filled") or 0) > 0:
                    self._open_position(side, p, float(o["filled"]), float(o.get("average") or 0))
                else:
                    self.journal.log("entry_gone", side=side, status=o["status"])
                    self.state["pending"][side] = None

        pos = self.state["position"]
        if not pos:
            return
        if b.position_contracts() == 0:
            b.cancel_all()
            self.journal.log("position_closed", side=pos["side"], tp1_done=pos["tp1_done"],
                             equity=b.equity_usdt())
            self.state["position"] = None
            return
        if not pos["tp1_done"] and b.fetch(pos["tp1_id"])["status"] == "closed":
            # TP1 แล้ว → ยกเลิก SL ทั้งหมด (รวมตัวที่ผูกมากับ entry) วาง SL ใหม่ที่ทุน
            for o in b.ex.fetch_open_orders(b.symbol, params={"trigger": True}):
                b.cancel(o["id"], algo=True)
            remaining = abs(b.position_contracts())
            sl = b.stop_market(CLOSE_SIDE[pos["side"]], remaining, pos["entry_px"])
            pos.update(tp1_done=True, be_sl_id=sl["id"])
            self.journal.log("tp1_move_sl_be", remaining=remaining, sl=pos["entry_px"])


def _same(a: OrderSpec, b: dict, tol: float = 1e-6) -> bool:
    return a.setup_id == b["setup_id"] and abs(a.entry - b["entry"]) <= tol * a.entry \
        and abs(a.sl - b["sl"]) <= tol * a.entry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--once", action="store_true", help="warm-up + ประมวลผลรอบเดียวแล้วออก")
    args = ap.parse_args()
    cfg = load_config()
    if args.dry_run:
        # dry-run แยก state/journal จากของจริง
        cfg["live"]["state_file"] = "state/dry_state.json"
        cfg["live"]["journal_db"] = "state/dry_journal.db"
    bot = LiveBot(cfg, dry_run=args.dry_run)
    if args.once:
        bot.warmup()
        if not args.dry_run:
            bot.sync()
        bot._save()
        return
    bot.run()


if __name__ == "__main__":
    main()
