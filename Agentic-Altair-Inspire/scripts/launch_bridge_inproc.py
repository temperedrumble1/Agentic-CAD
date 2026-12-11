# Launcher para bridge in-proc dentro de hwx (API-first)
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from AltairAgentBridge import bridge_inproc
import time
try:
    while True:
        time.sleep(60)
except KeyboardInterrupt:
    pass
