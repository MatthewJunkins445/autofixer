"""Low-level keyboard/mouse hooks and SendInput, via ctypes."""
from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable

from autofixer.keys import KeyKind, classify
from autofixer.tracker import Edit

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

MARKER = 0x7F1C0DE5  # dwExtraInfo on every event AutoFixer injects

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN = 0x201, 0x204, 0x207
WM_QUIT = 0x12
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4
VK_BACK, VK_RETURN, VK_TAB, VK_CAPITAL = 0x08, 0x0D, 0x09, 0x14
VK_MASK = 0xE8  # unassigned key, used to stop a swallowed Alt combo opening menus

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=MARKER)
    return inp


def _tap_vk(vk: int) -> list[INPUT]:
    return [_key(vk=vk), _key(vk=vk, flags=KEYEVENTF_KEYUP)]


def _tap_char(ch: str) -> list[INPUT]:
    if ch == "\n":
        return _tap_vk(VK_RETURN)
    if ch == "\t":
        return _tap_vk(VK_TAB)
    out = []
    data = ch.encode("utf-16-le")  # surrogate pairs become two units
    for i in range(0, len(data), 2):
        code = int.from_bytes(data[i : i + 2], "little")
        out +=[_key(scan=code, flags=KEYEVENTF_UNICODE), _key(scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    return out


def _send(inputs: list[INPUT]) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        log.warning("SendInput sent %d of %d events (error %d)", sent, len(inputs), ctypes.get_last_error())


def send_text(text: str) -> None:
    _send([i for ch in text for i in _tap_char(ch)])


def send_edit(edit: Edit) -> None:
    inputs: list[INPUT] = []
    for _ in range(edit.delete):
        inputs += _tap_vk(VK_BACK)
    for ch in edit.text:
        inputs += _tap_char(ch)
    _send(inputs)


def send_mask_key() -> None:
    _send(_tap_vk(VK_MASK))


user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
kernel32.GetTickCount.restype = wintypes.DWORD


def last_input_tick() -> int:
    """When Windows last saw any keyboard or mouse input (GetTickCount ms)."""
    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    user32.GetLastInputInfo(ctypes.byref(info))
    return info.dwTime


def wait_for_modifiers_released(timeout: float = 2.0) -> None:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
            return
        time.sleep(0.02)


_SHIFT = {0x10, 0xA0, 0xA1}
_CTRL = {0x11, 0xA2, 0xA3}
_ALT = {0x12, 0xA4, 0xA5}
_WIN = {0x5B, 0x5C}


class KeyboardHook:
    """Runs the hooks on their own thread with a message loop.

    on_key(kind) -> True swallows the key. on_click(x, y) is told about mouse
    button presses (they may move the text cursor).
    """

    def __init__(self, on_key: Callable[[KeyKind], bool], on_click: Callable[[int, int], None]):
        self.on_key = on_key
        self.on_click = on_click
        self._down: set[int] = set()
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()
        self._kh = self._mh = None
        self.last_event_tick = 0  # when a hook last saw any input (GetTickCount ms)
        # keep references so ctypes callbacks aren't garbage-collected
        self._kproc = HOOKPROC(self._keyboard_proc)
        self._mproc = HOOKPROC(self._mouse_proc)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Install the hooks on a fresh thread (safe to call again after stop())."""
        if self.running:
            return
        self._down.clear()
        self._ready.clear()
        self.last_event_tick = kernel32.GetTickCount()
        self._thread = threading.Thread(target=self._run, name="autofixer-hook", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self, timeout: float = 2.0) -> None:
        """Remove the hooks. Don't call while holding a lock the hook callback takes."""
        thread, tid = self._thread, self._tid
        if tid:
            user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        self._thread = None
        self._tid = 0

    def _run(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        hmod = kernel32.GetModuleHandleW(None)
        kh = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kproc, hmod, 0)
        mh = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mproc, hmod, 0)
        if not kh or not mh:
            log.error("Could not install hooks (error %d)", ctypes.get_last_error())
        self._kh, self._mh = kh, mh
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(kh)
        user32.UnhookWindowsHookEx(mh)

    def _mods(self) -> tuple[bool, bool, bool, bool]:
        d = self._down
        return bool(d & _SHIFT), bool(d & _CTRL), bool(d & _ALT), bool(d & _WIN)

    def _keyboard_proc(self, code: int, wparam: int, lparam: int) -> int:
        swallow = False
        if code == 0:
            self.last_event_tick = kernel32.GetTickCount()
            try:
                kb = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if kb.dwExtraInfo != MARKER:
                    vk = kb.vkCode
                    if wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        shift, ctrl, alt, win = self._mods()
                        caps = bool(user32.GetKeyState(VK_CAPITAL) & 1)
                        self._down.add(vk)
                        swallow = self.on_key(classify(vk, shift, caps, ctrl, alt, win))
                    elif wparam in (WM_KEYUP, WM_SYSKEYUP):
                        self._down.discard(vk)
            except Exception:  # never let an error break the user's keyboard
                log.exception("keyboard hook error")
                swallow = False
        if swallow:
            return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _mouse_proc(self, code: int, wparam: int, lparam: int) -> int:
        if code == 0:
            self.last_event_tick = kernel32.GetTickCount()
        if code == 0 and wparam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
            try:
                ms = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if ms.dwExtraInfo != MARKER:
                    self.on_click(ms.pt.x, ms.pt.y)
            except Exception:
                log.exception("mouse hook error")
        return user32.CallNextHookEx(None, code, wparam, lparam)
