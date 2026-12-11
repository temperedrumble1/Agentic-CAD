"""State machine for takeover control."""
STATES = {"IDLE", "AGENT_RUNNING", "AGENT_PAUSED", "USER_CONTROL", "AGENT_RESUMING", "AGENT_STOPPED", "ERROR"}

class State:
    def __init__(self):
        self._s = "IDLE"
        self._cb = []

    def register(self, cb):
        self._cb.append(cb)
        return cb

    def set(self, s, reason=""):
        if s not in STATES:
            raise ValueError(f"invalid state: {s}")
        old = self._s
        if old == s:
            return old
        self._s = s
        for cb in self._cb:
            try:
                cb(old, s, reason)
            except Exception:
                pass
        return old

    def get(self):
        return self._s
