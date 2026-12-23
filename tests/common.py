import asyncio
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import aiohttp

from sidehands.__main__ import ensure_hub, post, state

HERE = Path(__file__).parent
FORM = f'-NoProfile -ExecutionPolicy Bypass -File "{HERE / "form.ps1"}"'


def call(agent, tool, **args):
    return post("/rpc", {"agent": agent, "tool": tool, "args": args})


def ok(agent, tool, **args):
    r = call(agent, tool, **args)
    assert "error" not in r, r["error"]
    return r


def form(who, x, room):
    """Opens form.ps1 in a room. PowerShell shows its own console window first, so this looks for the form it opens after that."""
    before = set(re.findall(r'(w\d+) "form', ok(who, "look", room=room)["text"]))
    console = ok(who, "open", app="powershell", args=f"{FORM} {x}", room=room)["text"].split()[0]
    for _ in range(100):
        for w in set(re.findall(rf'(w\d+) "form{x} ', ok(who, "look")["text"])) - before:
            return w, console
        time.sleep(0.1)
    raise AssertionError("the form did not open")


def ref(text, name):
    return re.search(rf'(e\d+) \w+ "{re.escape(name)}"', text)[1]


def at(text, name):
    m = re.search(rf'"{re.escape(name)}".*@(-?\d+),(-?\d+)', text)
    return {"x": int(m[1]), "y": int(m[2])}


def viewer(*messages, want=None, stay=0):
    """Says things to the hub the way the viewer page does; returns the first message that has the key `want`. Clicks need
    the page to `stay` open until they are done."""
    async def go():
        s = state()
        async with aiohttp.ClientSession(headers={"X-Sidehands-Token": s["token"]}) as c, c.ws_connect(f"http://127.0.0.1:{s['port']}/live") as ws:
            for m in messages:
                await ws.send_json(m)
            await asyncio.sleep(stay)
            async for m in ws:
                if m.type == aiohttp.WSMsgType.TEXT and (want or "rooms") in (d := json.loads(m.data)):
                    return d
    return asyncio.run(asyncio.wait_for(go(), 15))


def together(*jobs):
    """Runs the jobs at the same time and raises the first failure."""
    errors = []

    def run(job):
        try:
            job()
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
    [t.start() for t in threads]
    [t.join() for t in threads]
    if errors:
        raise errors[0]


class Watch:
    """Counts injected input and foreground changes on the real desktop while the block runs."""

    def __enter__(self):
        self.p = subprocess.Popen([sys.executable, str(HERE / "watchdog.py"), "600"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert self.p.stdout.readline().strip() == "ready"
        return self

    def __exit__(self, *_):
        out, _ = self.p.communicate("\n")
        self.seen = json.loads(out)
        assert self.seen["hooks"], "the hooks could not be installed, so nothing was measured"
