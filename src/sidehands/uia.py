"""Reads buttons, fields and text of a window through UI Automation, and acts on them by name."""
import ctypes
import functools
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError

sys.coinit_flags = 0  # multithreaded COM: element references are shared between worker threads
import comtypes  # noqa: E402
import comtypes.client  # noqa: E402

_tls = threading.local()
_mod = _client = _useful = None
_start = threading.Lock()
_pool = ThreadPoolExecutor(8)
TYPES = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50006: "image",
         50007: "item", 50008: "list", 50009: "menu", 50010: "menubar", 50011: "menuitem", 50013: "radio",
         50019: "tab", 50020: "text", 50024: "treeitem", 50029: "row", 50030: "document", 50031: "splitbutton"}
USEFUL = set(TYPES) - {50008, 50009, 50010}
NAME, CTYPE, RECT, ENABLED, OFFSCREEN, PASSWORD, VALUE, ID, CLASS = 30005, 30003, 30001, 30010, 30022, 30019, 30045, 30000, 30012
INVOKE, TOGGLE, SELECT, EXPAND, VALUEP, SCROLL, TEXT = 10000, 10015, 10010, 10005, 10002, 10004, 10014
READ_ONLY = 40015  # of a piece of text
PRESS = ((INVOKE, "IUIAutomationInvokePattern", "Invoke"), (TOGGLE, "IUIAutomationTogglePattern", "Toggle"),
         (SELECT, "IUIAutomationSelectionItemPattern", "Select"), (EXPAND, "IUIAutomationExpandCollapsePattern", "Expand"))
STATE = {TOGGLE: ("CurrentToggleState", ("off", "on", "half on")), SELECT: ("CurrentIsSelected", ("not selected", "selected")),
         EXPAND: ("CurrentExpandCollapseState", ("closed", "open", "half open", None))}
OLD = ("Win32", "WinForm")  # here a click on a list row or tab always selects it
CAN_PRESS, CAN_SCROLL, HAS_VALUE = (30031, 30041, 30036, 30028), (30034,), 30043  # properties saying which of these an element has


def _uia():
    global _mod, _client
    if not hasattr(_tls, "ready"):
        try:
            comtypes.CoInitializeEx(0)  # MTA, as recommended for UIA clients
        except OSError:
            pass
        _tls.ready = True
    with _start:  # its first use fails when several threads make it at once
        if _client is None:
            # The first time ever this writes a file. Another room starting just then would read half of it.
            alone = ctypes.windll.kernel32.CreateMutexW(None, False, "sidehands-uia")
            ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(alone), 30000)
            try:
                _mod = comtypes.client.GetModule("UIAutomationCore.dll")
            finally:
                ctypes.windll.kernel32.ReleaseMutex(ctypes.c_void_p(alone))
            client = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=_mod.IUIAutomation2)
            client.AutoSetFocus = False  # else every press asks for the focus first, and waits 2 s when it does not get it
            client.GetRootElement()
            _client = client
    return _client


def _wanted():
    """Useful and on the screen. The app sorts this out itself, which on a long page is many times faster than sending everything."""
    global _useful
    if _useful is None:
        kinds = functools.reduce(_client.CreateOrCondition, [_client.CreatePropertyCondition(CTYPE, k) for k in sorted(USEFUL)])
        seen = _client.CreateAndCondition(_client.ControlViewCondition, _client.CreatePropertyCondition(OFFSCREEN, False))
        _useful = _client.CreateAndCondition(seen, kinds)
    return _useful


def read(hwnd, limit=150, name=None, part=False):
    """[(element, type, name, value, (l, t, r, b), enabled, id)] for everything useful in the window. With name: only what is
    called that, in upper or lower case; with part: what has that in its name."""
    end = time.time() + 0.5
    while True:
        try:
            return _read(hwnd, limit, name, part)
        except comtypes.COMError:  # it was just changing, like a browser on its way to another page
            if time.time() > end:
                raise
            time.sleep(0.05)


