"""Pruebas del broker y del gestor de instancias con backends simulados. No toca SolidWorks.
python -m unittest discover -s broker/tests"""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from swbroker import Broker, Backend, make_server  # noqa: E402
from client import BrokerClient                      # noqa: E402
import instances                                     # noqa: E402

P = "principal"


class Fake(Backend):
    """Un hilo "STA" por instancia: detecta si el broker lanza dos operaciones a la vez EN LA MISMA instancia."""
    def __init__(self, log=None):
        self.running, self.order, self.overlap = {}, [], False
        self.durations, self.hang = {}, set()
        self.lock = threading.Lock()
        self.log = log if log is not None else []

    def submit(self, operation, operation_id, arguments):
        with self.lock:
            if any(v["end"] > time.time() for v in self.running.values()):
                self.overlap = True
            tag = arguments.get("tag")
            self.order.append((operation, tag)); self.log.append((time.time(), tag))
            d = 1e9 if tag in self.hang else self.durations.get(tag, 0.05)
            self.running[operation_id] = {"end": time.time() + d}

    def poll(self, operation_id):
        r = self.running.get(operation_id)
        if r is None:
            raise KeyError("desconocido")
        return {"state": "running"} if r["end"] > time.time() else {"state": "succeeded", "result": {"ok": operation_id}}

    def ping(self): return {"pong": True}


def mk(tmp, backends=None, **kw):
    f = Fake()
    kw.setdefault("poll_s", 0.02)
    b = Broker(backends or f, tmp, **kw).start()
    return f, b


