"""Run cycle example."""
import os, time, json
from pathlib import Path

def converge_cycle(client, runs_dir):
    rd = Path(runs_dir); rd.mkdir(parents=True, exist_ok=True)
    run = rd / f"run_{int(time.time())}"
    run.mkdir(exist_ok=True)
    # example: create block, get mass
    res = client.exec("m=inspire.newModel(); b=m.createSolidBlock(5,5,5); result=float(m.getMass())")
    (run/"result.json").write_text(json.dumps(res, indent=2))
    return {"ok":True,"run":str(run),"res":res}
