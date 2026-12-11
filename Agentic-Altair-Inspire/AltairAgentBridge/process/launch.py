"""Launch Altair Inspire in a hidden Win32 desktop or batch.

The hidden-desktop path uses CreateProcessW with STARTUPINFO.lpDesktop (via
:func:`AltairAgentBridge.isolation.desktop.launch_on_desktop`).  Python's
``subprocess`` cannot set ``lpDesktop``, so the old code silently failed to
isolate input.  Global input injection is forbidden on import.
"""
import os
import subprocess

from ..isolation.desktop import launch_on_desktop
from ..safety import install_guards

install_guards()

# Instalación de Altair: variable ALTAIR_HOME (por defecto C:\Program Files\Altair\2026).
ALTAIR_HOME = os.environ.get("ALTAIR_HOME", r"C:\Program Files\Altair\2026")
HWX_EXE = os.path.join(ALTAIR_HOME, r"common\framework\win64\hwx\bin\win64\hwx.exe")
EXEC_ENV = os.environ.get("ALTAIR_INSPIRE_EXEC", os.path.join(ALTAIR_HOME, r"Inspire2026\hwx\bin\win64\ExecWinEnvInsp.exe"))
ALT_PY = os.environ.get("ALTAIR_PYTHON", os.path.join(ALTAIR_HOME, r"common\python\python3.10\win64\python.exe"))


def launch_interactive(desktop_name="AgenticInspire-Agent", use_hidden=True, cwd=None):
    cmd = [HWX_EXE, "-c", "Inspire", "-v", "Inspire2026", "-ef", "Insp.env",
           "-ex", "hwx.exe", "-l", "es_MX"]
    if cwd is None:
        cwd = os.path.expandvars(r"%USERPROFILE%\Documents")
    if use_hidden and desktop_name:
        info = launch_on_desktop(cmd, desktop_name, cwd=cwd, hidden=True)
        info["cmd"] = cmd
        return info
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE if use_hidden else subprocess.SW_SHOWNORMAL
    p = subprocess.Popen(cmd, cwd=cwd, startupinfo=si)
    return {"pid": p.pid, "cmd": cmd, "desktop": None}


def launch_batch(script_path, use_rs=True, cwd=None):
    cmd = [EXEC_ENV, "-b", "-p", "Inspire", "-ex", "hwx.exe", "-f", script_path]
    if use_rs:
        cmd.append("-rs")
    if cwd is None:
        cwd = os.path.expandvars(r"%USERPROFILE%\Documents")
    p = subprocess.Popen(cmd, cwd=cwd)
    return {"pid": p.pid, "cmd": cmd}
