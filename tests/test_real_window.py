"""Work in a window on the real desktop that the person shared. It opens windows there, so it only runs when asked:
set SIDEHANDS_REAL=1 and leave the mouse and keyboard alone for ten seconds."""
import os
import subprocess
import time

import pytest
from common import FORM, Watch, at, call, ensure_hub, ok, ref, viewer

from sidehands import win32 as w


@pytest.mark.skipif(not os.environ.get("SIDEHANDS_REAL"), reason="SIDEHANDS_REAL is not set")
def test_shared_window():
    ensure_hub()
    app, cover = (subprocess.Popen(f"powershell {FORM} {x}", creationflags=0x08000000) for x in (40, 60))
    try:
        found, end = {}, time.time() + 10
        while len(found) < 2 and time.time() < end:
            time.sleep(0.2)
            found = {w.owner(x)[0]: x for x in w.windows() if w.owner(x)[0] in (app.pid, cover.pid)}
        h = found[app.pid]
        w.user32.SetWindowPos(h, 1, 0, 0, 0, 0, 1 | 2 | 0x10)  # below everything, the cover included
        form, look = f"d{h}", lambda t, **k: ok("Desk", "look", target=t, **k)["text"]
        with Watch() as seen:
            assert "NOT_SHARED" in call("Desk", "look", target=form)["error"]
            viewer({"do": "share", "hwnd": h, "on": True})
            t = look(form)
            for step in ({"do": "click", **at(t, "Save")}, {"do": "click", "ref": ref(t, "Save")}, {"do": "click", "ref": ref(t, "Agree")},
                         {"do": "click", **at(t, "Name")}, {"do": "type", "text": "bỏ đi"}, {"do": "key", "keys": "ctrl+a"}, {"do": "type", "text": "từ nền"},
                         {"do": "scroll", **at(t, "row 1"), "amount": 3}):
                ok("Desk", "act", target=form, steps=[step], image=False)
                assert w.user32.GetForegroundWindow() != h, step
            title = look(form, elements=False)
            assert "save=2" in title and "agree=True" in title and "top=9" in title and "text=từ nền" in title, title
            # The person's own click in the picture, from their phone for example: the same window, still behind the cover.
            (l, top, _, _), save = w.rect(h), at(t, "Save")
            viewer({"do": "room", "room": "your windows"}, {"do": "input", "kind": "click", "x": l + save["x"], "y": top + save["y"]}, stay=1)
            assert "save=3" in look(form, elements=False)
            assert w.user32.GetForegroundWindow() != h
            assert "NOT_YOURS" in call("Desk", "close", target=form)["error"]
            # A dialog comes with its window.
            ok("Desk", "act", target=form, steps=[{"do": "click", **at(t, "Ask")}, {"do": "wait", "seconds": 0.5}], image=False)
            ask = next(x.split()[0] for x in ok("Desk", "look")["text"].splitlines() if x.startswith("d") and '"question"' in x)
            d = look(ask)
            ok("Desk", "act", target=ask, steps=[{"do": "click", "ref": ref(d, "Yes")}], image=False)
            time.sleep(0.4)
            assert "ask=Yes" in look(form, elements=False)
            assert w.ex_style(h) & w.NOACTIVATE
            time.sleep(3)
            assert not w.ex_style(h) & w.NOACTIVATE, "the mark has to go away"
            viewer({"do": "share", "hwnd": h, "on": False})
            assert "NOT_SHARED" in call("Desk", "act", target=form, steps=[{"do": "click", "x": 9, "y": 9}])["error"]
    finally:
        app.kill()
        cover.kill()
    print(seen.seen)
    assert seen.seen["injected_mouse"] == seen.seen["injected_keys"] == 0
    assert not [f for f in seen.seen["foreground"] if f[1] == app.pid], seen.seen["foreground"]
