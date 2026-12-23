"""A Windows notification for a question only the person can answer. It never takes the focus."""
import ctypes as C
import ctypes.wintypes as W
import threading
import winreg
from concurrent.futures import ThreadPoolExecutor

from .win32 import WNDCLASS, WNDPROC, _sig, kernel32, user32

shell32 = C.WinDLL("shell32", use_last_error=True)
WM_TRAY, CLICKS = 0x8001, (0x0202, 0x0405)  # left button up on the icon, click on the notification
ADD, MODIFY, DELETE = 0, 1, 2


class _Icon(C.Structure):
    _fields_ = [("size", W.DWORD), ("hwnd", W.HWND), ("id", W.UINT), ("flags", W.UINT), ("message", W.UINT), ("icon", W.HICON), ("tip", W.WCHAR * 128),
                ("state", W.DWORD), ("mask", W.DWORD), ("info", W.WCHAR * 256), ("version", W.UINT), ("title", W.WCHAR * 64), ("info_flags", W.DWORD),
                ("guid", C.c_byte * 16), ("balloon", W.HICON)]


_sig(user32.LoadIconW, W.HICON, W.HINSTANCE, W.LPVOID)
_sig(shell32.Shell_NotifyIconW, W.BOOL, W.DWORD, C.POINTER(_Icon))


def vietnamese():
    """Whether it is among the person's languages; many use Windows itself in English."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International\User Profile") as k:
            return any(x.split("-")[0] == "vi" for x in winreg.QueryValueEx(k, "Languages")[0])
    except OSError:
        return kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x2A


VI = vietnamese()


class Notice:
    def __init__(self, clicked):
        self.clicked, self.hwnd, self.up, self.ready = clicked, None, False, threading.Event()
        self.one = ThreadPoolExecutor(1)  # the shell can be slow to answer, and showing and hiding must keep their order
        threading.Thread(target=self._run, daemon=True).start()
        self.ready.wait(5)

    def _run(self):
        self.proc = WNDPROC(self._proc)  # kept here, or Python would free it while Windows still calls it
        user32.RegisterClassW(C.byref(WNDCLASS(proc=self.proc, name="SidehandsNotice")))
        self.hwnd = user32.CreateWindowExW(0, "SidehandsNotice", None, 0, 0, 0, 0, 0, W.HWND(-3), None, None, None)  # -3: a window only for messages
        self.ready.set()
        m = W.MSG()
        while user32.GetMessageW(C.byref(m), None, 0, 0) > 0:
            user32.DispatchMessageW(C.byref(m))

    def _proc(self, h, msg, wp, lp):
        if msg == WM_TRAY and lp & 0xFFFF in CLICKS:
            threading.Thread(target=self.clicked, daemon=True).start()
        return user32.DefWindowProcW(h, msg, wp, lp)

    def _icon(self, **more):
        return _Icon(size=C.sizeof(_Icon), hwnd=self.hwnd, id=1, **more)

    def show(self, title, text):
        return self.one.submit(self._show, title, text)

    def hide(self):
        return self.one.submit(self._hide)

    def _show(self, title, text):
        d = self._icon(flags=1 | 2 | 4 | 0x10, message=WM_TRAY, icon=user32.LoadIconW(None, 32514), tip="Sidehands",
                       title=title[:63], info=text[:255], info_flags=1)
        self.up = bool(shell32.Shell_NotifyIconW(MODIFY if self.up else ADD, C.byref(d)))
        return self.up

    def _hide(self):
        if self.up:
            shell32.Shell_NotifyIconW(MODIFY, C.byref(self._icon(flags=0x10)))  # an empty text takes the notification away; removing the icon alone does not
            shell32.Shell_NotifyIconW(DELETE, C.byref(self._icon()))
            self.up = False
