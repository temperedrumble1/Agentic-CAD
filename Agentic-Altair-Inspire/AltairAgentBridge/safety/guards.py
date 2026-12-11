"""Guards: forbid global input mechanisms and enforce target verification."""
import sys

FORBIDDEN = [
    "pyautogui",
    "pynput",
    "keyboard",
    "mouse",
    "pywinauto",
    "uiautomation",
    "ahk",
    "autoit",
    "pyHook",
    "pyhk",
]

_installed = False
_finder = None


class GlobalInputForbidden(Exception):
    pass


class _ImportBlocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname and fullname.split(".")[0] in FORBIDDEN:
            raise GlobalInputForbidden(f"Import of {fullname} is forbidden")
        return None


def forbid_global_input():
    """Install an import hook that blocks global input-injection libraries.

    Idempotent: safe to call from every runtime entrypoint.
    """
    global _installed, _finder
    for name in FORBIDDEN:
        if name in sys.modules:
            raise GlobalInputForbidden(f"Module {name} already imported")
    if _installed and _finder is not None:
        return _finder
    _finder = _ImportBlocker()
    sys.meta_path.insert(0, _finder)
    _installed = True
    return _finder


def install_guards():
    """Alias used by runtime entrypoints (bridge, batch, launch)."""
    return forbid_global_input()


class Target:
    def __init__(self, app="Altair Inspire", pid=None, hwnd=None, desktop=None, window=None):
        self.app = app
        self.pid = pid
        self.hwnd = hwnd
        self.desktop = desktop
        self.window = window

    def verify(self, ctx):
        for k in ("pid", "hwnd", "desktop"):
            vself = getattr(self, k)
            vctx = ctx.get(k) if isinstance(ctx, dict) else getattr(ctx, k, None)
            if vself is not None and vctx is not None and str(vself) != str(vctx):
                raise ValueError(f"target mismatch {k}: {vself}!={vctx}")
        return True
