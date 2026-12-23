"""The person goes from window to window while an agent works in one of the same browser. Its window has to stay where it is,
behind theirs, whatever the browser does. Runs on hidden desktops."""
import ctypes
import itertools
import os
import threading
import time
from contextlib import contextmanager

from hidden import ARGS, CHROMIUM, PAGE, main, on_hidden_desktop, their_browser

UNSAVED = """<!doctype html><title>unsaved</title><textarea placeholder="Name"></textarea> <a href="page.html">Away</a>
<script>onbeforeunload = (e) => { e.preventDefault(); return "x"; }</script>"""
TALL = """<!doctype html><meta charset="utf-8"><title>tall</title>
<style>html { background: linear-gradient(white, blue) fixed }</style><div style="position: fixed; top: 8px"><button>Dead</button>
<button onclick="this.textContent = 'clicked'">Press</button> <input placeholder="Name"></div><p style="margin-top: 3000px">far"""


class Person:
    """Goes to windows the way Windows does it, and sees whether one of the agent's is ever in front of theirs."""

    def __init__(self, home):
        from sidehands import desk, room
        from sidehands import win32 as w
        self.w, self.room, self.desk, self.args = w, room, desk, f'--user-data-dir="{home}" {ARGS} '
        self.browser = their_browser(home)
        self.other = None
        threading.Thread(target=self.work, daemon=True).start()
        assert room.wait_for(lambda: self.other, 5)
        self.at, self.seen = self.other, []
        w.user32.GetForegroundWindow = lambda: self.at
        desk.hands_rest = lambda *_: True  # that looks at the real mouse
        room.pressed = lambda *_: 0  # and that at the real keys
        desk.start(room.because_of_us, room.news)
        self.go(self.browser)
        self.go(self.other)

    def work(self):
        """The window of another app, which answers while the test is busy."""
        u, msg = self.w.user32, self.w.W.MSG()
        self.other = u.CreateWindowExW(0, "Static", "work", 0x90CF0000, 0, 0, 1100, 1060, None, None, None, None)
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.DispatchMessageW(ctypes.byref(msg))

    def go(self, hwnd):
        self.w.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x13)
        self.at = hwnd
        if hwnd == self.browser:
            self.w.user32.SendMessageTimeoutW(hwnd, 6, 1, 0, 2, 1000, None)
        self.desk.turned.set()

    def open(self, url):
        mine = self.room.open_behind(CHROMIUM, f'{self.args}--new-window "{url}"')["window"]["hwnd"]
        time.sleep(0.5)
        self.room.lower()
        return mine

    def active(self):
        return self.w.root_owner(self.w.thread_state(self.browser).hwndActive or 0)

    @contextmanager
    def watching(self, *mine):
        on = True

        def watch():
            while on:
                order = [self.w.root_owner(h) for h in self.w.windows()]
                first = next((i for i, h in enumerate(order) if h in mine), None)
                if first is not None and any(h in order[first:] for h in (self.browser, self.other)):
                    self.seen.append((round(time.time() - began, 3), [names.get(h, h) for h in order]))
                time.sleep(0.001)
        began, names = time.time(), {self.browser: "theirs", self.other: "work", **dict.fromkeys(mine, "MINE")}
        thread = threading.Thread(target=watch)
        thread.start()
        try:
            yield
            time.sleep(0.6)  # apps answer late
        finally:
            on = False
            thread.join()
        assert not self.seen, f"the agent's window was in front {len(self.seen)} times: {self.seen[:5]}"


def leaving(home):
    """A page asks whether to leave it. While it does, no window of that browser can be used, and the question comes up instead."""
    page = home.parent / "unsaved.html"
    page.write_text(UNSAVED, "utf-8")
    home.parent.joinpath("page.html").write_text("<title>gone there</title>there", "utf-8")
    you = Person(home)
    room, mine = you.room, you.open(page.as_uri())
    do = lambda **s: room.act("Ann", mine, s)["did"]
    look = lambda: room.look("Ann", mine, image=False)
    with you.watching(mine):
        do(do="click", name="Name")
        do(do="type", text="abc")
        assert "told no" in (did := do(do="click", name="Away")), did
        you.go(you.browser)
        time.sleep(0.3)
        assert you.active() == you.browser, "the person cannot use their own window"
        now = look()
        assert '"abc"' in str(now["elements"]) and "asked" not in now, now
        you.go(you.other)

        try:
            room.close(mine)
        except room.SideError as e:
            assert e.code == "UNSAVED"
        else:
            raise AssertionError("it was closed with something unsaved in it")
        assert you.w.user32.IsWindow(mine) and '"abc"' in str(look()["elements"])

        assert "told yes" in (did := do(do="click", name="Away", leave=True)), did
        assert room.wait_for(lambda: "gone there" in you.w.title(mine), 5), "it did not leave"
        again = you.open(page.as_uri())
    with you.watching(mine, again):
        room.act("Ann", again, {"do": "click", "name": "Name"})
        room.act("Ann", again, {"do": "type", "text": "abc"})
        assert room.close(again, leave=True)["closed"]


