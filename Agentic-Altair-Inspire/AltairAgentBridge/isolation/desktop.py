"""Win32 desktop isolation helpers.

Provides REAL hidden-desktop isolation: a child process is created on a
dedicated Win32 desktop via CreateProcessW + STARTUPINFO.lpDesktop.  Note
that Python's ``subprocess.STARTUPINFO`` does NOT expose ``lpDesktop`` (it
silently accepts the attribute and the OS ignores it), so subprocess-based
launching cannot isolate input.  Use :func:`launch_on_desktop` instead.
"""
import ctypes
import os
import subprocess
import threading
import time
from ctypes import wintypes

GENERIC_ALL = 0x10000000
DESKTOP_SWITCHDESKTOP = 0x0100
DESKTOP_CREATEMENU = 0x0004
DESKTOP_CREATEWINDOW = 0x0002
DESKTOP_ENUMERATE = 0x0040
DESKTOP_HOOKCONTROL = 0x0008
DESKTOP_JOURNALPLAYBACK = 0x0020
DESKTOP_JOURNALRECORD = 0x0010
DESKTOP_READOBJECTS = 0x0001
DESKTOP_WRITEOBJECTS = 0x0080

ACCESS = (DESKTOP_SWITCHDESKTOP | DESKTOP_CREATEMENU | DESKTOP_CREATEWINDOW |
          DESKTOP_ENUMERATE | DESKTOP_HOOKCONTROL | DESKTOP_JOURNALPLAYBACK |
          DESKTOP_JOURNALRECORD | DESKTOP_READOBJECTS | DESKTOP_WRITEOBJECTS)

UOI_NAME = 2
STARTF_USESHOWWINDOW = 0x00000001
STARTF_USESTDHANDLES = 0x00000100

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

# Keep desktop handles alive for the process lifetime so the desktop is not
# destroyed between launches.
_desktop_cache = {}
_cache_lock = threading.Lock()


class STARTUPINFO(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong), ("lpReserved", ctypes.c_wchar_p),
        ("lpDesktop", ctypes.c_wchar_p), ("lpTitle", ctypes.c_wchar_p),
        ("dwX", ctypes.c_ulong), ("dwY", ctypes.c_ulong),
        ("dwXSize", ctypes.c_ulong), ("dwYSize", ctypes.c_ulong),
        ("dwXCountChars", ctypes.c_ulong), ("dwYCountChars", ctypes.c_ulong),
        ("dwFillAttribute", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
        ("wShowWindow", ctypes.c_ushort), ("cbReserved2", ctypes.c_ushort),
        ("lpReserved2", ctypes.c_void_p), ("hStdInput", ctypes.c_void_p),
        ("hStdOutput", ctypes.c_void_p), ("hStdError", ctypes.c_void_p),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", ctypes.c_void_p), ("hThread", ctypes.c_void_p),
        ("dwProcessId", ctypes.c_ulong), ("dwThreadId", ctypes.c_ulong),
    ]


def _name_of(hdesk):
    buf = ctypes.create_unicode_buffer(256)
    needed = ctypes.c_ulong(0)
    if _user32.GetUserObjectInformationW(hdesk, UOI_NAME, buf,
                                         ctypes.sizeof(buf), ctypes.byref(needed)):
        return buf.value
    return None


def current_desktop_name():
    h = _user32.GetThreadDesktop(_kernel32.GetCurrentThreadId())
    return _name_of(h)


def input_desktop_name():
    h = _user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    name = _name_of(h) if h else None
    if h:
        _user32.CloseDesktop(h)
    return name


def ensure_desktop(name):
    """Open the named desktop, creating it if missing. Handle is cached."""
    with _cache_lock:
        h = _desktop_cache.get(name)
        if h:
            return h
        h = _user32.OpenDesktopW(ctypes.c_wchar_p(name), 0, False, ACCESS)
        created = False
        if not h:
            h = _user32.CreateDesktopW(ctypes.c_wchar_p(name), None, None, 0, ACCESS, None)
            created = bool(h)
        if not h:
            raise ctypes.WinError()
        _desktop_cache[name] = h
        return h


def release_desktop(name):
    with _cache_lock:
        h = _desktop_cache.pop(name, None)
        if h:
            _user32.CloseDesktop(h)
    return True


