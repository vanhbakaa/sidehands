"""Opening and using apps on the person's desktop, behind their windows. Nothing here may touch the mouse, the keyboard or
the focus, so it is fine to keep working while it runs. Set SIDEHANDS_REAL=1, as it does open windows."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from common import Watch, at, call, ensure_hub, ok, ref

from sidehands import uia
from sidehands import win32 as w
from sidehands.apps import focus

pytestmark = pytest.mark.skipif(not os.environ.get("SIDEHANDS_REAL"), reason="SIDEHANDS_REAL is not set")
PYTHON = Path(getattr(sys, "_base_executable", sys.executable)).with_name("pythonw.exe")
NOTE = f'"{Path(__file__).with_name("note.py")}"'
PUSHY = f'"{Path(__file__).with_name("pushy.py")}"'


def open_(agent, app, args=""):
    return re.match(r"d\d+", ok(agent, "open", app=str(app), args=args, where="desktop")["text"])[0]


def mine(agent, title, seconds=6):
    end = time.time() + seconds
    while time.time() < end:
        for x in ok(agent, "look")["text"].splitlines():
            if x.startswith("d") and f'"{title}' in x:
                return x.split()[0]
        time.sleep(0.1)
    raise AssertionError(f"no window called {title}")


def test_an_app_that_wants_the_focus():
    ensure_hub()
    with Watch() as seen:
        before = w.user32.GetForegroundWindow()
        splash = open_("Back", PYTHON, PUSHY)
        main = mine("Back", "Pushy\"")
        assert main != splash
        order = w.windows()
        if before in order:
            assert order.index(int(main[1:])) > order.index(before), "it has to be behind what the person is doing"
        assert "MOUSE_ONLY" in call("Back", "act", target=main, steps=[{"do": "click", "x": 260, "y": 120}])["error"]  # no false "clicked"
        ok("Back", "act", target=main, steps=[{"do": "key", "keys": "tab"}, {"do": "key", "keys": "space"}], image=False)
        dialog = mine("Back", "Sure?")
        ok("Back", "act", target=dialog, steps=[{"do": "click", "ref": ref(ok("Back", "look", target=dialog)["text"], "Yes")}], image=False)
        main = mine("Back", "Pushy True")
        # Minimized windows have no picture: it comes back behind the others for as long as it is needed.
        h = int(main[1:])
        w.user32.ShowWindowAsync(h, 6)
        time.sleep(0.5)
        assert w.user32.IsIconic(h)
        ok("Back", "act", target=main, steps=[{"do": "type", "text": "phía sau"}])
        assert not w.user32.IsIconic(h)
        ok("Back", "close", target=main)
    disturbed(seen)


def disturbed(seen):
    print(seen.seen)
    assert seen.seen["injected_mouse"] == seen.seen["injected_keys"] == 0
    assert not [f for f in seen.seen["foreground"] if f[2].lower() in ("python.exe", "pythonw.exe", "calculatorapp.exe", "applicationframehost.exe")]


def test_an_app_the_person_has_open():
    ensure_hub()
    focus.hold()
    end = time.time() + 20
    while not focus.keepers and time.time() < end:  # the hub may still have the promise for the app of the test before
        time.sleep(0.1)
        focus.renew()
    theirs = subprocess.Popen(f'"{PYTHON}" {PUSHY} single')
    try:
        end = time.time() + 8
        while not any(w.title(h) == "Pushy" and w.owner(h)[0] == theirs.pid for h in w.windows()) and time.time() < end:
            time.sleep(0.1)
        focus.let_go()
        with Watch() as seen:
            e = call("Back", "open", app=str(PYTHON), args=f"{PUSHY} single", where="desktop")["error"]
            assert "ALREADY_OPEN" in e and "Pushy" in e, e
        disturbed(seen)
    finally:
        theirs.kill()


def test_an_editor_that_brings_back_a_note():
    ensure_hub()
    with Watch() as seen:
        for step in ({"do": "type", "text": "mine"}, {"do": "key", "keys": "delete"}):
            e = call("Back", "open", app=str(PYTHON), args=f"{NOTE} theirs", where="desktop", steps=[step])["error"]
            assert "HAS_TEXT" in e and "theirs" in e, e
            note = mine("Back", "theirs")
            assert uia.written(int(note[1:])) == "theirs"
            ok("Back", "act", target=note, steps=[{"do": "type", "text": "+"}], image=False)  # now the agent has seen it
            assert uia.written(int(note[1:])) == "+theirs"
            ok("Back", "close", target=note)
        t = ok("Back", "open", app=str(PYTHON), args=f'{NOTE} " "', where="desktop", steps=[{"do": "type", "text": "a"}, {"do": "type", "text": "b"}])["text"]
        note = t.split()[0]
        assert uia.written(int(note[1:])) == "ab"
        ok("Back", "close", target=note)
    disturbed(seen)


def test_a_store_app():
    ensure_hub()
    with Watch() as seen:
        r = call("Back", "open", app="Calculator")  # it cannot run in a room, so it opens on the desktop by itself
        if "ALREADY_OPEN" in r.get("error", ""):
            pytest.skip("the person has Calculator open")
        calc = r["text"].split()[0]
        assert calc.startswith("d"), r
        t = r["text"]
        t = ok("Back", "act", target=calc, steps=[{"do": "click", **at(t, n)} for n in ("Clear", "Seven", "Multiply by")] +
               [{"do": "click", "ref": ref(t, n)} for n in ("Eight", "Equals")], image=False)["text"]
        assert "Display is 56" in t, t
        assert "MOUSE_ONLY" in call("Back", "act", target=calc, steps=[{"do": "drag", "x": 100, "y": 300, "x2": 200, "y2": 400}])["error"]
        ok("Back", "close", target=calc)
        # The whole job in one call: open it, press things by name, hear the result.
        t = ok("Back", "open", app="Calculator", image=False, steps=[{"do": "click", "name": n} for n in ("Nine", "Multiply by", "Nine", "Equals")])["text"]
        assert "Display is 81" in t, t
        ok("Back", "close", target=t.split()[0])
    disturbed(seen)
