"""Room worker: one process living on one hidden desktop.

The hub starts it with STARTUPINFO.lpDesktop set, so every thread here (UI Automation's own
threads included) belongs to the room and cannot touch the desktop the person is using.
One more worker, NAME "Default", works on the person's own desktop, in the background.
"""
import io
import os
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import takewhile
from multiprocessing.connection import Client

from . import apps, desk
from . import win32 as w
from .errors import SideError
from .paths import HOME, OWN_BROWSER

REAL_DESKTOP = "Default"
refs = {}       # (agent, hwnd) -> Refs
stood = {}      # (agent, hwnd) -> windows there were before the agent's last call
filled = {}     # (agent, hwnd) -> the field it filled just now
unread = set()  # windows opened on the person's desktop that no agent has seen the inside of
scales = {}     # (agent, hwnd) -> image px to window px
key_locks = {}  # target thread id -> lock: which keys are down is known per target thread
order_lock = threading.Lock()
open_lock = threading.Lock()
opening = {}    # job of each app being opened right now -> True
claimed = set()  # windows already handed to whoever opened them
NAME = ""
JOB = None


def need(hwnd):
    if not w.user32.IsWindow(hwnd):
        raise SideError("WINDOW_GONE", "that window is closed; call look to get the current list")
    wait_for(lambda: w.root_owner(hwnd) not in giving, 2)
    if w.user32.IsIconic(hwnd):  # it has no picture then
        if NAME == REAL_DESKTOP:
            stay_back(hwnd)
            with apps.focus, unseen(hwnd):  # some apps ask for the focus when they come back
                bring_back(hwnd)
                if not ours(hwnd):
                    restored[hwnd] = time.time() + 45
                settled(hwnd)
                give_back(hwnd)
        else:
            bring_back(hwnd)
            settled(hwnd)
    if hwnd in restored:
        restored[hwnd] = time.time() + 45
    if desk.wake(hwnd):
        settled(hwnd)
    return hwnd


def bring_back(hwnd):
    w.user32.ShowWindowAsync(hwnd, 4)
    end = time.time() + 2
    while w.user32.IsIconic(hwnd) and time.time() < end:
        time.sleep(0.01)


def in_front_now():
    return w.root_owner(w.user32.GetForegroundWindow())


def give_back(hwnd):
    """For a window that slipped to the front. If the person was in another window of the same app, that one is told that it is
    the active one. Else minimizing ours makes Windows return to the one before, which takes about a tenth of a second."""
    root = w.root_owner(hwnd)
    with key_lock(root):
        if in_front_now() != root:
            return
        stay_back(root)
        before = seat(root)
        if before and w.owner(before)[1] == w.owner(root)[1]:
            desk.attend(before)
        if in_front_now() == root:
            giving.add(root)
            try:
                w.user32.ShowWindowAsync(root, 6)
                wait_for(lambda: w.user32.IsIconic(root), 1)
                bring_back(root)
            finally:
                giving.discard(root)
        w.send_back(root)


def seat(root, same_app=False):
    """The window the person was in last, other than this one, or the one in front of the rest when we have not seen them in any."""
    fit = lambda h: (h != root and w.root_owner(h) == h and not w.user32.IsIconic(h) and theirs(h) and (h in lifted or not w.ex_style(h) & 8)
                     and not scenery(h) and (not same_app or w.owner(h)[1] == w.owner(root)[1]))
    return max(filter(fit, w.windows()), key=lambda h: desk.visited.get(h, 0), default=None)


def info(h):
    l, t, r, b = w.rect(h)
    return {"hwnd": h, "root": w.root_owner(h), "title": w.title(h), "class": w.cls(h), "pid": w.owner(h)[0], "rect": [l, t, r, b]}


def list_windows(**_):
    """Leaves out what only looks like a window: the desktop itself, and overlays that clicks pass through."""
    return [i | {"ours": ours(i["hwnd"])} for i in map(info, w.windows())
            if (i["title"] or i["class"] == "#32768") and i["class"] not in ("Progman", "WorkerW") and not w.ex_style(i["hwnd"]) & 0x20]


def _jpeg(img, quality=70):
    b = io.BytesIO()
    img.save(b, "JPEG", quality=quality)
    return b.getvalue()


def settled(hwnd, longest=0.3):
    """The window's picture once it stopped changing, so it shows what the last step did. Things that never stop moving
    (games, videos) get the time limit."""
    start, last = time.time(), None
    while True:
        img = w.capture(hwnd)
        raw, spent = img.tobytes(), time.time() - start
        if spent > longest or (raw == last and spent > 0.09):
            return img
        last = raw
        time.sleep(0.025)


def picture(agent, hwnd, max_w=1280, settle=False):
    img = settled(hwnd) if settle else w.capture(hwnd)
    s = max(1.0, img.width / max_w)
    scales[agent, hwnd] = s
    if s > 1:
        img = img.resize((round(img.width / s), round(img.height / s)))
    return _jpeg(img)


class Refs:
    """The elements an agent was told of in one window. Each keeps its number for as long as it exists."""

    def __init__(self):
        self.ids, self.now, self.count = {}, {}, 0  # id in the app -> ref; ref -> (element, name)
        self.spots = {}  # (kind, name, place) -> ref, as old-style lists give their rows another id at every look

    def tell(self, agent, hwnd, found, all=False):
        """The rows an agent gets to read. all: these are all there are, and the others are gone."""
        spots = self.spots
        if all:
            self.now, self.spots = {}, {}
        if len(self.ids) > 5000:
            self.ids = {}  # the numbers go on, so none ever means something else
        s = scales.setdefault((agent, hwnd), max(1.0, (w.rect(hwnd)[2] - w.rect(hwnd)[0]) / 1280))
        (l, t, _, _), rows, used = w.rect(hwnd), [], set()
        for e, kind, name, value, r, on, i in found:
            spot = kind, name, r[0] - l, r[1] - t, r[2] - l, r[3] - t
            ref = self.ids.get(i) or spots.get(spot)
            if not ref or ref in used:  # new, or the app gives two things the same id
                self.count += 1
                ref = f"e{self.count}"
            if i:
                self.ids.setdefault(i, ref)
            self.spots[spot] = ref
            used.add(ref)
            self.now[ref] = e, name
            cx, cy = round(((r[0] + r[2]) / 2 - l) / s), round(((r[1] + r[3]) / 2 - t) / s)
            rows.append(f'{ref} {kind} "{name}"' + (f' = "{value}"' if value else "") + f" @{cx},{cy}" + ("" if on else " disabled"))
        return rows


def told(agent, hwnd):
    return refs.setdefault((agent, hwnd), Refs())


def look(agent, hwnd, image=True, elements=True, settle=False, **_):
    need(hwnd)
    works_in(agent, hwnd)
    out = {"window": info(hwnd)}
    if image:
        out["image"] = picture(agent, hwnd, settle=settle)
    elif settle:
        settled(hwnd)
    if elements:
        from . import uia
        found, end = uia.read(hwnd), time.time() + 2
        while w.is_chromium(hwnd) and not any(f[1] == "document" for f in found) and time.time() < end:
            time.sleep(0.05)  # Chromium only builds the page's part after somebody asked once
            found = uia.read(hwnd)
        out["elements"] = told(agent, hwnd).tell(agent, hwnd, found, all=True)
        unread.discard(hwnd)
    if settle and (new := opened(agent, hwnd)):
        out["opened"] = new
    if said := asked(hwnd):
        out["asked"] = said
    return out


def _point(agent, hwnd, x, y):
    s = scales.get((agent, hwnd), 1.0)
    l, t, r, b = w.rect(hwnd)
    sx, sy = l + round(x * s), t + round(y * s)
    if not (l <= sx < r and t <= sy < b):
        raise SideError("OUTSIDE", f"point {x},{y} is outside the window")
    return sx, sy


def _element(agent, hwnd, ref):
    e = told(agent, hwnd).now.get(ref)
    if e is None:
        raise SideError("STALE_REF", f"{ref} is not there any more; call look again")
    return e[0]


def find(agent, hwnd, name, do, longest):
    """The ref of the one thing called this. Waits a moment for it, as the step before may still be bringing it up."""
    from . import uia
    began, name = time.time(), name.strip()
    while True:
        need(hwnd)
        spent = time.time() - began
        hits = fitting(uia.read(hwnd, name=name), do)
        if not hits and spent > 0.4:  # then a part of the name will do
            hits = fitting(uia.read(hwnd, name=name, part=True), do)
        if len(hits) == 1 and hits[0][5] or hits and spent > (0.4 if len(hits) > 1 else longest):
            break
        if spent > longest:
            raise SideError("NOT_FOUND", f'nothing on the screen is called "{name}"' + (" and takes text" if do == "set" else ""))
        time.sleep(0.03)
    rows = told(agent, hwnd).tell(agent, hwnd, hits[:20])
    if len(hits) > 1:
        raise SideError("AMBIGUOUS", f'{len(hits)} things are called "{name}"; use the ref of the one you mean: ' + "; ".join(rows))
    return rows[0].split()[0]


