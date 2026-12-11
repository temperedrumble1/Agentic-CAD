# Launcher para bridge in-proc dentro de hwx (API-first)
import sys
sys.path.insert(0, r"C:\PMTVA\Agentic-CAD\Agentic-Altair-Inspire")
from AltairAgentBridge import bridge_inproc
import time
try:
    while True:
        time.sleep(60)
except KeyboardInterrupt:
    pass