def S(b, agent, op, args, **kw):
    kw.setdefault("session", P)
    return b.submit(agent, op, args, **kw)


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def wait_all(self, b):
        for j in list(b.jobs):
            b.wait(j, 5)

    def test_serial_and_priority(self):
        f, b = mk(self.tmp.name)
        f.durations["blocker"] = 0.4
        S(b, "a1", "documents.status", {"tag": "blocker"}); time.sleep(0.1)
        S(b, "a2", "documents.list", {"tag": "low"}, priority=8)
        S(b, "a3", "documents.list", {"tag": "high"}, priority=1)
        self.wait_all(b); b.stop()
        self.assertFalse(f.overlap)
        self.assertEqual([t for _, t in f.order], ["blocker", "high", "low"])

    def test_aging_prevents_starvation(self):
        f, b = mk(self.tmp.name, age_s=0.2)
        f.durations["blocker"] = 0.5
        S(b, "a1", "documents.status", {"tag": "blocker"}); time.sleep(0.05)
        S(b, "a2", "documents.list", {"tag": "old"}, priority=9); time.sleep(0.45)
        S(b, "a3", "documents.list", {"tag": "new"}, priority=8)
        self.wait_all(b); b.stop()
        self.assertEqual([t for _, t in f.order], ["blocker", "old", "new"])

    def test_session_is_mandatory_and_must_exist(self):
        f, b = mk(self.tmp.name)
        for bad in (None, "", "X", "con espacio", "a"):
            with self.assertRaises(ValueError):
                b.submit("a1", "documents.list", {}, session=bad)
        with self.assertRaises(KeyError) as e:
            b.submit("a1", "documents.list", {}, session="otro-proyecto")
        self.assertIn("principal", str(e.exception))
        b.stop()

    def test_project_mismatch_rejected(self):
        f, b = mk(self.tmp.name, backends={})
        b.register_session("dinamica-claude", Fake(), project="dinamica", owner="claude")
        with self.assertRaises(ValueError):
            b.submit("codex", "documents.list", {}, session="dinamica-claude", project="banda")
        ok = b.submit("claude", "documents.list", {}, session="dinamica-claude", project="dinamica")
        self.assertEqual(b.wait(ok["job_id"], 5)["state"], "succeeded")
        with self.assertRaises(ValueError):
            b.register_session("dinamica-claude", Fake(), project="otro")       # nombre duplicado
        b.stop()

    def test_sessions_run_in_parallel_but_serial_inside(self):
        log = []
        fa, fb = Fake(log), Fake(log)
        fa.durations.update(a1=0.4, a2=0.1); fb.durations.update(b1=0.4)
        _, b = mk(self.tmp.name, backends={"proy-a": fa, "proy-b": fb})
        t0 = time.time()
        b.submit("x", "documents.list", {"tag": "a1"}, session="proy-a")
        b.submit("x", "documents.list", {"tag": "a2"}, session="proy-a")
        b.submit("y", "documents.list", {"tag": "b1"}, session="proy-b")
        self.wait_all(b); b.stop()
        self.assertFalse(fa.overlap or fb.overlap)
        starts = {tag: t - t0 for t, tag in log}
        self.assertLess(abs(starts["a1"] - starts["b1"]), 0.2)     # en paralelo entre instancias
        self.assertGreater(starts["a2"], starts["a1"] + 0.35)      # en serie dentro de una instancia

    def test_lease_blocks_other_writer_and_other_instance(self):
        _, b = mk(self.tmp.name, backends={"proy-a": Fake(), "proy-b": Fake()}, lock_wait_s=0.3)
        b.acquire_lease("dueno", ["@cad/R3/A.SLDPRT"], 30, session="proy-a")
        w = b.submit("intruso", "document.save", {"path": "@CAD\\R3\\a.sldprt"}, session="proy-a")
        twin = b.submit("dueno", "document.save", {"path": "@cad/R3/A.SLDPRT"}, session="proy-b")   # mismo agente, OTRA instancia
        r = b.submit("intruso", "documents.status", {"path": "@cad/R3/A.SLDPRT"}, session="proy-b")
        ok = b.submit("dueno", "document.save", {"path": "@cad/R3/A.SLDPRT"}, session="proy-a")
        self.wait_all(b)
        self.assertEqual(b.get(w["job_id"])["state"], "lock_timeout")
        self.assertEqual(b.get(twin["job_id"])["state"], "lock_timeout")
        self.assertEqual(b.get(r["job_id"])["state"], "succeeded")
        self.assertEqual(b.get(ok["job_id"])["state"], "succeeded")
        with self.assertRaises(RuntimeError):
            b.acquire_lease("dueno", ["@cad/r3/a.sldprt"], session="proy-b")
        b.release_lease("dueno", ["@cad/R3/A.SLDPRT"])
        w2 = b.submit("intruso", "document.save", {"path": "@cad/R3/A.SLDPRT"}, session="proy-b")
        self.assertEqual(b.wait(w2["job_id"], 5)["state"], "succeeded")
        b.stop()

    def test_blocked_job_does_not_stall_others(self):
        f, b = mk(self.tmp.name, lock_wait_s=5)
        b.acquire_lease("dueno", ["p1"], 30, session=P)
        w = S(b, "x", "document.save", {"path": "p1"}, priority=0)
        o = S(b, "y", "document.save", {"path": "p2"}, priority=9)
        self.assertEqual(b.wait(o["job_id"], 5)["state"], "succeeded")
        self.assertEqual(b.get(w["job_id"])["state"], "queued")
        b.stop()

    def test_timeout_pauses_only_that_session_and_recover(self):
        killed, fa, fb = [], Fake(), Fake()
        fa.hang.add("stuck")
        _, b = mk(self.tmp.name, backends={"proy-a": fa, "proy-b": fb}, hard_timeout_s=0.4,
                  kill_bridge=lambda info: killed.append(info["name"]))
        j = b.submit("a1", "part.build", {"tag": "stuck"}, session="proy-a", timeout_s=0.2)
        self.assertEqual(b.wait(j["job_id"], 5)["state"], "timed_out")
        nxt = b.submit("a2", "documents.list", {"tag": "next"}, session="proy-a")
        other = b.submit("a3", "documents.list", {"tag": "other"}, session="proy-b")
        self.assertEqual(b.wait(other["job_id"], 5)["state"], "succeeded")      # la otra instancia sigue
        time.sleep(0.5)
        self.assertEqual(b.get(nxt["job_id"])["state"], "queued")
        self.assertEqual(b.lanes["proy-a"].status, "needs_attention")
        with self.assertRaises(RuntimeError):
            b.submit("a3", "documents.list", {}, session="proy-a")
        b.recover("a2", "proy-a")
        self.assertEqual(killed, ["proy-a"])
        self.assertEqual(b.wait(nxt["job_id"], 5)["state"], "succeeded")
        b.stop()

    def test_late_result_after_timeout_resumes(self):
        f, b = mk(self.tmp.name)
        f.durations["slow"] = 0.5
        j = S(b, "a1", "part.build", {"tag": "slow"}, timeout_s=0.2)
        time.sleep(0.3)
        self.assertEqual(b.get(j["job_id"])["state"], "timed_out")
        nxt = S(b, "a2", "documents.list", {"tag": "n"})
        self.assertEqual(b.wait(nxt["job_id"], 5)["state"], "succeeded")
        self.assertFalse(f.overlap)
        b.stop()

    def test_idempotent_operation_id(self):
        f, b = mk(self.tmp.name)
        v1 = S(b, "a1", "part.build", {"path": "x"}, operation_id="op-12345678")
        v2 = S(b, "a1", "part.build", {"path": "x"}, operation_id="op-12345678")
        self.assertEqual(v1["job_id"], v2["job_id"])
        b.wait("op-12345678", 5)
        self.assertEqual(len(f.order), 1)
        with self.assertRaises(ValueError):
            S(b, "a1", "part.build", {"path": "otro"}, operation_id="op-12345678")
        b.stop()

    def test_persistence_requeue_and_reconcile(self):
        f, b = mk(self.tmp.name)
        f.durations["long"] = 0.3
        S(b, "a1", "documents.status", {"tag": "long"}, operation_id="long-0001"); time.sleep(0.1)
        S(b, "a1", "documents.list", {"tag": "wait"}, operation_id="wait-0001")
        b.stop()
        f.durations["long"] = 0; time.sleep(0.4)
        b2 = Broker(f, self.tmp.name, poll_s=0.02)
        self.assertEqual(b2.jobs["long-0001"]["state"], "succeeded")
        self.assertEqual(b2.jobs["wait-0001"]["state"], "queued")
        b2.start()
        self.assertEqual(b2.wait("wait-0001", 5)["state"], "succeeded")
        b2.stop()
        self.assertTrue((Path(self.tmp.name) / "sessions.json").exists())

    def test_retire_session(self):
        f, b = mk(self.tmp.name, backends={"proy-a": Fake()})
        r = b.retire_session("proy-a", "usuario")
        self.assertEqual(r["status"], "retired")
        with self.assertRaises(KeyError):
            b.submit("x", "documents.list", {}, session="proy-a")
        b.stop()

    def test_agent_cap_and_audit(self):
        f, b = mk(self.tmp.name, per_agent_cap=2)
        f.durations["s"] = 0.3
        S(b, "a1", "documents.list", {"tag": "s"}); S(b, "a1", "documents.list", {"tag": "s"})
        with self.assertRaises(RuntimeError):
            S(b, "a1", "documents.list", {"tag": "s"})
        self.wait_all(b); b.stop()
        lines = (Path(self.tmp.name) / "audit.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(any('"event": "finish"' in l and '"session": "principal"' in l for l in lines))

    def test_http_end_to_end_and_auth(self):
        f, b = mk(self.tmp.name)
        srv = make_server(b, "secreto", port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        c = BrokerClient("codex-1", base, "secreto", session=P)
        j = c.submit("documents.status", {"tag": "h"}, operation_id="http-0001", priority=2)
        self.assertEqual(c.wait(j["job_id"], 5)["state"], "succeeded")
        self.assertEqual(c.get("http-0001")["result"], {"ok": "http-0001"})
        self.assertEqual([s["name"] for s in c.sessions()], [P])
        c.lease(["doc1"]); self.assertIn("doc1", c.leases())
        with self.assertRaises(ValueError):
            BrokerClient("otro", base, "secreto", session=P).lease(["doc1"])
        with self.assertRaises(ValueError):
            BrokerClient("sin-sesion", base, "secreto").submit("documents.list")     # sesion obligatoria (cliente)
        with self.assertRaises(ValueError):
            c._req("POST", "/v1/jobs", {"agent": "x", "operation": "documents.list"})  # sesion obligatoria (servidor)
        with self.assertRaises(ValueError):
            BrokerClient("x", base, "mal", session=P).queue()
        with self.assertRaises(ValueError):
            make_server(b, "t", host="0.0.0.0")
        srv.shutdown(); b.stop()


class FakeProc:
    _n = 1000

    def __init__(self, args, **kw):
        FakeProc._n += 1
        self.pid, self.args = FakeProc._n, args


class FakeProbe:
    def __init__(self):
        self.elev, self.ram, self.dismissed, self.ready_after = False, 16000, [], 2

    def elevated(self): return self.elev
    def free_ram_mb(self): return self.ram
    def image(self, pid): return "SLDWORKS.exe" if pid == 4242 else "notepad.exe"
    def dismiss_journal(self, pid): self.dismissed.append(pid); return 0

    def main_window_ready(self, pid):
        self.ready_after -= 1
        return self.ready_after <= 0


class InstanceManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "SLDWORKS.exe").write_text(""); (d / "Phase0Bridge.exe").write_text("")
        self.launched = []
        self.broker = Broker({}, d / "state", poll_s=0.02).start()
        self.probe = FakeProbe()

        def popen(args, **kw):
            p = FakeProc(args, **kw); self.launched.append(args); return p
        self.mgr = instances.InstanceManager(self.broker, max_instances=1, sw_exe=d / "SLDWORKS.exe", bridge_exe=d / "Phase0Bridge.exe",
                                             popen=popen, probe=self.probe, backend_factory=lambda pipe: Fake(), sleep=lambda s: None)
        self.sb = lambda n: str(d / ("sandbox_" + n))

    def tearDown(self):
        self.broker.stop(); self.tmp.cleanup()

    def test_launch_registers_named_session_with_own_pipe_and_pid(self):
        s = self.mgr.open_session("dinamica-claude", "claude", "dinamica", self.sb("a"))
        self.assertEqual(self.launched[0][1:], ["/r"])                       # SolidWorks silencioso
        bridge = self.launched[1]
        self.assertEqual(bridge[2], instances.pipe_for("dinamica-claude"))  # tuberia propia
        self.assertEqual(bridge[3], str(s["sw_pid"]))                        # atado al PID
        self.assertTrue(s["launched_by_broker"])
        self.assertIn(s["sw_pid"], self.probe.dismissed)                     # se vigilo el aviso de journal
        j = self.broker.submit("claude", "documents.list", {}, session="dinamica-claude", project="dinamica")
        self.assertEqual(self.broker.wait(j["job_id"], 5)["state"], "succeeded")

    def test_preflight_refusals(self):
        with self.assertRaises(ValueError):
            self.mgr.open_session("Mal Nombre", "a", "p", self.sb("x"))
        with self.assertRaises(ValueError):
            self.mgr.open_session("sin-proyecto", "a", "", self.sb("x"))
        with self.assertRaises(ValueError):
            self.mgr.open_session("relativo", "a", "p", "cad/sandbox")
        self.probe.elev = True
        with self.assertRaises(RuntimeError):
            self.mgr.open_session("elevado", "a", "p", self.sb("x"))
        self.probe.elev, self.probe.ram = False, 1000
        with self.assertRaises(RuntimeError):
            self.mgr.open_session("poca-ram", "a", "p", self.sb("x"))
        self.probe.ram = 16000
        self.mgr.open_session("uno-ok", "a", "p", self.sb("1"))
        with self.assertRaises(RuntimeError):
            self.mgr.open_session("dos-tope", "a", "p", self.sb("2"))       # max_instances=1
        with self.assertRaises(ValueError):
            self.mgr.open_session("mismo-sandbox", "a", "p", self.sb("1"), mode="attach", sw_pid=4242)
        self.assertEqual(len(self.launched), 2)                              # solo 1 SolidWorks + 1 puente

    def test_attach_checks_process_image_and_does_not_launch_sw(self):
        with self.assertRaises(ValueError):
            self.mgr.open_session("ajeno", "a", "p", self.sb("x"), mode="attach", sw_pid=1)
        s = self.mgr.open_session("usuario-dos", "a", "p", self.sb("y"), mode="attach", sw_pid=4242)
        self.assertFalse(s["launched_by_broker"])
        self.assertEqual([a[0].endswith("Phase0Bridge.exe") for a in self.launched], [True])

    def test_journal_warning_detection(self):
        self.assertTrue(instances.is_journal_warning("Unable to create the journal file. AutoRecover will not work."))
        self.assertTrue(instances.is_journal_warning("No se pudo crear el archivo de diario. Otra sesión de SOLIDWORKS"))
        self.assertFalse(instances.is_journal_warning("¿Desea guardar los cambios en Pieza1?"))


if __name__ == "__main__":
    unittest.main()
