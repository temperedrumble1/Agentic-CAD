"""Quick demo autonomous run."""
from AltairAgentBridge.inspire import BridgeClient
from AltairAgentBridge.run_cycle import converge_cycle
from AltairAgentBridge.observation import Logger
from AltairAgentBridge.config import AGENT_LOG

if __name__ == '__main__':
    c = BridgeClient()
    log = Logger(AGENT_LOG)
    log.log({'event':'demo_start'})
    # expects bridge running in hwx
    try:
        st = c.state()
        log.log({'event':'state','st':st})
    except Exception as e:
        log.log({'event':'err','msg':str(e)})
    print('done')
