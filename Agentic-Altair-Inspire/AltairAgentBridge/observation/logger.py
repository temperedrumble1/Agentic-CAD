"""Observation utilities."""
import os, json, time
from pathlib import Path

class Logger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
    def log(self, evt):
        evt.setdefault("ts", time.time())
        evt.setdefault("iso", time.strftime("%Y-%m-%dT%H:%M:%S"))
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(evt, default=str) + "\n")
