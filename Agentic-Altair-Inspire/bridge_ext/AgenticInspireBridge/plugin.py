import itertools
import json
import os
import socket
import sys
import threading
import time
import traceback
from queue import Empty, Queue

repo = os.path.join(os.path.dirname(__file__), '..', '..')
repo = os.path.abspath(repo)
if repo not in sys.path:
    sys.path.insert(0, repo)

def _env(nuevo, viejo, defecto=None):
    """Variable AGENTIC_INSPIRE_* con fallback a la antigua PMTVA_*."""
    return os.environ.get(nuevo) or os.environ.get(viejo) or defecto


def _temp_file(nuevo, viejo):
    """Archivo en %TEMP%: el nuevo; si no existe y el viejo si, el viejo (compat)."""
    base = os.environ.get('TEMP', '.')
    n, v = os.path.join(base, nuevo), os.path.join(base, viejo)
    return v if (not os.path.exists(n) and os.path.exists(v)) else n

LOG_PATH = os.path.join(os.environ.get('TEMP', '.'), 'agentic_inspire_bridge_plugin.log')
_SELF_FILE = globals().get('__file__') or '<plugin>'
STATE_PATH = os.path.join(os.environ.get('TEMP', '.'), 'agentic_inspire_bridge.state.json')
HOST = '127.0.0.1'
BASE_PORT = int(_env('AGENTIC_INSPIRE_BRIDGE_PORT', 'PMTVA_BRIDGE_PORT', '58201'))

# --- Long-job policy (Fase 2). All values are overridable at runtime via the
# --- 'job_config' handler and at load time via environment variables.
# RPC_WAIT_DEFAULT: how long a synchronous RPC (exec/state/snapshot) waits on
# the main thread before returning a 'job_timeout'. Locked to the client wait,
# NOT to the operation itself: a timed-out operation keeps running and its
# result stays retrievable by id.
# EXEC_LIMIT: advisory execution ceiling (seconds). Cancellation is NOT
# supported by the underlying API, so this only flags over_limit; it never
# kills or drops a job. 0 = disabled.
# JOB_TTL: how long a finished result is kept before it is purged ('expired').
# JOB_EXPIRE_GRACE: how long the (result-less) expired record is kept so an
# expired id stays distinguishable from an unknown one.
# JOB_MAX: hard cap on retained job records (oldest finished are dropped).
RPC_WAIT_DEFAULT = float(_env('AGENTIC_INSPIRE_RPC_WAIT', 'PMTVA_RPC_WAIT', '120'))
EXEC_LIMIT = float(_env('AGENTIC_INSPIRE_EXEC_LIMIT', 'PMTVA_EXEC_LIMIT', '0'))
JOB_TTL = float(_env('AGENTIC_INSPIRE_JOB_TTL', 'PMTVA_JOB_TTL', '1800'))
JOB_EXPIRE_GRACE = float(_env('AGENTIC_INSPIRE_JOB_EXPIRE_GRACE', 'PMTVA_JOB_EXPIRE_GRACE', '600'))
JOB_MAX = int(_env('AGENTIC_INSPIRE_JOB_MAX', 'PMTVA_JOB_MAX', '500'))

PROTO_VERSION = 2


def _log(stage, msg):
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write('[%s][pid=%d] module=%s stage=%s %s\n' % (
                time.strftime('%Y-%m-%d %H:%M:%S'), os.getpid(), _SELF_FILE, stage, msg))
    except Exception:
        pass


def _token():
    try:
        fp = _env('AGENTIC_INSPIRE_BRIDGE_TOKEN_FILE', 'PMTVA_BRIDGE_TOKEN_FILE') or _temp_file('agentic_inspire_bridge.token', 'pmtva_bridge.token')
        with open(fp) as f:
            return f.read().strip()
    except Exception:
        return None


def _thread_name():
    return threading.current_thread().name


_EXEC_NS = {}
_server = None  # module-local view; authoritative handle lives on hwx module


def _ins():
    import hwx.inspire as inspire
    return inspire


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(x) for x in obj]
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    try:
        return str(obj)
    except Exception:
        return repr(obj)


class BridgeError(Exception):
    # Distinguishable error carrier. 'code' is machine-readable and stable:
    #   bad_token, unknown_method, no_dispatcher, job_timeout, job_active,
    #   job_failed, unknown_job, job_expired, exec_error.
    def __init__(self, code, message, job_id=None, extra=None):
        super().__init__(message)
        self.code = code
        self.job_id = job_id
        self.extra = extra or {}


