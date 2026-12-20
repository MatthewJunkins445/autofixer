"""Small popup near the text cursor: "bceuase -> because  [Undo]".

It never takes focus from the app you're typing in (WS_EX_NOACTIVATE), so
clicking Undo leaves your cursor where it was.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
from ctypes import wintypes
from typing import Callable

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x8, 0x80, 0x08000000
HWND_TOPMOST = wintypes.HWND(-1)
SWP_NOSIZE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x10, 0x40
SW_HIDE = 0

BG, FG, MUTED, ACCENT = "#1f2328", "#f0f3f6", "#9aa4af", "#58a6ff"
FONT = ("Segoe UI", 10)


class Popup:
    def __init__(self, root: tk.Tk, seconds: float = 4.0):
        self.root = root
        self.seconds = seconds
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.configure(bg=BG, padx=10, pady=6)
        self.win.attributes("-alpha", 0.96)
        self.text = tk.Label(self.win, bg=BG, fg=FG, font=FONT)
        self.text.pack(side="left")
        self.undo = tk.Label(self.win, text="Undo", bg=BG, fg=ACCENT, font=FONT + ("underline",), cursor="hand2", padx=8)
        self.undo.pack(side="left")
        self.undo.bind("<Button-1>", self._clicked)
        for w in (self.win, self.text, self.undo):
            w.bind("<Enter>", self._hover_in)
            w.bind("<Leave>", self._hover_out)
        self._on_undo: Callable[[], None] | None = None
        self._hide_job: str | None = None
        self._hovering = False
        self.rect: tuple[int, int, int, int] | None = None  # visible screen rect, read by the mouse hook

        self.win.update_idletasks()
        self.hwnd = int(self.win.wm_frame(), 16)
        ex = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        user32.ShowWindow(self.hwnd, SW_HIDE)

    def contains(self, x: int, y: int) -> bool:
        r = self.rect
        return bool(r) and r[0] <= x <= r[2] and r[1] <= y <= r[3]

    def show_fix(self, typed: str, shown: str, x: int, y: int, on_undo: Callable[[], None]) -> None:
        self.text.configure(text=f"{typed}  →  {shown}", fg=FG)
        self.undo.pack(side="left")
        self._on_undo = on_undo
        self._place(x, y)

    def show_message(self, message: str, x: int, y: int) -> None:
        self.text.configure(text=message, fg=MUTED)
        self.undo.pack_forget()
        self._on_undo = None
        self._place(x, y)

    def hide(self) -> None:
        self.rect = None
        user32.ShowWindow(self.hwnd, SW_HIDE)

    def _place(self, x: int, y: int) -> None:
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = max(0, min(x, sw - w - 4))
        y = y + 6 if y + 6 + h < sh else y - h - 30
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)
        self.rect = (x, y, x + w, y + h)
        self._schedule_hide()

    def _schedule_hide(self) -> None:
        if self._hide_job:
            self.root.after_cancel(self._hide_job)
        self._hide_job = self.root.after(int(self.seconds * 1000), self._maybe_hide)

    def _maybe_hide(self) -> None:
        self._hide_job = None
        if self._hovering:
            self._schedule_hide()
        else:
            self.hide()

    def _hover_in(self, _e) -> None:
        self._hovering = True

    def _hover_out(self, _e) -> None:
        self._hovering = False

    def _clicked(self, _e) -> str:
        cb = self._on_undo
        self.hide()
        if cb:
            cb()
        return "break"
