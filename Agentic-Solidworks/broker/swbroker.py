"""Broker local para SolidWorks con SESIONES CON NOMBRE (una sesion = una instancia de SLDWORKS.exe + su puente).

- Cada trabajo DEBE indicar `session` (nombre de la instancia, p. ej. "dinamica-claude"). Sin nombre no se ejecuta nada:
  asi un agente nunca manda trabajo al SolidWorks de otro proyecto. Si la sesion declara `project`, el trabajo que diga
  otro proyecto se rechaza.
- Una cola (carril) por sesion: dentro de una sesion se ejecuta uno a la vez (hilo STA); sesiones distintas corren en paralelo.
- Reservas (leases) de documentos GLOBALES entre sesiones: el mismo archivo no puede estar siendo escrito en dos instancias.
- Prioridad 0..9 con aging, tope por agente, operation_id idempotente, timeouts sin matar SolidWorks, recuperacion
  que reinicia SOLO el proceso puente de esa sesion, auditoria JSONL, API HTTP loopback + token. Solo biblioteca estandar.
"""
import hashlib
import json
import os
import re
import secrets
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ID_RE = re.compile(r"^[a-z0-9_-]{8,100}$")
SESSION_RE = re.compile(r"^[a-z][a-z0-9-]{2,47}$")
TERMINAL = {"succeeded", "failed", "timed_out", "cancelled", "interrupted", "lock_timeout"}


def now():
    return time.time()


def iso(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t if t is not None else now()))


def norm_path(p):
    return str(p).replace("\\", "/").lower().rstrip("/")


def check_session_name(name):
    if not isinstance(name, str) or not SESSION_RE.match(name):
        raise ValueError("Nombre de sesion obligatorio: 3-48 caracteres, minusculas, digitos y '-', empieza con letra "
                         "(recomendado '<proyecto>-<agente>', p. ej. 'dinamica-claude').")
    return name


# ----------------------------------------------------------------------------- backends
class Backend:
    """Ejecuta UNA operacion a la vez. submit() no bloquea; poll() devuelve {'state','result','error'}."""
    def submit(self, operation, operation_id, arguments): raise NotImplementedError
    def poll(self, operation_id): raise NotImplementedError
    def ping(self): raise NotImplementedError


def rpc_pipe(pipe, method, **params):
    """Cliente de la tuberia de Phase0Bridge (mismo protocolo que mcp_server.rpc, pero con nombre de tuberia explicito)."""
    request = (json.dumps({"method": method, **params}, allow_nan=False) + "\n").encode("utf-8")
    deadline = time.monotonic() + 3
    while True:
        try:
            connection = open(pipe, "r+b", buffering=0)
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)
    with connection:
        remaining = memoryview(request)
        while remaining:
            sent = connection.write(remaining)
            if not sent:
                raise OSError("Bridge connection closed during request.")
            remaining = remaining[sent:]
        response = bytearray()
        while not response.endswith(b"\n"):
            chunk = connection.read(65536)
            if not chunk or len(response) > 16 * 1024 * 1024:
                raise OSError("Incomplete or oversized bridge response.")
            response.extend(chunk)
    reply = json.loads(response)
    if not reply["ok"]:
        raise ValueError(reply["error"])
    return reply["data"]


class BridgeBackend(Backend):
    """pipe=None -> tuberia clasica (mcp_server.pipe_name()); si no, la tuberia de la instancia con nombre."""
    def __init__(self, pipe=None, rpc=None):
        if rpc is None:
            if pipe is None:
                import mcp_server
                pipe = r"\\.\pipe\phase0-solidworks-%d" % _win_session()
                rpc = mcp_server.rpc
            else:
                rpc = lambda method, **p: rpc_pipe(pipe if pipe.startswith("\\\\") else r"\\.\pipe" + "\\" + pipe, method, **p)
        self.rpc, self.pipe = rpc, pipe

    def submit(self, operation, operation_id, arguments):
        return self.rpc("submit", operation=operation, operation_id=operation_id, arguments=arguments)

    def poll(self, operation_id):
        status = self.rpc("status", job_id=operation_id)
        if status.get("state") in ("succeeded", "failed", "interrupted"):
            full = self.rpc("result", job_id=operation_id)
            status = dict(status, result=full.get("result"))
        return status

    def ping(self):
        return self.rpc("ping")