# ---------------------------------------------------------------------------
# Main-thread dispatcher.
# Altair's Python API drives Qt widgets (Qt6Core/Qt6Gui), which are NOT
# thread-safe: calling model/gui API from a worker thread corrupts Qt state and
# hard-crashes the process (confirmed: access violation in Qt6Core.dll). All
# Inspire API calls are therefore marshalled onto the Qt application thread via
# a queued signal, while the TCP/RPC plumbing stays on background threads.
# ---------------------------------------------------------------------------
try:
    from PyQt6.QtCore import QObject, pyqtSignal, Qt
    _QT_OK = True
    _QT_IMPORT_ERR = None
except Exception:
    _QT_OK = False
    _QT_IMPORT_ERR = traceback.format_exc()

_disp = None
_disp_lock = threading.Lock()
_jobs = {}
_jobs_lock = threading.Lock()
_job_seq = itertools.count(1)


class _Job:
    # Explicit states: queued -> running -> {succeeded | failed}.
    # A finished record may later become 'expired' (result purged) and then be
    # dropped (becomes unknown). 'cancelled' is intentionally NOT used: the
    # Inspire API cannot safely stop a running operation, so we never claim it.
    def __init__(self, jid, method, fn):
        self.jid = jid
        self.method = method
        self.fn = fn
        self.state = 'queued'
        self.submit_thread = _thread_name()
        self.exec_thread = None
        self.t_queued = time.time()
        self.t_started = None
        self.t_finished = None
        self.t_expired = None
        self.timed_out = False
        self.result = None
        self.exc = None
        self.done = threading.Event()


if _QT_OK:
    class _Dispatcher(QObject):
        _wake = pyqtSignal()

        def __init__(self):
            super().__init__()
            self._queue = Queue()
            self.created_thread = _thread_name()
            self._wake.connect(self._drain, Qt.ConnectionType.QueuedConnection)

        def submit(self, job):
            self._queue.put(job)
            self._wake.emit()

        def _drain(self):
            while True:
                try:
                    job = self._queue.get_nowait()
                except Empty:
                    return
                job.state = 'running'
                job.exec_thread = _thread_name()
                job.t_started = time.time()
                _log('job_started', 'id=%d method=%s exec_thread=%s' % (
                    job.jid, job.method, job.exec_thread))
                try:
                    job.result = job.fn()
                    job.state = 'succeeded'
                except Exception:
                    job.exc = traceback.format_exc()
                    job.state = 'failed'
                finally:
                    job.t_finished = time.time()
                    dur = job.t_finished - job.t_started
                    job.done.set()
                    _log('job_finished', 'id=%d method=%s state=%s dur=%.3fs' % (
                        job.jid, job.method, job.state, dur))
                    if job.timed_out:
                        _log('job_late_done', 'id=%d method=%s state=%s exec_thread=%s' % (
                            job.jid, job.method, job.state, job.exec_thread))
                    if EXEC_LIMIT and dur > EXEC_LIMIT:
                        _log('job_over_limit', 'id=%d method=%s dur=%.3fs limit=%.1fs' % (
                            job.jid, job.method, dur, EXEC_LIMIT))
else:
    _Dispatcher = None


def _start_dispatcher():
    global _disp
    if not _QT_OK:
        _log('dispatcher_missing', 'PyQt6 unavailable: %s' % _QT_IMPORT_ERR)
        return
    with _disp_lock:
        if _disp is not None:
            return
        _disp = _Dispatcher()
        _log('dispatcher_ready', 'created_thread=%s' % _disp.created_thread)


def _prune_locked():
    # Called with _jobs_lock held. Enforces the retention policy:
    # finished -> expired (result purged) -> dropped (unknown).
    now = time.time()
    for jid in list(_jobs.keys()):
        job = _jobs.get(jid)
        if job is None:
            continue
        if job.state in ('succeeded', 'failed') and job.t_finished is not None:
            if (now - job.t_finished) > JOB_TTL:
                job.result = None
                job.exc = None
                job.state = 'expired'
                job.t_expired = now
        elif job.state == 'expired' and job.t_expired is not None:
            if (now - job.t_expired) > JOB_EXPIRE_GRACE:
                del _jobs[jid]
    if len(_jobs) > JOB_MAX:
        for jid in sorted(_jobs.keys()):
            if len(_jobs) <= JOB_MAX:
                break
            job = _jobs.get(jid)
            if job is not None and job.state in ('succeeded', 'failed', 'expired'):
                del _jobs[jid]


