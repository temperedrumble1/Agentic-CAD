"""Cliente HTTP minimo del broker (biblioteca estandar).
Identidad: SW_AGENT_ID (agente), SW_SESSION (nombre de la instancia de SolidWorks, OBLIGATORIO para trabajos),
SW_PROJECT (proyecto; el broker rechaza trabajos de otro proyecto en esa sesion)."""
import json
import os
import urllib.request
import urllib.error
from pathlib import Path


def default_state():
    return Path(os.environ.get("SW_BROKER_STATE", Path(os.environ.get("LOCALAPPDATA", ".")) / "Phase0SolidWorks" / "broker"))


class BrokerClient:
    def __init__(self, agent=None, base=None, token=None, session=None, project=None):
        st = default_state()
        self.agent = agent or os.environ.get("SW_AGENT_ID") or "anon-%d" % os.getpid()
        self.session = session or os.environ.get("SW_SESSION")
        self.project = project or os.environ.get("SW_PROJECT")
        port = (st / "port.txt").read_text().strip() if (st / "port.txt").exists() else "8765"
        self.base = base or os.environ.get("SW_BROKER_URL") or "http://127.0.0.1:%s" % port
        self.token = token or os.environ.get("SW_BROKER_TOKEN") or (st / "token.txt").read_text().strip()

    def _req(self, method, path, body=None, timeout=60):
        data = None if body is None else json.dumps(body).encode()
        r = urllib.request.Request(self.base + path, data=data, method=method,
                                   headers={"X-SW-Token": self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise ValueError(json.loads(e.read() or b"{}").get("error", str(e)))

    def _need_session(self, session):
        s = session or self.session
        if not s:
            raise ValueError("Falta la sesion: defina SW_SESSION o use sw_session_use / --session. Vea sw_session_list.")
        return s

    def submit(self, operation, arguments=None, session=None, **kw):
        body = dict(kw, agent=self.agent, operation=operation, arguments=arguments or {},
                    session=self._need_session(session), project=kw.get("project") or self.project)
        return self._req("POST", "/v1/jobs", body)

    def get(self, job_id): return self._req("GET", "/v1/jobs/" + job_id)
    def wait(self, job_id, timeout=30): return self._req("GET", "/v1/jobs/%s/wait?timeout=%s" % (job_id, timeout), timeout=timeout + 10)
    def cancel(self, job_id): return self._req("POST", "/v1/jobs/%s/cancel" % job_id, {"agent": self.agent})
    def queue(self, session=None): return self._req("GET", "/v1/queue" + ("?session=" + session if session else ""))
    def leases(self): return self._req("GET", "/v1/leases")
    def lease(self, paths, ttl_s=None, session=None):
        return self._req("POST", "/v1/leases", {"agent": self.agent, "paths": paths, "ttl_s": ttl_s, "session": self._need_session(session)})
    def release(self, paths): return self._req("DELETE", "/v1/leases", {"agent": self.agent, "paths": paths})
    def audit(self): return self._req("GET", "/v1/audit")
    def health(self): return self._req("GET", "/health")
    def sessions(self): return self._req("GET", "/v1/sessions")
    def open_session(self, name, project, sandbox, mode="launch", sw_pid=None):
        return self._req("POST", "/v1/sessions", {"name": name, "agent": self.agent, "project": project, "sandbox": sandbox,
                                                  "mode": mode, "sw_pid": sw_pid}, timeout=400)
    def retire(self, name): return self._req("POST", "/v1/sessions/%s/retire" % name, {"agent": self.agent})
    def recover(self, session=None): return self._req("POST", "/v1/sessions/%s/recover" % self._need_session(session), {"agent": self.agent})