def _win_session():
    import ctypes
    from ctypes import wintypes
    s = wintypes.DWORD()
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(s))
    return s.value


# ----------------------------------------------------------------------------- broker
class Lane:
    """Carril de una sesion: su backend, estado y trabajo actual."""
    def __init__(self, name, backend, info):
        self.name, self.backend, self.info = name, backend, info
        self.status = "ok"          # ok | paused | needs_attention | retired
        self.current = None
        self.thread = None


class Broker:
    def __init__(self, backends, state_dir, *, default_timeout_s=300, hard_timeout_s=900,
                 lock_wait_s=120, lease_ttl_s=600, per_agent_cap=20, age_s=30.0,
                 poll_s=0.2, kill_bridge=None, restart_bridge=None):
        """backends: dict nombre->Backend, o un Backend (se registra como sesion 'principal')."""
        self.dir = Path(state_dir)
        (self.dir / "jobs").mkdir(parents=True, exist_ok=True)
        self.audit_path = self.dir / "audit.jsonl"
        self.default_timeout_s, self.hard_timeout_s = default_timeout_s, hard_timeout_s
        self.lock_wait_s, self.lease_ttl_s = lock_wait_s, lease_ttl_s
        self.per_agent_cap, self.age_s, self.poll_s = per_agent_cap, age_s, poll_s
        self.kill_bridge = kill_bridge or _kill_bridge_pid       # f(lane_info) -> None ; nunca SLDWORKS
        self.restart_bridge = restart_bridge                     # f(name, lane_info) -> Backend nuevo o None
        self.cv = threading.Condition()
        self.jobs = {}
        self.leases = {}      # path -> {agent, session, expires, acquired, auto?}
        self.lanes = {}
        self.stop_flag = False
        self.started = False
        if isinstance(backends, Backend):
            backends = {"principal": backends}
        with self.cv:
            for name, be in (backends or {}).items():
                self._add_lane(name, be, {"kind": "attach"})
            self._load()

    # ---- sesiones
    def _add_lane(self, name, backend, info):
        check_session_name(name)
        if name in self.lanes and self.lanes[name].status != "retired":
            raise ValueError("La sesion '%s' ya existe (dueno: %s, proyecto: %s)." % (
                name, self.lanes[name].info.get("owner"), self.lanes[name].info.get("project")))
        info = dict(info, name=name, created_utc=info.get("created_utc") or iso())
        lane = Lane(name, backend, info)
        self.lanes[name] = lane
        self._save_sessions()
        if self.started:
            self._start_lane(lane)
        return lane

    def register_session(self, name, backend, *, project=None, owner=None, kind="attach", **meta):
        with self.cv:
            lane = self._add_lane(name, backend, dict(meta, project=project, owner=owner, kind=kind))
            self._audit("session_register", agent=owner, session=name, project=project, kind=kind)
            self.cv.notify_all()
            return self._lane_view(lane)

    def retire_session(self, name, agent):
        """Saca la sesion de servicio (no cierra SolidWorks). Falla si tiene trabajos pendientes."""
        with self.cv:
            lane = self._lane(name)
            busy = [j for j in self.jobs.values() if j["session"] == name and j["state"] in ("queued", "running")]
            if busy:
                raise RuntimeError("La sesion '%s' tiene %d trabajos pendientes." % (name, len(busy)))
            lane.status = "retired"
            for p in [p for p, l in self.leases.items() if l.get("session") == name]:
                del self.leases[p]
            self._save_sessions()
            self._audit("session_retire", agent=agent, session=name)
            self.cv.notify_all()
            return self._lane_view(lane)

    def sessions(self):
        with self.cv:
            return [self._lane_view(l) for l in self.lanes.values()]

    def _lane(self, name):
        lane = self.lanes.get(name)
        if not lane or lane.status == "retired":
            names = sorted(n for n, l in self.lanes.items() if l.status != "retired")
            raise KeyError("Sesion '%s' no existe. Sesiones activas: %s. Abra una con sw_session_open." % (name, names or "ninguna"))
        return lane

    def _lane_view(self, lane):
        q = sum(1 for j in self.jobs.values() if j["session"] == lane.name and j["state"] == "queued")
        return dict(lane.info, status=lane.status, current=lane.current, queued=q)

    def _save_sessions(self):
        data = {n: dict(l.info, status=l.status) for n, l in self.lanes.items()}
        tmp = self.dir / "sessions.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.dir / "sessions.json")

    # ---- persistencia / auditoria
    def _job_path(self, jid): return self.dir / "jobs" / (jid + ".json")

    def _save(self, job):
        tmp = self._job_path(job["job_id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._job_path(job["job_id"]))

    def _audit(self, event, job=None, **extra):
        rec = {"ts": iso(), "event": event}
        if job:
            rec.update(job_id=job["job_id"], agent=job["agent"], session=job["session"], operation=job["operation"], state=job["state"])
        rec.update({k: v for k, v in extra.items() if v is not None})
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _load(self):
        for p in (self.dir / "jobs").glob("*.json"):
            job = json.loads(p.read_text(encoding="utf-8"))
            job.setdefault("session", "principal")
            self.jobs[job["job_id"]] = job
            if job["state"] == "running":
                self._reconcile(job)
            elif job["state"] == "queued":
                job["queued_t"] = now()

    def _reconcile(self, job):
        lane = self.lanes.get(job["session"])
        try:
            st = lane.backend.poll(job["job_id"]) if lane else {"state": "unknown"}
        except Exception as e:
            st = {"state": "unknown", "error": str(e)}
        if st.get("state") in ("succeeded", "failed"):
            self._finish(job, st["state"], st.get("result"), st.get("error"))
        else:
            self._finish(job, "interrupted", None, "Broker reiniciado con el trabajo en curso; reconcilie con el puente (%s)." % st.get("state"))

    # ---- API publica de trabajos
    def submit(self, agent, operation, arguments, *, session=None, project=None, priority=5, timeout_s=None,
               lock_paths=(), operation_id=None, write=None):
        if not agent:
            raise ValueError("agent requerido")
        check_session_name(session)
        arguments = dict(arguments or {})
        fp = hashlib.sha256(json.dumps([session, operation, arguments], sort_keys=True).encode()).hexdigest()
        jid = operation_id or ("j" + uuid.uuid4().hex)
        if not ID_RE.match(jid):
            raise ValueError("operation_id debe cumplir ^[a-z0-9_-]{8,100}$")
        with self.cv:
            old = self.jobs.get(jid)
            if old:
                if old["fingerprint"] != fp or old["agent"] != agent:
                    raise ValueError("operation_id ya usado con otros argumentos, otra sesion u otro agente")
                return self.view(old)
            lane = self._lane(session)
            sp = lane.info.get("project")
            if project and sp and project != sp:
                raise ValueError("La sesion '%s' es del proyecto '%s', no de '%s'. Use su propia sesion." % (session, sp, project))
            if lane.status == "needs_attention":
                raise RuntimeError("Sesion '%s' en needs_attention; use recover." % session)
            mine = sum(1 for j in self.jobs.values() if j["agent"] == agent and j["state"] in ("queued", "running"))
            if mine >= self.per_agent_cap:
                raise RuntimeError("Tope de %d trabajos activos por agente." % self.per_agent_cap)
            sb = lane.info.get("sandbox")   # el puente recibe rutas relativas a SU sandbox: la reserva usa la ruta absoluta
            paths = {norm_path(os.path.join(sb, arguments[k]) if sb and not os.path.isabs(arguments[k]) else arguments[k])
                     for k in ("path", "model_path", "output_dir", "output_path") if isinstance(arguments.get(k), str)}
            paths |= {norm_path(p) for p in lock_paths}
            job = {"job_id": jid, "agent": agent, "session": session, "operation": operation, "arguments": arguments,
                   "fingerprint": fp, "priority": max(0, min(9, int(priority))), "state": "queued",
                   "timeout_s": float(timeout_s or self.default_timeout_s), "lock_paths": sorted(paths),
                   "write": bool(write) or operation in WRITE_HINT, "queued_utc": iso(), "queued_t": now()}
            self.jobs[jid] = job
            self._save(job)
            self._audit("submit", job, priority=job["priority"], args=_summ(arguments))
            self.cv.notify_all()
            return self.view(job)

    def get(self, jid, with_result=True):
        with self.cv:
            job = self.jobs.get(jid)
            if not job:
                raise KeyError("job_id desconocido")
            return self.view(job, with_result)

    def wait(self, jid, timeout=30):
        end = now() + timeout
        with self.cv:
            if jid not in self.jobs:
                raise KeyError("job_id desconocido")
            while self.jobs[jid]["state"] not in TERMINAL and now() < end:
                self.cv.wait(0.2)
            return self.view(self.jobs[jid])

    def cancel(self, jid, agent):
        with self.cv:
            job = self.jobs[jid]
            if job["agent"] != agent:
                raise PermissionError("solo el dueno puede cancelar")
            if job["state"] == "queued":
                self._finish(job, "cancelled", None, None)
            elif job["state"] == "running":
                job["cancel_requested"] = True
                self._save(job)
            return self.view(job)

    def queue(self, session=None):
        with self.cv:
            q = [self.view(j, False) for j in self.jobs.values()
                 if j["state"] in ("queued", "running") and (session is None or j["session"] == session)]
            return {"sessions": [self._lane_view(l) for l in self.lanes.values() if session in (None, l.name)],
                    "queue": sorted(q, key=lambda j: (j["session"], j["state"] != "running", j["priority"], j["queued_utc"])),
                    "leases": self._leases_view()}

    # ---- reservas de documentos (globales entre sesiones)
    def acquire_lease(self, agent, paths, ttl_s=None, session=None):
        check_session_name(session)
        ttl = float(ttl_s or self.lease_ttl_s)
        with self.cv:
            self._lane(session)
            self._expire_leases()
            ps = [norm_path(p) for p in paths]
            for p in ps:
                l = self.leases.get(p)
                if l and (l["agent"] != agent or l["session"] != session):
                    raise RuntimeError("%s reservado por %s en la sesion %s hasta %s" % (p, l["agent"], l["session"], iso(l["expires"])))
            for p in ps:
                self.leases[p] = {"agent": agent, "session": session, "expires": now() + ttl, "acquired": now()}
            self._audit("lease_acquire", agent=agent, session=session, paths=ps, ttl_s=ttl)
            return self._leases_view()

    def release_lease(self, agent, paths):
        with self.cv:
            for p in (norm_path(x) for x in paths):
                l = self.leases.get(p)
                if l and l["agent"] == agent:
                    del self.leases[p]
            self._audit("lease_release", agent=agent, paths=[norm_path(p) for p in paths])
            self.cv.notify_all()
            return self._leases_view()

    def recover(self, agent, session):
        """Reinicia SOLO el proceso puente de esa sesion. Nunca SolidWorks."""
        with self.cv:
            lane = self._lane(session)
            self._audit("recover_request", agent=agent, session=session)
            self.kill_bridge(lane.info)
            if lane.current:
                self._finish(self.jobs[lane.current], "interrupted", None, "Puente reiniciado por recover (%s)." % agent)
            lane.current = None
            restarted = False
            if self.restart_bridge:
                nb = self.restart_bridge(session, lane.info)
                if nb is not None:
                    lane.backend, restarted = nb, True
            lane.status = "ok"
            self.cv.notify_all()
            return {"session": session, "status": lane.status, "restarted": restarted}

    # ---- internos
    def view(self, job, with_result=True):
        v = {k: v for k, v in job.items() if k not in ("arguments", "fingerprint", "queued_t", "started_t")}
        if not with_result:
            v.pop("result", None)
        return v

    def _leases_view(self):
        return {p: {"agent": l["agent"], "session": l["session"], "expires_utc": iso(l["expires"])} for p, l in self.leases.items()}

    def _expire_leases(self):
        t = now()
        for p in [p for p, l in self.leases.items() if l["expires"] < t]:
            del self.leases[p]

    def _finish(self, job, state, result, error):
        job["state"] = state
        job["finished_utc"] = iso()
        if result is not None:
            job["result"] = result
        if error:
            job["error"] = error
        self._save(job)
        self._audit("finish", job, error=error,
                    duration_s=round(now() - job["started_t"], 3) if "started_t" in job else None)
        lane = self.lanes.get(job["session"])
        if lane and lane.current == job["job_id"]:
            lane.current = None
        self.cv.notify_all()

    def _blocked(self, job):
        """Una escritura espera si el documento esta reservado por otro agente o desde otra sesion (otra instancia)."""
        if not job["write"]:
            return None
        for p in job["lock_paths"]:
            l = self.leases.get(p)
            if l and (l["agent"] != job["agent"] or l["session"] != job["session"]):
                return "%s reservado por %s (sesion %s)" % (p, l["agent"], l["session"])
        return None

    def _pick(self, lane):
        t = now()
        best = None
        for job in self.jobs.values():
            if job["state"] != "queued" or job["session"] != lane.name:
                continue
            waited = t - job["queued_t"]
            why = self._blocked(job)
            if why:
                if waited > self.lock_wait_s:
                    self._finish(job, "lock_timeout", None, "Documento reservado: " + why)
                continue
            key = (job["priority"] - waited / self.age_s, job["queued_t"])
            if best is None or key < best[0]:
                best = (key, job)
        return best[1] if best else None

    def start(self):
        with self.cv:
            self.started = True
            for lane in self.lanes.values():
                self._start_lane(lane)
        return self

    def _start_lane(self, lane):
        if lane.thread is None or not lane.thread.is_alive():
            lane.thread = threading.Thread(target=self._loop, args=(lane,), daemon=True, name="lane-" + lane.name)
            lane.thread.start()

    def stop(self):
        self.stop_flag = True
        with self.cv:
            self.cv.notify_all()
        for lane in list(self.lanes.values()):
            if lane.thread:
                lane.thread.join(5)

    def _loop(self, lane):
        while not self.stop_flag:
            with self.cv:
                if lane.status == "retired":
                    return
                self._expire_leases()
                job = self._pick(lane) if lane.status == "ok" else None
                if not job:
                    self.cv.wait(0.25)
                    continue
                job["state"] = "running"
                job["started_utc"], job["started_t"] = iso(), now()
                lane.current = job["job_id"]
                if job["write"]:
                    for p in job["lock_paths"]:
                        if p not in self.leases:
                            self.leases[p] = {"agent": job["agent"], "session": lane.name, "expires": now() + job["timeout_s"] + 30,
                                              "acquired": now(), "auto": job["job_id"]}
                self._save(job)
                self._audit("start", job)
                lane.info["last_used_utc"] = iso()
            self._run(lane, job)

    def _run(self, lane, job):
        try:
            lane.backend.submit(job["operation"], job["job_id"], job["arguments"])
        except Exception as e:
            with self.cv:
                self._finish(job, "failed", None, "submit al puente fallo: %s" % e)
                self._drop_auto(lane, job)
            return
        deadline = job["started_t"] + job["timeout_s"]
        hard = job["started_t"] + self.hard_timeout_s
        timed_out = False
        while not self.stop_flag:
            try:
                st = lane.backend.poll(job["job_id"])
            except Exception as e:
                st = {"state": "running", "poll_error": str(e)}
            if st.get("state") in ("succeeded", "failed", "interrupted"):
                with self.cv:
                    if timed_out:
                        job["late_result"], job["bridge_state"] = True, st["state"]
                        self._finish(job, "timed_out", st.get("result"), "Excedio timeout_s; el puente termino despues.")
                    else:
                        self._finish(job, st["state"], st.get("result"), st.get("error"))
                    self._drop_auto(lane, job)
                    if lane.status == "needs_attention":
                        lane.status = "ok"
                return
            t = now()
            if not timed_out and t > deadline:
                timed_out = True
                with self.cv:
                    job["state"] = "timed_out"
                    lane.status = "paused"   # el hilo STA de ESTA instancia sigue ocupado; las otras sesiones siguen
                    self._save(job)
                    self._audit("timeout", job)
                    self.cv.notify_all()
            if timed_out and t > hard:
                with self.cv:
                    lane.status = "needs_attention"
                    self._audit("needs_attention", job)
                    self.cv.notify_all()
                while not self.stop_flag and lane.current == job["job_id"]:
                    time.sleep(self.poll_s)
                return
            time.sleep(self.poll_s)

    def _drop_auto(self, lane, job):
        for p, l in list(self.leases.items()):
            if l.get("auto") == job["job_id"]:
                del self.leases[p]
        if lane.status == "paused":
            lane.status = "ok"


def _kill_bridge_pid(info):
    """taskkill de Phase0Bridge.exe de la sesion (por PID si se conoce). Jamas SLDWORKS."""
    pid = info.get("bridge_pid")
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Phase0Bridge.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == "phase0bridge.exe" and (pid is None or str(pid) == parts[1]):
            subprocess.run(["taskkill", "/PID", parts[1], "/F"], capture_output=True)


# operaciones que escriben aunque el cliente no lo declare (mismo conjunto que Program.cs "Writes")
WRITE_HINT = {
    "documents.open", "documents.close_owned", "part.create_parametric", "assembly.create_from_manifest",
    "drawing.create_from_spec", "document.rebuild", "document.save", "document.export", "properties.write",
    "flow.qualify", "part.create_pipe", "part.create_elbow", "part.probe_planes", "part.create_tee",
    "part.create_reducer", "part.create_union", "part.create_valve", "part.create_pump", "part.create_tank_box",
    "part.create_tank_cyl", "part.create_tower", "part.create_slab", "part.build", "part.import_step",
    "assembly.retransform", "documents.close_under", "assembly.add_components", "assembly.name_components",
    "drawing.new", "drawing.add_sheet", "drawing.delete_sheet", "drawing.draw", "drawing.insert_picture",
    "drawing.notes", "drawing.add_model_view", "drawing.export_png", "drawing.add_detail_view",
    "assembly.pack_and_go", "assembly.replace_component", "documents.close_safe", "documents.close_all_owned",
    "documents.close_discard", "assembly.add_mate", "assembly.add_gear_mate", "assembly.delete_mate",
    "motion.run", "assembly.set_fixed", "drawing.insert_model_dimensions", "drawing.add_dimension",
}


def _summ(args, n=300):
    s = json.dumps(args, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "...(%d bytes)" % len(s)


# ----------------------------------------------------------------------------- HTTP
def make_server(broker, token, host="127.0.0.1", port=0, manager=None):
    """manager: objeto con open_session(...)/attach_session(...) (instances.InstanceManager) o None."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("El broker solo escucha en loopback.")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, obj):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _auth(self):
            ok = secrets.compare_digest(self.headers.get("X-SW-Token", ""), token)
            if not ok:
                self._send(401, {"error": "token invalido"})
            return ok

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 4 * 1024 * 1024:
                raise ValueError("cuerpo demasiado grande")
            return json.loads(self.rfile.read(n) or b"{}")

        def _query(self):
            if "?" not in self.path:
                return {}
            return dict(x.split("=", 1) for x in self.path.split("?", 1)[1].split("&") if "=" in x)

        def _route(self, method):
            if not self._auth():
                return
            try:
                u = self.path.split("?")[0].rstrip("/")
                b = self._body() if method in ("POST", "DELETE") else {}
                q = self._query()
                if method == "GET" and u == "/health":
                    return self._send(200, {"ok": True, "sessions": broker.sessions()})
                if method == "GET" and u == "/v1/sessions":
                    return self._send(200, broker.sessions())
                if method == "POST" and u == "/v1/sessions":
                    if manager is None:
                        raise RuntimeError("Este broker no tiene gestor de instancias.")
                    return self._send(201, manager.open_session(**b))
                m = re.match(r"^/v1/sessions/([a-z][a-z0-9-]*)/(retire|recover)$", u)
                if m and method == "POST":
                    fn = broker.retire_session if m.group(2) == "retire" else broker.recover
                    return self._send(200, fn(m.group(1), b["agent"]) if fn is broker.retire_session else fn(b["agent"], m.group(1)))
                if method == "GET" and u == "/v1/queue":
                    return self._send(200, broker.queue(q.get("session")))
                if method == "GET" and u == "/v1/leases":
                    return self._send(200, broker.queue()["leases"])
                if method == "GET" and u == "/v1/audit":
                    lines = broker.audit_path.read_text(encoding="utf-8").splitlines()[-200:] if broker.audit_path.exists() else []
                    return self._send(200, [json.loads(x) for x in lines])
                if method == "POST" and u == "/v1/jobs":
                    return self._send(202, broker.submit(b["agent"], b["operation"], b.get("arguments", {}),
                                                         session=b.get("session"), project=b.get("project"),
                                                         priority=b.get("priority", 5), timeout_s=b.get("timeout_s"),
                                                         lock_paths=b.get("lock_paths", []), operation_id=b.get("operation_id"),
                                                         write=b.get("write")))
                m = re.match(r"^/v1/jobs/([a-z0-9_-]+)(/cancel|/wait)?$", u)
                if m:
                    if method == "GET" and not m.group(2):
                        return self._send(200, broker.get(m.group(1)))
                    if method == "GET" and m.group(2) == "/wait":
                        return self._send(200, broker.wait(m.group(1), float(q.get("timeout", 30))))
                    if method == "POST" and m.group(2) == "/cancel":
                        return self._send(200, broker.cancel(m.group(1), b["agent"]))
                if method == "POST" and u == "/v1/leases":
                    return self._send(200, broker.acquire_lease(b["agent"], b["paths"], b.get("ttl_s"), b.get("session")))
                if method == "DELETE" and u == "/v1/leases":
                    return self._send(200, broker.release_lease(b["agent"], b["paths"]))
                self._send(404, {"error": "ruta desconocida"})
            except KeyError as e:
                self._send(404, {"error": str(e).strip("'\"")})
            except PermissionError as e:
                self._send(403, {"error": str(e)})
            except (ValueError, RuntimeError, TypeError, json.JSONDecodeError) as e:
                self._send(409 if isinstance(e, RuntimeError) else 400, {"error": str(e)})

        def do_GET(self): self._route("GET")
        def do_POST(self): self._route("POST")
        def do_DELETE(self): self._route("DELETE")

    return ThreadingHTTPServer((host, port), H)


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Broker SolidWorks con sesiones con nombre")
    ap.add_argument("--state", default=str(Path(os.environ.get("LOCALAPPDATA", ".")) / "Phase0SolidWorks" / "broker"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--principal", default="principal",
                    help="nombre para la instancia ya abierta del usuario (puente clasico); '' = no registrarla")
    ap.add_argument("--principal-project", default=None)
    ap.add_argument("--max-instances", type=int, default=2, help="instancias NUEVAS que el broker puede lanzar")
    o = ap.parse_args()
    state = Path(o.state)
    state.mkdir(parents=True, exist_ok=True)
    tokf = state / "token.txt"
    if not tokf.exists():
        tokf.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    token = tokf.read_text(encoding="utf-8").strip()
    (state / "port.txt").write_text(str(o.port))
    import instances
    b = Broker({}, state)
    mgr = instances.InstanceManager(b, max_instances=o.max_instances)
    b.restart_bridge = mgr.restart_bridge
    if o.principal:
        b.register_session(o.principal, BridgeBackend(), project=o.principal_project, owner="usuario", kind="attach",
                           pipe="phase0-solidworks-%d" % _win_session())
    b.start()
    srv = make_server(b, token, port=o.port, manager=mgr)
    print("Broker en http://127.0.0.1:%d  token en %s" % (o.port, tokf), flush=True)
    try:
        srv.serve_forever()
    finally:
        b.stop()


if __name__ == "__main__":
    main()