def _submit(method, fn):
    # Register + enqueue a job exactly once. Never called twice for the same
    # operation; retrieval handlers never submit.
    if _disp is None:
        raise BridgeError('no_dispatcher', 'dispatcher not available')
    jid = next(_job_seq)
    job = _Job(jid, method, fn)
    with _jobs_lock:
        _prune_locked()
        _jobs[jid] = job
    _log('job_submitted', 'id=%d method=%s submit_thread=%s' % (jid, method, job.submit_thread))
    _disp.submit(job)
    return job


def _wait_job(job, wait):
    # Wait at most 'wait' seconds. On expiry the job is flagged (timed_out) and
    # a 'job_timeout' BridgeError carrying the job id is raised; the operation
    # is NOT resubmitted and keeps running on the main thread.
    if job.done.wait(wait):
        if job.exc:
            raise BridgeError('exec_error', job.exc, job_id=job.jid, extra={'state': 'failed'})
        return job.result
    job.timed_out = True
    _log('job_timeout', 'id=%d method=%s waited=%.1fs (NOT re-run)' % (job.jid, job.method, wait))
    raise BridgeError(
        'job_timeout',
        'job %d exceeded RPC wait %.1fs; poll job_status/job_result with this job_id' % (job.jid, wait),
        job_id=job.jid, extra={'state': job.state, 'method': job.method})


def _call_main(method, fn, timeout=None):
    # Back-compat helper for short main-thread calls (state/snapshot).
    wait = RPC_WAIT_DEFAULT if timeout is None else float(timeout)
    job = _submit(method, fn)
    result = _wait_job(job, wait)
    return result, job.exec_thread


def _job_lookup(jid, allow_expired=False):
    with _jobs_lock:
        _prune_locked()
        job = _jobs.get(jid)
    if job is None:
        raise BridgeError('unknown_job', 'unknown job id: %r' % (jid,))
    if job.state == 'expired' and not allow_expired:
        raise BridgeError('job_expired', 'job %s result expired (purged after ttl)' % (jid,), job_id=jid)
    return job


def _job_view(job):
    dur = None
    if job.t_started is not None and job.t_finished is not None:
        dur = job.t_finished - job.t_started
    return {
        'job_id': job.jid,
        'method': job.method,
        'state': job.state,
        'submit_thread': job.submit_thread,
        'exec_thread': job.exec_thread,
        't_queued': job.t_queued,
        't_started': job.t_started,
        't_finished': job.t_finished,
        'duration': dur,
        'timed_out': job.timed_out,
        'exec_limit': EXEC_LIMIT,
        'over_limit': bool(EXEC_LIMIT and dur is not None and dur > EXEC_LIMIT),
    }


def _ping(params=None):
    with _jobs_lock:
        n = len(_jobs)
    return {'pid': os.getpid(), 'port': _server['port'] if _server else None,
            'time': time.time(), 'thread': _thread_name(),
            'proto': PROTO_VERSION, 'jobs': n}


def _state(params=None):
    def work():
        ins = _ins()
        m = ins.getActiveModel()
        st = {'has_model': m is not None}
        if not m:
            return st
        try:
            st['file'] = m.getFilePath()
        except Exception as e:
            st['file_err'] = str(e)
        try:
            st['parts'] = len(list(m.parts))
        except Exception as e:
            st['parts_err'] = str(e)
        try:
            st['mass'] = float(m.getMass())
        except Exception as e:
            st['mass_err'] = str(e)
        return st
    st, exect = _call_main('state', work)
    st['_exec_thread'] = exect
    st['_rpc_thread'] = _thread_name()
    return st


def _exec_work(code):
    def work():
        global _EXEC_NS
        ns = {'inspire': _ins()}
        try:
            import hwx
            ns['hwx'] = hwx
        except Exception:
            pass
        ns.update(_EXEC_NS)
        exec(compile(code, '<agent>', 'exec'), ns)
        _EXEC_NS = {k: v for k, v in ns.items() if k != '__builtins__'}
        return {'result': _jsonable(ns.get('result'))}
    return work


def _exec(params=None):
    params = params or {}
    code = params.get('code', '')
    wait = params.get('wait')
    wait = RPC_WAIT_DEFAULT if wait is None else float(wait)
    job = _submit('exec', _exec_work(code))
    out = dict(_wait_job(job, wait) or {})
    out['job_id'] = job.jid
    out['_exec_thread'] = job.exec_thread
    out['_rpc_thread'] = _thread_name()
    return out


def _exec_async(params=None):
    params = params or {}
    code = params.get('code', '')
    job = _submit('exec', _exec_work(code))
    view = _job_view(job)
    return {'job_id': job.jid, 'state': view['state'], 'method': 'exec'}


