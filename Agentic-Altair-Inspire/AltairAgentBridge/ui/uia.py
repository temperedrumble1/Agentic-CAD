"""Minimal UIA helpers (targeted)."""
class UIAHelper:
    def __init__(self): pass
    def find_inspire_hwnd(self): return None
    def click_by_name(self, name): raise NotImplementedError
    def set_text(self, name, text): raise NotImplementedError
