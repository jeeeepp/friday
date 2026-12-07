import math

import numpy as np
import pandas as pd


def summarize(trades: pd.DataFrame, equity: pd.Series) -> dict:
    out = {"trades": len(trades)}
    if equity.empty:
        return out
    start, end = equity.iloc[0], equity.iloc[-1]
    years = max((equity.index[-1] - equity.index[0]).days / 365.25, 1e-9)
    out["return_pct"] = (end / start - 1) * 100
    out["cagr_pct"] = ((end / start) ** (1 / years) - 1) * 100 if end > 0 else -100.0
    dd = equity / equity.cummax() - 1
    out["max_dd_pct"] = dd.min() * 100
    daily = equity.resample("1D").last().pct_change().dropna()
    out["sharpe"] = (daily.mean() / daily.std() * math.sqrt(365)) if daily.std() > 0 else 0.0
    if len(trades):
        wins, losses = trades[trades.pnl > 0], trades[trades.pnl <= 0]
        out["win_rate_pct"] = len(wins) / len(trades) * 100
        out["avg_R"] = trades.R.mean()
        out["median_R"] = trades.R.median()
        if "gross_R" in trades:
            out["gross_avg_R"] = trades.gross_R.mean()
        gl = -losses.pnl.sum()
        out["profit_factor"] = wins.pnl.sum() / gl if gl > 0 else np.inf
        out["long/short"] = f"{(trades.side == 'long').sum()}/{(trades.side == 'short').sum()}"
        out["exits"] = trades.exit_reason.value_counts().to_dict()
        # t-stat ของค่าเฉลี่ย R (หยาบๆ: >2 ถึงเริ่มน่าเชื่อว่าไม่ใช่ noise)
        out["t_stat_R"] = (trades.R.mean() / (trades.R.std(ddof=1) / math.sqrt(len(trades)))
                           if len(trades) > 1 and trades.R.std(ddof=1) > 0 else 0.0)
    return out


def format_summary(name: str, s: dict) -> str:
    lines = [f"== {name} =="]
    for k, v in s.items():
        lines.append(f"  {k:<14} {v:.2f}" if isinstance(v, float) else f"  {k:<14} {v}")
    return "\n".join(lines)
