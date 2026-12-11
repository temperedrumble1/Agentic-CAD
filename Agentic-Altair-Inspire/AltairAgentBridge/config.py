import os

from .envcompat import env, temp_file

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(BASE, "runs")
LOGS = os.path.join(RUNS, "logs")
AGENT_LOG = os.path.join(LOGS, "agent.jsonl")
BRIDGE_LOG = os.path.join(LOGS, "bridge.jsonl")
os.makedirs(LOGS, exist_ok=True)

BRIDGE_HOST = env("AGENTIC_INSPIRE_BRIDGE_HOST", "PMTVA_BRIDGE_HOST", "127.0.0.1")
BRIDGE_PORT = int(env("AGENTIC_INSPIRE_BRIDGE_PORT", "PMTVA_BRIDGE_PORT", "58200"))
TOKEN_FILE = env("AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE", "PMTVA_BRIDGE_TOKEN_FILE") or temp_file("agentic_inspire_bridge.token", "pmtva_bridge.token")

DESKTOP_NAME = env("AGENTIC_INSPIRE_AGENT_DESKTOP", "PMTVA_AGENT_DESKTOP", "AgenticInspire-Agent")
