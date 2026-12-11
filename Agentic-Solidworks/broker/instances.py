"""Gestor de instancias de SolidWorks con nombre (sin probar contra SolidWorks: ver PLAN_MEJORA.md §1.4).

Una sesion = (nombre obligatorio) + (proyecto) + (SLDWORKS.exe con su PID) + (Phase0Bridge.exe atado a ese PID por la ROT)
+ (tuberia propia "phase0-solidworks-<sesionWindows>-<nombre>") + (sandbox propio).

Modos:
- launch: el broker arranca un SLDWORKS.exe NUEVO con /r (silencioso) y un puente atado a su PID.
- attach: se ata un puente a un SLDWORKS.exe ya abierto (por PID); el broker nunca lo cierra.
Reglas: nunca se cierra ni se mata SLDWORKS.exe (ni las instancias lanzadas por el broker: el usuario decide);
puente y SolidWorks sin elevar (la ROT es por nivel de integridad); tope de instancias y de memoria libre.
"""
import ctypes
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
BRIDGE_EXE = HERE.parent / "bin" / "Phase0Bridge.exe"
SW_EXE = Path(os.environ.get("SW_EXE") or Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "SOLIDWORKS Corp" / "SOLIDWORKS" / "SLDWORKS.exe")
JOURNAL_WORDS = ("journal", "diario", "autorecover", "autorrecuper", "another solidworks", "otra sesi")


# ----------------------------------------------------------------------------- utilidades Win32 (puras o de solo lectura)
def is_elevated():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def free_ram_mb():
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS(); m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys // (1024 * 1024)


def win_session():
    s = wintypes.DWORD()
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(s))
    return s.value


def pipe_for(name, session=None):
    return "phase0-solidworks-%d-%s" % (win_session() if session is None else session, name)


def top_windows(pid):
    """[(hwnd, clase, titulo, visible)] de las ventanas de nivel superior del proceso."""
    u = ctypes.windll.user32
    res = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            cls = ctypes.create_unicode_buffer(256); u.GetClassNameW(h, cls, 256)
            t = ctypes.create_unicode_buffer(512); u.GetWindowTextW(h, t, 512)
            res.append((h, cls.value, t.value, bool(u.IsWindowVisible(h))))
        return True
    u.EnumWindows(proto(cb), 0)
    return res


def dialog_text(hwnd):
    u = ctypes.windll.user32
    parts = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        t = ctypes.create_unicode_buffer(1024); u.GetWindowTextW(h, t, 1024)
        if t.value:
            parts.append(t.value)
        return True
    u.EnumChildWindows(hwnd, proto(cb), 0)
    return " ".join(parts)


def is_journal_warning(text):
    t = (text or "").lower()
    return any(w in t for w in JOURNAL_WORDS)


def dismiss_journal_warning(pid):
    """Cierra SOLO el aviso de journal/AutoRecover de ESA instancia (dialogo #32770 de ese PID), con IDCANCEL (=2,
    lo mismo que usa ycpss91255-lab/Solidworks-MCP). Devuelve cuantos cerro. Consecuencia: esa instancia no tiene
    AutoRecover; el agente debe guardar a menudo."""
    n = 0
    for h, cls, title, vis in top_windows(pid):
        if cls == "#32770" and vis and is_journal_warning(title + " " + dialog_text(h)):
            ctypes.windll.user32.PostMessageW(h, 0x0111, 2, 0)   # WM_COMMAND, IDCANCEL
            n += 1
    return n


def process_image(pid):
    out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) > 1 and parts[1] == str(pid):
            return parts[0]
    return None


