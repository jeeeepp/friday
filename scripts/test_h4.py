import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pandas as pd
from test_filters import go

if __name__ == "__main__":
    with ProcessPoolExecutor() as p:
        res = dict(p.map(go, ["BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"]))
    rows = []
    for inst, t in res.items():
        t["period"] = pd.to_datetime(t.entry_time).dt.year.map(lambda y: "2020-22" if y <= 2022 else ("2023-24" if y <= 2024 else "2025-26"))
        for th in [-1, 0, 0.01, 0.02, 0.03]:
            for per, g in t.groupby("period"):
                s = g[g.h4_dir > th] if th > -1 else g
                rows.append((inst[:3], "all" if th == -1 else f"h4_dir>{th}", per, len(s), round(s.R.mean(), 3)))
    d = pd.DataFrame(rows, columns=["inst", "filter", "period", "n", "avgR"])
    print(d.pivot_table(index=["inst", "filter"], columns="period", values=["avgR", "n"]).to_string())
