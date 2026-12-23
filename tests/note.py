"""A note pad of one field, for test_background.py. It opens with the text it is given, like an editor that brings back a note."""
import ctypes
import sys
from ctypes import wintypes as t

u = ctypes.windll.user32
u.CreateWindowExW.restype = t.HWND
u.CreateWindowExW.argtypes = [t.DWORD, t.LPCWSTR, t.LPCWSTR, t.DWORD, *[ctypes.c_int] * 4, t.HWND, t.HMENU, t.HINSTANCE, t.LPVOID]
h = u.CreateWindowExW(0, "EDIT", " ".join(sys.argv[1:]), 0x10CF0004, 260, 260, 420, 220, None, None, None, None)  # visible, several lines
m = t.MSG()
while u.IsWindow(t.HWND(h)) and u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
    u.TranslateMessage(ctypes.byref(m))
    u.DispatchMessageW(ctypes.byref(m))
