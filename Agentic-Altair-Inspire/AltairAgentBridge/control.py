from AltairAgentBridge.safety.guards import forbid_global_input
try:
    forbid_global_input()
except Exception:
    pass

"""File-based shared control plane between dashboard, agent loop and recovery.

Single source of truth is ``runs/agent_state.json`` so that the dashboard
(host python) and the agent loop (any python) agree on PAUSE / TAKEOVER /
RETURN / STOP.  Writes are atomic via os.replace.
"""
import json
import os
import time

from .config import RUNS

STATE_FILE = os.path.join(RUNS, "agent_state.json")

VALID = {"IDLE", "AGENT_RUNNING", "AGENT_PAUSED", "USER_CONTROL",
         "AGENT_RESUMING", "AGENT_STOPPED", "ERROR"}


def _default():
    return {"status": "IDLE", "reason": "init", "pid": None,
            "run_id": None, "ts": time.time(), "iterations": 0, "detail": {}}


def read():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("status") not in VALID:
            d["status"] = "IDLE"
        return d
    except Exception:
        return _default()


def write(d):
    d = dict(d)
    d["ts"] = time.time()
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, default=str)
    os.replace(tmp, STATE_FILE)
    return d


def set_status(status, reason="", **detail):
    if status not in VALID:
        raise ValueError("invalid status: %s" % status)
    d = read()
    d["status"] = status
    d["reason"] = reason
    d.setdefault("detail", {})
    if detail:
        d["detail"].update(detail)
    return write(d)


def bump(run_id=None):
    d = read()
    d["iterations"] = int(d.get("iterations", 0)) + 1
    if run_id is not None:
        d["run_id"] = run_id
    return write(d)


def is_stopped():
    return read().get("status") == "AGENT_STOPPED"


def is_blocked():
    return read().get("status") in ("AGENT_PAUSED", "USER_CONTROL")
