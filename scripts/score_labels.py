"""ให้คะแนนป้าย take/skip เทียบกับผลจริง
python scripts/score_labels.py labels.csv results/label_<inst>_key.csv
"""
import math
import sys

import pandas as pd

lab = pd.read_csv(sys.argv[1])
key = pd.read_csv(sys.argv[2])
d = key.merge(lab, on="id")
print(f"ติดป้ายแล้ว {len(d)}/{len(key)} ไม้")
for name, g in d.groupby("label"):
    t = g.R.mean() / (g.R.std(ddof=1) / math.sqrt(len(g))) if len(g) > 1 else float("nan")
    print(f"  {name:<5} n={len(g):<4} avg R {g.R.mean():+.3f}  win {(g.R > 0).mean() * 100:.1f}%  t {t:.2f}")
print(f"  baseline (ทุกไม้) avg R {key.R.mean():+.3f}")
