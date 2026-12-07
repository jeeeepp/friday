import json
import sqlite3
import time
from pathlib import Path


class Journal:
    """บันทึกทุก event ของ bot ลง SQLite ไว้เทียบกับ backtest"""

    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS events (ts REAL, kind TEXT, data TEXT)")
        self.db.commit()

    def log(self, kind: str, **data):
        line = json.dumps(data, default=str, ensure_ascii=False)
        self.db.execute("INSERT INTO events VALUES (?, ?, ?)", (time.time(), kind, line))
        self.db.commit()
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {kind} {line}")