def _read(hwnd, limit, name, part):
    u, want = _uia(), _wanted()
    if name:
        want = u.CreateAndCondition(want, u.CreatePropertyConditionEx(NAME, name, 3 if part else 1))
    req = u.CreateCacheRequest()
    for p in (NAME, CTYPE, RECT, ENABLED, PASSWORD, VALUE, ID):
        req.AddProperty(p)
    found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, want, req)
    out = []
    for i in range(found.Length):
        e = found.GetElement(i)
        ct = e.CachedControlType
        name = (e.CachedName or "").strip()
        value = e.GetCachedPropertyValue(VALUE) or ""
        if not name and not value and ct in (50006, 50020, 50007, 50029):
            continue
        r = e.CachedBoundingRectangle
        if r.right <= r.left or r.bottom <= r.top:
            continue
        if e.CachedIsPassword:
            value = "(password)" if value else ""
        out.append((e, TYPES[ct], name[:120], str(value)[:200], (r.left, r.top, r.right, r.bottom), bool(e.CachedIsEnabled), e.GetCachedPropertyValue(ID)))
        if len(out) >= limit:
            break
    return out


def tabs(hwnd):
    """How many tabs a browser window has, not counting any that a page draws."""
    return len(tab_items(hwnd))


def tab_items(hwnd):
    """Those tabs."""
    u = _uia()
    req, out, todo = u.CreateCacheRequest(), [], [u.ElementFromHandle(hwnd)]
    req.AddProperty(CTYPE)
    while todo:
        found = todo.pop().FindAllBuildCache(2, u.ControlViewCondition, req)
        for e in map(found.GetElement, range(found.Length)):
            if e.CachedControlType == 50019:
                out.append(e)
            elif e.CachedControlType != 50030:
                todo.append(e)
    return out


def selected(items):
    """(the tab of these that is shown, what tells it apart for as long as it lives), or (None, None)."""
    _uia()
    for e in items:
        e = e.BuildUpdatedCache(_client.CreateCacheRequest())
        p = _pattern(e, SELECT, "IUIAutomationSelectionItemPattern")
        if p and p.CurrentIsSelected:
            return e, tuple(e.GetRuntimeId())
    return None, None


def close_button(tab):
    """The cross on a tab of a Chromium browser, or None."""
    u = _uia()
    found = tab.FindAll(4, u.CreatePropertyCondition(CLASS, "TabCloseButton"))
    return found.GetElement(0) if found.Length else None


def under(hwnd, x, y, able):
    """The smallest thing at this point of the screen, also where another window covers it, that has one of these patterns."""
    u = _uia()
    req = u.CreateCacheRequest()
    for p in (RECT, ENABLED, OFFSCREEN, *able):
        req.AddProperty(p)
    found = u.ElementFromHandle(hwnd).FindAllBuildCache(4, u.ControlViewCondition, req)
    best, size = None, None
    for i in range(found.Length):
        e = found.GetElement(i)
        r = e.CachedBoundingRectangle
        area = (r.right - r.left) * (r.bottom - r.top)
        if (r.left <= x < r.right and r.top <= y < r.bottom and (best is None or area <= size) and e.CachedIsEnabled
                and not e.CachedIsOffscreen and any(e.GetCachedPropertyValue(p) for p in able)):
            best, size = e, area
    return best


def scroll(e, amount):
    """amount: positive = down, in steps of three lines like a notch of the wheel. False when it is at the end already."""
    p = _pattern(e, SCROLL, "IUIAutomationScrollPattern")
    if not p or not p.CurrentVerticallyScrollable:
        return False
    before = p.CurrentVerticalScrollPercent
    for _ in range(abs(int(amount)) * 3):
        p.Scroll(2, 4 if amount > 0 else 1)  # not sideways; one small step
    return p.CurrentVerticalScrollPercent != before


def _pattern(e, pid, iface):
    p = e.GetCurrentPattern(pid)
    return p.QueryInterface(getattr(_mod, iface)) if p else None


def activate(e):
    """Press / tick / select an element. Returns what to tell the agent, or None when only a click can do it."""
    _uia()
    job = _pool.submit(_activate, e)
    try:
        return "clicked" if job.result(3) else None
    except TimeoutError:  # some apps answer only after the dialog they opened is closed again
        return "clicked; the app has not answered yet"


