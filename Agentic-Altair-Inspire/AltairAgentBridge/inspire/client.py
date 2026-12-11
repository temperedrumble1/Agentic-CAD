"""Semantic client for Inspire Python API via bridge RPC (API-first)."""
import os
import json
import socket

from ..envcompat import env, temp_file

STATE_FILE = temp_file("agentic_inspire_bridge.state.json", "pmtva_bridge.state.json")


def discover_port():
    """Return the live bridge port published by the plugin, else None."""
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return int(json.load(f)["port"])
    except Exception:
        return None


class BridgeClient:
    def __init__(self, host=None, port=None, token_file=None, timeout=300):
        self.host = host or env("AGENTIC_INSPIRE_BRIDGE_HOST", "PMTVA_BRIDGE_HOST", "127.0.0.1")
        env_port = env("AGENTIC_INSPIRE_BRIDGE_PORT", "PMTVA_BRIDGE_PORT")
        if port is not None:
            self.port = int(port)
        elif env_port:
            self.port = int(env_port)
        else:
            self.port = discover_port() or 58201
        self.token_file = token_file or env(
            "AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE", "PMTVA_BRIDGE_TOKEN_FILE"
        ) or temp_file("agentic_inspire_bridge.token", "pmtva_bridge.token")
        self.timeout = timeout

    def _token(self):
        try:
            with open(self.token_file, "r", encoding="utf-8") as f:
                return f.read().strip()
        except Exception:
            return ""

    def rpc(self, method, params=None):
        req = {"id": 1, "method": method, "params": params or {}, "token": self._token()}
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        try:
            s.connect((self.host, self.port))
            s.sendall((json.dumps(req) + "\n").encode("utf-8"))
            data = s.recv(65536)
        finally:
            s.close()
        res = json.loads(data)
        if not res.get("ok"):
            raise RuntimeError(res.get("error", "rpc error"))
        return res.get("result", {})

    def ping(self):
        return self.rpc("ping")

    def state(self):
        return self.rpc("state")

    def exec(self, code):
        return self.rpc("exec", {"code": code})

    def snapshot(self, path):
        return self.rpc("snapshot", {"path": path})
