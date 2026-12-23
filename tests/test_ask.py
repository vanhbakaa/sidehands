"""Asking the person. Runs its own hub, with a listener in the place of an app, so no real notification pops up."""
import ctypes
import threading
import time

import pytest

from common import call, ensure_hub, ok, post, viewer

TITLE = "sidehands ask test"
heard = []  # what the app in between was told, in order


@pytest.fixture(scope="module", autouse=True)
def own_hub(tmp_path_factory):
    import sidehands.hub as hub
    home, on, m = tmp_path_factory.mktemp("home"), [True], pytest.MonkeyPatch()
    m.setenv("SIDEHANDS_HOME", str(home))
    m.setenv("SIDEHANDS_PORT", "47994")
    m.setattr(hub, "STATE", home / "hub.json")
    ensure_hub()

    def listen():
        rev = 0
        while on:
            try:
                r = post(f"/asks?after={rev}", None, 40)
            except OSError:
                return
            rev = r["rev"]
            heard.append(r["asks"])
    threading.Thread(target=listen, daemon=True).start()
    yield
    on.clear()
    post("/stop", {}, 5)
    m.undo()


@pytest.fixture
def window():
    """A real window of this process, off every screen and never active."""
    u = ctypes.WinDLL("user32")
    u.CreateWindowExW.restype = ctypes.c_void_p
    h = u.CreateWindowExW(0x08000080, "STATIC", TITLE, 0x80000000, -9000, -9000, 60, 60, None, None, None, None)
    u.ShowWindow(ctypes.c_void_p(h), 4)
    yield h
    u.DestroyWindow(ctypes.c_void_p(h))


class Asking:
    """An agent whose question is out while the test goes on."""

    def __init__(self, who, text, **kw):
        self.t0 = time.time()
        self.t = threading.Thread(target=lambda: setattr(self, "got", call(who, "team", do="ask", text=text, **kw)))
        self.t.start()
        while not any(q["who"] == who and q["text"] == text for q in (heard[-1] if heard else [])):
            assert time.time() - self.t0 < 5, "the app was not told"
            time.sleep(0.01)
        self.told = time.time() - self.t0
        self.q = next(q for q in heard[-1] if q["who"] == who)

    def result(self):
        self.t.join(10)
        return self.got["text"]


def test_yes_shares_the_window(window):
    assert "NOT_SHARED" in call("Ann", "look", target=f"d{window}")["error"]
    a = Asking("Ann", "to read the score", window="ASK test")
    assert a.told < 1 and a.q["window"] == TITLE
    assert viewer({"do": "room", "room": "main"})["asks"] == [a.q]
    assert post("/answer", {"id": a.q["id"], "yes": True}) == {"text": "ok"}
    assert f'd{window} "{TITLE}"' in a.result()
    assert f"d{window}" in ok("Ann", "look")["text"]
    assert "already shared" in ok("Ann", "team", do="ask", text="again", window=TITLE)["text"]
    assert "GONE" in post("/answer", {"id": a.q["id"], "yes": True})["error"]
    viewer({"do": "share", "hwnd": window, "on": False})


def test_no_keeps_it_closed(window):
    a = Asking("Bob", "to look around", window=TITLE)
    viewer({"do": "answer", "id": a.q["id"], "yes": False})  # this time from the viewer page
    assert "said no" in a.result()
    assert "NOT_SHARED" in call("Bob", "look", target=f"d{window}")["error"]
    assert viewer()["asks"] == []


def test_plain_question_and_a_new_one_instead():
    a = Asking("Cat", "May I send the form?")
    b = Asking("Cat", "May I send the form twice?")
    assert "something else" in a.result() and [q["text"] for q in viewer()["asks"]] == [b.q["text"]]
    post("/answer", {"id": b.q["id"], "yes": True})
    assert b.result() == "the person said yes"


def test_mistakes():
    assert "NOT_FOUND" in call("Dan", "team", do="ask", text="x", window="no such window anywhere")["error"]
    assert "BAD_ARGS" in call("Dan", "team", do="ask")["error"]
    assert "NOT_ALLOWED" in call("Dan", "open", url="http://127.0.0.1:47994/", where="chrome")["error"]


def test_late_answer_comes_as_a_message(window):
    a = Asking("Eve", "to try it", window=TITLE)
    a.t.join(55)
    assert "no answer yet" in a.got["text"] and [q["id"] for q in viewer()["asks"]] == [a.q["id"]]
    reader = threading.Thread(target=lambda: setattr(a, "msg", ok("Eve", "team", do="read", seconds=20)["text"]))
    reader.start()
    time.sleep(0.3)
    post("/answer", {"id": a.q["id"], "yes": True})
    reader.join(5)
    assert f"d{window}" in a.msg and a.msg.startswith("person: ")
    viewer({"do": "share", "hwnd": window, "on": False})
