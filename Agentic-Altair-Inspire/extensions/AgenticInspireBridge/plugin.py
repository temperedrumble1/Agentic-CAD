"""AgenticInspireBridge in-process JSON-RPC."""
import os, time

def _mark_import():
    try:
        _lf = (os.environ.get("AGENTIC_INSPIRE_BRIDGE_LOG") or os.environ.get("PMTVA_BRIDGE_LOG") or os.path.join(os.environ.get("TEMP", "."), "agentic_inspire_bridge.log"))
        with open(_lf, "a", encoding="utf-8") as _f:
            _f.write("%s MARKER plugin.py imported pid=%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), os.getpid()))
    except Exception:
        pass

_mark_import()
import json, socket, threading, traceback
_FORBIDDEN = ("pyautogui","pynput","keyboard","mouse","pywinauto","uiautomation","ahk","autoit","pyHook","pyhk")
class _Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname and fullname.split(".")[0] in _FORBIDDEN:
            raise ImportError("global input forbidden: %s" % fullname)
        return None
if not any(getattr(f,"__class__",None).__name__=="_Blocker" for f in __import__("sys").meta_path):
    __import__("sys").meta_path.insert(0, _Blocker())
def _tmpf(nuevo,viejo):
    b=os.environ.get("TEMP","."); n=os.path.join(b,nuevo); v=os.path.join(b,viejo)
    return v if (not os.path.exists(n) and os.path.exists(v)) else n
HOST="127.0.0.1"
PORT=int(os.environ.get("AGENTIC_INSPIRE_BRIDGE_PORT") or os.environ.get("PMTVA_BRIDGE_PORT") or "58200")
TOKEN_FILE=(os.environ.get("AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE") or os.environ.get("PMTVA_BRIDGE_TOKEN_FILE") or _tmpf("agentic_inspire_bridge.token","pmtva_bridge.token"))
LOG_FILE=(os.environ.get("AGENTIC_INSPIRE_BRIDGE_LOG") or os.environ.get("PMTVA_BRIDGE_LOG") or os.path.join(os.environ.get("TEMP","."),"agentic_inspire_bridge.log"))
_server=None
_EXEC_NS={}
def _log(m):
    try:
        with open(LOG_FILE,"a",encoding="utf-8") as f: f.write("%s %s\n"%(time.strftime("%Y-%m-%dT%H:%M:%S"),m))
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
def _ins(): from hwx import inspire; return inspire
def _state():
    ins=_ins(); m=ins.getActiveModel(); st={"has_model":m is not None}
    if not m: return st
    try: st["file"]=m.getFilePath()
    except Exception as e: st["file_err"]=str(e)
    try: st["parts"]=len(list(m.parts))
    except Exception as e: st["parts_err"]=str(e)
    try: st["mass"]=float(m.getMass())
    except Exception as e: st["mass_err"]=str(e)
    return st
def _exec(params):
    code=params.get("code",""); ins=_ins(); ns={"inspire":ins}
    try: import hwx; ns["hwx"]=hwx
    except Exception: pass
    ns.update(_EXEC_NS)
    exec(compile(code,"<agent>","exec"), ns)
    _EXEC_NS={k:v for k,v in ns.items() if k not in ("__builtins__",)}
    return {"result":_jsonable(ns.get("result"))}
def _snap(params):
    p=params.get("path"); from hwx.inspire.gui import saveSnapShot; saveSnapShot(p)
    if not os.path.exists(p): raise RuntimeError("no file")
    return {"path":p,"size":os.path.getsize(p)}
def _ping(params): return {"pid":os.getpid(),"port":PORT,"time":time.time()}
HANDLERS={"ping":_ping,"exec":_exec,"snapshot":_snap,"state":_state}
def _handle(req):
    t=_token()
    if t and req.get("token")!=t: raise PermissionError("bad token")
    fn=HANDLERS.get(req.get("method"))
    if not fn: raise ValueError("unknown")
    return fn(req.get("params") or {})
def _serve(s,stop):
    while not stop.is_set():
        try:
            s.settimeout(1.0)
            try: c,a=s.accept()
            except socket.timeout: continue
            c.settimeout(300.0); buf=b""
            while b"\n" not in buf:
                ch=c.recv(65536); 
                if not ch: break
                buf+=ch
            line=buf.split(b"\n",1)[0].decode("utf-8","replace")
            try: req=json.loads(line)
            except Exception as e: rep={"ok":False,"error":"bad json"}
            else:
                rid=req.get("id")
                try: rep={"id":rid,"ok":True,"result":_jsonable(_handle(req))}
                except Exception: rep={"id":rid,"ok":False,"error":traceback.format_exc()}
            c.sendall((json.dumps(rep)+"\n").encode("utf-8")); c.close()
        except Exception as e: _log("loop err"); time.sleep(0.5)
def _start():
    global _server
    if _server: return
    stop=threading.Event(); s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind((HOST,PORT)); s.listen(8)
    t=threading.Thread(target=_serve,args=(s,stop),daemon=True); t.start(); _server={"socket":s,"thread":t,"stop":stop}; _log("started")
try: _start()
except Exception as e: _log("start fail")
def onExtensionUnload():
    try:
        if _server: _server["stop"].set(); _server["socket"].close()
    except Exception: pass
