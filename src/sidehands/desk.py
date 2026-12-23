"""Favours for apps that other windows cover, asked of Windows by three windows of one pixel that nobody sees. Their thread
sleeps until Windows or an agent has something for it.

wake: apps built on Chromium stop drawing and ignore keys while other windows cover them, except while the taskbar shows its
previews. They know a preview by the name of its kind of window, so ours has that name.

spot: the same apps hand the wheel to whatever covers them, except over the little window that some touchpads keep under the
pointer while scrolling. They know that one by its name too.

attend: the windows of one app often share a keyboard, which goes to the active one of them. A browser window that is not it
asks for that at the first click, is refused, and drops what is typed next. Told that it is active, it does not ask.

button: an app that asks for the focus and is refused gets a red taskbar button that stays until somebody clicks it. When it
asked because of an agent, nobody needs to see that. The button of a new window appears only when the app is done asking. That
of a window the person had already keeps its place in the row, so there Windows plays the red once and it is gone.

floor: a window put behind all that are always on top becomes one of them only when another one comes after it. That is ours.

follow: an app may put any of its windows in front whenever the person is in another one of it, and no promise of Windows holds
it back then. So Windows tells us at once when it makes, shows or activates one."""
import threading
import time
import uuid
from contextlib import contextmanager

from . import win32 as w

C, W, user32 = w.C, w.W, w.user32
PAGE = "Chrome_RenderWidgetHostHWND"  # the part of a Chromium window with the page; it is hidden while the page sleeps
CREATED, ACTIVATED, FLASHED, CLOSE, TIMER, FOLLOW = 1, 4, 0x8006, 0x10, 0x113, 0x8000
MADE, SHOWN, FRONT = 0x8000, 0x8002, 3
HEARD = C.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
TASKBAR, ITASKBAR = (uuid.UUID(x).bytes_le for x in ("56FDF344-FD6D-11d0-958A-006097C9A090", "56FDF342-FD6D-11d0-958A-006097C9A090"))
w._sig(user32.RegisterShellHookWindow, W.BOOL, W.HWND)
w._sig(user32.SetTimer, C.c_size_t, W.HWND, C.c_size_t, W.UINT, C.c_void_p)
w._sig(user32.KillTimer, W.BOOL, W.HWND, C.c_size_t)
w._sig(user32.EnumChildWindows, W.BOOL, W.HWND, w.ENUMPROC, W.LPARAM)
w._sig(user32.EnumThreadWindows, W.BOOL, W.DWORD, w.ENUMPROC, W.LPARAM)
w._sig(user32.GetDesktopWindow, W.HWND)
w._sig(user32.SetWinEventHook, W.HANDLE, W.DWORD, W.DWORD, W.HMODULE, HEARD, W.DWORD, W.DWORD, W.DWORD)
w._sig(user32.UnhookWinEvent, W.BOOL, W.HANDLE)

preview, finger, floor, until = None, None, None, 0
visited = {}  # windows that have been in front, so the person has been in them -> when last
turned = threading.Event()  # another window is in front
followed = {}  # process id -> until when we want to hear of its windows


class FLASHWINFO(C.Structure):
    _fields_ = [("size", W.UINT), ("hwnd", W.HWND), ("flags", W.DWORD), ("count", W.UINT), ("timeout", W.DWORD)]


def pages(hwnd):
    """The parts of a Chromium window with a page, or None when it is another kind of window."""
    found = []
    user32.EnumChildWindows(hwnd, w.ENUMPROC(lambda h, _: w.cls(h) != PAGE or found.append(h) or True), 0)
    return found if found or w.is_chromium(hwnd) else None


def asleep(hwnd):
    found = pages(hwnd)
    return found is not None and not any(user32.IsWindowVisible(h) and w.rect(h)[3] - w.rect(h)[1] > 120 for h in found)  # lower ones are toolbars