def fitting(found, do):
    """Those a step can mean: a field to fill, else something to press rather than its label, and of two inside each other the inner one."""
    if do == "set":
        found = [f for f in found if f[1] in ("edit", "combobox", "document")]
    else:
        found = [f for f in found if f[1] not in ("text", "image")] or found
    found = [f for f in found if f[5]] or found
    holds = lambda a, b: a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]
    return [f for i, f in enumerate(found) if not any(holds(f[4], g[4]) and (f[4] != g[4] or j > i) for j, g in enumerate(found) if j != i)]


def key_lock(hwnd):
    return key_locks.setdefault(w.owner(hwnd)[1], threading.Lock())


def beside(hwnd):
    """The window the person is in, if it is another one of the same app."""
    front = w.user32.GetForegroundWindow()
    return front if NAME == REAL_DESKTOP and w.owner(front)[1] == w.owner(hwnd)[1] and w.root_owner(front) != w.root_owner(hwnd) else None


def taken(hwnd):
    """Whether the keyboard of the app is the person's right now. Borrowing it even for some milliseconds makes their window
    flicker, so that is done only for what they do in the live picture themselves."""
    return beside(hwnd) and time.time() - steered > 1


def free(hwnd, longest=10):
    """Waits until the person has gone to another app, for a step that cannot do without the keyboard."""
    end = time.time() + longest
    while taken(hwnd):
        if time.time() > end:
            raise SideError("PERSON_HERE", "the person is in another window of this app, and this step needs its keyboard, which is theirs now. Until they "
                                           "leave the app, use what works without it: click by name or ref, set for text, scroll, open with a url")
        time.sleep(0.02)


@contextmanager
def attention(hwnd):
    """The window has the keyboard of its app while this is open."""
    free(hwnd)
    with key_lock(hwnd), unseen(hwnd):
        theirs = beside(hwnd)
        desk.attend(hwnd)
        try:
            yield
        finally:
            if theirs:
                desk.attend(beside(hwnd) or theirs)  # they may have gone to a third one


def _keys(hwnd, fn, *a):
    with attention(hwnd):
        fn(hwnd, *a)


@contextmanager
def in_front(hwnd):
    """Many apps ask which window is under the mouse, so ours has to be on top. In a room it can be; on the person's own
    desktop the order of the windows is theirs."""
    if NAME == REAL_DESKTOP:
        yield
    else:
        with order_lock:
            w.raise_in_room(hwnd)
            yield


NOTHING = ", but nothing in the window changed"
CHANGES = ("click", "type", "set", "key", "scroll", "drag")
fresh = (0, 0, None)  # window, time and picture of the last look at one
MOUSE_ONLY = "this kind of app hears only the real mouse, which is the person's. "


def _click(hwnd, x, y, button="left", count=1, again=False):
    if w.is_modern(w.target_at(hwnd, x, y)):
        from . import uia
        e = uia.under(hwnd, x, y, uia.CAN_PRESS) if button == "left" else None
        how = e and [_press(hwnd, e) for _ in range(count)][0]
        if not how:
            raise SideError("MOUSE_ONLY", MOUSE_ONLY + "Use a ref, or keys (tab, space, enter); for a text field use do=set with its ref")
        return how
    with in_front(hwnd), attention(hwnd):
        heard = w.click(hwnd, x, y, button, count, again=again)
    return "clicked" if heard else ("clicked, but another window covers this spot and this kind of app ignores such clicks: "
                                    "use the ref if it has one, or ask the person to uncover it")


def _fill(hwnd, e, at, text):
    """Fills a field and reads it back, as apps may refuse or change a text without a word."""
    from . import uia
    was = now = uia.value(e)
    if uia.set_value(e, text):
        now = uia.value(e, text)
        if now == was and desk.wake(hwnd):
            now = uia.value(e, text)
        if now is None or uia.same(now, text):
            return "set" if now is None else "set, and it shows that text"
    if now == was:  # it cannot be filled that way, or did not care
        free(hwnd)
        _click(hwnd, *at)
        _keys(hwnd, w.press, "ctrl+a")
        _keys(hwnd, w.type_text, text)
        now = uia.value(e, text)
        if now is None or uia.same(now, text):
            return "typed over" if now is None else "typed over, and it shows that text"
        if now == was:
            raise SideError("NOT_SET", "the field did not take the text and still shows what it had")
    return f'set, but the field made this of it: "{now[:80]}"'


def _press(hwnd, e):
    from . import uia
    with unseen(hwnd):
        return uia.activate(e)


def _quietly(agent, hwnd, e):
    """A click that leaves the keyboard alone. A field is only remembered, as text can be added to it without."""
    from . import uia
    if e and uia.takes_text(e):
        filled[agent, hwnd] = e
        return "chosen, and what is typed next goes into it"
    return e and _press(hwnd, e)


def _add(e, text):
    """Types at the end of a field without the keyboard. None when that cannot be done."""
    from . import uia
    was = uia.value(e)
    if was is None or not text or "\n" in text or "\t" in text or not uia.set_value(e, was + text):
        return None
    now = uia.value(e, was + text)
    if now == was:
        return None
    return f"typed {len(text)} characters" + ("" if now is None or uia.same(now, was + text) else f', but the field made this of it: "{now[:80]}"')