def switching(home):
    """The person goes to and fro during the steps, and in the half second after them."""
    page = home.parent / "tall.html"  # its buttons stay where they are, as Chrome sometimes tells late where a page was scrolled to
    page.write_text(TALL, "utf-8")
    you = Person(home)
    room, w, mine = you.room, you.w, you.open(page.as_uri())
    steps = itertools.cycle([{"do": "click", "name": "Dead"}, {"do": "click", "x": 640, "y": 600}, {"do": "set", "name": "Name", "text": "một"},
                             {"do": "type", "text": " hai"}, {"do": "key", "keys": "enter"}, {"do": "scroll", "amount": 5}, {"do": "scroll", "amount": -9}])
    done, on = [], True

    def agent():
        while on:
            try:
                done.append(room.act("Ann", mine, next(steps))["did"])
            except room.SideError as e:
                done.append(e)
            time.sleep(0.15)
    with you.watching(mine):
        thread = threading.Thread(target=agent)
        thread.start()
        for i in range(24):
            you.go((you.browser, you.other)[i % 2])
            time.sleep((0.05, 0.3, 0.12, 0.7)[i % 4])
        on = False
        thread.join()
        assert len(done) > 12 and all(isinstance(d, str) for d in done), done

        # Minimized and brought back for a step, as when the person did it, and put away again later.
        room.used[mine] = time.time()
        room.stage.refresh({mine})
        room.given.discard(mine)
        with never_black(room, mine):
            w.user32.ShowWindow(mine, 6)
            room.act("Ann", mine, {"do": "click", "name": "Press"})
            assert not w.user32.IsIconic(mine)
            room.restored[mine] = 0
            room.let_go()
            assert room.wait_for(lambda: w.user32.IsIconic(mine), 2), "it was not put away again"
            time.sleep(1.2)
    with never_black(room, mine):
        for i in range(24):  # whatever moment the picture is taken in
            w.user32.ShowWindow(mine, 6)
            time.sleep((0.01, 0.06, 0.2)[i % 3])
            w.user32.ShowWindow(mine, 4)
            time.sleep((0.05, 0.01, 0.1)[i % 3])


@contextmanager
def never_black(room, hwnd):
    """While this is open, the live picture shows the window all the time."""
    inside = lambda: room.stage.pic.crop((40, 200, 700, 700))
    assert not room.empty(inside())
    black, on = [], True

    def view():
        while on:
            room.acted = time.time()  # looks often then
            room.stage.refresh({hwnd})
            black.append(room.empty(inside()) and (inside().getpixel((0, 0)), room.stage.at, *room.stage.wins.values()))
            time.sleep(0.005)
    viewer = threading.Thread(target=view)
    viewer.start()
    try:
        yield
    finally:
        on = False
        viewer.join()
    assert len(black) > 20 and not any(black), f"the picture was empty {len(list(filter(None, black)))} of {len(black)} times: {set(black)}"
    assert hwnd in room.stage.wins


def coming_back(home):
    """After a step the agent's window is the active one of the browser. That ends when the person is about to go there."""
    you = Person(home)
    room, w, mine = you.room, you.w, you.open(PAGE)
    room.pointer["link"] = False
    with you.watching(mine):
        room.act("Ann", mine, {"do": "click", "x": 640, "y": 600})
        time.sleep(0.8)
        assert you.active() == mine, "menus and suggestions of the page would close"
        room.coming, was = lambda root: True, room.coming
        assert room.wait_for(lambda: you.active() not in (mine, 0), 1), "it stays the active one, so it is what would come up"
        room.coming = was
        page = home.parent / "link.html"
        page.write_text("<title>a link</title>x", "utf-8")
        w.spawn(f'"{CHROMIUM}" {you.args}"{page.as_uri()}"', room.NAME, behind=True)  # what another app does with a link
        titled = lambda: [h for h in w.windows() if "a link" in w.title(h)]
        assert room.wait_for(titled, 5) and titled() == [you.browser], "the person's link was opened in the agent's window"

    # A second page of the agent goes into the window it has already, while the person is in the same browser.
    from sidehands import uia
    room.OWN_BROWSER = type("There", (), {"exists": lambda self: True})()
    room.apps.is_browser = lambda *_: True
    you.go(you.browser)
    time.sleep(0.3)
    had = uia.tabs(you.browser)
    with you.watching(mine):
        for n in (2, 3, 4):
            assert room.new_tab([mine], CHROMIUM, f'{you.args}"{PAGE}?{n}"')["window"]["hwnd"] == mine
            assert uia.tabs(mine) == n and uia.tabs(you.browser) == had
        assert room.wait_for(lambda: you.active() == you.browser, 0.5), "the person cannot type in their window any more"
    assert len([h for h in w.windows() if w.exe(w.app_of(h)) == CHROMIUM.lower() and w.root_owner(h) == h and w.rect(h)[2] - w.rect(h)[0] > 500]) == 2


