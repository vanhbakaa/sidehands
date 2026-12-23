"""Finds apps by the name people call them, and starts them on the person's own desktop without taking the focus."""
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time

from . import win32 as w
from .errors import SideError

# Their background service answers a hidden start by opening a second copy on the person's desktop, focus included.
SERVICE_APPS = {"ultraviewer_desktop.exe"}
CHROMIUM = re.compile(r"^(chrome|msedge|brave)(\.exe)?$", re.I)
MANAGER, IMANAGER = "{45BA127D-10A8-46EA-8AB7-56EA9078943C}", "{2e941141-7f97-4756-ba1d-9decde894a3d}"
_menu, _menu_lock = {"t": 0, "apps": []}, threading.Lock()


class App:
    """`path` of an exe with the arguments its shortcut carries, or the `store` id of a Store app."""

    def __init__(self, path="", args="", store=""):
        self.path, self.args, self.store = path, args, store


def _com():
    from . import uia
    uia._uia()  # sets COM up for this thread
    import comtypes.client
    return comtypes.client


def start_menu():
    """[(name, id)] of every app in the Start menu, Store apps too. Takes half a second, so it is kept for five minutes."""
    with _menu_lock:
        if time.time() - _menu["t"] > 300:
            items = _com().CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
            _menu.update(t=time.time(), apps=[(i.Name, i.Path) for i in (items.Item(n) for n in range(items.Count))])
        return _menu["apps"]


def _from_menu(aumid):
    if "!" in aumid:
        return App(store=aumid)
    i = _com().CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").ParseName(aumid)
    path = i and i.ExtendedProperty("System.Link.TargetParsingPath")
    return App(path, i.ExtendedProperty("System.Link.Arguments") or "") if path and path.lower().endswith(".exe") and os.path.isfile(path) else None


def _installed(app):
    from winreg import HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, QueryValue
    exe = app if app.lower().endswith(".exe") else app + ".exe"
    for root in (HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE):
        try:
            return QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
        except OSError:
            pass
    return shutil.which(exe) or shutil.which(app)


def find(app):
    """A path, the name in the Start menu, or the name of an exe, in that order; then part of a Start menu name."""
    app = str(app).strip().strip('"')
    if os.path.isfile(app):
        return App(os.path.abspath(app))
    low, menu = app.lower(), start_menu()
    exact = next((i for n, i in menu if n.lower() == low), None)
    if exact and (got := _from_menu(exact)):
        return got
    if path := _installed(app):
        return App(path)
    near = {n: i for n, i in menu if len(low) > 2 and low in n.lower() and not re.search(r"uninstall|website|documentation", n, re.I)}
    if len(near) == 1 and (got := _from_menu(*near.values())):
        return got
    raise SideError("NO_APP", f"cannot find {app}; " + (f"did you mean one of: {', '.join(list(near)[:8])}?" if near else "give its Start menu name or the full path to the .exe"))


def is_console(path):
    """Programs made for a terminal have no window of their own."""
    try:
        with open(path, "rb") as f:
            f.seek(0x3C)
            f.seek(struct.unpack("<I", f.read(4))[0] + 92)
            return struct.unpack("<H", f.read(2))[0] == 3
    except (OSError, struct.error):
        return False


def is_browser(app, args):
    """A browser that is not told which profile to use."""
    return bool(CHROMIUM.match(os.path.basename(app.path))) and "--user-data-dir" not in f"{app.args} {args}"


def command(app, args, profile, new=True):
    """The command line. In a room a browser gets a profile of its own: with the person's, their running browser would open the
    window instead. On the person's desktop, where there is no such profile, that is just what it should do. new: in a new window,
    not in a tab of the one it was used in last."""
    args = f"{app.args} {args}".strip()
    if is_browser(app, args):
        args = ("--new-window " if new else "") + args
        if profile:
            args += (f' --user-data-dir="{profile / os.path.basename(app.path)[:-4]}" --no-first-run --no-default-browser-check'
                     " --hide-crash-restore-bubble --disable-features=CalculateNativeWinOcclusion")  # keeps drawing while covered
    cmd = f'"{app.path}" {args}'
    return f"conhost.exe {cmd}" if is_console(app.path) else cmd


def activate(store, args=""):
    """Starts a Store app and gives its process id."""
    import comtypes
    from ctypes import POINTER, c_int
    from ctypes.wintypes import DWORD, LPCWSTR
    client = _com()

    class Manager(comtypes.IUnknown):
        _iid_ = comtypes.GUID(IMANAGER)
        _methods_ = [comtypes.COMMETHOD([], comtypes.HRESULT, "ActivateApplication", (["in"], LPCWSTR), (["in"], LPCWSTR), (["in"], c_int),
                                        (["out"], POINTER(DWORD)))]
    try:
        return client.CreateObject(MANAGER, interface=Manager).ActivateApplication(store, args, 2)  # 2: no error dialogs
    except comtypes.COMError as e:
        raise SideError("FAILED", f"Windows could not start this Store app ({e.hresult & 0xFFFFFFFF:#x})") from None


# A program that has just been started may ask Windows to keep the foreground window where it is; one that has been running
# for a while may not. So a tiny new one does it, and keeps it so until its input closes.
KEEPER = 'import ctypes,sys;f=ctypes.WinDLL("user32").LockSetForegroundWindow;print(f(1),flush=True);sys.stdin.read();f(2)'


class FocusStays:
    """While somebody holds this, no app can put itself in front of what the person is doing. Clicks and Alt of the person
    end it, so it never holds them back; `renew` takes it again."""

    def __init__(self):
        self.lock, self.users, self.keepers, self.input, self.at = threading.Lock(), 0, [], None, 0

    def _take(self):
        """Windows refuses a new program while another one has the promise (maybe an earlier one of ours), or when the person
        has just pressed something."""
        self.input, self.at = w.last_input(), time.time()
        p = subprocess.Popen([getattr(sys, "_base_executable", sys.executable), "-I", "-S", "-c", KEEPER],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=0x08000000)
        got = p.stdout.readline().strip() == b"1"
        if got:
            self.keepers.append(p)
        else:
            self._end(p)
        return got or bool(self.keepers)

    def _end(self, p):
        p.stdin.close()
        p.wait(5)
        p.stdout.close()

    def hold(self):
        """After 0.3 s of refusals this goes on without the promise. Somebody else has it then, which keeps the focus just as
        still, or the person is pressing keys, and then Windows lets no new program near the focus. `renew` gets it when it is free."""
        end = time.time() + 0.3
        with self.lock:
            self.users += 1
            while not (self.keepers and not self.touched() or self._take()) and time.time() < end:
                time.sleep(0.02)

    def touched(self):
        """The person used the mouse or keyboard since the promise."""
        return w.last_input() != self.input

    def renew(self):
        with self.lock:
            if time.time() - self.at > (1 if self.keepers else 0.25) and (self.touched() or not self.keepers):
                self._take()

    def let_go(self):
        with self.lock:
            self.users -= 1
            if not self.users:
                while self.keepers:
                    self._end(self.keepers.pop())

    def __enter__(self):
        self.hold()

    def __exit__(self, *_):
        self.let_go()


focus = FocusStays()