def _into(hwnd, e):
    """Puts the keyboard into the field that was just filled, at the end of its text. Filling it leaves the keyboard where it
    was, and what is typed next would go there. A click does it, as an app that is told to focus something comes to the front."""
    from . import uia
    free(hwnd)
    try:
        if uia.focused(e):
            return
        l, t, r, b = uia.rect(e)
        _click(hwnd, (l + r) // 2, (t + b) // 2)
        uia.to_end(e)
    except (uia.comtypes.COMError, SideError):  # it is gone, or of a kind that takes no clicks
        pass


def step(agent, hwnd, s):
    """Runs one step, returns (what happened, cursor position on screen or None)."""
    do, field = s.get("do"), filled.get((agent, hwnd))
    if field and do == "type" and taken(hwnd) and (did := _add(field, s["text"])):
        return did, None
    if field and do in CHANGES and do != "scroll":
        if do in ("type", "key"):
            _into(hwnd, field)
        filled.pop((agent, hwnd), None)
    if do in ("click", "set", "drag", "scroll") and w.cls(hwnd) == "TkTopLevel":  # Tk asks Windows whether the button is really down
        raise SideError("MOUSE_ONLY", MOUSE_ONLY + "Its buttons and fields work with keys: tab to reach them, space or enter to press, then type")
    if do in ("click", "set") and s.get("ref"):
        from . import uia
        e = _element(agent, hwnd, s["ref"])
        l, t, r, b = uia.rect(e)
        at = ((l + r) // 2, (t + b) // 2)
        if not uia.enabled(e):
            raise SideError("DISABLED", "that element is disabled")
        if do == "set":
            filled[agent, hwnd] = e
            return _fill(hwnd, e, at, s["text"]), at
        plain = _plain(s)
        if plain and taken(hwnd) and (how := _quietly(agent, hwnd, e)):
            return how, at
        own = uia.click_window(e)
        quick = own and w.target_at(hwnd, *at) == own  # nothing covers it, so a click does the same in no time
        how = _press(hwnd, e) if plain and not quick and not s.get("mouse") else None
        return how or _click(hwnd, *at, s.get("button", "left"), s.get("count", 1)), at
    if do == "click":
        at = _point(agent, hwnd, s["x"], s["y"])
        if _plain(s) and taken(hwnd):
            from . import uia
            if how := _quietly(agent, hwnd, uia.under(hwnd, *at, (*uia.CAN_PRESS, uia.HAS_VALUE))):
                return how, at
        return _click(hwnd, *at, s.get("button", "left"), s.get("count", 1), s.get("again", False)), at
    if do == "type":
        _keys(hwnd, w.type_text, s["text"])
        return f"typed {len(s['text'])} characters", None
    if do == "key":
        _keys(hwnd, w.press, s["keys"])
        return f"pressed {s['keys']}", None
    if do == "scroll":
        l, t, r, b = w.rect(hwnd)
        at = _point(agent, hwnd, s["x"], s["y"]) if "x" in s else ((l + r) // 2, (t + b) // 2)
        if w.is_modern(w.target_at(hwnd, *at)):
            from . import uia
            e = uia.under(hwnd, *at, uia.CAN_SCROLL)
            return "scrolled" if e and uia.scroll(e, s.get("amount", 3)) else "nothing moved: it is at the end, or cannot scroll here", at
        with in_front(hwnd), desk.spot(hwnd, *at):
            w.scroll(hwnd, *at, s.get("amount", 3))
        return "scrolled", at
    if do == "drag":
        a, b = _point(agent, hwnd, s["x"], s["y"]), _point(agent, hwnd, s["x2"], s["y2"])
        if w.is_modern(w.target_at(hwnd, *a)):
            raise SideError("MOUSE_ONLY", MOUSE_ONLY + "Dragging does not work in it; look for a button or menu that does the same")
        with in_front(hwnd), attention(hwnd):
            w.drag(hwnd, *a, *b)
        return "dragged", b
    if do == "wait":
        end = time.time() + min(float(s.get("seconds", 10)), 30)
        text = (s.get("text") or "").lower()
        if not text:
            time.sleep(min(float(s.get("seconds", 1)), 30))
            return "waited", None
        from . import uia
        while time.time() < end:
            need(hwnd)
            if text in w.title(hwnd).lower() or any(text in f"{n} {v}".lower() for _, _, n, v, *_ in uia.read(hwnd, 400)):
                return f"found \"{s['text']}\"", None
            time.sleep(0.1)
        raise SideError("NOT_FOUND", f"\"{s['text']}\" did not show up in time")
    raise SideError("BAD_STEP", f"unknown step: {do}")


def _plain(s):
    return s.get("button", "left") == "left" and s.get("count", 1) == 1


def snap(hwnd):
    """A picture to compare with later, or None when there is none to be had. The look after one step serves the next too."""
    global fresh
    h, when, img = fresh
    if h != hwnd or time.time() - when > 0.05:
        try:
            img = w.capture(hwnd)
        except OSError:
            return None
        fresh = hwnd, time.time(), img
    return img


def moved_on(hwnd, was, longest=0.25):
    """Whether the window looks different from before, as soon as it does, seen twice as the first may be a window caught
    half drawn. A blinking caret does not count, and one that prints as one flat colour tells nothing, so it counts as changed."""
    global fresh
    from PIL import ImageChops
    end, seen = time.time() + longest, False
    while True:
        try:
            now = w.capture(hwnd)
        except OSError:
            return True
        fresh = hwnd, time.time(), now
        box = ImageChops.difference(now, was).getbbox() if now.size == was.size else (0, 0, *now.size)
        before, seen = seen, bool(box) and box[2] - box[0] > 3
        if before and seen:
            return True
        if time.time() > end:
            return seen or all(low == high for low, high in now.getextrema())
        time.sleep(0.01 if seen else 0.025)


def opened(agent, hwnd):
    """Windows this app opened since the agent's last call began, each told once. The person may be working in the same app;
    a window they open is the one in front, and stays theirs."""
    (known, root, app), out = stood.get((agent, hwnd), (None, 0, 0)), []
    for h in [h for h in w.windows() if known is not None and h not in known]:
        if w.root_owner(h) != root:
            if w.app_of(h) != app or NAME == REAL_DESKTOP and not ours(h) and (w.root_owner(h) != h or visited(h)):
                continue
            given.add(h)
        known.add(h)
        out.append(_called(h))
    return out


def visited(hwnd):
    """Whether the person has been in this window."""
    return hwnd in desk.visited or hwnd == w.root_owner(w.user32.GetForegroundWindow())


def _called(h):
    return f'{"d" if NAME == REAL_DESKTOP else "w"}{h} ' + ("(a menu)" if w.cls(h) == "#32768" else f'"{w.title(h)[:80]}"')


def checked(agent, hwnd, s):
    """Runs one step and looks whether it took effect, as apps ignore input without a word. Whatever can be read back (ticked,
    selected, open, the text of a field) is read back; for the rest the window has to look different afterwards."""
    from . import uia
    do, (e, _) = s.get("do"), told(agent, hwnd).now.get(s.get("ref"), (None, ""))
    was = uia.state(e) if e and do == "click" and _plain(s) else None
    sure = was or e and do == "set" and uia.value(e) is not None
    pic = snap(hwnd) if do in CHANGES and not sure else None
    did, at = step(agent, hwnd, s)
    if was:
        now = uia.pressed(e, was)
        if now == was and desk.wake(hwnd):  # it fell asleep, and tells what changed only when awake
            now = uia.pressed(e, was)
        if now == was and now not in ("selected", "open"):
            raise SideError("NO_EFFECT", f"it was clicked and is still {now}")
        did += f", now {now}" if now else ""
    elif question(hwnd):
        pass
    elif pic and "," not in did and not moved_on(hwnd, pic) and not (desk.wake(hwnd) and moved_on(hwnd, pic)):
        did += NOTHING
    answer(hwnd)
    new = opened(agent, hwnd)
    if new:
        did = did.removesuffix(NOTHING) + f", and this opened: {', '.join(new)}"
    if said := asked(hwnd):
        did = did.removesuffix(NOTHING) + ". " + said
    return did, at, new


def asked(hwnd):
    """What to tell the agent about a question that was answered for it, once."""
    title, yes = answered.pop(w.root_owner(hwnd), ("", False))
    return title and f'The page asked "{title}", which it does when something typed there is not saved. ' + (
        "It was told yes" if yes else "It was told no, so you are still on it. Save that first, or repeat the step with leave=true to lose it")


def question(hwnd):
    """The window in which a browser asks whether to leave a page with something unsaved, or a like question. No other window of
    that browser can be used before it is answered: each time the person goes to one, the question comes up instead."""
    root = w.root_owner(hwnd)
    if w.user32.IsWindowEnabled(root) or not apps.CHROMIUM.match(os.path.basename(w.exe(w.app_of(root)))):
        return None
    return next((h for h in w.windows() if h != root and w.root_owner(h) == root and w.is_chromium(h) and w.user32.IsWindowEnabled(h)), None)


def answer(hwnd):
    """Answers it at once, so nobody is held up: no, which changes nothing, unless the agent said that it wants to leave."""
    root = w.root_owner(hwnd)
    with answer_lock:
        ask = question(root)
        if not ask:
            return False
        title, yes = w.title(ask)[:80], leaving.get(root, 0) > time.time()
        gone, pause = lambda: not w.user32.IsWindow(ask), w.user32.GetDoubleClickTime() / 1000 + 0.1 if yes else 0
        with unseen(root):  # the window comes up when the question goes away
            for _ in range(4 if yes else 0):
                if wait_for(gone, pause):  # it takes no answer so soon after it came up, or after the last one
                    break
                from . import uia
                try:
                    buttons = [f for f in uia.read(ask) if f[1] == "button"]
                    uia.activate(next((f for f in buttons if uia.focused(f[0])), buttons[0])[0])
                except (uia.comtypes.COMError, IndexError):
                    pass
            if not wait_for(gone, pause):
                yes = False
                w.user32.PostMessageW(ask, 0x10, 0, 0)
                wait_for(gone, 2)
            wait_for(lambda: w.user32.IsWindowEnabled(root) or not w.user32.IsWindow(root), 0.5)
        answered[root] = title, yes
        return gone()


def usable(hwnd):
    """Whether it takes input, after a question that is in the way was answered, here or just now by somebody else."""
    return bool(w.user32.IsWindowEnabled(hwnd)) or answer(hwnd) or bool(w.user32.IsWindowEnabled(hwnd))


def not_over_theirs(hwnd):
    """Editors bring back what the person had open last, unsaved notes too. An agent that has not looked yet does not know."""
    from . import uia
    if uia.written(hwnd) is not None:
        settled(hwnd, 0.6)  # the text may come a moment after the window
        if uia.written(hwnd):
            raise SideError("HAS_TEXT", "nothing was typed: it opened with text in it, which may be the person's own. "
                                        "Leave that as it is and start a new document or tab, unless they asked you to change this one")
    unread.discard(hwnd)


def act(agent, hwnd, step_, first=True, **_):
    global acted
    root = w.root_owner(need(hwnd))
    works_in(agent, hwnd)
    acted = time.time()
    if first:
        stood[agent, hwnd] = set(w.windows()), root, w.app_of(hwnd)
    if step_.get("do") != "wait" and not w.accepts(hwnd):
        raise SideError("ADMIN_APP", "that app runs as administrator, so Windows blocks input to it; ask the person to start it without that")
    if step_.get("leave"):
        leaving[w.root_owner(hwnd)] = time.time() + 15
    if step_.get("do") != "wait" and not usable(hwnd):
        front = [_called(h) for h in w.windows() if w.root_owner(h) == w.root_owner(hwnd) and w.user32.IsWindowEnabled(h)]
        raise SideError("BLOCKED", f"that window waits for {front[0]} and takes no input until then" if front else "that window takes no input right now")
    if NAME == REAL_DESKTOP and step_.get("do") != "wait":
        if in_use(hwnd):
            raise SideError("PERSON_HERE", "the person is using that window right now; do something else and try again later")
        stay_back(hwnd)
        with place_lock:
            keep(hwnd, 0, 3)
    elif NAME == REAL_DESKTOP:
        longest = min(float(step_.get("seconds", 10)), 30)
        desk.follow(w.app_of(hwnd), longest)
        with place_lock:
            keep(hwnd, 0, longest)  # a page may come up by itself, say when an upload is done
    if hwnd in unread and (step_.get("do") in ("type", "set") or step_.get("do") == "key" and "+" not in step_.get("keys", "")):
        not_over_theirs(hwnd)
    if step_.get("name") and step_.get("do") in ("click", "set") and not step_.get("ref"):
        step_ = step_ | {"ref": find(agent, hwnd, step_["name"], step_["do"], min(float(step_.get("seconds", 3)), 30))}
    try:
        did, at, new = checked(agent, hwnd, step_)
    except KeyError as e:
        raise SideError("BAD_STEP", f"{step_.get('do')} needs {e}{', a name or a ref' if e.args[0] == 'x' else ''}")
    finally:
        leaving.pop(w.root_owner(hwnd), None)
        if place := home.get(w.root_owner(hwnd)):
            place.end = max(place.end, time.time() + 3)
    acted = time.time()
    if hwnd in tabbed:
        note_tab(hwnd)  # it may have gone to another one
    return {"did": did, "opened": new, "at": at, "root": root, "name": told(agent, hwnd).now.get(step_.get("ref"), (0, ""))[1][:80], "title": w.title(hwnd)[:80]}


def open_app(app, args="", timeout=15, settle=True, **_):
    """Opens an app in this room."""
    found = apps.find(app)
    if found.store or "\\windowsapps\\" in found.path.lower():
        raise SideError("STORE_APP", "Store apps cannot run in a room; open it with where=desktop, behind the person's windows")
    if os.path.basename(found.path).lower() in apps.SERVICE_APPS:
        raise SideError("SERVICE_APP", "this app cannot run in a room; open it with where=desktop, behind the person's windows")
    before = set(w.windows())
    mine = w.kernel32.CreateJobObjectW(None, None)  # tells our window apart from one another agent is opening
    opening[mine] = True
    try:
        pid = start(found, args, [JOB, mine])
        began = time.time()
        while time.time() - began < timeout:
            time.sleep(0.05)
            with open_lock:
                new = [h for h in w.windows() if h not in before and h not in claimed and w.title(h)]
                hit = next((h for h in new if w.in_job(w.owner(h)[0], mine)), None)
                if not hit and time.time() - began > 1.5:  # handed over to a copy already running in this room
                    others = [j for j in list(opening) if j != mine]
                    hit = next((h for h in new if not any(w.in_job(w.owner(h)[0], j) for j in others)), None)
                if hit:
                    claimed.add(hit)
            if hit:
                if settle:
                    settled(hit, 0.6)
                if apps.is_browser(found, args):
                    note_tab(hit)
                return {"window": info(hit), "pid": pid}
    finally:
        opening.pop(mine, None)
        w.kernel32.CloseHandle(mine)
    raise SideError("NO_WINDOW", "the app started but showed no window in this room. It may have handed over to a copy that is already "
                                 "running on the person's desktop: team ask with window asks them for it")


def profile():
    return None if NAME == REAL_DESKTOP else HOME / "profiles" / NAME


def new_tab(into, app, args="", settle=True, replace=False, **_):
    """Opens a page in the first of these windows that can take it. None when none can. With replace it takes the place of the
    tab that the agent was in, else it stays beside it."""
    found = apps.find(app)
    if found.store or not apps.is_browser(found, args) or NAME == REAL_DESKTOP and not OWN_BROWSER.exists():
        return None
    for hwnd in into:
        try:
            if w.exe(w.app_of(need(hwnd))) == found.path.lower() and (done := _new_tab(hwnd, found, args, replace)):
                if settle:
                    settled(hwnd, 0.6)
                note_tab(hwnd)
                return {"window": info(hwnd), "replaced": done == "replaced"}
        except SideError as e:
            if e.code == "NO_TAB":
                raise
    return None


def _new_tab(hwnd, found, args, replace):
    """A browser puts a page into the window it was used in last, so that is ours for a moment."""
    from . import uia
    if not usable(hwnd) or NAME == REAL_DESKTOP and in_use(hwnd) or not wait_for(lambda: tab_count(uia, hwnd), 1):
        return False
    if NAME == REAL_DESKTOP:
        stay_back(hwnd)
    if person := beside(hwnd):
        desk.hands_rest(person)  # what they type just then would be lost
    with desktop_lock, key_lock(hwnd), unseen(hwnd):
        old, which = shown_tab(uia, hwnd) if replace else (None, None)
        person, was, pages = beside(hwnd), tab_count(uia, hwnd), set(desk.pages(hwnd) or ())
        desk.attend(hwnd)
        try:
            ready = w.root_owner(w.thread_state(hwnd).hwndActive or 0) == hwnd
            took = ready and w.hand_over(hwnd, apps.command(found, args, profile(), new=False), os.path.dirname(found.path))
            if took:  # it answers first, and takes the window that is active a moment later
                wait_for(lambda: set(desk.pages(hwnd) or ()) - pages, 1)
        finally:
            if person:
                desk.attend(beside(hwnd) or person)  # they may have gone to a third one
        if took and not wait_for(lambda: tab_count(uia, hwnd) > was, 5):
            raise SideError("NO_TAB", "the browser took the page, but its window shows no new tab yet; look at it")
    # Only the tab the agent was last in goes: one that somebody else chose since then may be theirs.
    if took and which and which == tabbed.get(hwnd) and close_tab(uia, hwnd, old, was):
        return "replaced"
    return took


def close_tab(uia, hwnd, tab, left):
    """Closes a tab by its cross. False when it stays, as its page asks about something typed there that is not saved."""
    try:
        new, cross = shown_tab(uia, hwnd)[0], uia.close_button(tab)
        if not cross:
            return False
        with unseen(hwnd):
            uia.activate(cross)
            gone = wait_for(lambda: answer(hwnd) or tab_count(uia, hwnd) <= left, 2) and tab_count(uia, hwnd) <= left
            answered.pop(w.root_owner(hwnd), None)
            if not gone and new:
                uia.activate(new)  # the question left the old page in front
        return gone
    except uia.comtypes.COMError:  # it was just changing
        return False


def tab_count(uia, hwnd):
    try:
        return uia.tabs(hwnd)
    except uia.comtypes.COMError:  # it was just changing
        return 0


def shown_tab(uia, hwnd):
    try:
        return uia.selected(uia.tab_items(hwnd))
    except uia.comtypes.COMError:
        return None, None


def note_tab(hwnd):
    """Remembers which tab of a browser window the agent is in."""
    from . import uia
    tabbed[hwnd] = shown_tab(uia, hwnd)[1]


def start(found, args, jobs, **kw):
    try:
        return w.spawn(apps.command(found, args, profile()), NAME, jobs, os.path.dirname(found.path), **kw)
    except OSError as e:
        if e.winerror == 740:
            raise SideError("ADMIN_APP", "that app only runs as administrator, and Windows asks the person for that; ask them to open it") from None
        raise


# ---------- the person's own desktop: open behind their windows ----------

jobs = []            # one for each app started here; never closes the apps
given = set()        # single windows that are the agents', in an app the person may be using too
started = {}         # process id of each Store app started here -> its handle, which keeps the number from being used again
desktop_lock = threading.Lock()


def ours(hwnd, **_):
    """Whether a window belongs to an app started here, so its dialogs and later windows need no new permission, or is one
    that an agent opened in another app."""
    pid = w.app_of(hwnd)
    return w.root_owner(hwnd) in given or pid in started or any(w.in_job(pid, j) for j in jobs)


there = ()  # the windows there were when the one being opened now was started


def open_behind(app, args="", timeout=20, settle=True, **_):
    """Opens an app on the person's desktop, behind everything, while the focus stays where it is."""
    found = apps.find(app)
    browser = apps.is_browser(found, args)  # the person's own, with their tabs: only the window opened here is the agent's
    if browser and not OWN_BROWSER.exists():
        raise SideError("ASK_FIRST", "the person has not allowed the use of their own browser yet")
    global there
    with desktop_lock:
        front, seen, shown = w.user32.GetForegroundWindow(), w.every_window(), w.windows()
        there, was = shown, front
        frame = lambda h: h not in shown and w.cls(h) == "ApplicationFrameWindow" and w.app_of(h) == w.owner(h)[0]
        running = {w.app_of(h) for h in shown if w.exe(w.app_of(h)) == found.path.lower()}
        if front and w.app_of(front) in running:
            desk.hands_rest(front, 3)  # what they type just as the window opens could be lost
        with place_lock:
            lift(in_view(running))
        apps.focus.hold()
        for pid in running:
            desk.follow(pid)  # a copy that runs already may open the window
        try:
            job = None
            if found.store:
                # it asks before activate comes back, with a frame that has no app inside yet
                asking[frame] = time.time() + 30
                pid = apps.activate(found.store, args)
                path = w.exe(pid)
                if not any(w.app_of(h) == pid for h in shown):
                    started[pid] = w.kernel32.OpenProcess(0x1000, False, pid)
            else:
                job, path = w.kernel32.CreateJobObjectW(None, None), found.path.lower()
                pid = start(found, args, [job], behind=True)
                if not browser:
                    jobs.append(job)
            hit, began, moved = None, time.time(), set()
            passed_on = lambda: time.time() - began > 1.5 or job and not w.busy(job)  # to a copy that was already running

            def same(h):
                p = w.app_of(h)
                if browser and hit and not w.busy(job):
                    return h == hit
                return p == pid or job and w.in_job(p, job) or path and w.exe(p) == path and passed_on()
            asking[same] = time.time() + 30
            old = [h for h in shown if w.title(h) and w.exe(w.app_of(h)) == path]
            while not hit and time.time() - began < timeout:
                time.sleep(0.01)
                apps.focus.renew()
                if (now := w.user32.GetForegroundWindow()) != was:
                    was = now
                    with place_lock:
                        went_to(w.root_owner(now))
                        if lifted:
                            lift(in_view(running))
                new = [h for h in w.windows() if h not in shown and h not in moved and same(h)]
                for h in new:
                    w.send_back(h)
                    if h in seen or w.title(h):
                        moved.add(h)
                        if h in seen:  # it was running all along, just hidden
                            old.append(h)
                        else:
                            hit = hit or h
                if old and not hit and time.time() - began > 4 and not (job and w.busy(job)):
                    break
        except BaseException:
            put_down()
            apps.focus.let_go()
            raise
        asking.pop(frame, None)
        if hit:
            given.add(hit)
            if not browser and not w.is_chromium(hit):  # a web page is a document too
                unread.add(hit)
            threading.Thread(target=keep_back, args=(same, seen, moved, front), daemon=True).start()
            if kept := list(lifted):
                wait_for(lambda: behind(hit, kept[-1]) and not w.ex_style(hit) & 8, 1.5)  # an app that is busy starting goes back late
            with place_lock:
                keep(hit, 0.5, 5).above = [h for h in shown if h not in home and not scenery(h) and (h in lifted or not w.ex_style(h) & 8)]
            put_down()
            desk.wake(hit, new=True)
            if settle:
                settled(hit, 0.6)
            return {"window": info(hit), "pid": pid}
        put_down()
        apps.focus.let_go()
    if old:
        if mine := next(filter(ours, old), None):
            return {"window": info(mine), "pid": pid}
        raise SideError("ALREADY_OPEN", f'the person already has this app open as "{w.title(old[0])[:80]}"; team ask with window asks them for it')
    raise SideError("NO_WINDOW", "the app started but showed no window; it may be in the tray or still loading, look again in a while")


def put_down():
    """Ends what open_behind holds up, unless one of ours may still come up; then keep_places does it a little later."""
    with place_lock:
        if not any(place.up > time.time() for place in home.values()):
            lower()


def keep_back(same, seen, moved, front):
    """Many apps show a splash screen first and the real window later, so this watches them for a while. The promise about the
    focus lasts as long, also while the person works on: moving the mouse does not end the right to come to the front that an
    app got at its start. It ends when the person goes to another window, as what they open there may need to come up."""
    end, held, new = time.time() + 12, True, dict.fromkeys(moved, time.time())
    try:
        while time.time() < end:
            time.sleep(0.02)
            now = w.user32.GetForegroundWindow()
            for h in w.windows():
                if h not in seen and h not in moved and same(h):
                    moved.add(h)
                    new[h] = time.time()
                    if not same(now):  # else the person went to work in it
                        w.send_back(h)
            if now in (front, None):
                if held:
                    apps.focus.renew()
            elif time.time() - new.pop(now, 0) < 0.7 and not same(front):  # too soon for a click of the person
                give_back(now)
            elif held:
                held = apps.focus.let_go()
    finally:
        if held:
            apps.focus.let_go()


def close(hwnd, leave=False, **_):
    if not w.user32.IsWindow(hwnd):
        raise SideError("WINDOW_GONE", "that window is closed already")
    root = w.root_owner(hwnd)
    if leave:
        leaving[root] = time.time() + 30
    try:
        with unseen(hwnd):
            w.user32.PostMessageW(hwnd, 0x10, 0, 0)
            end = time.time() + 3
            while time.time() < end and w.user32.IsWindow(hwnd):
                if answer(hwnd):  # each page in it may ask
                    end = time.time() + 3
                if (said := answered.pop(root, None)) and not said[1]:
                    raise SideError("UNSAVED", f'it is still open: a page in it asked "{said[0]}", as something typed there is not saved. '
                                               "Save that first, or close with leave=true to lose it")
                time.sleep(0.02)
    finally:
        leaving.pop(root, None)
        answered.pop(root, None)
    return {"closed": not w.user32.IsWindow(hwnd)}


def tidy_away(hwnd, **_):
    """Closes a page window whose agent is gone. One that the person has been in, or whose page asks something, stays."""
    if not w.user32.IsWindow(hwnd) or NAME == REAL_DESKTOP and (not ours(hwnd) or visited(hwnd)):
        return {"closed": False}
    return close(hwnd)


# ---------- the live picture for the people watching ----------

BACK = (22, 23, 27)
watching = {}  # viewer -> what it has been sent
steered = 0    # when the person last did something in the live picture
acted = 0      # when an agent last did something here; the picture is refreshed more often around that
good = {}      # windows in the picture -> how they looked last, where, and when that was
used = {}      # windows agents looked at or worked in -> when last
lead = None, "", 0  # the one of them that is in front in the picture of the person's desktop, the agent there, its last step


def works_in(agent, hwnd):
    """When several agents work at once, the picture stays with one of them until it rests."""
    global lead
    root, now = w.root_owner(hwnd), time.time()
    used[root] = now
    if root == lead[0] or agent == lead[1] or now - lead[2] > 3:
        lead = root, agent, now


def showing(only, root=None):
    """The windows in the live picture, front to back: all of a room, or with root one window and its dialogs and menus. On the
    person's desktop only those the agents opened, and shared ones while an agent has something to do there; the one it works in
    is in front, wherever it really is. While that one is minimized, it stays in the picture as it was."""
    shown = [h for h in w.windows() if (not put_away(h) or h in good) and (not root or w.root_owner(h) == root)]
    if only is None:
        return shown
    now = time.time()
    shown = [h for h in shown if ours(h) or (root := w.root_owner(h)) in only and now - used.get(root, 0) < 300]
    return sorted(shown, key=lambda h: (w.root_owner(h) != lead[0], not ours(h)))


def put_away(h):
    """Minimized, or on the way to that or back, when Windows has the window at the size of an icon already or still."""
    a, b, c, d = w.rect(h)
    return bool(w.user32.IsIconic(h)) or a <= -30000 or (c - a, d - b) == (w.user32.GetSystemMetrics(57), w.user32.GetSystemMetrics(58))


def where(h):
    at = w.visible_rect(h)  # without the invisible resize border, which prints black
    return good[h][1] if h in good and put_away(h) else at


def empty(img):
    return all(low == high for low, high in img.resize((32, 32), 0).getextrema())


def take(h, stay):
    """How a window looks, and where it is. stay: that is kept for the moments in which it cannot be had, as the window is
    minimized, has only just come back and draws nothing yet, or its app is busy."""
    old, now = good.get(h), time.time()
    if not put_away(h):
        try:
            (l, t, r, e), (a, b, c, d), img = w.rect(h), w.visible_rect(h), w.capture(h)
            new = [img.crop((a - l, b - t, c - l, d - t)), (a, b, c, d), now]
            if old and (put_away(h) or img.size != (r - l, e - t)):  # it went away or came back meanwhile, so this may show anything
                old[2] = now
            elif not old or now - old[2] > 1.5 or not empty(new[0]) or empty(old[0]):
                if stay:
                    good[h] = new
                return new[:2]
        except (OSError, ValueError):
            pass  # closed a moment ago, perhaps
    elif old:
        old[2] = now
    return old and old[:2]


class Stage:
    """One picture, of a whole room or of one window with its dialogs and menus, kept up to date only while somebody watches."""

    def __init__(self, root=None):
        self.root, self.main, self.at = root, None, None  # at: the part of the screen it shows
        self.lock, self.moved, self.made, self.pic, self.wins = threading.Lock(), 0, 0, None, {}
        self.seq, self.changes = time.time_ns() // 10 ** 6, deque(maxlen=200)  # (seq, box); a later Stage of the same window goes on from higher numbers

    def area(self, boxes):
        """The whole screen, or what the window and its dialogs take. That only grows until the window itself moves, so that the
        picture does not jump each time a menu closes."""
        if not self.root:
            return 0, 0, w.user32.GetSystemMetrics(0), w.user32.GetSystemMetrics(1)
        if not boxes:
            raise SideError("WINDOW_GONE", "that window is closed, or not shared any more")
        main = boxes.get(self.root) or max(boxes.values(), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        before, self.main = self.main, main
        return around([*boxes.values(), *([self.at] if main == before else [])])

    def refresh(self, only):
        from PIL import Image, ImageChops
        with self.lock:
            now = time.time()
            calm = now - max(self.moved, acted)  # the longer nothing happens, the less often it looks: 30 times a second, then 8, down to 2
            if now - self.made < (1 / 30 if calm < 1.5 else min(max(1 / 8, calm / 40), 1 / 2)):
                return
            wins, front, parts = {h: where(h) for h in showing(only, self.root)}, [], []
            x0, y0, x1, y1 = at = self.area(wins)
            pic = Image.new("RGB", (x1 - x0, y1 - y0), BACK)
            for h, (a, b, c, d) in wins.items():
                if any(x <= a and y <= b and c <= x2 and d <= y2 for x, y, x2, y2 in front):
                    continue  # nothing of it can be seen
                if not w.ex_style(h) & 0x80000:  # layered windows may be see-through
                    front.append((a, b, c, d))
                parts.append(h)
            for h in reversed(parts):
                if got := take(h, w.root_owner(h) in (lead[0], self.root)):
                    img, wins[h] = got
                    pic.paste(img, (wins[h][0] - x0, wins[h][1] - y0))
            same = self.pic is not None and self.at == at
            box = ImageChops.difference(pic, self.pic).getbbox() if same else (0, 0, *pic.size)
            self.made, self.wins, self.at = time.time(), wins, at
            if box:
                self.pic, self.seq, self.moved = pic, self.seq + 1, self.made
                self.changes.append((self.seq, box))

    def since(self, seq):
        """The box around everything that changed after picture number seq."""
        if seq == self.seq:
            return None
        if seq < 0 or not self.changes or self.changes[0][0] > seq + 1:
            return 0, 0, *self.pic.size
        return around([b for n, b in self.changes if n > seq])


def around(boxes):
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


stage = Stage()
stages = {}  # window -> the Stage with only that one, while several are watched side by side


def extent(win, only=None, **_):
    """The part of the screen that the picture of only this window shows."""
    one = stages.setdefault(win, Stage(win))
    one.refresh(only)
    return one.at


def frame(viewer, width=1280, only=None, wait=1.0, win=None, **_):
    """The part of the live picture that changed since this viewer's last one, or None when nothing did. Quick and a little
    rough while things move; once they rest, the same part again in full quality. win: only of that window."""
    one = stages.setdefault(win, Stage(win)) if win else stage
    v, end = watching.setdefault(viewer, {"seq": -1, "rough": []}), time.time() + wait
    v["seen"] = time.time()
    for k in [k for k, x in list(watching.items()) if v["seen"] - x["seen"] > 60]:
        watching.pop(k, None)
    while True:
        one.refresh(only)
        with one.lock:
            pic, seq, box, wins, at, still = one.pic, one.seq, one.since(v["seq"]), one.wins, one.at, time.time() - one.moved
        if box:
            v["rough"].append(box)
            break
        if v["rough"] and still > 0.4:
            box, v["rough"] = around(v["rough"]), []
            break
        if time.time() > end:
            return None
        time.sleep(0.012)
    v["seq"], (W, H) = seq, pic.size
    tw = max(16, min(int(width), W))
    th = max(1, round(H * tw / W))
    x, y = int(box[0] * tw / W) & ~15, int(box[1] * th / H) & ~15  # whole blocks, so the seams of the parts stay invisible
    x2, y2 = min(tw, -(-box[2] * tw // W) + 15 & ~15), min(th, -(-box[3] * th // H) + 15 & ~15)
    from PIL import Image
    part = pic.crop((x, y, x2, y2)) if tw == W else pic.resize((x2 - x, y2 - y), Image.Resampling.BILINEAR, (x * W / tw, y * H / th, x2 * W / tw, y2 * H / th))
    out = io.BytesIO()
    part.save(out, "JPEG", quality=74, subsampling=2) if v["rough"] else part.save(out, "JPEG", quality=90, subsampling=0)
    return {"image": out.getvalue(), "box": [x, y, x2 - x, y2 - y], "size": [tw, th], "screen": [W, H], "at": at[:2], "wins": wins,
            "roots": {h: w.root_owner(h) for h in wins}}


def person(kind, x=0, y=0, x2=0, y2=0, text="", keys="", amount=0, button="left", again=False, only=None, win=None, **_):
    """Input from a person watching. x, y are screen coordinates; it reaches only windows that are in the live picture, or with
    win only that one and its dialogs."""
    global last, acted, steered
    acted, places = time.time(), kind in ("click", "scroll", "drag")
    if places:
        last = next((h for h in showing(only, win) if (r := where(h)) and r[0] <= x < r[2] and r[1] <= y < r[3]), None)
    if not last or not w.user32.IsWindow(last) or not places and last not in showing(only, win):
        raise SideError("NO_WINDOW", "click a window in the picture first" if not places else "there is no window at that spot")
    used[w.root_owner(last)] = acted
    if w.user32.IsIconic(last):
        need(last)
    s = {"do": kind, "x": x, "y": y, "x2": x2, "y2": y2, "text": text, "keys": keys, "amount": amount, "button": button, "again": again}
    if places:
        l, t, _, _ = w.rect(last)
        s |= {"x": x - l, "y": y - t, "x2": x2 - l, "y2": y2 - t}
    if not w.accepts(last):
        raise SideError("ADMIN_APP", "that app runs as administrator, so Windows blocks input to it")
    if NAME == REAL_DESKTOP:
        stay_back(last)
        desk.wake(last)
        steered = time.time()
    return {"did": step("the person", last, s)[0]}


restored = {}  # windows the person had minimized -> when to minimize them again
quiet = {}  # the person's windows we are working in -> when to let go, what mark added
asking = {}  # process ids of apps, or tests for windows, that may ask for the person's attention because of us -> until when
lifted = {}  # windows of the person that are kept above ours for a moment -> until when
home = {}  # windows of ours that may come up -> their Place
giving = set()  # windows of ours that are minimized for a moment, to give the focus back
tabbed = {}  # browser window of ours -> the tab in it that the agent was last in
judging = set()  # windows of ours in front of the person, while we find out whether they went there themselves
awake = {}  # thread of an app -> the window of ours that is the active one there, until when that may stay so
leaving = {}  # windows whose agent wants to leave the page although it asks -> until when
answered = {}  # windows in which a page asked that -> its question, whether the answer was yes
quiet_lock = threading.Lock()
place_lock = threading.Lock()
answer_lock = threading.Lock()
hands_lock = threading.Lock()
KEYS = CLICK, _, _, ENTER, CTRL, ALT, WIN, WIN2 = 1, 2, 4, 13, 17, 0x12, 0x5B, 0x5C
hands = dict.fromkeys(KEYS, 0)  # when the person last pressed each of these
pointer = {"at": None, "moved": 0, "clicked": None, "link": False}  # theirs: the window they clicked last, and whether on a link
looked = stayed = 0  # when we last looked at that, and when an agent's step last began


def stay_back(hwnd):
    """An app that gets a click may bring itself to the front, and Windows lets it. Marking the window as one that never
    takes the focus stops that. The mark stays 2 s after the last step, for apps that answer late."""
    global stayed
    desk.follow(w.app_of(hwnd))
    stayed = time.time()
    hush(hwnd)


def hush(hwnd):
    with quiet_lock:
        asking[w.app_of(hwnd)] = time.time() + 5
        added = quiet[hwnd][1] if hwnd in quiet else w.mark(hwnd)
        if added:
            quiet[hwnd] = time.time() + 2, added


def pressed(*keys):
    """When the person last pressed one of these. Windows only tells that it was since anybody last asked, which may be long ago,
    so that counts only while we ask all the time."""
    global looked
    with hands_lock:
        now, before = time.time(), looked
        looked, at = now, w.W.POINT()
        if w.user32.GetCursorPos(w.C.byref(at)) and pointer["at"] != (at.x, at.y):
            pointer.update(at=(at.x, at.y), moved=now if pointer["at"] else 0)
        for k in KEYS:
            s = w.user32.GetAsyncKeyState(k)
            if s & 0x8000 or s & 1 and now - before < 0.1:
                if k == CLICK and hands[k] < before:  # it was not down already
                    pointer.update(clicked=w.root_owner(w.user32.WindowFromPoint(at)), link=w.on_link())
                hands[k] = now
        return max((hands[k] for k in keys), default=0)


def called_by_person(hwnd):
    """Whether they went to this window themselves: with a click on it, or with Alt+Tab, the Windows key or the taskbar. With
    these a browser may only pass through it on the way to the window they chose, so it has to stay in front for a moment."""
    root, now = w.root_owner(hwnd), time.time()
    chosen = now - pressed(ALT, WIN, WIN2) < 1
    if now - pressed(CLICK) < 1:
        if pointer["clicked"] == root:
            return True
        chosen = chosen or of_the_shell(pointer["clicked"])
    return chosen and not wait_for(lambda: in_front_now() != root, 0.15)


def of_the_shell(hwnd):
    """The taskbar, its previews, the start menu."""
    return w.exe(w.owner(hwnd)[0]).endswith("\\explorer.exe") and bool(w.ex_style(hwnd) & 8)


def judge(root):
    """One of ours is in front of the person. If they did not go there themselves, they get their window back."""
    if root in judging:
        return
    judging.add(root)

    def run():
        try:
            if not called_by_person(root):
                give_back(root)
            elif place := home.get(root):
                with place_lock:
                    place.above, place.up = [], 0  # they want to see it, so it stays
                    lower()
        finally:
            judging.discard(root)
    threading.Thread(target=run, daemon=True).start()


def news(what, hwnd):
    """Something about a window of an app that an agent works in, or opens a window of. When the person is in the same app,
    Windows lets it come up in front of them."""
    root = w.root_owner(hwnd)
    if what == desk.FRONT:
        place = home.get(root)
        if hwnd in quiet or root in quiet or place and place.above:
            judge(root)
    elif what == desk.SHOWN:
        if hwnd in quiet:
            w.send_back(hwnd)
    elif w.app_of(w.user32.GetForegroundWindow()) == w.app_of(hwnd):
        if root == hwnd and not desktop_lock.locked() and pressed(CLICK, 4, ENTER, CTRL) > stayed:
            desk.visited[hwnd] = time.time()  # the person clicked, or pressed enter or ctrl, just now, so it may well be theirs
        elif root == hwnd:
            given.add(hwnd)
            hush(hwnd)
        elif root in quiet:
            hush(hwnd)


def because_of_us(hwnd):
    return w.app_of(w.root_owner(hwnd)) in asking or any(callable(same) and same(hwnd) for same in list(asking))


def theirs(hwnd):
    """Whether the person is in this window because they went there, and not because it came up by itself."""
    return not home[hwnd].above if hwnd in home else not ours(hwnd)


def scenery(hwnd):
    """What nobody works in: the desktop, the taskbars, and overlays that cannot be seen or that clicks pass through. An overlay
    may fill the screen and hide nothing. A taskbar is now and then on top of all others, and Windows puts what goes behind such a
    window on top as well."""
    return w.cls(hwnd) in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd") or w.ex_style(hwnd) & 0x20 or w.invisible(hwnd)


def ahead(hwnd):
    """The windows in front of this one, front to back, without its own dialogs. It comes up on top when it was minimized, so
    then all are."""
    root, order = w.root_owner(hwnd), w.windows()
    main = None if w.user32.IsIconic(root) or w.user32.IsIconic(hwnd) else root if root in order else hwnd
    return [h for h in takewhile(lambda h: h != main, order) if w.root_owner(h) != root and not scenery(h)]


def in_view(same, below=None):
    """The person's windows that one which comes up would cover, front to back; with below, only those above that one. It comes
    up right behind the window in front, so one that fills the screen there covers it, unless it is of the same app (process ids).
    The agents' other windows are not among them: held up, they would show over whatever the person goes to next."""
    out, full = [], set()
    front = w.root_owner(w.user32.GetForegroundWindow())
    for h in ahead(below) if below else w.windows():
        screen = w.user32.MonitorFromWindow(h, 2)
        if w.ex_style(h) & 8 and h not in lifted or w.user32.IsIconic(h) or screen in full or scenery(h):
            continue
        if fills := w.fills_screen(h):
            full.add(screen)
        # one of ours that they are in now, and that no step is keeping back, stays on top of the others held up with it
        if not (fills and h == front and w.app_of(h) not in same) and (theirs(h) or h == front and h not in home):
            out.append(h)
    return out


def lift(windows, first=False):
    """Keeps windows above all others that are not always on top, while one of ours may come up. They go right behind those that
    are, so nothing changes to the eye. first: in front of those held up already. Returns the ones that needed it."""
    done, last = [], None
    if first:
        last = -1
        for h in takewhile(lambda h: w.ex_style(h) & 8 and h not in lifted, w.every_window()):
            last = h
    for h in windows:
        if h in lifted or w.user32.IsHungAppWindow(h):
            continue
        last = last or lowest_on_top()
        lifted[h] = time.time() + 8
        for _ in range(5):  # Chromium refuses it until it was asked for the opposite once
            w.send_back(h, -2)
            if not w.send_back(h, last) or wait_for(lambda: w.ex_style(h) & 8, 0.06):
                break
        if w.ex_style(h) & 8:
            done.append(h)
            last = h
        else:
            w.send_back(h, -2)  # it may still get to it
            lifted.pop(h, None)
    return done


def lowest_on_top():
    """The last window that is always on top, with our floor right behind it, or -1 when there is no such place."""
    seen, top = set(w.windows()), []
    for h in w.every_window():
        if w.ex_style(h) & 8:
            top.append(h)
        elif h in seen:
            break
    top = [h for h in top if h != desk.floor]
    if not top or not desk.floor:
        return top[-1] if top else -1
    placed = lambda: w.user32.GetWindow(top[-1], 2) == desk.floor and w.ex_style(desk.floor) & 8
    if not placed():
        w.send_back(desk.floor, -1)
        w.send_back(desk.floor, top[-1])
    return top[-1] if wait_for(placed, 0.1) else -1


def lower(windows=None):
    """Ends that, from back to front, so they keep their order. When the person went to another window, they go behind it."""
    now, held = w.root_owner(w.user32.GetForegroundWindow()), list(lifted)
    left = now and now not in held and not w.ex_style(now) & 8 and theirs(now)
    for h in [h for h in reversed(w.windows()) if h in held] + [h for h in held if not w.user32.IsWindowVisible(h)]:
        if (windows is None or h in windows) and lifted.pop(h, None):
            w.send_back(h, now if left else -2)
            if not wait_for(lambda: not w.ex_style(h) & 8, 0.06) and left and w.ex_style(now) & 8:
                w.send_back(h, -2)  # the other one is on top of all others itself by now


def wait_for(true, longest):
    end = time.time() + longest
    while not (got := true()) and time.time() < end:
        time.sleep(0.002)
    return got


class Place:
    """Where a window belongs that an agent works in."""

    def __init__(self):
        self.above, self.up, self.end, self.sent = [], 0, 0, 0  # windows in front of it, until when it may come up, until when we look
        self.steps = 0  # how many things are being done that may bring it up


def behind(hwnd, other):
    order = w.windows()
    return hwnd not in order or other not in order or order.index(hwnd) > order.index(other)


@contextmanager
def unseen(hwnd):
    """The window, and what it opens, may come up among the others while this is open and half a second after, as apps answer
    late. The person sees nothing of it, and then it is back in its place."""
    if NAME != REAL_DESKTOP:
        yield
        return
    with place_lock:
        place = keep(hwnd, 8, 8)
        place.steps += 1
        awake.pop(w.owner(hwnd)[1], None)
        lift(in_view([w.app_of(hwnd)], hwnd))
    try:
        yield
    finally:
        with place_lock:
            place.steps -= 1
            if not place.steps:
                place.up, place.end = time.time() + 0.5, time.time() + 3
            if w.is_chromium(hwnd):
                awake[w.owner(hwnd)[1]] = w.root_owner(hwnd), time.time() + 60


keeping = False  # whether keep_places runs


def keep(hwnd, up, longest):
    """From now on, and for so long, the window goes back behind those in front of it when its app brings it up. up: how long
    that may be because of us."""
    global keeping
    root, now = w.root_owner(hwnd), time.time()
    if not keeping:
        keeping = True
        threading.Thread(target=keep_places, daemon=True).start()
    place = home.setdefault(root, Place())
    place.above += [h for h in ahead(hwnd) if h not in place.above and h not in home and (h in lifted or not w.ex_style(h) & 8)]
    place.up, place.end = max(place.up, now + up), max(place.end, now + longest)
    return place


def keep_places():
    global keeping
    front, up = in_front_now(), False
    while True:
        desk.turned.wait(0.01 if up else 0.02 if home else 0.05)
        desk.turned.clear()
        pressed()
        with place_lock:
            now = in_front_now()
            if now != front:
                front = now
                went_to(now)
            up = any(place.up > time.time() for place in home.values())
            if lifted and not up and not desktop_lock.locked():
                lower()
            order = w.windows() if home else ()
            for root, place in list(home.items()):
                wrong = root != now and came_up(root, place, order)
                if root == now and place.above:
                    judge(root)
                elif place.end + 5 * wrong < time.time():
                    del home[root]
            if not home and not awake:
                keeping = False
                return
        for root, place in list(home.items()):
            if (place.above or not in_use(root)) and not answer_lock.locked() and question(root):
                threading.Thread(target=answer, args=(root,), daemon=True).start()
        hand_back()


def went_to(now):
    """The person went to another window. From now on it belongs in front of ours, at once if one of ours may come up."""
    if not now or desktop_lock.locked() and now not in there and any(callable(same) and same(now) for same in list(asking)):
        return
    if w.cls(now) in ("Progman", "WorkerW"):
        return lower()
    if scenery(now) or w.ex_style(now) & 8 and now not in lifted or not theirs(now):
        return
    desk.visited[now] = time.time()
    for root, place in home.items():
        if root != now and now not in place.above:
            place.above.append(now)
    busy = [root for root, place in home.items() if root != now and place.up > time.time()]
    if lifted and now not in lifted:
        if not w.fills_screen(now) or any(w.app_of(root) == w.app_of(now) for root in busy):
            lift([now], first=True)
        if now not in lifted:
            lower()
    for root in busy:
        lift(in_view([w.app_of(root)], root))


def came_up(root, place, order):
    """Whether a window is in front of one that it belongs behind. It is sent there."""
    now = time.time()
    if w.ex_style(root) & 8 and now - place.sent < 2:  # what it went behind was on top of all others when it got there
        place.sent, place.up = now, max(place.up, now + 0.5)
        lift(in_view([w.app_of(root)]))
        w.send_back(root)
        return True
    normal = [h for h in order if not w.ex_style(h) & 8 and not w.user32.IsIconic(h)]
    last = next((h for h in reversed(normal) if h in place.above and h not in home and not scenery(h)), None)
    if not last or not any(w.root_owner(h) == root for h in normal[:normal.index(last)]):
        return False
    if now - place.sent > 0.05:  # the app may take a moment
        place.sent, place.up = now, max(place.up, now + 0.5)  # it may do it again
        lift(in_view([w.app_of(root)], root))
        if not w.ex_style(last) & 8:  # else it is in front already
            w.send_back(root, last)
    return True


def hand_back():
    """After a step the window stays the active one of its browser, as menus and suggestions close when that ends. But when the
    person comes back to that browser, or opens a link, it brings up the active one. So that ends when they are about to."""
    for thread, (root, until) in list(awake.items()):
        if time.time() < until and not coming(root):
            continue
        lock = key_lock(root)
        if lock.acquire(blocking=False):
            try:
                if awake.pop(thread, None) and w.root_owner(w.thread_state(root).hwndActive or 0) == root != in_front_now():
                    desk.release(root, seat(root, same_app=True))
            finally:
                lock.release()


def coming(root):
    """Whether the person is about to go to another window of this app, or to open a link with it."""
    now = time.time()
    if now - pressed(ALT, WIN, WIN2) < 0.3 or pointer["link"] and now - hands[CLICK] < 0.3:
        return True
    if now - pointer["moved"] > 1:
        return False
    over = w.root_owner(w.user32.WindowFromPoint(w.W.POINT(*pointer["at"])))
    return over != root and (w.owner(over)[1] == w.owner(root)[1] or of_the_shell(over))


def let_go(everything=False):
    desk.rest()
    with place_lock:
        lower(None if everything else [h for h, end in list(lifted.items()) if end < time.time()])
    with quiet_lock:
        for k in [k for k, until in asking.items() if until < time.time()]:
            del asking[k]
        for h in [h for h, (until, _) in quiet.items() if everything or until < time.time()]:
            w.unmark(h, quiet.pop(h)[1])
        for h in [h for h, until in restored.items() if everything or until < time.time()]:
            del restored[h]
            if w.root_owner(w.user32.GetForegroundWindow()) != h:  # else the person took it up again
                w.user32.ShowWindowAsync(h, 7)


def in_use(hwnd):
    """The person has this window in front and touched the mouse or keyboard just now."""
    return w.root_owner(w.user32.GetForegroundWindow()) == w.root_owner(hwnd) and w.idle() < 5


last = None
CALLS = {"windows": list_windows, "look": look, "act": act, "open": open_app, "open_behind": open_behind, "new_tab": new_tab, "ours": ours, "close": close, "tidy_away": tidy_away, "frame": frame, "extent": extent, "person": person}


def main():
    global NAME, JOB
    NAME, pipe = sys.argv[1], sys.argv[2]
    w.user32.SetProcessDpiAwarenessContext(w.C.c_void_p(-4))
    JOB = w.kill_on_close_job()
    conn = Client(pipe, "AF_PIPE", authkey=bytes.fromhex(os.environ.pop("SIDEHANDS_PIPE_KEY")))
    send_lock = threading.Lock()

    def run(rid, call, kw):
        try:
            res = (rid, True, CALLS[call](**kw))
        except SideError as e:
            res = (rid, False, (e.code, str(e)))
        except Exception as e:  # noqa: BLE001 - the agent needs to see the reason
            res = (rid, False, ("FAILED", f"{type(e).__name__}: {e}"))
        with send_lock:
            conn.send(res)

    def tidy():
        global fresh
        while True:
            time.sleep(0.5)
            let_go()
            if time.time() - fresh[1] > 1:
                fresh = 0, 0, None
            for known in (refs, stood, filled):  # of windows that are closed by now
                for k in [k for k in list(known) if not w.user32.IsWindow(k[1])]:
                    known.pop(k, None)
            for h in [h for h in list(used) if not w.user32.IsWindow(h)]:
                used.pop(h, None)
            given.difference_update([h for h in list(given) if not w.user32.IsWindow(h)])  # Windows gives their numbers to new ones
            for known in (desk.visited, answered, leaving):
                for h in [h for h in list(known) if not w.user32.IsWindow(h)]:
                    known.pop(h, None)
            for h in [h for h, s in list(stages.items()) if time.time() - s.made > 5]:  # nobody watches any more, so the pictures need not stay in memory
                stages.pop(h, None)
            with stage.lock:
                if time.time() - stage.made > 5:
                    stage.pic = None
            for h in [h for h in list(good) if not (stages or stage.pic) or not w.user32.IsWindow(h) or w.root_owner(h) not in (lead[0], *stages)]:
                good.pop(h, None)
    threading.Thread(target=tidy, daemon=True).start()
    desk.start(because_of_us, news)

    with ThreadPoolExecutor(24) as pool:
        while True:
            try:
                pool.submit(run, *conn.recv())
            except (EOFError, OSError):  # hub is gone; the job object closes every app of this room
                let_go(everything=True)
                desk.stop()
                os._exit(0)


if __name__ == "__main__":
    main()
