import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(BASE, "runs")
LOGS = os.path.join(RUNS, "logs")
AGENT_LOG = os.path.join(LOGS, "agent.jsonl")
BRIDGE_LOG = os.path.join(LOGS, "bridge.jsonl")
os.makedirs(LOGS, exist_ok=True)

BRIDGE_HOST = os.environ.get("PMTVA_BRIDGE_HOST", "127.0.0.1")
BRIDGE_PORT = int(os.environ.get("PMTVA_BRIDGE_PORT", "58200"))
TOKEN_FILE = os.environ.get("PMTVA_BRIDGE_TOKEN_FILE", os.path.join(os.environ.get("TEMP", "."), "pmtva_bridge.token"))

DESKTOP_NAME = os.environ.get("PMTVA_AGENT_DESKTOP", "PMTVA-Agent")
