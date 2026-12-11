from AltairAgentBridge.safety.guards import forbid_global_input
try:
    forbid_global_input()
except Exception:
    pass

"""Batch runner helpers for ExecWinEnvInsp -b."""
import os
import subprocess
import tempfile
import time

from ..safety import install_guards

install_guards()


def run_batch_script(script_code, cwd=None, timeout=None, use_rs=True):
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".py", prefix="agentic_inspire_batch_", delete=False, encoding="utf-8")
    script_path = tmp.name
    try:
        tmp.write(script_code)
        tmp.flush()
    finally:
        tmp.close()

    cmd = [
        os.environ.get("ALTAIR_INSPIRE_EXEC", os.path.join(os.environ.get("ALTAIR_HOME", r"C:\Program Files\Altair\2026"), r"Inspire2026\hwx\bin\win64\ExecWinEnvInsp.exe")),
        "-b",
        "-p",
        "Inspire",
        "-ex",
        "hwx.exe",
        "-f",
        script_path,
    ]
    if use_rs:
        cmd.append("-rs")

    if cwd is None:
        cwd = os.path.expandvars(r"%USERPROFILE%\Documents")

    try:
        p = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                p.kill()
            except Exception:
                pass
            out, err = p.communicate()
        return {"rc": p.returncode, "stdout": out or "", "stderr": err or "", "script": script_path}
    finally:
        try:
            if os.path.exists(script_path):
                os.unlink(script_path)
        except Exception:
            pass