def wake(hwnd, new=False):
    """Wakes the window, or keeps it from falling asleep, for 2 seconds. Returns whether it had to be woken, so its picture
    is only now being drawn. new: the app may just have started, and did not see the preview come."""
    global until
    until = time.time() + 2
    if not preview or pages(hwnd) is None:
        return False
    shown, slept = user32.IsWindowVisible(preview), asleep(hwnd)
    if shown and (slept or new):
        user32.ShowWindowAsync(preview, 0)  # the app takes note only when it appears
    if slept or new or not shown:
        user32.ShowWindowAsync(preview, 8)
    if not slept:
        return False
    start, up = time.time(), None
    tried = start
    while (now := time.time()) - start < 0.6:
        if asleep(hwnd):
            up = None
            if now - tried > 0.06:  # it may have been about to fall asleep when the preview came, or not been looking yet
                user32.ShowWindowAsync(preview, 0)
                user32.ShowWindowAsync(preview, 8)
                tried = now
        elif now - (up := up or now) > 0.02:
            return True
        time.sleep(0.004)
    return False


def attend(hwnd):
    """Makes it the active one of its app. It comes to the front only when the person is in another window of that app."""
    active = w.thread_state(hwnd).hwndActive
    if w.root_owner(active) != w.root_owner(hwnd) if active else w.is_chromium(hwnd):
        user32.SendMessageTimeoutW(hwnd, 6, 1, 0, 2, 1000, None)  # WM_ACTIVATE


def release(hwnd, theirs=None):
    """Takes that back from a Chromium window while the person is elsewhere. theirs: the window of the app they were in last, which
    it then takes for the latest again, so it opens their links there. After that none is active, only a hidden helper of the app."""
    found = []
    user32.EnumThreadWindows(w.owner(hwnd)[1], w.ENUMPROC(lambda h, _: found.append(h) or True), 0)
    helper = next((h for name in ("Base_PowerMessageWindow", "Chrome_StatusTrayWindow") for h in found if w.cls(h) == name), None)
    for h in (theirs, helper) if helper else ():
        if h:
            user32.SendMessageTimeoutW(h, 6, 1, 0, 2, 300, None)


def hands_rest(hwnd, longest=10):
    """Waits for a moment in which the person, who is in this app, does not type, click or drag. Whether there was one."""
    def look():
        at = W.POINT()
        return w.last_input(), user32.GetCursorPos(C.byref(at)) and (at.x, at.y)
    start, was = time.time(), look()
    busy = start - w.idle()
    while (now := time.time()) - start < longest:
        new = look()
        if new[0] != was[0] and new[1] == was[1] or w.thread_state(hwnd).hwndCapture:  # moving the mouse does no harm
            busy = now
        if now - busy > 0.25:
            return True
        was = new
        time.sleep(0.01)
    return False


def follow(pid, longest=3):
    new = pid not in followed
    followed[pid] = max(followed.get(pid, 0), time.time() + longest)
    if new and finger:
        user32.SendMessageTimeoutW(finger, FOLLOW, pid, 1, 2, 1000, None)


def rest():
    if preview and time.time() > until and user32.IsWindowVisible(preview):
        user32.ShowWindowAsync(preview, 0)
    for pid in [p for p, end in list(followed.items()) if end < time.time()]:
        del followed[pid]
        user32.SendMessageTimeoutW(finger, FOLLOW, pid, 0, 2, 1000, None)


@contextmanager
def spot(hwnd, x, y):
    """While this is open, the app takes the wheel at this point of the screen, covered or not."""
    if not finger or not w.cls(w.target_at(hwnd, x, y)).startswith("Chrome_"):
        yield
        return
    user32.SetWindowPos(finger, -1, x, y, 1, 1, 0x10 | 0x40)
    try:
        yield
    finally:
        user32.ShowWindow(finger, 0)


def main_window(x):
    """The taskbar draws a button for whatever it is told, even for the desktop, and that one has no name and stays."""
    return bool(x) and x != user32.GetDesktopWindow() and user32.IsWindowVisible(x) and w.root_owner(x) == x


