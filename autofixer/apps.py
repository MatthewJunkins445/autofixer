"""Which app is in front, where the text cursor is, and whether it's a password field."""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GWL_STYLE = -16
ES_PASSWORD = 0x20

user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

OWN_PID = os.getpid()

advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
]
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION_CLASS = 20


def _process_elevated(handle: int) -> bool | None:
    """True/False, or None if the token can't be read."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        elevated = wintypes.DWORD()
        size = wintypes.DWORD()
        if not advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION_CLASS, ctypes.byref(elevated), ctypes.sizeof(elevated), ctypes.byref(size)
        ):
            return None
        return bool(elevated.value)
    finally:
        kernel32.CloseHandle(token)


SELF_ELEVATED = bool(_process_elevated(kernel32.GetCurrentProcess()))
_elevated_cache: dict[int, tuple[int, bool]] = {}


def is_elevated_beyond_us(hwnd: int) -> bool:
    """True if the window's app runs as administrator and AutoFixer doesn't.

    Windows blocks simulated keystrokes into such windows, so a fix would
    swallow your space without replacing the word.
    """
    if SELF_ELEVATED or not hwnd:
        return False
    pid = window_pid(hwnd)
    cached = _elevated_cache.get(hwnd)
    if cached and cached[0] == pid:
        return cached[1]
    result = True  # can't tell: assume we can't type into it
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            elevated = _process_elevated(h)
            result = True if elevated is None else elevated
        finally:
            kernel32.CloseHandle(h)
    if len(_elevated_cache) > 500:
        _elevated_cache.clear()
    _elevated_cache[hwnd] = (pid, result)
    return result


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]

_name_cache: dict[int, tuple[int, str]] = {}


def clear_caches() -> None:
    _name_cache.clear()
    _elevated_cache.clear()


def foreground_hwnd() -> int:
    return user32.GetForegroundWindow() or 0


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_name(hwnd: int) -> str:
    """Lower-case exe name (e.g. 'code.exe') of the window's process; '' if unknown."""
    if not hwnd:
        return ""
    pid = window_pid(hwnd)
    cached = _name_cache.get(hwnd)
    if cached and cached[0] == pid:
        return cached[1]
    name = ""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        try:
            size = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                name = os.path.basename(buf.value).lower()
        finally:
            kernel32.CloseHandle(h)
    if len(_name_cache) > 500:
        _name_cache.clear()
    _name_cache[hwnd] = (pid, name)
    return name


def is_own_window(hwnd: int) -> bool:
    return bool(hwnd) and window_pid(hwnd) == OWN_PID


def _gui_info(hwnd: int) -> GUITHREADINFO | None:
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
        return None
    return info


def focused_hwnd() -> int:
    """The control with keyboard focus in the foreground app."""
    hwnd = foreground_hwnd()
    info = _gui_info(hwnd) if hwnd else None
    return (info.hwndFocus or 0) if info else 0


def class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


user32.GetWindowDpiAwarenessContext.argtypes = [wintypes.HWND]
user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
user32.LogicalToPhysicalPointForPerMonitorDPI.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]


def client_to_screen(hwnd: int, x: int, y: int) -> tuple[int, int] | None:
    """A point in a window's client area, in real screen pixels.

    Apps that aren't DPI-aware report positions in scaled-down units on a
    high-DPI display (half size at 200%), so the point is read in the window's
    own units and then converted. For DPI-aware apps nothing changes.
    """
    ctx = user32.GetWindowDpiAwarenessContext(hwnd)
    old = user32.SetThreadDpiAwarenessContext(ctx) if ctx else None
    try:
        pt = wintypes.POINT(x, y)
        if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return None
        user32.LogicalToPhysicalPointForPerMonitorDPI(hwnd, ctypes.byref(pt))
        return pt.x, pt.y
    finally:
        if old:
            user32.SetThreadDpiAwarenessContext(old)


def _caret_info() -> GUITHREADINFO | None:
    hwnd = foreground_hwnd()
    info = _gui_info(hwnd) if hwnd else None
    return info if info and info.hwndCaret else None


def caret_client_height() -> int | None:
    """The caret's height in its window's own units (a line of text), if there is a caret."""
    info = _caret_info()
    h = info.rcCaret.bottom - info.rcCaret.top if info else 0
    return h if h > 0 else None


def caret_rect() -> tuple[int, int, int, int] | None:
    """The system caret as (left, top, right, bottom) in screen pixels, if the app exposes one."""
    info = _caret_info()
    if info is None:
        return None
    rc = info.rcCaret
    if rc.left == rc.right == rc.top == rc.bottom == 0:
        return None
    top_left = client_to_screen(info.hwndCaret, rc.left, rc.top)
    bottom_right = client_to_screen(info.hwndCaret, rc.right, rc.bottom)
    if top_left is None or bottom_right is None:
        return None
    return top_left + bottom_right


def caret_screen_pos() -> tuple[int, int] | None:
    """Bottom-left of the system caret in screen pixels, if the app exposes one."""
    r = caret_rect()
    return (r[0], r[3]) if r else None


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    r = wintypes.RECT()
    if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return r.left, r.top, r.right, r.bottom
    return None


def bring_to_front(hwnd: int) -> bool:
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    if foreground_hwnd() == hwnd:
        return True
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.1)
    return foreground_hwnd() == hwnd


def _win32_password_focus(hwnd: int) -> bool:
    info = _gui_info(hwnd)
    if not info or not info.hwndFocus:
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(info.hwndFocus, cls, 64)
    if "edit" not in cls.value.lower():
        return False
    return bool(user32.GetWindowLongW(info.hwndFocus, GWL_STYLE) & ES_PASSWORD)


class PasswordWatcher:
    """Checks every 300 ms whether the focused field is a password field.

    Runs on its own thread so the keyboard hook never waits on another app.
    """

    def __init__(self, interval: float = 0.3):
        self.interval = interval
        self.is_password = False
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="autofixer-password", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            import uiautomation as auto
        except Exception:
            auto = None
            log.warning("uiautomation unavailable; using Win32 password check only")
        init = auto.UIAutomationInitializerInThread() if auto else None
        try:
            while not self._stop.is_set():
                self.is_password = self._check(auto)
                self._stop.wait(self.interval)
        finally:
            if init is not None:
                del init

    def _check(self, auto) -> bool:
        hwnd = foreground_hwnd()
        if not hwnd:
            return False
        try:
            if _win32_password_focus(hwnd):
                return True
            if auto is not None:
                ctrl = auto.GetFocusedControl()
                if ctrl is not None and ctrl.IsPassword:
                    return True
        except Exception:
            log.debug("password check failed", exc_info=True)
        return False
