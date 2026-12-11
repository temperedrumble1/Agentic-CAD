from AltairAgentBridge.safety.guards import forbid_global_input
try:
    forbid_global_input()
except Exception:
    pass

"""Autonomous agent loop that honors the shared control plane.

The loop reads ``runs/agent_state.json`` every cycle:
  * AGENT_PAUSED / USER_CONTROL  -> no action
  * AGENT_RESUMING               -> transitions back to AGENT_RUNNING
  * AGENT_STOPPED                -> exits
Work units are guarded by a circuit breaker; a string of failures opens the
breaker and the loop keeps running (recovers after the reset window).
"""
import json
import os
import time
import traceback

from ..config import RUNS
from ..observation import Logger
from ..recovery.cb import CircuitBreaker
from ..safety import install_guards, State
from .. import control

AGENT_LOG = os.path.join(RUNS, "logs", "agent.jsonl")


def _default_work():
    """Cheap work unit: ping the in-proc bridge if reachable, else a no-op."""
    try:
        from ..inspire import BridgeClient
        c = BridgeClient(timeout=5)
        return {"work": "bridge_ping", "result": c.ping()}
    except Exception:
        return {"work": "noop", "result": None}


def run(duration_sec=60, interval=5.0, work=None, run_id=None, logger=None):
    install_guards()
    logger = logger or Logger(AGENT_LOG)
    work = work or _default_work
    run_id = run_id or time.strftime("run_%Y%m%d_%H%M%S")
    breaker = CircuitBreaker(fail_max=3, reset_sec=10)
    state = State()
    state.set("AGENT_RUNNING", "loop start")
    control.set_status("AGENT_RUNNING", "loop start", run_id=run_id)
    logger.log({"event": "loop_start", "run_id": run_id,
                "duration_sec": duration_sec, "interval": interval,
                "pid": os.getpid()})
    end = time.time() + float(duration_sec)
    iterations = 0
    errors = 0
    while time.time() < end:
        status = control.read().get("status")
        if status == "AGENT_STOPPED":
            logger.log({"event": "loop_stop_signal"})
            state.set("AGENT_STOPPED", "control")
            break
        if status in ("AGENT_PAUSED", "USER_CONTROL"):
            if state.get() != "USER_CONTROL" or status == "AGENT_PAUSED":
                state.set(status, "control")
            logger.log({"event": "paused", "status": status, "iter": iterations})
            time.sleep(interval)
            continue
        if status == "AGENT_RESUMING":
            state.set("AGENT_RUNNING", "resume")
            control.set_status("AGENT_RUNNING", "resumed")
            logger.log({"event": "resumed", "iter": iterations})
        if not breaker.allow():
            logger.log({"event": "breaker_open", "cb": breaker.state(), "iter": iterations})
            time.sleep(interval)
            continue
        try:
            res = work()
            breaker.success()
            logger.log({"event": "work_ok", "iter": iterations, "res": res})
        except Exception as e:
            breaker.failure()
            errors += 1
            logger.log({"event": "work_err", "iter": iterations,
                        "err": str(e), "cb": breaker.state(),
                        "tb": traceback.format_exc()[-500:]})
        iterations += 1
        control.bump(run_id=run_id)
        time.sleep(interval)
    state.set("AGENT_STOPPED", "done")
    control.set_status("AGENT_STOPPED", "loop end")
    logger.log({"event": "loop_end", "run_id": run_id,
                "iterations": iterations, "errors": errors})
    return {"run_id": run_id, "iterations": iterations, "errors": errors}