def bar(*calls):
    """Tells the taskbar about windows. 3: hello, 4: add a button, 5: take it away, 6: this window is the active one, 2: bye."""
    calls = (5, user32.GetDesktopWindow()), *(c for c in calls if c[0] == 5 or main_window(c[1]))
    it = C.c_void_p()
    if not C.windll.ole32.CoCreateInstance(TASKBAR, None, 1, ITASKBAR, C.byref(it)):  # else there is no taskbar right now
        table = C.cast(C.cast(it, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
        for n, *a in ((3,), *calls, (2,)):
            C.WINFUNCTYPE(C.c_long, C.c_void_p, *[W.HWND] * len(a))(table[n])(it, *a)


def start(because_of_us, news):
    """because_of_us(hwnd): whether an agent is the reason that this window asks for attention. news(what, hwnd): told of the
    windows of the apps we follow."""
    def live():
        global preview, finger, floor
        C.windll.ole32.CoInitializeEx(None, 2)
        told = user32.RegisterWindowMessageW("SHELLHOOK")
        hooks = {}
        born, left, new = {}, {}, set()  # window -> when it appeared; window -> rounds left to look after it; those without a button

        def look_after(x):
            left[x] -= 1
            front = 6, w.root_owner(user32.GetForegroundWindow())  # the focus itself stays where it is
            if x not in new:
                bar((6, x), front)  # having been in front for a moment is what takes the red away
            elif left[x]:
                bar((5, x))
            else:  # unless it moved into a frame, which has the button
                bar((4, x), front)
            if not left[x]:
                del left[x]
                new.discard(x)

        @HEARD
        def happened(_, event, h, part, child, *__):
            if h and not part and not child and event in (MADE, SHOWN, FRONT) and user32.GetAncestor(h, 2) == h:
                if event == FRONT:
                    turned.set()
                news(event, h)

        @w.WNDPROC
        def hear(h, msg, a, b):
            if msg == FOLLOW:
                for hook in hooks.pop(a, ()):
                    user32.UnhookWinEvent(hook)
                if b:
                    hooks[a] = [user32.SetWinEventHook(*events, None, happened, a, 0, 0) for events in ((MADE, SHOWN), (FRONT, FRONT))]
                return 0
            if msg == told and a & 0x7FFF == ACTIVATED and b:
                visited[w.root_owner(b)] = time.time()
                turned.set()
            if msg == told and a in (CREATED, FLASHED):
                x, now = w.root_owner(b), time.time()
                for y in [y for y in born if now - born[y] > 5]:
                    del born[y]
                if a == CREATED and b == x:
                    born[x] = now
                if because_of_us(b):
                    if a == FLASHED:
                        user32.FlashWindowEx(C.byref(FLASHWINFO(C.sizeof(FLASHWINFO), b, 0, 0, 0)))
                    if x in born:
                        new.add(x)
                    left[x] = max(left.get(x, 0), 8 if a == CREATED else 6)
                    look_after(x)
                    user32.SetTimer(finger, 1, 250, None)
            if msg == TIMER:
                for x in list(left):
                    look_after(x)
                if not left:
                    user32.KillTimer(h, 1)
            if msg == CLOSE:
                bar(*((4, x) for x in new))
                return 0
            return user32.DefWindowProcW(h, msg, a, b)
        # out of the taskbar, on top, never active; the preview lets clicks through and is above the screen
        def make(name, style, y):
            user32.RegisterClassW(C.byref(w.WNDCLASS(proc=hear, name=name)))
            return user32.CreateWindowExW(0x80 | 8 | 0x08000000 | style, name, "", 0x80000000, 0, y, 1, 1, None, None, None, None)
        preview = make("TaskListThumbnailWnd", 0x20, -32000)
        finger = make("SynTrackCursorWindowClass", 0x80000, 0)
        user32.SetLayeredWindowAttributes(finger, 0, 1, 2)  # as good as invisible
        floor = make("SidehandsFloor", 0x20, -32000)  # never shown
        user32.RegisterShellHookWindow(preview)
        msg = W.MSG()
        while user32.GetMessageW(C.byref(msg), None, 0, 0) > 0:
            user32.DispatchMessageW(C.byref(msg))
    threading.Thread(target=live, daemon=True).start()


def stop():
    """Gives every window its button back before this program ends."""
    if finger:
        user32.SendMessageTimeoutW(finger, CLOSE, 0, 0, 2, 1000, None)
