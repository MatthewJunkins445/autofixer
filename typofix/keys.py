"""Turns a Windows virtual-key press into what it means for word tracking.

US keyboard layout. Pure: no Windows calls.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Char:
    c: str


@dataclass(frozen=True)
class Boundary:
    ending: str


@dataclass(frozen=True)
class Backspace:
    pass


@dataclass(frozen=True)
class Poison:
    """A character that makes the current word not-a-word (digit, symbol).

    `c` is set for the characters code mode cares about: "#" and "/".
    """

    c: str = ""


@dataclass(frozen=True)
class Reset:
    """The cursor may have moved or the context changed."""


@dataclass(frozen=True)
class Hotkey:
    name: str


@dataclass(frozen=True)
class Ignore:
    pass


KeyKind = Char | Boundary | Backspace | Poison | Reset | Hotkey | Ignore

VK_BACK, VK_TAB, VK_RETURN, VK_SPACE = 0x08, 0x09, 0x0D, 0x20

_MODIFIERS = {0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C, 0x90, 0x91, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}
_MEDIA = set(range(0xAD, 0xB8))  # volume, media keys

# (unshifted, shifted) -> what it is. "b:" boundary, "c:" char, "p" poison
_OEM = {
    0xBA: ("b:;", "b::"),
    0xBC: ("b:,", "p"),
    0xBD: ("b:-", "p"),
    0xBE: ("b:.", "p"),
    0xBF: ("p:/", "b:?"),
    0xDE: ("c:'", 'b:"'),
}
_SHIFTED_DIGITS = {ord("1"): "!", ord("9"): "(", ord("0"): ")"}


def classify(vk: int, shift: bool, caps: bool, ctrl: bool, alt: bool, win: bool) -> KeyKind:
    if vk in _MODIFIERS or vk in _MEDIA:
        return Ignore()
    if ctrl and alt and not win and not shift and vk == ord("P"):
        return Hotkey("pause")  # Ctrl+Alt+P
    if alt and not ctrl and not win and not shift and vk == ord("Z"):
        return Hotkey("undo")  # Alt+Z
    if ctrl or alt or win:
        return Reset()
    if 0x41 <= vk <= 0x5A:
        c = chr(vk).lower()
        return Char(c.upper() if shift != caps else c)
    if vk == VK_BACK:
        return Backspace()
    if vk == VK_SPACE:
        return Boundary(" ")
    if vk == VK_RETURN:
        return Boundary("\n")
    if vk == VK_TAB:
        return Reset() if shift else Boundary("\t")
    if 0x30 <= vk <= 0x39:
        if shift and vk in _SHIFTED_DIGITS:
            return Boundary(_SHIFTED_DIGITS[vk])
        if shift and vk == ord("3"):
            return Poison("#")
        return Poison()
    if vk in _OEM:
        spec = _OEM[vk][1 if shift else 0]
        if spec.startswith("b:"):
            return Boundary(spec[2:])
        if spec.startswith("c:"):
            return Char(spec[2:])
        return Poison(spec[2:])
    if vk in (0xBB, 0xC0, 0xDB, 0xDC, 0xDD, 0xE2) or 0x60 <= vk <= 0x6F:
        return Poison()  # = ` [ ] \ and numpad
    return Reset()  # arrows, Home/End, Delete, Esc, F-keys, anything unknown
