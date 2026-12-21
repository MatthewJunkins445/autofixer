"""A blue highlight that flashes over a word AutoFixer just corrected, then fades.

The window never takes focus and clicks pass straight through it, so it can't
get in the way of your typing or your mouse.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from typing import Callable

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = 0x8, 0x20, 0x80
WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80000, 0x08000000
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x10, 0x40
LWA_ALPHA = 0x2
SW_HIDE = 0

COLOR = "#2f81f7"
PEAK = 0.45      # how strong the blue is at first (0..1)
HOLD_MS = 180    # stays at full strength this long...
FADE_MS = 450    # ...then fades out over this long
STEP_MS = 30
PAD = 2          # pixels of blue around the word
ESTIMATE_FONT = "Segoe UI"  # the usual Windows UI font, for guessing word widths
FONT_PER_LINE = 0.72  # a caret is a line tall; the font's pixel size is about this much of it


def alpha_at(ms: int) -> float:
    """How opaque the flash is `ms` after it appears."""
    if ms <= HOLD_MS:
        return PEAK
    return max(0.0, PEAK * (1 - (ms - HOLD_MS) / FADE_MS))


def estimate_rect(
    caret: tuple[int, int, int, int] | None,
    word: str,
    after: str,
    measure: Callable[[str, int], float],
) -> tuple[int, int, int, int] | None:
    """Guess where `word` is when the app doesn't expose its text: it ends `after`
    (what was typed since) to the left of the caret. measure(text, line_height) -> pixels."""
    if caret is None:
        return None
    left, top, _, bottom = caret
    height = bottom - top
    if height <= 0:
        return None
    right = left - measure(after, height)
    return round(right - measure(word, height)), top, round(right), bottom


class Flash:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.configure(bg=COLOR)
        self.win.update_idletasks()
        self.hwnd = int(self.win.wm_frame(), 16)
        ex = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(
            self.hwnd, GWL_EXSTYLE,
            ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
        )
        user32.ShowWindow(self.hwnd, SW_HIDE)
        self._job: str | None = None
        self._ms = 0
        self._fonts: dict[int, tkfont.Font] = {}

    def measure(self, text: str, line_height: int) -> int:
        """Width of `text` in a typical UI font sized for a line this tall. UI thread only."""
        px = max(6, round(line_height * FONT_PER_LINE))
        font = self._fonts.get(px)
        if font is None:
            font = self._fonts[px] = tkfont.Font(root=self.root, family=ESTIMATE_FONT, size=-px)
        return font.measure(text)

    def show(self, rect: tuple[int, int, int, int]) -> None:
        """Flash over (left, top, right, bottom), in screen pixels."""
        left, top, right, bottom = rect
        if right <= left or bottom <= top:
            return
        if self._job:
            self.root.after_cancel(self._job)
        self._ms = 0
        self._set_alpha(PEAK)
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, left - PAD, top - PAD,
                            right - left + 2 * PAD, bottom - top + 2 * PAD,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW)
        self._job = self.root.after(STEP_MS, self._tick)

    def hide(self) -> None:
        if self._job:
            self.root.after_cancel(self._job)
            self._job = None
        user32.ShowWindow(self.hwnd, SW_HIDE)

    def _tick(self) -> None:
        self._ms += STEP_MS
        a = alpha_at(self._ms)
        if a <= 0:
            self._job = None
            user32.ShowWindow(self.hwnd, SW_HIDE)
            return
        self._set_alpha(a)
        self._job = self.root.after(STEP_MS, self._tick)

    def _set_alpha(self, a: float) -> None:
        user32.SetLayeredWindowAttributes(self.hwnd, 0, int(a * 255), LWA_ALPHA)
