"""The person and an agent in two windows of one browser, which share a keyboard. Runs on a hidden desktop, where the active
window of the browser plays the one the person is in, and then a small one that is always on top, with the browser behind it."""
import threading
import time

from hidden import ARGS, CHROMIUM, PAGE, main, on_hidden_desktop, their_browser


def work(home):
    """The part on the hidden desktop."""
    from sidehands import desk, room
    from sidehands import win32 as w
    big = lambda: [h for h in w.windows() if w.exe(w.app_of(h)) == CHROMIUM.lower() and w.rect(h)[2] - w.rect(h)[0] > 500]

    def open_():
        hwnd = room.open_behind(CHROMIUM, f'--user-data-dir="{home}" {ARGS} --new-window "{PAGE}"')["window"]["hwnd"]
        time.sleep(0.3)
        return hwnd

    theirs = their_browser(home)
    front = lambda: w.root_owner(w.thread_state(theirs).hwndActive or 0)
    w.user32.GetForegroundWindow = lambda: front() or theirs
    desk.hands_rest = lambda *_: True  # that looks at the real mouse
    desk.start(room.because_of_us, room.news)
    w.user32.SendMessageTimeoutW(theirs, 6, 1, 0, 2, 1000, None)

    covered, lost, watching = [], [], True

    def watch():
        while watching:
            if front() != theirs:
                lost.append(time.time())
            if big()[0] != theirs:
                covered.append(time.time())
            time.sleep(0.001)
    thread = threading.Thread(target=watch)
    thread.start()
    try:
        mine = open_()
        room.lower()
        assert not covered, "the new window was in front of the person's"
        assert room.wait_for(lambda: front() == theirs and not w.ex_style(theirs) & 8, 0.5), (front(), theirs, mine, hex(w.ex_style(theirs)))
        lost.clear()
        do = lambda *steps: [room.act("Ann", mine, s)["did"] for s in steps]
        did = do({"do": "click", "name": "Press"}, {"do": "set", "name": "Name", "text": "một"}, {"do": "type", "text": " hai"},
                 {"do": "type", "text": " ba"}, {"do": "click", "name": "Agree"})
        text = str(room.look("Ann", mine, image=False)["elements"])
        assert "clicked 1" in text and "một hai ba" in text, (did, text)
        do({"do": "scroll", "amount": 40}, {"do": "wait", "text": "view far:true", "seconds": 5})
        assert not lost and not covered, "that has to work without the keyboard"
        room.free.__defaults__ = (1,)
        try:
            room.act("Ann", mine, {"do": "key", "keys": "enter"})
        except room.SideError as e:
            assert e.code == "PERSON_HERE"
        else:
            raise AssertionError("a key was pressed while the keyboard was the person's")
        assert not lost and not covered

        small = w.user32.CreateWindowExW(8 | 0x80, "Static", "note", 0x90000000, 900, 600, 80, 60, None, None, None, None)
        lowest = [h for h in w.every_window() if w.ex_style(h) & 8 and h != small][-1]
        w.user32.SetWindowPos(small, lowest, 0, 0, 0, 0, 0x13)  # nothing on top is behind it, as with most people's windows
        w.user32.GetForegroundWindow = lambda: small
        do({"do": "scroll", "amount": -40}, {"do": "click", "name": "Name"}, {"do": "type", "text": " bốn"},
           {"do": "key", "keys": "ctrl+a"}, {"do": "type", "text": "năm"})
        assert set(room.lifted) <= {theirs}, "what nobody sees was held up too"
        text = str(room.look("Ann", mine, image=False)["elements"])
        assert '"năm"' in text, text
        other = open_()
        do({"do": "click", "x": 640, "y": 500}, {"do": "key", "keys": "enter"}, {"do": "click", "x": 640, "y": 500},
           {"do": "click", "name": "Popup"}, {"do": "wait", "seconds": 0.8}, {"do": "click", "name": "Script tab"}, {"do": "wait", "seconds": 0.8})
        assert not covered, "a window came up in front of what the person sees"
        text = str(room.look("Ann", mine, image=False)["elements"])
        assert "Press" in text and '"năm"' not in text, "the new tab did not open"
        order = w.windows()
        assert order.index(theirs) < order.index(mine) and order.index(theirs) < order.index(other)
        assert not room.lifted and not any(w.ex_style(h) & 8 for h in (theirs, mine, other))

        w.user32.ShowWindow(mine, 6)
        do({"do": "click", "x": 640, "y": 500}, {"do": "wait", "seconds": 1})
        assert not w.user32.IsIconic(mine) and not covered, "it came up in front when it was brought back"

        up = lambda: w.user32.SetWindowPos(mine, 0, 0, 0, 0, 0, 0x13)  # what the app may do by itself at any time
        in_front = lambda: w.windows().index(mine) < w.windows().index(theirs)
        waiting = threading.Thread(target=do, args=({"do": "wait", "seconds": 5},))
        waiting.start()
        time.sleep(4)
        up()
        assert room.wait_for(lambda: not in_front(), 0.5), "it stayed in front of the person's window"
        room.called_by_person = lambda _: True
        w.user32.GetForegroundWindow = lambda: mine
        room.news(desk.FRONT, mine)
        assert room.wait_for(lambda: not room.home[mine].above, 1)
        up()
        time.sleep(0.5)
        assert in_front(), "the person went there, and it was taken away"
        waiting.join()
        w.user32.GetForegroundWindow = lambda: small

        box = lambda ex, owner=None: w.user32.CreateWindowExW(ex | 0x80, "Static", "", 0x90000000, 0, 0, 90, 90, owner, None, None, None)
        below, above = box(0), box(0)
        box(8, below)  # like the tip or menu of a window, which is on top of everything
        w.user32.SetWindowPos(above, 0, 0, 0, 0, 0, 0x13)
        assert above in room.ahead(below) and above in room.in_view([], below), "its own tip hid what is in front of it"

        assert room.showing({theirs})[0] in (mine, other) and theirs not in room.showing({theirs}), "nobody works in the person's window"
        room.act("Ann", mine, {"do": "wait", "seconds": 0.1})
        assert room.showing({theirs})[0] == mine
        room.look("Ann", theirs, image=False)
        assert room.showing({theirs})[0] == theirs, "the picture shows another window than the one the agent is in"
    finally:
        watching = False
        thread.join()


def test_the_person_is_in_the_same_browser(tmp_path):
    on_hidden_desktop(__file__, "work", tmp_path)


if __name__ == "__main__":
    main(globals())
else:
    import pytest
    pytestmark = pytest.mark.skipif(not CHROMIUM, reason="SIDEHANDS_CHROMIUM is not set")