def _job_status(params=None):
    params = params or {}
    job = _job_lookup(params.get('job_id'), allow_expired=True)
    return _job_view(job)


def _job_result(params=None):
    params = params or {}
    job = _job_lookup(params.get('job_id'))
    if job.state in ('queued', 'running'):
        raise BridgeError('job_active', 'job %d still %s' % (job.jid, job.state),
                          job_id=job.jid, extra={'state': job.state})
    if job.state == 'failed':
        raise BridgeError('job_failed', 'job %d failed' % (job.jid,),
                          job_id=job.jid, extra={'state': 'failed', 'traceback': job.exc})
    dur = (job.t_finished - job.t_started) if (job.t_started is not None and job.t_finished is not None) else None
    return {'job_id': job.jid, 'state': 'succeeded', 'result': job.result, 'duration': dur}


def _job_config(params=None):
    global RPC_WAIT_DEFAULT, EXEC_LIMIT, JOB_TTL, JOB_EXPIRE_GRACE, JOB_MAX
    params = params or {}
    if params.get('rpc_wait') is not None:
        RPC_WAIT_DEFAULT = float(params['rpc_wait'])
    if params.get('exec_limit') is not None:
        EXEC_LIMIT = float(params['exec_limit'])
    if params.get('ttl') is not None:
        JOB_TTL = float(params['ttl'])
    if params.get('expiry_grace') is not None:
        JOB_EXPIRE_GRACE = float(params['expiry_grace'])
    if params.get('max') is not None:
        JOB_MAX = int(params['max'])
    return {'rpc_wait': RPC_WAIT_DEFAULT, 'exec_limit': EXEC_LIMIT,
            'ttl': JOB_TTL, 'expiry_grace': JOB_EXPIRE_GRACE, 'max': JOB_MAX}


def _snap(params=None):
    params = params or {}
    p = params.get('path')

    def fit():
        return bool(params.get('fit'))

    def work():
        ins = _ins()
        # D1 fix: gui.saveSnapShot returns a CACHED buffer unless the view is
        # redrawn first. Keep redrawView() before the capture (do not remove).
        try:
            ins.redrawView(True)
        except Exception:
            pass
        if fit():
            try:
                ins.fitView()
                ins.redrawView(True)
            except Exception:
                pass
        from hwx.inspire.gui import saveSnapShot
        try:
            saveSnapShot(p, fitToImage=fit())
        except TypeError:
            saveSnapShot(p)
        if not os.path.exists(p):
            raise RuntimeError('no file')
        b = b''
        try:
            b = open(p, 'rb').read(24)
        except Exception:
            pass
        dims = None
        if b[:8] == b'\x89PNG\r\n\x1a\n':
            import struct
            dims = list(struct.unpack('>II', b[16:24]))
        return {'path': p, 'size': os.path.getsize(p), 'dims': dims, 'redraw': True, 'fit': fit()}
    out, exect = _call_main('snapshot', work)
    out['_exec_thread'] = exect
    out['_rpc_thread'] = _thread_name()
    return out


def _register_unload():
    # Ensure the socket is released when the extension is unloaded, so a reload
    # can rebind the same port (idempotent).
    try:
        from hwx.inspire import gui
        em = gui.getExtensionManager()
        em.onUnload(stop_server)
        _log('onunload_registered', 'ok')
    except Exception:
        _log('onunload_register_error', traceback.format_exc())


def _shutdown(params=None):
    threading.Thread(target=stop_server, daemon=True).start()
    return {'stopping': True}


HANDLERS = {
    'ping': _ping,
    'state': _state,
    'exec': _exec,
    'exec_async': _exec_async,
    'job_status': _job_status,
    'job_result': _job_result,
    'job_config': _job_config,
    'snapshot': _snap,
    'shutdown': _shutdown,
}


def _handle(req):
    t = _token()
    if t and req.get('token') != t:
        raise BridgeError('bad_token', 'bad token')
    fn = HANDLERS.get(req.get('method'))
    if not fn:
        raise BridgeError('unknown_method', 'unknown method: %s' % req.get('method'))
    return fn(req.get('params') or {})


