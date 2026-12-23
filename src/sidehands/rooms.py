"""Rooms: hidden desktops where agents work, each with a worker process (room.py) living on it."""
import asyncio
import os
import re
import secrets
import sys
import threading
from multiprocessing.connection import Listener

from . import win32 as w
from .errors import SideError

DESKTOP = "your windows"  # the real desktop, limited to windows the person shared


class Room:
    def __init__(self, name, loop):
        self.name, self.loop, self.waiting, self.n, self.dead = name, loop, {}, 0, False
        self.desktop = w.create_desktop(name) if name != "Default" else None  # keeps the desktop alive
        key = secrets.token_bytes(32)
        pipe = rf"\\.\pipe\sidehands-{secrets.token_hex(12)}"
        listener = Listener(pipe, "AF_PIPE", authkey=key)
        os.environ["SIDEHANDS_PIPE_KEY"] = key.hex()
        try:
            self.job = w.kill_on_close_job()
            # Apps opened on the person's desktop stay when the hub ends, and that worker still has their windows to put back.
            self.pid = w.spawn(f'"{sys.executable}" -m sidehands.room {name} {pipe}', name, [self.job] if self.desktop else [])
        finally:
            del os.environ["SIDEHANDS_PIPE_KEY"]
        # accept() has no timeout: if the worker dies on start, a dummy knock wakes us up
        alarm = threading.Timer(20, lambda: open(pipe, "r+b", buffering=0).close())
        alarm.start()
        try:
            self.conn = listener.accept()
        except Exception:
            w.kernel32.CloseHandle(self.job)
            raise SideError("ROOM_FAILED", "the room did not start") from None
        finally:
            alarm.cancel()
            listener.close()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while True:
                rid, ok, val = self.conn.recv()
                self.loop.call_soon_threadsafe(self._done, rid, ok, val)
        except (EOFError, OSError):
            self.dead = True
            self.loop.call_soon_threadsafe(self._fail_all)

    def _done(self, rid, ok, val):
        f = self.waiting.pop(rid, None)
        if f and not f.done():
            f.set_result(val) if ok else f.set_exception(SideError(*val))

    def _fail_all(self):
        for f in self.waiting.values():
            if not f.done():
                f.set_exception(SideError("ROOM_CLOSED", "this room was closed"))
        self.waiting.clear()

    async def call(self, name, timeout=60, **kw):
        if self.dead:
            raise SideError("ROOM_CLOSED", "this room was closed")
        self.n += 1
        rid, f = self.n, self.loop.create_future()
        self.waiting[rid] = f
        self.conn.send((rid, name, kw))
        try:
            return await asyncio.wait_for(f, timeout)
        except asyncio.TimeoutError:
            self.waiting.pop(rid, None)
            raise SideError("TIMEOUT", "the app did not answer in time") from None

    def close(self):
        self.dead = True
        if not self.desktop:
            return self.conn.close()
        w.kernel32.CloseHandle(self.job)  # takes the worker and every app of the room with it


def split(target):
    """'w12' window in the agent's room, 'd12' window on the person's desktop."""
    m = re.fullmatch(r"([wd])(\d+)", str(target))
    if not m:
        raise SideError("BAD_TARGET", "targets look like w12 or d12; call look to list them")
    return {"w": None, "d": DESKTOP}[m[1]], int(m[2])
