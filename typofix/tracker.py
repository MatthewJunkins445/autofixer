"""Keeps track of the word being typed and decides what to send back.

Pure: gets classified key events, returns Edits for the keyboard layer to send.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

# After these endings focus has often moved to another field (Tab) or the text
# was submitted (Enter), so the next word is treated as "first in the field".
_FIELD_ENDINGS = ("\n", "\t")


@dataclass(frozen=True)
class Fix:
    original: str
    fixed: str
    ending: str
    lead: str = ""
    trail: str = ""

    @property
    def typed(self) -> str:
        return self.lead + self.original + self.trail

    @property
    def shown(self) -> str:
        return self.lead + self.fixed + self.trail


@dataclass(frozen=True)
class Edit:
    """Press Backspace `delete` times, then type `text`."""

    delete: int
    text: str


class Tracker:
    def __init__(self, decide: Callable[[str], str | None], on_word: Callable[[str], None] = lambda w: None):
        self.decide = decide
        self.on_word = on_word
        self.buf: list[str] = []
        self.poisoned = False
        self.last_fix: Fix | None = None
        self.fresh = False  # True right after a fix, until any other key
        self.since_reset = 0  # words finished since focus/cursor last changed

    def on_char(self, c: str) -> None:
        self.fresh = False
        self.buf.append(c)

    def on_poison(self) -> None:
        self.fresh = False
        self.poisoned = True

    def on_reset(self) -> None:
        self.fresh = False
        self.buf.clear()
        self.poisoned = False
        self.since_reset = 0

    def on_backspace(self) -> tuple[Edit, Fix] | None:
        if self.fresh and not self.buf:
            return self.revert_last()
        self.fresh = False
        if self.buf:
            self.buf.pop()
        else:
            self.poisoned = True  # deleting into the previous word: contents unknown
        return None

    def revert_last(self) -> tuple[Edit, Fix] | None:
        fix = self.last_fix
        if not self.fresh or fix is None:
            return None
        self.fresh = False
        self.buf.clear()
        self.poisoned = False
        return Edit(len(fix.shown) + len(fix.ending), fix.typed + fix.ending), fix

    def on_boundary(self, ending: str) -> tuple[Edit, Fix] | None:
        word = "".join(self.buf)
        poisoned = self.poisoned
        self.buf.clear()
        self.poisoned = False
        self.fresh = False
        if not word:
            return None
        first_in_field = self.since_reset == 0
        self.since_reset = 0 if ending in _FIELD_ENDINGS else self.since_reset + 1
        if poisoned:
            return None
        if first_in_field and ending in _FIELD_ENDINGS:
            return None  # likely a username, password or one-word entry

        core = word.strip("'")
        if not core:
            return None
        lead = word[: len(word) - len(word.lstrip("'"))]
        trail = word[len(word.rstrip("'")):]

        fixed = self.decide(core)
        if fixed is None or fixed == core:
            self.on_word(core)
            return None
        fix = Fix(core, fixed, ending, lead, trail)
        self.last_fix = fix
        self.fresh = True
        self.on_word(fixed)
        return Edit(len(word), fix.shown + ending), fix