def _conn(c):
    # One connection per thread: lets clients poll job_status/job_result while
    # another job is still running on the main thread.
    try:
        c.settimeout(300.0)
        buf = b''
        while b'\n' not in buf:
            ch = c.recv(65536)
            if not ch:
                break
            buf += ch
        line = buf.split(b'\n', 1)[0].decode('utf-8', 'replace')
        try:
            req = json.loads(line)
        except Exception:
            rep = {'ok': False, 'error': 'bad json'}
        else:
            rid = req.get('id')
            try:
                rep = {'id': rid, 'ok': True, 'result': _jsonable(_handle(req))}
            except BridgeError as e:
                rep = {'id': rid, 'ok': False, 'error': str(e), 'code': e.code}
                if e.job_id is not None:
                    rep['job_id'] = e.job_id
                rep.update(e.extra)
            except Exception:
                rep = {'id': rid, 'ok': False, 'error': traceback.format_exc()}
        c.sendall((json.dumps(rep) + '\n').encode('utf-8'))
    except Exception:
        _log('conn_err', traceback.format_exc())
    finally:
        try:
            c.close()
        except Exception:
            pass


def _serve(s, stop):
    while not stop.is_set():
        try:
            s.settimeout(1.0)
            try:
                c, a = s.accept()
            except socket.timeout:
                continue
            threading.Thread(target=_conn, args=(c,), daemon=True).start()
        except Exception:
            _log('loop_err', traceback.format_exc())
            time.sleep(0.5)


def _make_handle(s, stop, port):
    return {'socket': s, 'stop': stop, 'port': port}


def _get_prev_handle():
    for mod in (_safe_hwx(), sys):
        try:
            h = getattr(mod, '__agentic_inspire_bridge__', None)
            if h:
                return h
        except Exception:
            pass
    return None


def _store_handle(handle):
    for mod in (_safe_hwx(), sys):
        if mod is None:
            continue
        try:
            setattr(mod, '__agentic_inspire_bridge__', handle)
        except Exception:
            pass


def _clear_handle(handle):
    for mod in (_safe_hwx(), sys):
        if mod is None:
            continue
        try:
            if getattr(mod, '__agentic_inspire_bridge__', None) is handle:
                delattr(mod, '__agentic_inspire_bridge__')
        except Exception:
            pass


def _safe_hwx():
    try:
        import hwx
        return hwx
    except Exception:
        return None


def _close_handle(handle):
    if not handle:
        return
    _clear_handle(handle)
    try:
        handle['stop'].set()
    except Exception:
        pass
    try:
        handle['socket'].close()
    except Exception:
        pass


def stop_server():
    global _server
    if _server:
        _close_handle(_server)
        _server = None
        _log('server_stopped', 'closed by stop_server')
    try:
        if os.path.exists(STATE_PATH):
            os.remove(STATE_PATH)
    except Exception:
        pass


def _bind_port():
    for port in range(BASE_PORT, BASE_PORT + 50):
        s = socket.socket()
        try:
            s.bind((HOST, port))
            s.listen(8)
            return s, port
        except OSError:
            try:
                s.close()
            except Exception:
                pass
            continue
    raise RuntimeError('no free port in range')


def _reap_prior():
    for port in range(BASE_PORT, BASE_PORT + 10):
        try:
            s = socket.create_connection((HOST, port), timeout=0.5)
        except Exception:
            continue
        try:
            s.sendall((json.dumps({'id': 0, 'method': 'shutdown', 'params': {}, 'token': _token()}) + '\n').encode())
            try:
                s.recv(2048)
            except Exception:
                pass
        except Exception:
            pass
        finally:
            try:
                s.close()
            except Exception:
                pass
    time.sleep(0.3)


def start_server():
    global _server
    prev = _get_prev_handle()
    if prev is not None:
        _log('reload', 'closing previous in-process server before rebind')
        _close_handle(prev)
    _reap_prior()
    stop = threading.Event()
    s, port = _bind_port()
    t = threading.Thread(target=_serve, args=(s, stop), daemon=True)
    t.start()
    _server = _make_handle(s, stop, port)
    _store_handle(_server)
    try:
        with open(STATE_PATH, 'w', encoding='utf-8') as f:
            json.dump({'pid': os.getpid(), 'port': port, 'module': _SELF_FILE,
                       'proto': PROTO_VERSION, 'ts': time.time()}, f)
    except Exception:
        pass
    _log('server_started', 'port=%d proto=%d' % (port, PROTO_VERSION))


def start():
    _start_dispatcher()
    start_server()
    _log('plugin_loaded', 'proto=%d port=%s rpc_wait=%.1f ttl=%.1f' % (
        PROTO_VERSION, _server['port'] if _server else None, RPC_WAIT_DEFAULT, JOB_TTL))


try:
    start()
except Exception:
    _log('start_error', traceback.format_exc())
