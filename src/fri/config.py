from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: str | Path | None = None) -> dict:
    path = Path(path) if path else ROOT / "config.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def tf_hours(timeframe: str) -> float:
    unit, n = timeframe[-1], float(timeframe[:-1])
    return {"m": n / 60, "h": n, "d": n * 24}[unit]
