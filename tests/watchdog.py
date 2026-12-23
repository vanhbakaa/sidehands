"""Counts everything that would disturb the person: injected mouse/keyboard events and foreground changes.

Only the "injected" flag of each event is looked at; keys are never read or stored.
usage: python watchdog.py <seconds>   (pressing Enter ends it earlier)
"""
import ctypes as C
import ctypes.wintypes as W
import json
import sys
import threading
import time

u, k = C.WinDLL("user32"), C.WinDLL("kernel32")
k.OpenProcess.restype = W.HANDLE
u.GetForegroundWindow.restype = W.HWND
HOOK = C.WINFUNCTYPE(C.c_ssize_t, C.c_int, W.WPARAM, W.LPARAM)
EVENT = C.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
u.SetWindowsHookExW.argtypes = C.c_int, HOOK, W.HINSTANCE, W.DWORD
u.CallNextHookEx.argtypes = W.HANDLE, C.c_int, W.WPARAM, W.LPARAM
u.CallNextHookEx.restype = C.c_ssize_t
u.SetWinEventHook.argtypes = W.DWORD, W.DWORD, W.HMODULE, EVENT, W.DWORD, W.DWORD, W.DWORD
seen = {"injected_mouse": 0, "injected_keys": 0, "foreground": [], "injected_at": []}


@HOOK
def mouse(n, wp, lp):
    if n >= 0 and C.cast(lp, C.POINTER(W.DWORD))[3] & 3:
        seen["injected_mouse"] += 1
        seen["injected_at"].append(round(time.time() - t0, 1))
    return u.CallNextHookEx(None, n, wp, lp)


@HOOK
def keys(n, wp, lp):
    if n >= 0 and C.cast(lp, C.POINTER(W.DWORD))[2] & 0x12:
        seen["injected_keys"] += 1
        seen["injected_at"].append(round(time.time() - t0, 1))
    return u.CallNextHookEx(None, n, wp, lp)


@EVENT
def front(_h, _e, hwnd, *_):
    """Windows also sends this event when a window becomes the active one of its own app in the background. The person keeps
    the focus then: the foreground window is still the same, and no event about its return follows."""
    global now, notice
    was, now = now, u.GetForegroundWindow()
    if now == was != hwnd:
        notice = hwnd, time.time() - t0
        return
    if now == was and notice and time.time() - t0 - notice[1] < 0.5:  # later events are the person's own app talking about itself
        note(*notice, "came back at once")
    notice = None
    note(hwnd, time.time() - t0)


def note(hwnd, at, how=""):
    pid = W.DWORD()
    u.GetWindowThreadProcessId(W.HWND(hwnd), C.byref(pid))
    p, name, n = k.OpenProcess(0x1000, False, pid), C.create_unicode_buffer(260), W.DWORD(260)
    k.QueryFullProcessImageNameW(W.HANDLE(p), 0, name, C.byref(n))
    k.CloseHandle(W.HANDLE(p))
    seen["foreground"].append([round(at, 2), pid.value, name.value.rsplit("\\", 1)[-1], hwnd] + [how] * bool(how))


ok = u.SetWindowsHookExW(14, mouse, None, 0), u.SetWindowsHookExW(13, keys, None, 0), u.SetWinEventHook(3, 3, None, front, 0, 0, 0)
seen["hooks"] = all(ok)
now, notice = u.GetForegroundWindow(), None
done = threading.Event()
threading.Thread(target=lambda: sys.stdin and sys.stdin.readline() and done.set(), daemon=True).start()
print("ready", flush=True)
t0 = time.time()
end, m = t0 + float(sys.argv[1]), W.MSG()
while time.time() < end and not done.is_set():
    while u.PeekMessageW(C.byref(m), None, 0, 0, 1):
        u.DispatchMessageW(C.byref(m))
    time.sleep(0.005)
print(json.dumps(seen))