def click_window(e):
    """The window that takes the clicks for an old-style button, list row or tab, or None. When UI Automation presses one of
    these, a row may stay unselected, and a button that opens a dialog hangs until the dialog is closed. A click does neither."""
    u = _uia()
    if e.CurrentControlType in (50000, 50002, 50013):
        return e.CurrentNativeWindowHandle
    if e.CurrentControlType not in (50007, 50019, 50024) or e.CurrentFrameworkId not in (*OLD, ""):
        return None
    while e and not e.CurrentNativeWindowHandle:
        e = u.ControlViewWalker.GetParentElement(e)
    return e.CurrentNativeWindowHandle if e and e.CurrentFrameworkId in OLD else None


def _activate(e):
    _uia()
    for pid, iface, call in PRESS:
        p = _pattern(e, pid, iface)
        if p:
            getattr(p, call)()
            return True
    return False


def enabled(e):
    _uia()
    return bool(e.CurrentIsEnabled)


def state(e):
    """What a press changes here, read fresh from the app: "on", "selected", "open"... None when it need not change anything,
    as with a plain button, or an item that a press opens instead of selecting it."""
    _uia()
    try:
        for pid, iface, _ in PRESS[1:]:
            p = _pattern(e, pid, iface)
            if p:
                what, words = STATE[pid]
                sure = pid == TOGGLE or not e.GetCurrentPattern(INVOKE) or pid == SELECT and click_window(e)
                return words[int(getattr(p, what))] if sure else None
    except comtypes.COMError:  # it is gone
        pass
    return None


def pressed(e, was, longest=0.6):
    """The state after a press that found it in `was`. Apps may take a moment, so this looks until it has moved."""
    end = time.time() + longest
    while (now := state(e)) == was and now not in ("selected", "open") and time.time() < end:
        time.sleep(0.025)
    return now


def value(e, text=None, longest=0.6):
    """What a field shows; with text, waits a moment for exactly that. None when it cannot be told; a password is never read."""
    _uia()
    end = time.time() + longest
    try:
        p = _pattern(e, VALUEP, "IUIAutomationValuePattern")
        if not p or p.CurrentIsReadOnly or e.CurrentIsPassword:
            return None
        while not same(now := p.CurrentValue or "", text) and text is not None and time.time() < end:
            time.sleep(0.025)
        return now
    except comtypes.COMError:
        return None


def same(a, b):
    """Fields write the end of a line in their own way, and some add one at the very end."""
    a, b = (str(x).replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") for x in (a, b))
    return a == b


def set_value(e, text):
    """False when only typing can fill this field. Whether the app kept the text is for value() to tell."""
    _uia()
    p = _pattern(e, VALUEP, "IUIAutomationValuePattern")
    if not p or p.CurrentIsReadOnly:
        return False
    p.SetValue(text)
    return True


def takes_text(e):
    """Whether it is a field to write in, one whose text can be changed from outside."""
    return value(e) is not None and bool(e.GetCurrentPattern(TEXT))


def written(hwnd):
    """The start of what is written in the first document here that can be changed and is not empty; "" when all are empty, None without any."""
    u, out = _uia(), None
    found = u.ElementFromHandle(hwnd).FindAll(7, u.CreatePropertyCondition(CTYPE, 50030))
    for i in range(found.Length):
        try:
            p = _pattern(found.GetElement(i), TEXT, "IUIAutomationTextPattern")
            if p and p.DocumentRange.GetAttributeValue(READ_ONLY) is not True:
                out = p.DocumentRange.GetText(200).strip()
        except comtypes.COMError:
            continue
        if out:
            break
    return out


def focused(e):
    _uia()
    return bool(e.CurrentHasKeyboardFocus)


def to_end(e):
    """Puts the caret behind the text of a field."""
    _uia()
    if p := _pattern(e, TEXT, "IUIAutomationTextPattern"):
        spot = p.DocumentRange
        spot.MoveEndpointByRange(0, spot, 1)
        spot.Select()


def rect(e):
    _uia()
    r = e.CurrentBoundingRectangle
    return r.left, r.top, r.right, r.bottom
