from AltairAgentBridge.safety.guards import forbid_global_input
try:
    forbid_global_input()
except Exception:
    pass

"""Minimal MCP server exposing inspire.* tools (semántic)."""
import os
import json
import socket

try:
    from mcp.server.fastmcp import FastMCP
except Exception as e:
    raise SystemExit(f"mcp not installed: {e}")

mcp = FastMCP("agentic-inspire")


def _rpc(method, params=None, timeout=180):
    from AltairAgentBridge.envcompat import env, temp_file
    host = env("AGENTIC_INSPIRE_BRIDGE_HOST", "PMTVA_BRIDGE_HOST", "127.0.0.1")
    port = int(env("AGENTIC_INSPIRE_BRIDGE_PORT", "PMTVA_BRIDGE_PORT", "58200"))
    token_path = env("AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE", "PMTVA_BRIDGE_TOKEN_FILE") or temp_file("agentic_inspire_bridge.token", "pmtva_bridge.token")
    try:
        with open(token_path, "r", encoding="utf-8") as f:
            token = f.read().strip()
    except Exception:
        token = ""
    req = {"id": 1, "method": method, "params": params or {}, "token": token}
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        data = s.recv(65536)
    finally:
        s.close()
    return json.loads(data)


@mcp.tool()
def inspire_ping():
    return _rpc("ping")


@mcp.tool()
def inspire_state():
    return _rpc("state")


@mcp.tool()
def inspire_exec(code: str):
    """Execute Inspire Python API code in-process (via extension)."""
    return _rpc("exec", {"code": code})


@mcp.tool()
def inspire_snapshot(path: str):
    """Save viewport snapshot via inspire.gui.saveSnapShot (in-process)."""
    return _rpc("snapshot", {"path": path})


if __name__ == "__main__":
    mcp.run()
