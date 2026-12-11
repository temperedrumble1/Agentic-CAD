"""CLI del broker para agentes sin MCP (Codex, Gemini, scripts). La sesion es OBLIGATORIA (--session o SW_SESSION).
Ejemplos:
  python swq.py sessions
  python swq.py --agent codex-1 open dinamica-codex --project dinamica --sandbox "C:\\Proyecto\\cad\\sandbox_codex"
  python swq.py --agent codex-1 --session dinamica-codex --project dinamica submit documents.status --wait 30
  python swq.py --agent codex-1 --session dinamica-codex lease @cad/R3/x.SLDPRT --ttl 900
  python swq.py queue | audit | status JOB | release PATH | recover | retire NOMBRE
"""
import argparse
import json
import sys
import uuid
from client import BrokerClient


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent"); ap.add_argument("--session"); ap.add_argument("--project")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit"); s.add_argument("operation"); s.add_argument("arguments", nargs="?", default="{}")
    s.add_argument("--priority", type=int, default=5); s.add_argument("--timeout", type=float)
    s.add_argument("--id"); s.add_argument("--wait", type=float, default=0); s.add_argument("--lock", action="append", default=[])
    for n in ("status", "result", "cancel"):
        sub.add_parser(n).add_argument("job_id")
    l = sub.add_parser("lease"); l.add_argument("paths", nargs="+"); l.add_argument("--ttl", type=float)
    sub.add_parser("release").add_argument("paths", nargs="+")
    op = sub.add_parser("open"); op.add_argument("name"); op.add_argument("--sandbox", required=True)
    op.add_argument("--mode", choices=("launch", "attach"), default="launch"); op.add_argument("--sw-pid", type=int)
    sub.add_parser("retire").add_argument("name")
    for n in ("queue", "audit", "recover", "health", "leases", "sessions"):
        sub.add_parser(n)
    o = ap.parse_args(argv)
    c = BrokerClient(o.agent, session=o.session, project=o.project)
    if o.cmd == "submit":
        r = c.submit(o.operation, json.loads(o.arguments), priority=o.priority, timeout_s=o.timeout,
                     lock_paths=o.lock, operation_id=o.id or ("j" + uuid.uuid4().hex))
        if o.wait:
            r = c.wait(r["job_id"], o.wait)
    elif o.cmd in ("status", "result"):
        r = c.get(o.job_id)
    elif o.cmd == "cancel":
        r = c.cancel(o.job_id)
    elif o.cmd == "lease":
        r = c.lease(o.paths, o.ttl)
    elif o.cmd == "release":
        r = c.release(o.paths)
    elif o.cmd == "open":
        if not o.project:
            ap.error("open necesita --project")
        r = c.open_session(o.name, o.project, o.sandbox, o.mode, o.sw_pid)
    elif o.cmd == "retire":
        r = c.retire(o.name)
    elif o.cmd == "queue":
        r = c.queue(o.session)
    else:
        r = getattr(c, o.cmd)()
    print(json.dumps(r, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
