from AltairAgentBridge.safety.guards import forbid_global_input
try:
    forbid_global_input()
except Exception:
    pass

"""Dashboard: status + shared control plane + live log + snapshot.

State is persisted through ``AltairAgentBridge.control`` (runs/agent_state.json)
so PAUSE / TAKEOVER / RETURN / STOP actually affect the running agent loop.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.responses import JSONResponse

BASE = Path(__file__).parent.parent
sys.path.insert(0, str(BASE))

from AltairAgentBridge import control  # noqa: E402

app = FastAPI(title="Agentic Inspire Agent Dashboard")

RUNS = BASE / "runs"
LOGS = RUNS / "logs"
LOGS.mkdir(parents=True, exist_ok=True)


@app.get("/health")
def health():
    return {"ok": True, "ts": time.time()}


@app.get("/state")
def get_state():
    return control.read()


@app.post("/start")
def start():
    return control.set_status("AGENT_RUNNING", "dashboard start")


@app.post("/pause")
def pause():
    return control.set_status("AGENT_PAUSED", "dashboard pause")


@app.post("/resume")
def resume():
    return control.set_status("AGENT_RESUMING", "dashboard resume")


@app.post("/takeover")
def takeover():
    return control.set_status("USER_CONTROL", "dashboard takeover")


@app.post("/return")
def retctrl():
    return control.set_status("AGENT_RESUMING", "dashboard return")


@app.post("/stop")
def stop():
    return control.set_status("AGENT_STOPPED", "dashboard stop")


@app.post("/estop")
def estop():
    return control.set_status("AGENT_STOPPED", "dashboard estop")


@app.get("/logs")
def logs(n: int = 50):
    p = LOGS / "agent.jsonl"
    if not p.exists():
        return {"lines": []}
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except Exception:
            out.append({"raw": ln})
    return {"lines": out}


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await asyncio.sleep(1.0)
            await websocket.send_text(json.dumps(control.read(), default=str))
    except Exception:
        pass
