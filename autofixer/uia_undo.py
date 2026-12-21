"""Find a word in the focused text field, to undo a fix or to flash it.

Uses UI Automation in apps that expose their text (Notepad, Word, most
browsers) and window messages in classic Win32 text boxes. Undo returns
False elsewhere; word_rect falls back to an estimate from the text cursor.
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


def word_rect(shown: str) -> tuple[int, int, int, int] | None:
    """Screen rect (left, top, right, bottom) of the nearest whole-word `shown` before the
    cursor, when the app exposes its text; otherwise None."""
    try:
        import uiautomation as auto
    except Exception:
        auto = None
    if auto is not None:
        with auto.UIAutomationInitializerInThread():
            try:
                rect = _rect_uia(auto, shown)
                if rect:
                    return rect
            except Exception:
                log.info("UIA word rect failed", exc_info=True)
    try:
        return _rect_win32_edit(shown)
    except Exception:
        log.info("Win32 edit word rect failed", exc_info=True)
        return None


def union_rect(rects) -> tuple[int, int, int, int] | None:
    rects = [r for r in rects if r[2] > r[0] and r[3] > r[1]]
    if not rects:
        return None
    return (min(r[0] for r in rects), min(r[1] for r in rects),
            max(r[2] for r in rects), max(r[3] for r in rects))


def _last_whole_word(text: str, word: str) -> int:
    pattern = rf"(?<![\w']){re.escape(word)}(?![\w'])"
    matches = list(re.finditer(pattern, text))
    return matches[-1].start() if matches else -1


def _win32_edit_find(shown: str):
    """For classic Win32 Edit controls (no UIA TextPattern): (hwnd, send, caret, start) or None."""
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

    WM_GETTEXT, WM_GETTEXTLENGTH, EM_GETSEL = 0x0D, 0x0E, 0xB0
    hwnd = apps.focused_hwnd()
    if not hwnd or apps.class_name(hwnd).lower() != "edit":
        return None
    length = send(hwnd, WM_GETTEXTLENGTH)
    if length is None or length > 60000:
        return None
    buf = ctypes.create_unicode_buffer(length + 1)
    if send(hwnd, WM_GETTEXT, length + 1, ctypes.addressof(buf)) is None:
        return None
    sel = send(hwnd, EM_GETSEL)
    if sel is None:
        return None
    caret = (sel >> 16) & 0xFFFF
    start = _last_whole_word(buf.value[:caret], shown)
    if start < 0:
        return None
    return hwnd, send, caret, start


def _undo_win32_edit(typed: str, shown: str) -> bool:
    found = _win32_edit_find(shown)
    if found is None:
        return False
    hwnd, send, caret, start = found
    EM_SETSEL = 0xB1
    send(hwnd, EM_SETSEL, start, start + len(shown))
    time.sleep(0.03)
    send_text(typed)
    time.sleep(0.08)
    new_caret = caret + len(typed) - len(shown)
    send(hwnd, EM_SETSEL, new_caret, new_caret)
    return True


def _rect_win32_edit(shown: str) -> tuple[int, int, int, int] | None:
    import ctypes

    from autofixer import apps

    found = _win32_edit_find(shown)
    if found is None:
        return None
    hwnd, send, caret, start = found
    EM_POSFROMCHAR = 0xD6

    def pos(i: int) -> tuple[int, int] | None:
        res = send(hwnd, EM_POSFROMCHAR, i)
        if res is None or res & 0xFFFFFFFF == 0xFFFFFFFF:
            return None
        return ctypes.c_short(res & 0xFFFF).value, ctypes.c_short((res >> 16) & 0xFFFF).value

    first, last = pos(start), pos(start + len(shown) - 1)
    if first is None or last is None or first[1] != last[1]:
        return None  # wrapped across lines: skip rather than draw a wrong box
    after = pos(start + len(shown))
    if after is not None and after[1] == first[1]:
        right = after[0]
    else:  # the word ends the text: add an average letter's width
        right = last[0] + (last[0] - first[0]) // max(len(shown) - 1, 1)
    height = apps.caret_client_height() or 16
    top_left = apps.client_to_screen(hwnd, first[0], first[1])
    bottom_right = apps.client_to_screen(hwnd, right, first[1] + height)
    if top_left is None or bottom_right is None:
        return None
    return top_left + bottom_right


def _uia_find(auto, shown: str):
    """(text pattern, document range, caret range, found range) or None."""
    Start, End = auto.TextPatternRangeEndpoint.Start, auto.TextPatternRangeEndpoint.End
    Char = auto.TextUnit.Character
    ctrl = auto.GetFocusedControl()
    if ctrl is None:
        return None
    tp = ctrl.GetPattern(auto.PatternId.TextPattern)
    if tp is None:
        return None
    doc = tp.DocumentRange
    sel = tp.GetSelection()
    if not sel:
        return None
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
        return None
    return tp, doc, caret, found


def _rect_uia(auto, shown: str) -> tuple[int, int, int, int] | None:
    hit = _uia_find(auto, shown)
    if hit is None:
        return None
    rects = hit[3].GetBoundingRectangles()
    return union_rect([(r.left, r.top, r.right, r.bottom) for r in rects])


def _undo(auto, typed: str, shown: str) -> bool:
    Start, End = auto.TextPatternRangeEndpoint.Start, auto.TextPatternRangeEndpoint.End
    Char = auto.TextUnit.Character
    hit = _uia_find(auto, shown)
    if hit is None:
        return False
    tp, doc, caret, found = hit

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
