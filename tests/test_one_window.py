"""One job stays in one browser window. A Chromium nobody uses plays the browser, in a room, so nothing of it is on your desktop: set
SIDEHANDS_CHROMIUM to its chrome.exe. Runs its own hub."""
import functools
import http.server
import os
import re
import threading
from pathlib import Path

import pytest
from common import call, ensure_hub, ok, post

CHROMIUM = os.environ.get("SIDEHANDS_CHROMIUM", "")
pytestmark = pytest.mark.skipif(not CHROMIUM, reason="SIDEHANDS_CHROMIUM is not set")


class Page(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if not self.path.startswith("/unsaved.html"):
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(UNSAVED)


UNSAVED = b"""<!doctype html><title>unsaved</title><textarea placeholder="Note"></textarea>
<script>onbeforeunload = (e) => { e.preventDefault(); return "x"; }</script>"""


@pytest.fixture(scope="module", autouse=True)
def home(tmp_path_factory):
    import sidehands.hub as hub
    home, m = tmp_path_factory.mktemp("home"), pytest.MonkeyPatch()
    m.setenv("SIDEHANDS_HOME", str(home))
    m.setenv("SIDEHANDS_PORT", "47988")
    m.setattr(hub, "STATE", home / "hub.json")
    ensure_hub()
    yield home
    post("/stop", {}, 5)
    m.undo()


@pytest.fixture(scope="module")
def url():
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Page, directory=Path(__file__).parent))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    first = ok("Eve", "open", app=CHROMIUM, room="one")["text"].split()[0]  # Chrome for Testing never loads the
    ok("Eve", "close", target=first)                                        # first page of a new profile
    yield f"http://127.0.0.1:{web.server_port}/page.html"
    web.shutdown()


def open_(who, url, **kw):
    t = ok(who, "open", app=CHROMIUM, url=url, room="one", **kw)["text"]
    return t.split()[0], t


def windows():
    return set(re.findall(r"(w\d+) ", ok("Ann", "look", room="one")["text"]))


def tabs(who, target):
    return len(re.findall(r'e\d+ tab "', ok(who, "look", target=target, image=False)["text"]))


def test_later_pages_take_the_place_of_the_page_in_the_same_window(url):
    first, t = open_("Ann", url)
    assert "in place of" not in t
    for n in (2, 3):
        again, t = open_("Ann", f"{url}?{n}", steps=[{"do": "click", "name": "Press", "seconds": 20}, {"do": "wait", "text": "clicked 1", "seconds": 5}])
        assert again == first and "in place of the page before" in t, t
        assert tabs("Ann", first) == 1
    assert windows() == {first}


def test_tabs_stay_where_the_pages_are_kept(url):
    first, _ = open_("Kim", url, keep=True)
    again, t = open_("Kim", f"{url}?k", keep=True)
    assert again == first and "in a new tab" in t and tabs("Kim", first) == 2, t
    ok("Kim", "close", target=first)


def test_a_page_with_unsaved_text_is_not_thrown_away(url):
    first, _ = open_("Lee", url.replace("page.html", "unsaved.html"))
    ok("Lee", "act", target=first, steps=[{"do": "click", "name": "Note", "seconds": 20}, {"do": "type", "text": "mine"}], image=False)
    again, t = open_("Lee", f"{url}?u")
    assert again == first and "in a new tab" in t and tabs("Lee", first) == 2, t
    assert "Press" in ok("Lee", "look", target=first, image=False)["text"], "the new page is the one in front"
    ok("Lee", "close", target=first, leave=True)


def test_a_window_of_its_own_when_asked_for(url):
    before = windows()
    extra, t = open_("Ann", url, new_window=True)
    assert extra not in before and "You still have" in t and next(iter(before)) in t, t
    ok("Ann", "close", target=extra)
    again, t = open_("Ann", f"{url}?4")
    assert {again} == before and "You still have" not in t, t


def test_never_the_window_of_another_agent(url):
    anns = windows()
    bobs, t = open_("Bob", url)
    assert bobs not in anns and not anns & set(re.findall(r"w\d+", t)), t
    assert open_("Ann", f"{url}?5")[0] in anns, "hers, though the browser was used in his last"
    assert open_("Bob", f"{url}?6")[0] == bobs
    assert tabs("Bob", bobs) == 1
    # What somebody else works in now is left alone.
    [hers] = anns
    ok("Ann", "team", do="release", target=hers)
    ok("Bob", "team", do="hold", target=hers)
    assert open_("Ann", f"{url}?7")[0] not in anns | {bobs}
