from AltairAgentBridge.safety.guards import forbid_global_input
try:
    forbid_global_input()
except Exception:
    pass

import json, os, socket, threading, time, traceback
try:
    from .safety import install_guards
    install_guards()
except Exception:
    pass
HOST="127.0.0.1"
from .envcompat import env, temp_file
PORT=int(env("AGENTIC_INSPIRE_BRIDGE_PORT","PMTVA_BRIDGE_PORT","58200"))
TOKEN_FILE=env("AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE","PMTVA_BRIDGE_TOKEN_FILE") or temp_file("agentic_inspire_bridge.token","pmtva_bridge.token")
LOG_FILE=env("AGENTIC_INSPIRE_BRIDGE_LOG","PMTVA_BRIDGE_LOG") or os.path.join(os.environ.get("TEMP","."),"agentic_inspire_bridge.log")
_server=None
_EXEC_NS={}
def _log(m):
    try:
        with open(LOG_FILE,"a",encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), m))
    except Exception: pass
def _token():
    try:
        with open(TOKEN_FILE,"r",encoding="utf-8") as f: return f.read().strip()
    except Exception: return ""
def _jsonable(v,d=0):
    if d>6: return repr(v)
    if v is None or isinstance(v,(bool,int,float,str)): return v
    if isinstance(v,(list,tuple)): return [_jsonable(x,d+1) for x in v]
    if isinstance(v,dict): return {str(k):_jsonable(x,d+1) for k,x in v.items()}
    return repr(v)
def _state(params=None):
    try:
        from hwx import inspire
        m=inspire.getActiveModel(); st={"has_model":m is not None}
        if not m: return st
        try: st["file"]=m.getFilePath()
        except Exception as e: st["file_err"]=str(e)
        try: st["parts"]=len(list(m.parts))
        except Exception as e: st["parts_err"]=str(e)
        try: st["mass"]=float(m.getMass())
        except Exception as e: st["mass_err"]=str(e)
        return st
    except Exception as e: return {"error":str(e)}
def _exec(params=None):
    global _EXEC_NS
    code=(params or {}).get("code","")
    from hwx import inspire
    ns={"inspire":inspire,"result":None}
    try: import hwx; ns["hwx"]=hwx
    except Exception: pass
    ns.update(_EXEC_NS)
    exec(compile(code,"<agent>","exec"), ns)
    _EXEC_NS={k:v for k,v in ns.items() if k not in ("__builtins__",)}
    return {"result":_jsonable(ns.get("result"))}
def _snap(params=None):
    p=(params or {}).get("path")
    if not p: raise ValueError("path required")
    from hwx.inspire.gui import saveSnapShot
    saveSnapShot(p)
    if not os.path.exists(p): raise RuntimeError("no file")
    return {"path":p,"size":os.path.getsize(p)}
def _ping(params=None): return {"pid":os.getpid(),"port":PORT,"time":time.time()}
HANDLERS={"ping":_ping,"exec":_exec,"state":_state,"snapshot":_snap}
def _handle(req):
    t=_token()
    if t and req.get("token")!=t: raise PermissionError("bad token")
    fn=HANDLERS.get(req.get("method"))
    if not fn: raise ValueError("unknown")
    return fn(req.get("params") or {})
def _serve(s,stop):
    while not stop.is_set():
        try:
            s.settimeout(0.5)
            try: c,a=s.accept()
            except socket.timeout: continue
            buf=b""
            while b"\n" not in buf:
                try: ch=c.recv(65536)
                except socket.timeout: break
                if not ch: break
                buf+=ch
            if b"\n" not in buf: c.close(); continue
            line=buf.split(b"\n",1)[0].decode("utf-8","replace")
            try: req=json.loads(line)
            except Exception: rep={"ok":False,"error":"bad json"}
            else:
                rid=req.get("id")
                try: rep={"id":rid,"ok":True,"result":_jsonable(_handle(req))}
                except Exception: rep={"id":rid,"ok":False,"error":traceback.format_exc()}
            try: c.sendall((json.dumps(rep)+"\n").encode("utf-8"))
            finally: c.close()
        except Exception: time.sleep(0.1)
def start():
    global _server
    if _server: return
    stop=threading.Event(); s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    try: s.bind((HOST,PORT)); s.listen(4)
    except Exception as e: _log("bind fail"); return
    t=threading.Thread(target=_serve,args=(s,stop),daemon=True); t.start(); _server={"s":s,"t":t,"stop":stop}; _log("started")
start()