# ----------------------------------------------------------------------------- gestor
class InstanceManager:
    def __init__(self, broker, *, max_instances=2, min_free_mb=3500, sw_exe=SW_EXE, bridge_exe=BRIDGE_EXE,
                 startup_timeout_s=240, popen=subprocess.Popen, probe=None, backend_factory=None, sleep=time.sleep):
        self.broker = broker
        self.max_instances, self.min_free_mb = max_instances, min_free_mb
        self.sw_exe, self.bridge_exe = Path(sw_exe), Path(bridge_exe)
        self.startup_timeout_s = startup_timeout_s
        self.popen, self.sleep = popen, sleep
        self.probe = probe or _RealProbe()
        if backend_factory is None:
            from swbroker import BridgeBackend
            backend_factory = lambda pipe: BridgeBackend(pipe=pipe)
        self.backend_factory = backend_factory

    def _active(self):
        return [s for s in self.broker.sessions() if s["status"] != "retired"]

    def _preflight(self, name, project, sandbox, launching):
        from swbroker import check_session_name
        check_session_name(name)
        if not project:
            raise ValueError("project obligatorio (evita que un agente use el SolidWorks de otro proyecto).")
        if not sandbox or not Path(sandbox).is_absolute():
            raise ValueError("sandbox obligatorio y absoluto (carpeta de trabajo de ESTA sesion).")
        act = self._active()
        if any(s["name"] == name for s in act):
            raise ValueError("Ya existe la sesion '%s'." % name)
        if any(os.path.normcase(str(s.get("sandbox", ""))) == os.path.normcase(str(sandbox)) for s in act):
            raise ValueError("Otra sesion activa usa ese sandbox; cada sesion necesita el suyo (los _jobs del puente chocarian).")
        if self.probe.elevated():
            raise RuntimeError("El broker corre elevado: la ROT no ve SolidWorks sin elevar. Ejecute sin 'administrador'.")
        if launching:
            launched = [s for s in act if s.get("kind") == "launch"]
            if len(launched) >= self.max_instances:
                raise RuntimeError("Tope de %d instancias lanzadas por el broker alcanzado: %s" % (self.max_instances, [s["name"] for s in launched]))
            free = self.probe.free_ram_mb()
            if free < self.min_free_mb:
                raise RuntimeError("Solo %d MB libres (< %d). No se lanza otra instancia de SolidWorks." % (free, self.min_free_mb))
            if not self.sw_exe.exists():
                raise RuntimeError("No existe %s" % self.sw_exe)
        if not self.bridge_exe.exists():
            raise RuntimeError("No existe %s (compile con build.ps1)." % self.bridge_exe)

    def open_session(self, name, agent, project, sandbox, mode="launch", sw_pid=None, **_):
        launching = mode == "launch"
        if mode not in ("launch", "attach"):
            raise ValueError("mode debe ser launch o attach")
        self._preflight(name, project, sandbox, launching)
        Path(sandbox).mkdir(parents=True, exist_ok=True)
        if launching:
            proc = self.popen([str(self.sw_exe), "/r"], cwd=str(self.sw_exe.parent))
            sw_pid = proc.pid
            self._wait_ready(sw_pid)
        else:
            if not sw_pid:
                raise ValueError("attach necesita sw_pid (PID de un SLDWORKS.exe ya abierto).")
            img = self.probe.image(int(sw_pid))
            if (img or "").lower() != "sldworks.exe":
                raise ValueError("PID %s no es SLDWORKS.exe (%s)." % (sw_pid, img))
        info = {"sw_pid": int(sw_pid), "sandbox": str(sandbox), "pipe": pipe_for(name), "launched_by_broker": launching}
        info["bridge_pid"] = self._start_bridge(info)
        backend = self.backend_factory(info["pipe"])
        self._wait_bridge(backend)
        return self.broker.register_session(name, backend, project=project, owner=agent, kind=mode, **info)

    def restart_bridge(self, name, info):
        info["bridge_pid"] = self._start_bridge(info)
        b = self.backend_factory(info["pipe"])
        self._wait_bridge(b)
        return b

    def _start_bridge(self, info):
        p = self.popen([str(self.bridge_exe), info["sandbox"], info["pipe"], str(info["sw_pid"])],
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return p.pid

    def _wait_ready(self, pid):
        """Espera la ventana principal, cerrando el aviso de journal si aparece (2a instancia en adelante)."""
        end = time.monotonic() + self.startup_timeout_s
        while time.monotonic() < end:
            self.probe.dismiss_journal(pid)
            if self.probe.main_window_ready(pid):
                return
            self.sleep(1.0)
        raise RuntimeError("SOLIDWORKS PID %d no termino de arrancar en %d s (queda abierto; revise la pantalla)." % (pid, self.startup_timeout_s))

    def _wait_bridge(self, backend, tries=40):
        last = None
        for _ in range(tries):
            try:
                return backend.ping()
            except Exception as e:
                last = e
                self.sleep(0.25)
        raise RuntimeError("El puente no respondio en su tuberia: %s" % last)


class _RealProbe:
    def elevated(self): return is_elevated()
    def free_ram_mb(self): return free_ram_mb()
    def image(self, pid): return process_image(pid)
    def dismiss_journal(self, pid): return dismiss_journal_warning(pid)

    def main_window_ready(self, pid):
        return any(vis and cls != "#32770" and "SOLIDWORKS" in title.upper() for _, cls, title, vis in top_windows(pid))
