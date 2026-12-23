"""Thin ctypes layer over the Win32 calls Sidehands needs.

THE RULE: nothing in this package may move the real cursor, inject global input or
change the foreground window. The calls that do so are listed in tests/test_no_grab.py,
which fails the build if any of them shows up in the source.
"""
import ctypes as C
import ctypes.wintypes as W
import re
import time
from contextlib import contextmanager, nullcontext

user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)
gdi32 = C.WinDLL("gdi32", use_last_error=True)
dwmapi = C.WinDLL("dwmapi")

LRESULT = C.c_ssize_t
WNDPROC = C.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
ENUMPROC = C.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


_sig(user32.CreateDesktopW, W.HANDLE, W.LPCWSTR, C.c_void_p, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p)
_sig(user32.GetWindowLongPtrW, LRESULT, W.HWND, C.c_int)
_sig(user32.GetClassLongW, W.DWORD, W.HWND, C.c_int)
_sig(user32.SetWindowLongPtrW, LRESULT, W.HWND, C.c_int, LRESULT)
_sig(user32.GetAncestor, W.HWND, W.HWND, W.UINT)
_sig(user32.GetForegroundWindow, W.HWND)
_sig(user32.GetWindow, W.HWND, W.HWND, W.UINT)
_sig(user32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.SendMessageTimeoutW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, C.POINTER(C.c_size_t))
_sig(user32.EnumWindows, W.BOOL, ENUMPROC, W.LPARAM)
_sig(user32.GetWindowThreadProcessId, W.DWORD, W.HWND, C.POINTER(W.DWORD))
_sig(user32.GetClassNameW, C.c_int, W.HWND, W.LPWSTR, C.c_int)
_sig(user32.InternalGetWindowText, C.c_int, W.HWND, W.LPWSTR, C.c_int)
_sig(user32.IsWindowVisible, W.BOOL, W.HWND)
_sig(user32.IsWindow, W.BOOL, W.HWND)
_sig(user32.IsIconic, W.BOOL, W.HWND)
_sig(user32.GetWindowRect, W.BOOL, W.HWND, C.POINTER(W.RECT))
_sig(user32.ScreenToClient, W.BOOL, W.HWND, C.POINTER(W.POINT))
_sig(user32.ChildWindowFromPointEx, W.HWND, W.HWND, W.POINT, W.UINT)
_sig(user32.SetLayeredWindowAttributes, W.BOOL, W.HWND, W.DWORD, C.c_ubyte, W.DWORD)
_sig(user32.GetLayeredWindowAttributes, W.BOOL, W.HWND, C.c_void_p, C.c_void_p, C.c_void_p)
_sig(user32.WindowFromPoint, W.HWND, W.POINT)
_sig(user32.PrintWindow, W.BOOL, W.HWND, W.HDC, W.UINT)
_sig(user32.GetDC, W.HDC, W.HWND)
_sig(user32.ReleaseDC, C.c_int, W.HWND, W.HDC)
_sig(user32.SetWindowPos, W.BOOL, W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)
_sig(user32.MonitorFromWindow, W.HANDLE, W.HWND, W.DWORD)
_sig(user32.GetMonitorInfoW, W.BOOL, W.HANDLE, C.c_void_p)
_sig(user32.ShowWindow, W.BOOL, W.HWND, C.c_int)
_sig(user32.ShowWindowAsync, W.BOOL, W.HWND, C.c_int)
_sig(user32.FindWindowExW, W.HWND, W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
_sig(user32.AttachThreadInput, W.BOOL, W.DWORD, W.DWORD, W.BOOL)
_sig(user32.SetKeyboardState, W.BOOL, C.c_void_p)
_sig(user32.PeekMessageW, W.BOOL, C.c_void_p, W.HWND, W.UINT, W.UINT, W.UINT)
_sig(user32.MapVirtualKeyW, W.UINT, W.UINT, W.UINT)
_sig(user32.VkKeyScanW, C.c_short, W.WCHAR)
_sig(gdi32.CreateCompatibleDC, W.HDC, W.HDC)
_sig(gdi32.CreateCompatibleBitmap, W.HBITMAP, W.HDC, C.c_int, C.c_int)
_sig(gdi32.SelectObject, W.HGDIOBJ, W.HDC, W.HGDIOBJ)
_sig(gdi32.DeleteObject, W.BOOL, W.HGDIOBJ)
_sig(gdi32.DeleteDC, W.BOOL, W.HDC)
_sig(gdi32.GetDIBits, C.c_int, W.HDC, W.HBITMAP, W.UINT, W.UINT, C.c_void_p, C.c_void_p, W.UINT)
_sig(kernel32.CreateJobObjectW, W.HANDLE, C.c_void_p, W.LPCWSTR)
_sig(kernel32.SetInformationJobObject, W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD)
_sig(kernel32.QueryInformationJobObject, W.BOOL, W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.c_void_p)
_sig(kernel32.AssignProcessToJobObject, W.BOOL, W.HANDLE, W.HANDLE)
_sig(kernel32.IsProcessInJob, W.BOOL, W.HANDLE, W.HANDLE, C.POINTER(W.BOOL))
_sig(kernel32.OpenProcess, W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_sig(kernel32.QueryFullProcessImageNameW, W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD))
_sig(kernel32.ResumeThread, W.DWORD, W.HANDLE)
_sig(kernel32.SetThreadExecutionState, W.DWORD, W.DWORD)
_sig(kernel32.CloseHandle, W.BOOL, W.HANDLE)
_sig(kernel32.GetExitCodeProcess, W.BOOL, W.HANDLE, C.POINTER(W.DWORD))
_sig(kernel32.LocalFree, C.c_void_p, C.c_void_p)
_sig(dwmapi.DwmGetWindowAttribute, C.c_long, W.HWND, W.DWORD, C.c_void_p, W.DWORD)


class WNDCLASS(C.Structure):
    _fields_ = [("style", W.UINT), ("proc", WNDPROC), ("a", C.c_int), ("b", C.c_int), ("instance", W.HINSTANCE), ("icon", W.HICON),
                ("cursor", W.HANDLE), ("brush", W.HANDLE), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]


_sig(user32.RegisterClassW, W.ATOM, C.POINTER(WNDCLASS))
_sig(user32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)
_sig(user32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_sig(user32.GetMessageW, W.BOOL, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_sig(user32.DispatchMessageW, LRESULT, C.POINTER(W.MSG))


class GUITHREADINFO(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD), ("hwndActive", W.HWND), ("hwndFocus", W.HWND),
                ("hwndCapture", W.HWND), ("hwndMenuOwner", W.HWND), ("hwndMoveSize", W.HWND),
                ("hwndCaret", W.HWND), ("rcCaret", W.RECT)]


_sig(user32.GetGUIThreadInfo, W.BOOL, W.DWORD, C.POINTER(GUITHREADINFO))


class STARTUPINFO(C.Structure):
    _fields_ = [("cb", W.DWORD), ("r", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
                ("x", W.DWORD), ("y", W.DWORD), ("xs", W.DWORD), ("ys", W.DWORD), ("xc", W.DWORD),
                ("yc", W.DWORD), ("fill", W.DWORD), ("flags", W.DWORD), ("show", W.WORD), ("r2", W.WORD),
                ("r3", C.c_void_p), ("i", W.HANDLE), ("o", W.HANDLE), ("e", W.HANDLE)]


class PROCESS_INFORMATION(C.Structure):
    _fields_ = [("process", W.HANDLE), ("thread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]


class _JobLimits(C.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("a", C.c_int64 * 2), ("LimitFlags", W.DWORD), ("b", C.c_size_t * 2), ("c", W.DWORD),
                ("d", C.c_size_t), ("e", W.DWORD * 2), ("f", C.c_uint64 * 6), ("g", C.c_size_t * 4)]


def kill_on_close_job():
    """Everything put in this job dies with us, so no invisible app is ever left behind."""
    job = kernel32.CreateJobObjectW(None, None)
    info = _JobLimits()
    info.LimitFlags = 0x2000
    if not kernel32.SetInformationJobObject(job, 9, C.byref(info), C.sizeof(info)):
        raise C.WinError(C.get_last_error())
    return job


def adopt(job, pid):
    """Put a process someone else started into a job."""
    h = kernel32.OpenProcess(0x0101, False, pid)
    if h:
        kernel32.AssignProcessToJobObject(job, h)
        kernel32.CloseHandle(h)


def create_desktop(name):
    h = user32.CreateDesktopW(name, None, None, 0, 0x10000000, None)
    if not h:
        raise C.WinError(C.get_last_error())
    return h


def in_job(pid, job):
    p = kernel32.OpenProcess(0x1000, False, pid)
    if not p:
        return False
    yes = W.BOOL()
    kernel32.IsProcessInJob(p, job, C.byref(yes))
    kernel32.CloseHandle(p)
    return bool(yes.value)


def busy(job):
    """Whether any program in the job still runs."""
    n = (C.c_uint32 * 12)()  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
    return bool(kernel32.QueryInformationJobObject(job, 1, C.byref(n), 48, None) and n[10])


def spawn(cmdline, desktop=None, jobs=(), cwd=None, behind=False):
    """behind: asks the app to show its window without activating it, and Windows not to show the busy cursor."""
    si = STARTUPINFO()
    si.cb = C.sizeof(si)
    si.lpDesktop = desktop
    if behind:
        si.flags, si.show = 0x1 | 0x80, 4
    pi = PROCESS_INFORMATION()
    # CREATE_SUSPENDED so that children cannot escape the job, CREATE_NO_WINDOW for console helpers
    ok = kernel32.CreateProcessW(None, C.create_unicode_buffer(cmdline), None, None, False,
                                 0x4 | 0x08000000, None, cwd, C.byref(si), C.byref(pi))
    if not ok:
        raise C.WinError(C.get_last_error())
    for job in jobs:
        kernel32.AssignProcessToJobObject(job, pi.process)
    kernel32.ResumeThread(pi.thread)
    kernel32.CloseHandle(pi.thread)
    kernel32.CloseHandle(pi.process)
    return pi.pid


# ---------- windows ----------

def title(h):
    b = C.create_unicode_buffer(512)
    user32.InternalGetWindowText(h, b, 512)  # never blocks on a hung app
    return b.value


def cls(h):
    b = C.create_unicode_buffer(256)
    user32.GetClassNameW(h, b, 256)
    return b.value


NOACTIVATE = 0x08000000


def ex_style(h):
    return user32.GetWindowLongPtrW(h, -20)


def mark(h):
    """Makes a window one that never takes the focus. Returns what to hand to unmark, 0 if it was one already."""
    old = ex_style(h)
    if old & NOACTIVATE:
        return 0
    # The taskbar takes the button away from such windows, unless they say that they want one.
    added = NOACTIVATE | (0 if old & 0x40080 or user32.GetWindow(h, 4) else 0x40000)
    user32.SetWindowLongPtrW(h, -20, old | added)
    return added


def unmark(h, added):
    user32.SetWindowLongPtrW(h, -20, ex_style(h) & ~added)


def root_owner(h):
    """The main window a dialog belongs to; a main window gives itself."""
    return user32.GetAncestor(h, 3)


def last_input():
    i = (W.UINT * 2)(8, 0)
    user32.GetLastInputInfo(i)
    return i[1]


def idle():
    """Seconds since the person last touched the mouse or keyboard."""
    return ((kernel32.GetTickCount() - last_input()) & 0xFFFFFFFF) / 1000


class CURSORINFO(C.Structure):
    _fields_ = [("size", W.DWORD), ("flags", W.DWORD), ("cursor", W.HANDLE), ("at", W.POINT)]


def on_link():
    """Whether the person's pointer is the hand that apps show over links."""
    now = CURSORINFO(C.sizeof(CURSORINFO))
    return bool(user32.GetCursorInfo(C.byref(now))) and now.cursor == user32.LoadCursorW(None, C.c_void_p(32649))


class COPYDATA(C.Structure):
    _fields_ = [("kind", C.c_size_t), ("size", W.DWORD), ("at", C.c_void_p)]


def hand_over(h, cmdline, cwd):
    """Gives a running Chromium a command line, as its own program does when it is started again. Without that program it takes a
    few milliseconds, and the browser does not get the right to come to the front. Whether it took it."""
    pid, at, text = owner(h)[0], None, C.create_unicode_buffer(f"START\0{cwd}\0{cmdline}\0")
    while at := user32.FindWindowExW(-3, at, "Chrome_MessageWindow", None):
        if owner(at)[0] == pid and ":\\" in title(at):  # its profile folder; the others are for its own use
            took, data = C.c_size_t(), COPYDATA(0, C.sizeof(text), C.addressof(text))
            return bool(user32.SendMessageTimeoutW(at, 0x4A, 0, C.addressof(data), 2, 3000, C.byref(took)) and took.value)
    return False


def exe(pid):
    """Full path of a running program, lower case, or an empty string."""
    p = kernel32.OpenProcess(0x1000, False, pid)
    if not p:
        return ""
    name, n = C.create_unicode_buffer(1024), W.DWORD(1024)
    ok = kernel32.QueryFullProcessImageNameW(p, 0, name, C.byref(n))
    kernel32.CloseHandle(p)
    return name.value.lower() if ok else ""


def app_of(h):
    """Process id of the app a window shows. Store apps sit inside a frame that belongs to Windows."""
    inner = user32.FindWindowExW(h, None, "Windows.UI.Core.CoreWindow", None) if cls(h) == "ApplicationFrameWindow" else None
    return owner(inner or h)[0]


def invisible(h):
    """Fully see-through, like the overlay a graphics driver keeps over the whole screen."""
    alpha, flags = C.c_ubyte(255), W.DWORD()
    return bool(user32.GetLayeredWindowAttributes(h, None, C.byref(alpha), C.byref(flags)) and flags.value & 2 and not alpha.value)


def every_window():
    """All top-level windows, hidden ones too, front to back."""
    out = []
    user32.EnumWindows(ENUMPROC(lambda h, _: out.append(h) or True), 0)
    return out


def send_back(h, behind=None):
    """Behind another window, or behind all, without waiting for the app. False when Windows does not allow it."""
    return user32.SetWindowPos(h, behind or 1, 0, 0, 0, 0, 1 | 2 | 0x10 | 0x4000)


def fills_screen(h):
    info = (W.DWORD * 10)(40)  # size, the whole screen, the part without the taskbar, flags
    user32.GetMonitorInfoW(user32.MonitorFromWindow(h, 2), info)
    l, t, r, b = (C.c_long * 4).from_buffer(info, 4)
    x, y, x2, y2 = rect(h)
    return bool(user32.IsZoomed(h)) or x <= l and y <= t and x2 >= r and y2 >= b


def owner(h):
    p = W.DWORD()
    tid = user32.GetWindowThreadProcessId(h, C.byref(p))
    return p.value, tid


def rect(h):
    r = W.RECT()
    user32.GetWindowRect(h, C.byref(r))
    return r.left, r.top, r.right, r.bottom


def visible_rect(h):
    full, r = rect(h), W.RECT()
    if dwmapi.DwmGetWindowAttribute(h, 9, C.byref(r), C.sizeof(r)) or r.right <= r.left or r.bottom <= r.top:
        return full
    return max(r.left, full[0]), max(r.top, full[1]), min(r.right, full[2]), min(r.bottom, full[3])


def windows():
    """Visible top-level windows of this process's desktop, front to back."""
    out = []

    def cb(h, _):
        if user32.IsWindowVisible(h):
            cloaked = W.DWORD()
            dwmapi.DwmGetWindowAttribute(h, 14, C.byref(cloaked), 4)
            l, t, r, b = rect(h)
            if not cloaked.value and r - l > 1 and b - t > 1:
                out.append(h)
        return True

    user32.EnumWindows(ENUMPROC(cb), 0)
    return out


def capture(h):
    from PIL import Image
    l, t, r, b = rect(h)
    w, hh = r - l, b - t
    screen = user32.GetDC(None)
    dc = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, w, hh)
    old = gdi32.SelectObject(dc, bmp)
    try:
        if not user32.PrintWindow(h, dc, 2):  # PW_RENDERFULLCONTENT: works for covered and GPU windows
            raise OSError("PrintWindow failed")
        head = (C.c_uint32 * 10)(40, w, (-hh) & 0xFFFFFFFF, 1 | 32 << 16)
        buf = C.create_string_buffer(w * hh * 4)
        gdi32.GetDIBits(dc, bmp, 0, hh, buf, head, 0)
        return Image.frombuffer("RGB", (w, hh), buf, "raw", "BGRX", 0, 1)
    finally:
        gdi32.SelectObject(dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(dc)
        user32.ReleaseDC(None, screen)


# ---------- input, delivered to one window only ----------

BUTTONS = {"left": (0x201, 0x202, 0x203, 1), "right": (0x204, 0x205, 0x206, 2), "middle": (0x207, 0x208, 0x209, 16)}
KEYS = {"enter": 13, "return": 13, "tab": 9, "esc": 27, "escape": 27, "backspace": 8, "delete": 46, "del": 46,
        "insert": 45, "home": 36, "end": 35, "pageup": 33, "pagedown": 34, "left": 37, "up": 38, "right": 39,
        "down": 40, "space": 32, **{f"f{i}": 111 + i for i in range(1, 13)}}
MODS = {"ctrl": (0x11, 0xA2), "control": (0x11, 0xA2), "shift": (0x10, 0xA0), "alt": (0x12, 0xA4)}
EXTENDED = {33, 34, 35, 36, 37, 38, 39, 40, 45, 46}


def _lp(x, y):
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def _client(h, sx, sy):
    p = W.POINT(sx, sy)
    user32.ScreenToClient(h, C.byref(p))
    return p


def is_chromium(h):
    return cls(h).startswith("Chrome_WidgetWin")


# The Windows 10/11 kinds of interface, which hear only the real mouse. Their parts can still be used through UI Automation.
MODERN = re.compile(r"Microsoft\.UI\.Content\.|Windows\.UI\.(Core\.CoreWindow|Composition\.|Input\.)|InputSite")


def is_modern(h):
    return bool(MODERN.match(cls(h)))


def target_at(h, sx, sy):
    """The control that would receive a real click at this screen point."""
    if is_chromium(h):
        return h  # Chromium routes from its top-level window
    while True:
        c = user32.ChildWindowFromPointEx(h, _client(h, sx, sy), 1 | 2 | 4)
        if not c or c == h:
            return h
        h = c


def raise_in_room(h):
    """Only for rooms: puts the window above the others. Does not wait for the app, which may be busy."""
    user32.SetWindowPos(h, 0, 0, 0, 0, 0, 1 | 2 | 0x10 | 0x4000)
    settle(h)


def ignores_covered(h, sx, sy):
    """.NET Forms controls drop a click when another window covers the spot."""
    return cls(h).startswith("WindowsForms") and user32.WindowFromPoint(W.POINT(sx, sy)) != h


def hit_test(h, sx, sy):
    res = C.c_size_t()
    user32.SendMessageTimeoutW(h, 0x84, 0, _lp(sx, sy), 2, 500, C.byref(res))
    return C.c_int(res.value & 0xFFFFFFFF).value


PROBE = user32.RegisterWindowMessageW("SidehandsProbe")  # means nothing to any app


def accepts(h):
    """False when Windows drops everything we send, as it does for apps running as administrator."""
    return bool(user32.PostMessageW(h, PROBE, 0, 0))


def settle(h, rounds=1):
    """Waits until the app has worked through what was posted to it: milliseconds normally, longer only when it is busy.
    Each round lets its message loop turn once, so rounds should cover the number of messages posted."""
    for _ in range(rounds):
        time.sleep(0.002)
        user32.SendMessageTimeoutW(h, 0, 0, 0, 2, 1000, None)


# Games look at the mouse and keyboard once per frame, so a press has to last longer than one.
GAMES = re.compile(r"UnityWndClass|UnrealWindow|SDL_app|GLFW|Valve001|LaunchUnrealUWindowsClient|Godot|GodotEngine|Engine|YYGameMakerYY|"
                   r"LWJGL|allegro|WINDOWSCLIENT|RiotWindowClass|Bgfx|raylib|pygame|CryENGINE|TankWindowClass", re.I)


def hold_time(h):
    return 0.045 if GAMES.match(cls(h)) else 0


def last(h, hold):
    """Keeps a button or key down (or up) for `hold` seconds, and in a game for one whole frame however slow it runs."""
    end = time.monotonic() + hold
    if hold:
        settle(h, 2)
    time.sleep(max(0, end - time.monotonic()))


@contextmanager
def shared_keys(h):
    """Gives a function that sets which keys the app believes are down. Only that app's thread sees it, never the system."""
    me, tid = kernel32.GetCurrentThreadId(), owner(h)[1]
    user32.PeekMessageW(C.byref(W.MSG()), None, 0, 0, 0)  # make sure this thread has a message queue
    if not user32.AttachThreadInput(me, tid, True):
        raise OSError("cannot reach the app's keyboard state (is it running as administrator?)")

    def down(*codes):
        state = (C.c_ubyte * 256)()
        for c in codes:
            state[c] = 0x80
        user32.SetKeyboardState(state)
    try:
        yield down
    finally:
        down()
        user32.AttachThreadInput(me, tid, False)


def click(top, sx, sy, button="left", count=1, hold=None, again=False):
    """Returns False when the app is likely to have ignored it. again: this is the second half of a double click."""
    down, up, dbl, mk = BUTTONS[button]
    h = target_at(top, sx, sy)
    deaf = ignores_covered(h, sx, sy)
    if deaf and button == "left" and ".BUTTON." in cls(h).upper():
        for _ in range(count):
            user32.PostMessageW(h, 0xF5, 0, 0)  # BM_CLICK: presses the button without asking what is on top
        settle(h, 3)
        return True
    if h == top and button == "left" and not is_chromium(top):
        area = hit_test(top, sx, sy)  # title-bar buttons live outside the client area
        cmd = {8: 0xF020, 9: 0xF030, 20: 0xF060}.get(area)
        if cmd:
            user32.PostMessageW(top, 0x112, cmd, _lp(sx, sy))
            return True
    p = _client(h, sx, sy)
    pos = _lp(p.x, p.y)
    hold = hold_time(h) if hold is None else hold
    if not user32.GetClassLongW(h, -26) & 8:  # CS_DBLCLKS: without it Windows sends two plain clicks, and so do we
        dbl = down
    user32.PostMessageW(h, 0x200, 0, pos)
    last(h, min(hold, 0.045))
    for i in range(count):
        # Windows sees that the real mouse is elsewhere and tells the app it left, and many games then forget the point.
        # So every press and release comes right after a move.
        user32.PostMessageW(h, 0x200, 0, pos)
        user32.PostMessageW(h, dbl if again or i == 1 else down, mk, pos)
        last(h, hold)
        user32.PostMessageW(h, 0x200, mk, pos)
        user32.PostMessageW(h, up, 0, pos)
        if i + 1 < count:
            last(h, min(hold, 0.045))
    settle(h, 1 if hold else 3)  # the click may move the focus, and the next step may type (a game's next step waits by itself)
    return not deaf


def drag(top, x1, y1, x2, y2, steps=14):
    h = target_at(top, x1, y1)
    a, b = _client(h, x1, y1), _client(h, x2, y2)
    user32.PostMessageW(h, 0x200, 0, _lp(a.x, a.y))
    user32.PostMessageW(h, 0x201, 1, _lp(a.x, a.y))
    hold = hold_time(h)
    last(h, hold)
    for i in range(1, steps + 1):
        time.sleep(0.015)
        user32.PostMessageW(h, 0x200, 1, _lp(a.x + (b.x - a.x) * i // steps, a.y + (b.y - a.y) * i // steps))
    last(h, max(0.03, hold)) if hold else time.sleep(0.03)
    user32.PostMessageW(h, 0x200, 1, _lp(b.x, b.y))
    user32.PostMessageW(h, 0x202, 0, _lp(b.x, b.y))


def scroll(top, sx, sy, amount):
    """amount: wheel notches, positive = down."""
    h = target_at(top, sx, sy)
    for _ in range(abs(int(amount))):
        user32.PostMessageW(h, 0x20A, ((-120 if amount > 0 else 120) & 0xFFFF) << 16, _lp(sx, sy))
        settle(h, 2)  # lists that glide take 0.4 s a notch; come back when done


def thread_state(h):
    """Which window is the active one in the thread of this window, where its keyboard goes, and more."""
    gi = GUITHREADINFO(C.sizeof(GUITHREADINFO))
    user32.GetGUIThreadInfo(owner(h)[1], C.byref(gi))
    return gi


def focus_of(top):
    if is_chromium(top):
        return top
    focus = thread_state(top).hwndFocus
    return focus if focus and root_owner(focus) == root_owner(top) else top  # else it is in another window of the same app


def type_text(top, text):
    h = focus_of(top)
    for n, part in enumerate(text.replace("\r\n", "\n"), 1):
        if part in "\n\t":
            press(top, "enter" if part == "\n" else "tab")
            continue
        raw = part.encode("utf-16-le")  # WM_CHAR takes UTF-16 units; keyboard layout and IME do not matter
        for i in range(0, len(raw), 2):
            user32.PostMessageW(h, 0x102, raw[i] | raw[i + 1] << 8, 1)
        if n % 200 == 0:
            settle(h, 5)  # a message queue holds 10,000
    settle(h, 3)


def press(top, combo, hold=None):
    """'ctrl+shift+t', 'enter'... Modifiers are set in the target thread only, never system-wide."""
    *mods, key = [k.strip().lower() for k in combo.split("+")] if combo != "+" else ["+"]
    vk = KEYS.get(key)
    if vk is None:
        if len(key) != 1:
            raise ValueError(f"unknown key: {key}")
        scan = user32.VkKeyScanW(key)
        vk = scan & 0xFF
        if scan >> 8 & 1 and "shift" not in mods:
            mods.append("shift")
    bad = [m for m in mods if m not in MODS]
    if bad:
        raise ValueError(f"unknown modifier: {bad[0]}")
    h = focus_of(top)
    lp = 1 | user32.MapVirtualKeyW(vk, 0) << 16 | (1 << 24 if vk in EXTENDED else 0)
    alt = "alt" in mods and not ({"ctrl", "control"} & set(mods))
    with shared_keys(h) if mods else nullcontext(lambda *_: None) as keys:
        keys(*(code for m in mods for code in MODS[m]))
        user32.PostMessageW(h, 0x104 if alt else 0x100, vk, lp | (1 << 29 if alt else 0))
        hold = hold_time(h) if hold is None else hold
        last(h, hold)
        user32.PostMessageW(h, 0x105 if alt else 0x101, vk, lp | 0xC0000000 | (1 << 29 if alt else 0))
        settle(h, 6 if mods else 2 if hold else 3)  # the modifiers must stay down until the app has read the key


def alive(pid):
    """Whether a process is still running."""
    p = kernel32.OpenProcess(0x1000, False, pid)
    if not p:
        return False
    code = W.DWORD()
    ok = kernel32.GetExitCodeProcess(p, C.byref(code))
    kernel32.CloseHandle(p)
    return bool(ok) and code.value == 259  # STILL_ACTIVE