def _open_file_write(path):
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x1
    FILE_SHARE_WRITE = 0x2
    FILE_SHARE_DELETE = 0x4
    CREATE_ALWAYS = 0x2
    FILE_ATTRIBUTE_NORMAL = 0x80
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    h = _kernel32.CreateFileW(
        ctypes.c_wchar_p(os.path.abspath(path)),
        GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        None, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, None,
    )
    invalid = ctypes.c_void_p(-1).value
    if h == invalid or h == -1 or h == 0xFFFFFFFFFFFFFFFF or not h:
        raise ctypes.WinError()
    return h


def launch_on_desktop(command, desktop_name, cwd=None, hidden=True,
                      stdout=None, stderr=None):
    """Create a process attached to ``desktop_name`` (input-isolated).

    ``command`` may be a list (argv) or a string (command line).
    ``stdout``/``stderr`` may be file paths; the child's handles are
    redirected there (useful to capture Qt/hwx diagnostics).
    Returns a dict with pid, handles and the desktop name.
    """
    hdesk = ensure_desktop(desktop_name)
    if isinstance(command, (list, tuple)):
        cmdline = subprocess.list2cmdline([str(c) for c in command])
    else:
        cmdline = str(command)
    buf = ctypes.create_unicode_buffer(cmdline)
    si = STARTUPINFO()
    si.cb = ctypes.sizeof(STARTUPINFO)
    si.lpDesktop = desktop_name
    if hidden:
        si.dwFlags |= STARTF_USESHOWWINDOW
        si.wShowWindow = 0
    hOut, hErr = None, None
    try:
        if stdout:
            hOut = _open_file_write(stdout)
            si.hStdOutput = hOut
        if stderr:
            hErr = _open_file_write(stderr)
            si.hStdError = hErr
        if hOut or hErr:
            si.dwFlags |= STARTF_USESTDHANDLES
            si.hStdInput = _kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        pi = PROCESS_INFORMATION()
        cwd_buf = ctypes.c_wchar_p(cwd) if cwd else None
        ok = _kernel32.CreateProcessW(
            None, buf, None, None, bool(hOut or hErr), 0, None, cwd_buf,
            ctypes.byref(si), ctypes.byref(pi),
        )
    except Exception:
        raise
    finally:
        # parent copies closed; the child keeps its inherited duplicates
        if hOut:
            _kernel32.CloseHandle(hOut)
        if hErr:
            _kernel32.CloseHandle(hErr)
    if not ok:
        raise ctypes.WinError()
    return {
        "pid": int(pi.dwProcessId),
        "hProcess": pi.hProcess,
        "hThread": pi.hThread,
        "hdesk": hdesk,
        "desktop": desktop_name,
        "cmd": cmdline,
    }


class Desktop:
    def __init__(self, name="AgenticInspire-Agent"):
        self.name = name
        self.hdesk = None
        self._old = None

    def create(self):
        self.hdesk = _user32.CreateDesktopW(
            ctypes.c_wchar_p(self.name), None, None, 0, ACCESS, None
        )
        if not self.hdesk:
            raise ctypes.WinError()
        return self.hdesk

    def open(self):
        self.hdesk = _user32.OpenDesktopW(
            ctypes.c_wchar_p(self.name), 0, False, ACCESS
        )
        if not self.hdesk:
            raise ctypes.WinError()
        return self.hdesk

    def ensure(self):
        self.hdesk = ensure_desktop(self.name)
        return self.hdesk

    def name_of(self):
        return _name_of(self.hdesk) if self.hdesk else None

    def attach_thread(self):
        tid = _kernel32.GetCurrentThreadId()
        self._old = _user32.GetThreadDesktop(wintypes.DWORD(tid))
        if self.hdesk and not _user32.SetThreadDesktop(self.hdesk):
            raise ctypes.WinError()

    def switch_to(self):
        if not self.hdesk:
            raise RuntimeError("no desktop handle")
        if not _user32.SwitchDesktop(self.hdesk):
            raise ctypes.WinError()

    def switch_back(self):
        if self._old:
            _user32.SwitchDesktop(self._old)
            self._old = None

    def close(self):
        if self.hdesk:
            _user32.CloseDesktop(self.hdesk)
            self.hdesk = None
        self._old = None