def two_agents(home):
    """A step in one agent's window does not hold up the window of another, which would then show over whatever the person goes to."""
    you = Person(home)
    room, w, first = you.room, you.w, you.open(PAGE)
    second = you.open(PAGE + "?2")
    assert room.ahead(second).count(first) == 1, "the test needs the first one in front of the second"
    on, held = [True], []

    def watch():
        while on[0]:
            held.append(w.ex_style(first) & 8)
            time.sleep(0.001)
    thread = threading.Thread(target=watch)
    thread.start()
    with you.watching(first, second):
        for _ in range(4):  # the person is in the other app, as a click needs the keyboard of the browser
            room.act("Bob", second, {"do": "click", "x": 640, "y": 600})
            time.sleep(0.1)
    on[0] = False
    thread.join()
    assert not any(held), f"the other window was on top of all others in {len(list(filter(None, held)))} of {len(held)} looks"


def window(title, box=(0, 0, 900, 700), ex=0, busy=None):
    """A plain window of its own thread, in front. While busy is set, that thread does not listen to Windows."""
    from sidehands import win32 as w
    made, u = [], w.user32

    def run():
        msg = w.W.MSG()
        made.append(u.CreateWindowExW(ex, "Static", title, 0x90CF0000, *box, None, None, None, None))
        while True:
            while not (busy and busy.is_set()) and u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                u.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.001)
    threading.Thread(target=run, daemon=True).start()
    while not made:
        time.sleep(0.01)
    return made[0]


def overlay(home):
    """Something that fills the screen but cannot be seen, or that clicks pass through, hides none of the person's windows."""
    from sidehands import room
    from sidehands import win32 as w
    theirs, screen = window("theirs"), (0, 0, *map(w.user32.GetSystemMetrics, (0, 1)))
    assert room.in_view([]) == [theirs]
    for ex, alpha in ((0x80000, 0), (0x80020, 200), (0x80000, 255)):
        over = window("over", screen, ex)
        w.user32.SetLayeredWindowAttributes(over, 0, alpha, 2)
        assert w.windows()[0] == over and w.fills_screen(over)
        assert room.in_view([]) == ([over] if alpha == 255 else [theirs]), (ex, alpha)
        w.user32.ShowWindowAsync(over, 0)
        assert room.wait_for(lambda: over not in w.windows(), 2)


def late(home):
    """The agent's app is busy, so it takes its place late. By then the window it was to go behind may be one that is always on
    top, for example because we hold it up, and Windows puts what goes behind such a window on top of all others too."""
    from sidehands import room
    from sidehands import win32 as w
    room.NAME = room.REAL_DESKTOP = os.environ["SIDEHANDS_TEST_DESKTOP"]
    room.pressed = lambda *_: 0
    u, busy = w.user32, threading.Event()
    theirs, mine = window("theirs"), window("mine", busy=busy)
    w.user32.GetForegroundWindow = lambda: theirs
    top = lambda h: bool(w.ex_style(h) & 8)
    with room.place_lock:
        place = room.keep(mine, 0, 30)
        place.above = [theirs]
    assert room.wait_for(lambda: room.behind(mine, theirs) and not room.lifted, 3), "it does not go back at all"

    for pinned in (False, True):
        time.sleep(0.6)
        with room.place_lock:
            u.SetWindowPos(theirs, mine, 0, 0, 0, 0, 0x13)  # so ours is in front
            before, end = place.sent, time.time() + 1.5
            busy.set()
            time.sleep(0.02)
        assert room.wait_for(lambda: place.sent != before, 1)
        if pinned:  # this time it is the person, or the app itself, who does that
            u.SetWindowPos(theirs, -1, 0, 0, 0, 0, 0x13)
        time.sleep(0.2)
        busy.clear()
        rose = []
        while time.time() < end:
            if top(mine):
                rose.append(time.time())
            time.sleep(0.001)
        assert len(rose) < (30 if pinned else 1), f"it was on top of everything for {rose[-1] - rose[0]:.2f} s"
        assert room.behind(mine, theirs) and top(theirs) == pinned


def test_a_page_asks_whether_to_leave_it(tmp_path):
    on_hidden_desktop(__file__, "leaving", tmp_path)


def test_the_person_goes_to_and_fro(tmp_path):
    on_hidden_desktop(__file__, "switching", tmp_path)


def test_the_person_comes_back_to_the_browser(tmp_path):
    on_hidden_desktop(__file__, "coming_back", tmp_path)


def test_a_second_agent_works_beside_the_first(tmp_path):
    on_hidden_desktop(__file__, "two_agents", tmp_path)


def test_an_overlay_hides_nothing(tmp_path):
    on_hidden_desktop(__file__, "overlay", tmp_path)


def test_an_app_that_takes_its_place_late(tmp_path):
    on_hidden_desktop(__file__, "late", tmp_path)


if __name__ == "__main__":
    main(globals())
else:
    import pytest
    pytestmark = pytest.mark.skipif(not CHROMIUM, reason="SIDEHANDS_CHROMIUM is not set")
