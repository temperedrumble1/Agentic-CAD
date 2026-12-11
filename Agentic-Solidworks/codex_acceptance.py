"""Exercise the configured MCP from the installed Codex app-server."""
import json
from pathlib import Path
import queue
import subprocess
import threading
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]               # raiz del repo
REPORTS = Path(__file__).resolve().parent / "informes"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
REPORT = REPORTS / f"codex-mcp-{STAMP}.json"
SERVER = "solidworks_phase0"


def run():
    messages = queue.Queue()
    evidence = []
    request_id = 0
    (REPORTS / "logs").mkdir(parents=True, exist_ok=True)
    stderr_path = REPORTS / "logs" / f"codex-mcp-{STAMP}.err.log"
    with stderr_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(["codex.exe", "app-server"], cwd=ROOT, text=True,
                                   encoding="utf-8", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        try:
            def receive():
                for line in process.stdout:
                    messages.put(json.loads(line))
                messages.put(None)

            threading.Thread(target=receive, daemon=True).start()

            def notify(payload):
                process.stdin.write(json.dumps(payload) + "\n")
                process.stdin.flush()

            def save():
                temp = REPORT.with_suffix(".tmp")
                temp.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
                temp.replace(REPORT)

            def request(method, params, record=True):
                nonlocal request_id
                request_id += 1
                if record:
                    evidence.append({"method": method, "params": params})
                    save()
                notify({"id": request_id, "method": method, "params": params})
                while True:
                    reply = messages.get(timeout=45)
                    if reply is None:
                        raise RuntimeError("Codex app-server exited.")
                    if reply.get("id") != request_id:
                        continue
                    if record:
                        evidence[-1]["response"] = reply
                        save()
                    if "error" in reply:
                        raise RuntimeError(reply["error"])
                    return reply["result"]

            request("initialize", {"clientInfo": {"name": "phase0_validation", "version": "1.0.0"}}, False)
            notify({"method": "initialized"})
            # Ephemeral internal session for direct transport testing, without a model turn.
            thread = request("thread/start", {"cwd": str(ROOT), "ephemeral": True}, False)["thread"]["id"]

            def call(tool, arguments=None):
                result = request("mcpServer/tool/call", {
                    "threadId": thread, "server": SERVER, "tool": tool, "arguments": arguments or {},
                })
                if result.get("isError"):
                    raise RuntimeError(result)
                return json.loads(result["content"][0]["text"])

            if call("bridge_ping")["transport"] != "local_named_pipe":
                raise AssertionError("Wrong transport.")
            job = call("diagnostics")["job_id"]
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                status = call("job_status", {"job_id": job})["state"]
                if status not in ("queued", "running"):
                    break
                time.sleep(0.2)
            result = call("job_result", {"job_id": job})
            if result["state"] != "succeeded" or not result["result"]["connected"]:
                raise RuntimeError(result)
            evidence.append({"passed": True, "revision": result["result"]["revision"], "pid": result["result"]["pid"]})
            save()
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)


if __name__ == "__main__":
    print(f"Evidence: {REPORT}", flush=True)
    run()

