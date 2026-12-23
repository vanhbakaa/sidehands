"""The promise of this project: nothing here moves the mouse, presses keys or takes the focus on the person's desktop."""
import ctypes
import re
from pathlib import Path

from common import Watch, at, call, ensure_hub, form, ok, ref, together

SRC = Path(__file__).parents[1] / "src" / "sidehands"
FORBIDDEN = ("SendInput", "mouse_event", "keybd_event", "SetCursorPos", "SetPhysicalCursorPos", "ClipCursor", "BlockInput", "SetCapture",
             "SetForegroundWindow", "SwitchToThisWindow", "BringWindowToTop", "SwitchDesktop", "OpenClipboard", "SetClipboardData")


def test_source_has_no_grabbing_calls():
    for f in SRC.glob("*.py"):
        code = re.sub(r"#.*", "", f.read_text(encoding="utf-8"))
        assert not [n for n in FORBIDDEN if re.search(rf"\b{n}\b", code)], f.name


def test_two_agents_work_and_the_person_notices_nothing():
    ensure_hub()
    wins, consoles = {}, {}

    def work(who, x):
        w, consoles[who] = form(who, x, "test")
        wins[who] = w
        t = ok(who, "look", target=w, image=False)["text"]
        ok(who, "act", target=w, image=False, steps=[
            {"do": "click", **at(t, "Save")}, {"do": "click", "ref": ref(t, "Save")}, {"do": "click", "ref": ref(t, "Agree")},
            {"do": "click", **at(t, "Name")}, {"do": "type", "text": "bỏ đi"}, {"do": "key", "keys": "ctrl+a"}, {"do": "type", "text": f"{who} gõ tiếng Việt"},
            {"do": "scroll", **at(t, "row 1"), "amount": 3}, {"do": "wait", "text": "top=9 ", "seconds": 5}])
        title = ok(who, "look", target=w, image=False, elements=False)["text"]
        assert "save=2" in title and "agree=True" in title and "top=9" in title and f"text={who} gõ tiếng Việt" in title, title

    with Watch() as seen:
        together(lambda: work("Mai", 60), lambda: work("Binh", 100))  # one window covers the other
        assert "BUSY" in call("Mai", "act", target=wins["Binh"], steps=[{"do": "click", "x": 50, "y": 60}])["error"]
        ok("Mai", "team", do="say", text="done", to="Binh")
        assert "Mai: done" in ok("Binh", "team", do="read", seconds=5)["text"]
        together(*[lambda who=who: ok(who, "close", target=wins[who]) for who in wins])
        together(*[lambda who=who: call(who, "close", target=consoles[who]) for who in wins])  # gone already when its script is done
    assert seen.seen["injected_mouse"] == 0
    assert seen.seen["injected_keys"] == 0, "input methods such as UniKey inject keys while you type; run this again without typing"
    ours = [f for f in seen.seen["foreground"] if f[2] in ("powershell.exe", "python.exe")]
    assert not ours, ours
    print(seen.seen)


def test_what_is_refused(tmp_path):
    ensure_hub()
    theirs = f"d{ctypes.windll.user32.GetShellWindow()}"  # a window that is always there and never shared
    assert "NOT_SHARED" in call("Mai", "look", target=theirs)["error"]
    assert "NOT_SHARED" in call("Mai", "act", target=theirs, steps=[{"do": "key", "keys": "tab"}])["error"]
    assert "NOT_YOURS" in call("Mai", "close", target=theirs)["error"]
    assert "WINDOW_GONE" in call("Mai", "look", target="d1")["error"]
    fake = tmp_path / "UltraViewer_Desktop.exe"
    fake.touch()
    assert "SERVICE_APP" in call("Mai", "open", app=str(fake), room="test", where="room")["error"]
