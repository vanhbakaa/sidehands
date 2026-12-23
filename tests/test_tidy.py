"""The pages of an agent are closed after its process ends, but those it said to keep. A Chromium nobody uses plays the browser, in a
room: set SIDEHANDS_CHROMIUM to its chrome.exe. With SIDEHANDS_REAL=1 also on your desktop, behind the other windows. Runs its own hub."""
import functools
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from common import ensure_hub, ok, post

from sidehands import win32 as w

CHROMIUM = os.environ.get("SIDEHANDS_CHROMIUM", "")
pytestmark = pytest.mark.skipif(not CHROMIUM, reason="SIDEHANDS_CHROMIUM is not set")
GRACE = 3


class Page(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@pytest.fixture(scope="module", autouse=True)
def home(tmp_path_factory):
    import sidehands.hub as hub
    home, m = tmp_path_factory.mktemp("home"), pytest.MonkeyPatch()
    m.setenv("SIDEHANDS_HOME", str(home))
    m.setenv("SIDEHANDS_PORT", "47987")
    m.setenv("SIDEHANDS_TIDY", str(GRACE))
    m.setattr(hub, "STATE", home / "hub.json")
    ensure_hub()
    yield home
    post("/stop", {}, 5)
    m.undo()


@pytest.fixture(scope="module")
def url(home):
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Page, directory=Path(__file__).parent))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    first = ok("Eve", "open", app=CHROMIUM, room="one")["text"].split()[0]  # Chrome for Testing never loads the
    ok("Eve", "close", target=first)                                        # first page of a new profile
    yield f"http://127.0.0.1:{web.server_port}/page.html"
    web.shutdown()


class Mcp:
    """An agent the way an app runs it: its own `sidehands mcp` process."""

    def __init__(self, name):
        self.p = subprocess.Popen([sys.executable, "-m", "sidehands", "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  encoding="utf-8", env=os.environ | {"SIDEHANDS_AGENT": name})
        self.n = 0

    def __call__(self, tool, **args):
        self.n += 1
        print(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": "tools/call", "params": {"name": tool, "arguments": args}}), file=self.p.stdin, flush=True)
        r = json.loads(self.p.stdout.readline())["result"]
        assert not r["isError"], r["content"][0]["text"]
        return r["content"][0]["text"]

    def end(self):
        self.p.stdin.close()
        self.p.wait(10)


def left(room="one"):
    return set(re.findall(r"^([wd]\d+) ", ok("Watcher", "look", room=room)["text"], re.M))


def gone(*targets, room="one", within=GRACE + 20):
    end = time.time() + within
    while time.time() < end:
        if not left(room) & set(targets):
            return True
        time.sleep(0.5)
    return False


def test_closed_after_the_agent_is_gone(url):
    ann = Mcp("Ann")
    page = ann("open", app=CHROMIUM, url=url, room="one", image=False).split()[0]
    assert ann("open", app=CHROMIUM, url=f"{url}?2", room="one", image=False).split()[0] == page
    kept = ann("open", app=CHROMIUM, url=f"{url}?3", room="one", keep=True, image=False).split()[0]
    assert kept != page, "a page to keep does not share a window with pages to close"
    popup = re.search(r"this opened: (w\d+)", ann("act", target=page, steps=[{"do": "click", "name": "Popup", "seconds": 20}], image=False))[1]
    time.sleep(GRACE + 7)
    assert {page, kept, popup} <= left(), "nothing closes while the agent is there"
    ann.end()
    assert gone(page, popup), left()
    time.sleep(2)
    assert left() == {kept}


def test_act_can_keep_and_a_new_process_of_the_agent_holds_it_off(url):
    first = Mcp("Bob")
    a = first("open", app=CHROMIUM, url=url, room="one", image=False).split()[0]
    b = first("open", app=CHROMIUM, url=f"{url}?2", room="one", new_window=True, image=False).split()[0]
    first("act", target=b, steps=[{"do": "wait", "seconds": 0.1}], keep=True, image=False)
    second = Mcp("Bob")
    second("look", target=a, image=False)
    first.end()
    time.sleep(GRACE + 7)
    assert {a, b} <= left()
    second.end()
    assert gone(a), left()
    assert b in left()


@pytest.mark.skipif(not os.environ.get("SIDEHANDS_REAL"), reason="opens windows on your desktop; SIDEHANDS_REAL is not set")
def test_on_the_desktop_too(home, url):
    (home / "own-browser").touch()
    cat = Mcp("Cat")
    page = cat("open", app=CHROMIUM, args="--no-first-run", url=url, where="chrome", image=False).split()[0]
    kept = cat("open", app=CHROMIUM, args="--no-first-run", url=f"{url}?2", where="chrome", keep=True, image=False).split()[0]
    assert page != kept and page.startswith("d")
    cat.end()
    try:
        end = time.time() + GRACE + 20
        while w.user32.IsWindow(int(page[1:])) and time.time() < end:
            time.sleep(0.3)
        assert not w.user32.IsWindow(int(page[1:]))
        time.sleep(2)
        assert w.user32.IsWindow(int(kept[1:]))
    finally:
        for t in (page, kept):
            w.user32.PostMessageW(int(t[1:]), 0x10, 0, 0)
