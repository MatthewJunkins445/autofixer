"""Undo an older fix by editing the focused text field through UI Automation.

Used when you've kept typing after a fix, so Backspace can't reach it.
Works in apps that expose their text (Notepad, Word, most browsers); returns
False elsewhere.
"""
from __future__ import annotations

import logging
import re
import time

from autofixer.keyboard import send_text

log = logging.getLogger(__name__)

MAX_TRIES = 30  # occurrences to look through, nearest the cursor first


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch in "'_"


def undo_in_focused(typed: str, shown: str) -> bool:
    """Replace the nearest whole-word `shown` before the cursor with `typed`."""
    try:
        import uiautomation as auto
    except Exception:
        auto = None
    if auto is not None:
        with auto.UIAutomationInitializerInThread():
            try:
                if _undo(auto, typed, shown):
                    return True
            except Exception:
                log.info("UIA undo failed", exc_info=True)
    try:
        return _undo_win32_edit(typed, shown)
    except Exception:
        log.info("Win32 edit undo failed", exc_info=True)
        return False


def _last_whole_word(text: str, word: str) -> int:
    pattern = rf"(?<![\w']){re.escape(word)}(?![\w'])"
    matches = list(re.finditer(pattern, text))
    return matches[-1].start() if matches else -1


def _undo_win32_edit(typed: str, shown: str) -> bool:
    """Fallback for classic Win32 Edit controls, which have no UIA TextPattern."""
    import ctypes
    from ctypes import wintypes

    from autofixer import apps

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
    ]

    def send(hwnd, msg, wp=0, lp=0) -> int | None:
        res = ctypes.c_size_t()
        if not user32.SendMessageTimeoutW(hwnd, msg, wp, lp, 0x2, 500, ctypes.byref(res)):  # SMTO_ABORTIFHUNG
            return None
        return res.value

    WM_GETTEXT, WM_GETTEXTLENGTH, EM_GETSEL, EM_SETSEL = 0x0D, 0x0E, 0xB0, 0xB1
    hwnd = apps.focused_hwnd()
    if not hwnd or apps.class_name(hwnd).lower() != "edit":
        return False
    length = send(hwnd, WM_GETTEXTLENGTH)
    if length is None or length > 60000:
        return False
    buf = ctypes.create_unicode_buffer(length + 1)
    if send(hwnd, WM_GETTEXT, length + 1, ctypes.addressof(buf)) is None:
        return False
    text = buf.value
    sel = send(hwnd, EM_GETSEL)
    if sel is None:
        return False
    caret = (sel >> 16) & 0xFFFF
    start = _last_whole_word(text[:caret], shown)
    if start < 0:
        return False
    send(hwnd, EM_SETSEL, start, start + len(shown))
    time.sleep(0.03)
    send_text(typed)
    time.sleep(0.08)
    new_caret = caret + len(typed) - len(shown)
    send(hwnd, EM_SETSEL, new_caret, new_caret)
    return True


def _undo(auto, typed: str, shown: str) -> bool:
    Start, End = auto.TextPatternRangeEndpoint.Start, auto.TextPatternRangeEndpoint.End
    Char = auto.TextUnit.Character
    ctrl = auto.GetFocusedControl()
    if ctrl is None:
        return False
    tp = ctrl.GetPattern(auto.PatternId.TextPattern)
    if tp is None:
        return False
    doc = tp.DocumentRange
    sel = tp.GetSelection()
    if not sel:
        return False
    caret = sel[0]

    search = doc.Clone()
    search.MoveEndpointByRange(End, caret, Start, waitTime=0)
    found = None
    for _ in range(MAX_TRIES):
        r = search.FindText(shown, True, False)
        if r is None:
            break
        before = r.Clone()
        before.MoveEndpointByRange(End, r, Start, waitTime=0)
        before.MoveEndpointByUnit(Start, Char, -1, waitTime=0)
        after = r.Clone()
        after.MoveEndpointByRange(Start, r, End, waitTime=0)
        after.MoveEndpointByUnit(End, Char, 1, waitTime=0)
        b, a = before.GetText(1), after.GetText(1)
        if not (b and _is_word_char(b[-1])) and not (a and _is_word_char(a[0])):
            found = r
            break
        search.MoveEndpointByRange(End, r, Start, waitTime=0)
    if found is None:
        return False

    # Remember how far the cursor was past the word, to put it back afterwards.
    gap = found.Clone()
    gap.MoveEndpointByRange(Start, found, End, waitTime=0)
    gap.MoveEndpointByRange(End, caret, Start, waitTime=0)
    gap_text = gap.GetText(-1)
    tail = doc.Clone()
    tail.MoveEndpointByRange(Start, caret, Start, waitTime=0)
    at_end = tail.GetText(1) == ""

    found.Select(waitTime=0)
    time.sleep(0.03)
    send_text(typed)
    time.sleep(0.08)

    # Put the cursor back.
    doc = tp.DocumentRange
    if at_end:
        c = doc.Clone()
        c.MoveEndpointByRange(Start, doc, End, waitTime=0)
        c.Select(waitTime=0)
    elif gap_text and "\r" not in gap_text and "\n" not in gap_text:
        sel = tp.GetSelection()
        if sel:
            c = sel[0].Clone()
            c.MoveEndpointByRange(Start, c, End, waitTime=0)
            c.Move(Char, len(gap_text), waitTime=0)
            c.Select(waitTime=0)
    return True
