"""The person's own browser as an app like any other. A Chromium nobody uses plays its part, so set SIDEHANDS_CHROMIUM to its
chrome.exe, and SIDEHANDS_REAL=1, as it opens windows on your desktop, behind the others. Runs its own hub."""
import functools
import http.server
import os
import re
import threading
import time
from pathlib import Path

import pytest
from common import Watch, call, ensure_hub, ok, post

from sidehands import win32 as w

CHROMIUM = os.environ.get("SIDEHANDS_CHROMIUM", "")
pytestmark = pytest.mark.skipif(not (os.environ.get("SIDEHANDS_REAL") and CHROMIUM), reason="SIDEHANDS_REAL and SIDEHANDS_CHROMIUM are not set")
QUIET = "--no-first-run"


class Page(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@pytest.fixture(scope="module", autouse=True)
def home(tmp_path_factory):
    import sidehands.hub as hub
    home, m = tmp_path_factory.mktemp("home"), pytest.MonkeyPatch()
    m.setenv("SIDEHANDS_HOME", str(home))
    m.setenv("SIDEHANDS_PORT", "47993")
    m.setattr(hub, "STATE", home / "hub.json")
    ensure_hub()
    yield home
    for h in windows():
        w.user32.PostMessageW(h, 0x10, 0, 0)
    post("/stop", {}, 5)
    m.undo()


@pytest.fixture(scope="module")
def url():
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Page, directory=Path(__file__).parent))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_port}/page.html"
    web.shutdown()


def windows():
    return [h for h in w.windows() if w.exe(w.app_of(h)) == str(Path(CHROMIUM)).lower()]


def answer(yes):
    end = time.time() + 10
    while time.time() < end:
        for q in post("/asks?after=0", None, 40)["asks"]:
            return post("/answer", {"id": q["id"], "yes": yes})
        time.sleep(0.1)


def open_(url, yes=None, **kw):
    if yes is not None:
        threading.Thread(target=answer, args=(yes,), daemon=True).start()
    return call("Web", "open", app=CHROMIUM, args=QUIET, url=url, where="chrome", image=False, **kw)


def test_the_person_decides_once(home, url):
    assert "error" in open_(url, yes=False) and not windows()
    r = open_(url, yes=True)
    assert "error" not in r, r
    assert (home / "own-browser").exists()
    ok("Web", "close", target=r["text"].split()[0])


def test_work_in_it(home, url):
    (home / "own-browser").touch()
    with Watch() as seen:
        front = w.user32.GetForegroundWindow()
        r = open_(url, steps=[{"do": "click", "name": "Press"}, {"do": "set", "name": "Name", "text": "xin"},
                              {"do": "type", "text": " chào"}, {"do": "click", "name": "Agree"}])
        assert "error" not in r, r
        mine, order = r["text"].split()[0], w.windows()
        if front in order and front == w.user32.GetForegroundWindow():
            assert order.index(int(mine[1:])) > order.index(front), "it has to be behind what the person is doing"
        assert '"clicked 1"' in r["text"] and '"xin chào"' in r["text"], r["text"]
        ok("Web", "act", target=mine, image=False, steps=[{"do": "scroll", "amount": 40}, {"do": "wait", "text": "view far:true", "seconds": 5},
                                                          {"do": "scroll", "amount": -40}, {"do": "wait", "text": "view far:false", "seconds": 5}])

        # Enter goes to the address that was filled in, not to the page: it loads again, and its button has its first name back.
        ok("Web", "act", target=mine, image=False, steps=[{"do": "set", "name": "Address and search bar", "text": url + "?2"}, {"do": "key", "keys": "enter"},
                                                          {"do": "click", "name": "Press"}, {"do": "wait", "text": "clicked 1", "seconds": 5}])

        # A window that the page opens is the agent's too.
        t = ok("Web", "act", target=mine, image=False, steps=[{"do": "click", "name": "Popup"}])["text"]
        popup = re.search(r"this opened: (d\d+)", t)
        assert popup, t
        ok("Web", "act", target=popup[1], image=False, steps=[{"do": "wait", "text": "size 10", "seconds": 5}])
        ok("Web", "close", target=popup[1])
        ok("Web", "close", target=mine)
    print(seen.seen)
    assert seen.seen["injected_mouse"] == seen.seen["injected_keys"] == 0
    assert not {int(mine[1:]), int(popup[1][1:])} & {f[3] for f in seen.seen["foreground"]}


def test_a_window_of_the_person_stays_theirs(home, url):
    (home / "own-browser").touch()
    r = open_(url)  # starts the browser
    theirs = int(r["text"].split()[0][1:])
    post("/stop", {}, 5)  # a new hub does not know that window
    time.sleep(0.5)
    ensure_hub()
    mine = open_(url)["text"].split()[0]
    assert mine != f"d{theirs}"
    assert f"d{theirs}" not in ok("Web", "look")["text"]
    assert "NOT_SHARED" in call("Web", "look", target=f"d{theirs}")["error"]
    ok("Web", "close", target=mine)
    w.user32.PostMessageW(theirs, 0x10, 0, 0)
