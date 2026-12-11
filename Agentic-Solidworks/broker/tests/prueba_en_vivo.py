r"""Prueba EN VIVO de sesiones con nombre (broker v3.2 + puente en modo PID). Lista para cuando SolidWorks quede libre.

  Ensayo general sin SolidWorks (ahora):
      python broker\tests\prueba_en_vivo.py --simulado
  Prueba real (SOLO cuando el usuario/la sesion coordinadora avise que SolidWorks esta libre):
      powershell -File broker\build_test_bridge.ps1
      python broker\tests\prueba_en_vivo.py --en-vivo --confirmo-solidworks-libre [--sw-pid PID] [--sin-segunda]

Pasos: P0 chequeo previo (solo lectura) · P1 atar puente al SolidWorks abierto por PID (sesion agentic-prueba-a) ·
P2 lanzar 2a instancia (agentic-prueba-b): licencia/journal/RAM · P3 dos agentes en paralelo · P4 mismo archivo desde
dos sesiones -> lock_timeout · P5 proyecto/sesion equivocados rechazados · P6 cierre: guardar y DEJAR ABIERTO.

Candados (no se pueden desactivar por argumentos):
- Nunca cierra documentos (ninguna operacion *close*), nunca CloseAllDocuments, nunca mata SLDWORKS.exe.
- Solo escribe dentro de su sandbox: C:\Proyectos\Agentic-CAD\pruebas_broker\cad\sandbox_puente\<sesion>\.
- Aborta si una ruta nombra un documento protegido del usuario (RED_R2_v9.SLDASM, DIAGRAMA_R2.SLDDRW).
- No toca flow.*, motion.* ni nada de GUI. Al final solo detiene SUS puentes de prueba (Phase0Bridge de test_bin).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BROKER = HERE.parent
sys.path.insert(0, str(BROKER))
sys.path.insert(0, str(BROKER.parent))
import swbroker      # noqa: E402
import instances     # noqa: E402

PROYECTO = "agentic-cad-pruebas"
# Sandbox de pruebas: variable AGENTIC_CAD_SANDBOX; por defecto <raíz de Agentic-CAD>\pruebas_broker\cad\sandbox_puente.
SANDBOX_RAIZ = Path(os.environ.get("AGENTIC_CAD_SANDBOX", BROKER.parent.parent / "pruebas_broker" / "cad" / "sandbox_puente"))
TEST_BRIDGE = BROKER / "test_bin" / "Phase0Bridge.exe"
PROTEGIDOS = {"red_r2_v9.sldasm", "diagrama_r2.slddrw"}
PERMITIDAS = {"diagnostics", "documents.list", "documents.status", "part.create_parametric", "document.save",
              "geometry.mass_properties"}
SES_A, SES_B = "agentic-prueba-a", "agentic-prueba-b"


class Abortar(RuntimeError):
    pass


# ----------------------------------------------------------------------------- candados
def candado(operation, arguments, sandbox):
    if operation not in PERMITIDAS or "close" in operation:
        raise Abortar("operacion no permitida en la prueba: %s" % operation)
    for k, v in (arguments or {}).items():
        if not isinstance(v, str):
            continue
        if Path(v).name.lower() in PROTEGIDOS:
            raise Abortar("ruta protegida del usuario: %s" % v)
        if k.endswith("path"):
            p = os.path.normcase(os.path.abspath(os.path.join(str(sandbox), v)))
            if not p.startswith(os.path.normcase(str(sandbox)) + os.sep):
                raise Abortar("ruta fuera del sandbox %s: %s" % (sandbox, v))


class Prueba:
    def __init__(self, broker, manager, sandboxes, log):
        self.b, self.m, self.sb, self.log = broker, manager, sandboxes, log
        self.informe = {"inicio_utc": swbroker.iso(), "pasos": {}}

    def op(self, agent, session, operation, args=None, timeout=300, **kw):
        candado(operation, args, self.sb[session])
        j = self.b.submit(agent, operation, args or {}, session=session, project=PROYECTO, timeout_s=timeout, **kw)
        r = self.b.wait(j["job_id"], timeout=timeout + 30)
        self.log("   %s %s %s -> %s%s" % (session, agent, operation, r["state"], (" (%s)" % r.get("error")) if r.get("error") else ""))
        return r

    def paso(self, clave, fn):
        self.log("== %s" % clave)
        t = time.monotonic()
        try:
            res = fn()
            self.informe["pasos"][clave] = dict(ok=True, s=round(time.monotonic() - t, 1), **(res or {}))
        except Abortar:
            raise
        except Exception as e:
            self.informe["pasos"][clave] = {"ok": False, "s": round(time.monotonic() - t, 1), "error": "%s: %s" % (type(e).__name__, e)}
            self.log("   FALLO: %s" % e)
        return self.informe["pasos"][clave]


def ok_job(r):
    if r["state"] != "succeeded":
        raise RuntimeError("%s termino en %s: %s" % (r.get("operation"), r["state"], r.get("error")))
    return r.get("result")


def doc_names(result):
    s = json.dumps(result, ensure_ascii=False).lower()
    return sorted(p for p in PROTEGIDOS if p in s)


# ----------------------------------------------------------------------------- pasos
def correr(pr, sw_pid, segunda=True, sw_pids_antes=()):
    b, m, log = pr.b, pr.m, pr.log
    A, B = "agente-a", "agente-b"
    piezaA = "prueba_a.SLDPRT"; piezaA_abs = str(pr.sb[SES_A] / piezaA)

    def p0():
        return {"sldworks_pids": list(sw_pids_antes), "sw_pid_objetivo": sw_pid, "elevado": m.probe.elevated(),
                "ram_libre_mb": m.probe.free_ram_mb(), "puente": str(m.bridge_exe)}

    def p1():
        s = m.open_session(SES_A, A, PROYECTO, str(pr.sb[SES_A]), mode="attach", sw_pid=sw_pid)
        ping = s.get("ping") or b.lanes[SES_A].backend.ping()
        if int(ping.get("target_pid", -1)) != int(sw_pid):
            raise RuntimeError("el puente no quedo atado al PID pedido: %s" % ping)
        diag = ok_job(pr.op(A, SES_A, "diagnostics"))
        lista = ok_job(pr.op(A, SES_A, "documents.list"))
        st = ok_job(pr.op(A, SES_A, "documents.status"))
        ok_job(pr.op(A, SES_A, "part.create_parametric", {"path": piezaA, "width_m": 0.04, "height_m": 0.02, "depth_m": 0.01}))
        ok_job(pr.op(A, SES_A, "document.save", {"path": piezaA}))
        lista2 = ok_job(pr.op(A, SES_A, "documents.list"))
        return {"ping": ping, "protegidos_vistos_antes": doc_names(lista), "protegidos_vistos_despues": doc_names(lista2),
                "status": st, "diag_resumen": str(diag)[:400]}

    def p2():
        ram0 = m.probe.free_ram_mb()
        t = time.monotonic()
        s = (m.open_session(SES_B, B, PROYECTO, str(pr.sb[SES_B]), mode="attach", sw_pid=SW_PID_B) if SW_PID_B
             else m.open_session(SES_B, B, PROYECTO, str(pr.sb[SES_B]), mode="launch"))
        fin = time.monotonic() + 240   # la ROT registra SolidWorks_PID_<pid> despues de la ventana: esperar a que COM responda
        while pr.op(B, SES_B, "diagnostics")["state"] != "succeeded":
            if time.monotonic() > fin:
                raise RuntimeError("la 2a instancia no aparecio en la ROT en 240 s")
            time.sleep(10)
        ping = b.lanes[SES_B].backend.ping()
        if int(ping.get("target_pid", -1)) != int(s["sw_pid"]) or int(s["sw_pid"]) == int(sw_pid):
            raise RuntimeError("la 2a sesion no apunta a su propia instancia: %s" % ping)
        ventanas = [(c, t_) for _, c, t_, v in instances.top_windows(s["sw_pid"]) if v] if os.name == "nt" and not SIMULADO else []
        piezaB = "prueba_b1.SLDPRT"
        ok_job(pr.op(B, SES_B, "part.create_parametric", {"path": piezaB, "width_m": 0.03, "height_m": 0.03, "depth_m": 0.01}))
        ok_job(pr.op(B, SES_B, "document.save", {"path": piezaB}))
        diag = ok_job(pr.op(B, SES_B, "diagnostics"))
        return {"sw_pid_b": s["sw_pid"], "arranque_s": round(time.monotonic() - t, 1), "ram_libre_antes_mb": ram0,
                "ram_libre_despues_mb": m.probe.free_ram_mb(), "ventanas_visibles": ventanas, "diag_resumen": str(diag)[:400]}

    def p3():
        res = {}

        def trabajo(nombre, fn):
            t = time.monotonic(); fn(); res[nombre] = round(time.monotonic() - t, 2)

        fa = lambda: [ok_job(pr.op(A, SES_A, "geometry.mass_properties", {"path": piezaA})) for _ in range(2)]
        piezaB2 = "prueba_b2.SLDPRT"
        fb = lambda: ok_job(pr.op(B, SES_B, "part.create_parametric", {"path": piezaB2, "width_m": 0.05, "height_m": 0.01, "depth_m": 0.01}))
        t = time.monotonic()
        hs = [threading.Thread(target=trabajo, args=(n, f)) for n, f in (("a", fa), ("b", fb))]
        [h.start() for h in hs]; [h.join() for h in hs]
        res["total"] = round(time.monotonic() - t, 2)
        res["paralelo_real"] = res["total"] < 0.9 * (res["a"] + res["b"])
        return res

    def p4():
        b.acquire_lease(A, [piezaA_abs], ttl_s=120, session=SES_A)
        try:
            # el agente B, desde SU sesion, intenta guardar el archivo de A: debe quedar en lock_timeout sin ejecutarse
            j = b.submit(B, "document.save", {"path": piezaA_abs}, session=SES_B, project=PROYECTO, timeout_s=60)
            r = b.wait(j["job_id"], timeout=b.lock_wait_s + 15)
        finally:
            b.release_lease(A, [piezaA_abs])
        if r["state"] != "lock_timeout":
            raise RuntimeError("se esperaba lock_timeout y fue %s" % r["state"])
        return {"estado": r["state"], "error": r.get("error")}

    def p5():
        out = {}
        for nombre, kw in (("proyecto_ajeno", dict(session=SES_A, project="dinamica")),
                           ("sesion_inexistente", dict(session="dinamica-claude", project=PROYECTO))):
            try:
                b.submit(A, "documents.list", {}, **kw)
                out[nombre] = "ACEPTADO (mal)"
            except (ValueError, KeyError) as e:
                out[nombre] = "rechazado: %s" % str(e)[:120]
        if any(v.startswith("ACEPTADO") for v in out.values()):
            raise RuntimeError(out)
        return out

    def p6():
        out = {}
        for ses, ag in ((SES_A, A), (SES_B, B)):
            if ses in b.lanes and b.lanes[ses].status != "retired":
                out[ses] = ok_job(pr.op(ag, ses, "documents.status"))
        return out

    pr.paso("P0_chequeo", p0)
    pr.paso("P1_attach_pid", p1)
    if segunda:
        pr.paso("P2_segunda_instancia", p2)
        if pr.informe["pasos"]["P2_segunda_instancia"]["ok"]:
            pr.paso("P3_paralelo", p3)
            pr.paso("P4_mismo_archivo_dos_sesiones", p4)
    pr.paso("P5_proyecto_y_sesion_equivocados", p5)
    pr.paso("P6_estado_final", p6)


# ----------------------------------------------------------------------------- simulado (sin SolidWorks)
SIMULADO = False
SW_PID_B = None


class FakeBackend(swbroker.Backend):
    def __init__(self, pid):
        self.pid, self.jobs, self.lock = pid, {}, threading.Lock()

    def submit(self, operation, operation_id, arguments):
        with self.lock:
            time.sleep(0.3)   # una operacion COM a la vez por instancia
            res = {"documents": ["C:/Usuario/RED_R2_v9.SLDASM", "C:/Usuario/DIAGRAMA_R2.SLDDRW"]} if operation == "documents.list" else {"ok": True}
            self.jobs[operation_id] = {"state": "succeeded", "result": res}
        return {"accepted": True}

    def poll(self, operation_id):
        return self.jobs.get(operation_id, {"state": "running"})

    def ping(self):
        return {"bridge_version": "phase0-v3.2-instancias", "target_pid": self.pid}


class FakeProc:
    n = 9000

    def __init__(self, cmd, **kw):
        FakeProc.n += 1
        self.pid = FakeProc.n
        self.cmd = cmd


class FakeProbe:
    def elevated(self): return False
    def free_ram_mb(self): return 5800
    def image(self, pid): return "SLDWORKS.exe"
    def dismiss_journal(self, pid): return 0
    def main_window_ready(self, pid): return True


def sldworks_pids():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SLDWORKS.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [int(l.split('","')[1]) for l in out.splitlines() if l.lower().startswith('"sldworks.exe"')]


def main():
    global SIMULADO
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--simulado", action="store_true")
    g.add_argument("--en-vivo", action="store_true")
    ap.add_argument("--confirmo-solidworks-libre", action="store_true")
    ap.add_argument("--sw-pid", type=int)
    ap.add_argument("--sw-pid-b", type=int, help="2a instancia YA abierta (attach) en vez de lanzar otra")
    ap.add_argument("--sin-segunda", action="store_true", help="solo P1/P5/P6 (no lanza otra instancia)")
    ap.add_argument("--lock-wait", type=float, default=10.0)
    a = ap.parse_args()
    global SW_PID_B
    SIMULADO, SW_PID_B = a.simulado, a.sw_pid_b
    log = lambda s: print(s, flush=True)

    if a.simulado:
        raiz = Path(tempfile.mkdtemp(prefix="prueba_sim_"))
        sandboxes = {SES_A: raiz / SES_A, SES_B: raiz / SES_B}
        state = raiz / "state"
        fake_bridge = raiz / "Phase0Bridge.exe"; fake_bridge.write_text("x")
        fake_sw = raiz / "SLDWORKS.exe"; fake_sw.write_text("x")
        sw_pid, pids = 4242, [4242]
        procs = {}

        def popen(cmd, **kw):
            p = FakeProc(cmd)
            procs[p.pid] = cmd
            return p
        broker = swbroker.Broker({}, state, lock_wait_s=a.lock_wait, poll_s=0.05, kill_bridge=lambda info: None)
        # el backend falso responde con el PID de SU SolidWorks (el 3er argumento con que se lanzo el puente)
        last = {}
        mgr = instances.InstanceManager(broker, sw_exe=fake_sw, bridge_exe=fake_bridge, probe=FakeProbe(), sleep=lambda s: None,
                                        popen=lambda cmd, **kw: (last.update(pid=int(cmd[3])) if len(cmd) == 4 else None) or popen(cmd, **kw),
                                        backend_factory=lambda pipe: FakeBackend(last.get("pid", sw_pid)))
    else:
        if not a.confirmo_solidworks_libre:
            sys.exit("Falta --confirmo-solidworks-libre. Solo se corre cuando el usuario avisa que SolidWorks esta libre.")
        if not TEST_BRIDGE.exists():
            sys.exit("No existe %s: ejecute broker\\build_test_bridge.ps1" % TEST_BRIDGE)
        pids = sldworks_pids()
        if a.sw_pid:
            sw_pid = a.sw_pid
        elif len(pids) == 1:
            sw_pid = pids[0]
        else:
            sys.exit("Hay %d SLDWORKS.exe (%s): indique --sw-pid." % (len(pids), pids))
        if sw_pid not in pids:
            sys.exit("PID %s no es un SLDWORKS.exe abierto (%s)." % (sw_pid, pids))
        sandboxes = {SES_A: SANDBOX_RAIZ / SES_A, SES_B: SANDBOX_RAIZ / SES_B}
        state = SANDBOX_RAIZ.parent / "broker_state"
        broker = swbroker.Broker({}, state, lock_wait_s=a.lock_wait, default_timeout_s=300)
        mgr = instances.InstanceManager(broker, bridge_exe=TEST_BRIDGE, max_instances=1, min_free_mb=3500)

    broker.start()
    pr = Prueba(broker, mgr, sandboxes, log)
    try:
        correr(pr, sw_pid, segunda=not a.sin_segunda, sw_pids_antes=pids)
    except Abortar as e:
        pr.informe["abortado"] = str(e)
        log("ABORTADO POR CANDADO: %s" % e)
    finally:
        # Detener SOLO nuestros puentes de prueba. SolidWorks y sus documentos quedan abiertos (guardados).
        for name, lane in list(broker.lanes.items()):
            if not SIMULADO and lane.info.get("bridge_pid"):
                try:
                    swbroker._kill_bridge_pid(lane.info)
                except Exception as e:
                    log("no se pudo detener el puente de %s: %s" % (name, e))
        broker.stop()
        pr.informe["fin_utc"] = swbroker.iso()
        pr.informe["sesiones"] = broker.sessions()
        pr.informe["quedan_abiertos"] = "SolidWorks y las piezas de prueba quedan abiertos y guardados (no se cierra nada)."
        out = (sandboxes[SES_A].parent / "informe_prueba_en_vivo.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(pr.informe, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        ok = [k for k, v in pr.informe["pasos"].items() if v.get("ok")]
        bad = [k for k, v in pr.informe["pasos"].items() if not v.get("ok")]
        log("\nRESUMEN  ok=%s  fallo=%s\ninforme: %s" % (ok, bad, out))
        sys.exit(1 if bad or "abortado" in pr.informe else 0)


if __name__ == "__main__":
    main()
