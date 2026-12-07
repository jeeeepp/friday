"""สร้างหน้า HTML ให้ติดป้าย take/skip บน setup ที่ bot เจอ "โดยไม่เห็นอนาคต" (ตัด hindsight bias)

python scripts/make_label_page.py [--inst BTC-USDT-SWAP] [--n 150] [--start 2021-01-01 --end 2025-01-01]
→ results/label_<inst>.html  (เปิดในเบราว์เซอร์, กด T = take, S = skip, ←/→ เลื่อน, Export CSV)
→ results/label_<inst>_key.csv (ผลจริงของแต่ละไม้ — อย่าเปิดก่อนติดป้ายเสร็จ)
จากนั้น: python scripts/score_labels.py results/labels.csv results/label_<inst>_key.csv
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from fri.backtest import run_backtest
from fri.config import ROOT, load_config
from fri.data import load_local

LOOKBACK = 240  # จำนวนแท่งก่อนจุดเข้า

HTML = """<!doctype html><html lang="th"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Setup Labeler</title>
<script src="https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<style>
:root{--bg:#fff;--fg:#1a1a1a;--mut:#666;--line:#ddd;--take:#1a7f37;--skip:#b42318}
@media (prefers-color-scheme:dark){:root{--bg:#121212;--fg:#eee;--mut:#999;--line:#333}}
body{margin:0;background:var(--bg);color:var(--fg);font:14px system-ui,sans-serif}
header{display:flex;gap:12px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--line);flex-wrap:wrap}
#chart{height:calc(100vh - 120px);min-height:320px}
button{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid var(--line);background:transparent;color:var(--fg);cursor:pointer}
.take{border-color:var(--take);color:var(--take)}.skip{border-color:var(--skip);color:var(--skip)}
.mut{color:var(--mut)} #lab{font-weight:600}
footer{padding:6px 16px;color:var(--mut);font-size:12px}
</style></head><body>
<header><b id="pos"></b><span class="mut" id="info"></span><span id="lab"></span>
<span style="flex:1"></span>
<button onclick="go(-1)">← ก่อนหน้า</button>
<button class="skip" onclick="mark('skip')">S · Skip</button>
<button class="take" onclick="mark('take')">T · Take</button>
<button onclick="go(1)">ถัดไป →</button>
<button onclick="exportCsv()">Export CSV</button></header>
<div id="chart"></div>
<footer>แท่งสุดท้ายคือแท่งก่อนราคาลงมาแตะ entry · เส้น: A, B, Entry, SL, TP · ไม่แสดงวันที่เพื่อลดการจำได้ · ป้ายเก็บในเบราว์เซอร์นี้</footer>
<script>
const S = __DATA__;
const KEY = "labels___INST__";
let labels = {}; try { labels = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) {}
let i = 0;
const dark = matchMedia("(prefers-color-scheme: dark)").matches;
const chart = LightweightCharts.createChart(document.getElementById("chart"), {
  autoSize: true, layout: { background: { color: "transparent" }, textColor: dark ? "#ccc" : "#333" },
  grid: { vertLines: { visible: false }, horzLines: { color: dark ? "#222" : "#eee" } },
  timeScale: { visible: false }, rightPriceScale: { borderVisible: false } });
const series = chart.addCandlestickSeries();
let lines = [];
function save() { try { localStorage.setItem(KEY, JSON.stringify(labels)); } catch (e) {} }
function render() {
  const s = S[i];
  series.setData(s.bars.map((b, k) => ({ time: k + 1, open: b[0], high: b[1], low: b[2], close: b[3] })));
  lines.forEach(l => series.removePriceLine(l)); lines = [];
  [["A", s.a, "#888"], ["B", s.b, "#888"], ["Entry", s.entry, "#2563eb"], ["SL", s.sl, "#b42318"], ["TP", s.tp, "#1a7f37"]]
    .forEach(([t, p, c]) => lines.push(series.createPriceLine({ price: p, color: c, lineWidth: 1, lineStyle: 2, title: t })));
  chart.timeScale().fitContent();
  document.getElementById("pos").textContent = `${i + 1} / ${S.length}`;
  document.getElementById("info").textContent = `${s.side.toUpperCase()} · RR ${s.rr.toFixed(2)} · leg ${(s.leg_pct * 100).toFixed(2)}%`;
  const l = labels[s.id]; const el = document.getElementById("lab");
  el.textContent = l ? l.toUpperCase() : "ยังไม่ติดป้าย"; el.style.color = l === "take" ? "var(--take)" : l === "skip" ? "var(--skip)" : "var(--mut)";
}
function go(d) { i = Math.max(0, Math.min(S.length - 1, i + d)); render(); }
function mark(v) { labels[S[i].id] = v; save(); if (i < S.length - 1) i++; render(); }
function exportCsv() {
  const rows = ["id,label"].concat(S.filter(s => labels[s.id]).map(s => `${s.id},${labels[s.id]}`));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.join("\\n")], { type: "text/csv" }));
  a.download = "labels.csv"; a.click();
}
addEventListener("keydown", e => { if (e.key === "t") mark("take"); else if (e.key === "s") mark("skip");
  else if (e.key === "ArrowLeft") go(-1); else if (e.key === "ArrowRight") go(1); });
const first = S.findIndex(s => !labels[s.id]); i = first < 0 ? 0 : first; render();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inst", default="BTC-USDT-SWAP")
    ap.add_argument("--n", type=int, default=150)
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end", default="2025-01-01")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    cfg = load_config()
    df = load_local(args.inst, cfg["timeframe"])
    df = df[(df.index >= pd.Timestamp(args.start, tz="UTC") - pd.Timedelta(days=30)) &
            (df.index < pd.Timestamp(args.end, tz="UTC"))]
    trades, _ = run_backtest(df, cfg)
    trades["entry_time"] = pd.to_datetime(trades.entry_time)
    trades = trades[trades.entry_time >= pd.Timestamp(args.start, tz="UTC")]
    sample = trades.sample(min(args.n, len(trades)), random_state=args.seed).reset_index(drop=True)
    sample["id"] = [f"s{k:03d}" for k in range(len(sample))]

    pos = {ts: k for k, ts in enumerate(df.index)}
    items = []
    for r in sample.itertuples():
        k = pos[r.entry_time]
        bars = df.iloc[max(0, k - LOOKBACK):k][["open", "high", "low", "close"]].round(2).values.tolist()
        items.append({"id": r.id, "side": r.side, "a": r.a, "b": r.b, "entry": r.entry, "sl": r.sl, "tp": r.tp2,
                      "rr": abs(r.tp2 - r.entry) / abs(r.entry - r.sl), "leg_pct": abs(r.b - r.a) / abs(r.a),
                      "bars": bars})
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    page = out / f"label_{args.inst}.html"
    page.write_text(HTML.replace("__DATA__", json.dumps(items)).replace("__INST__", args.inst), encoding="utf-8")
    sample[["id", "side", "entry_time", "entry", "sl", "tp2", "R", "gross_R", "exit_reason"]].to_csv(
        out / f"label_{args.inst}_key.csv", index=False)
    print(f"{len(items)} setups → {page}")
    print(f"ค่าเฉลี่ยของทุกไม้ในตัวอย่าง (baseline): {sample.R.mean():.3f}R")


if __name__ == "__main__":
    main()
