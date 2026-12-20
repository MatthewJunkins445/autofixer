"""Keeps track of the word being typed and decides what to send back.

Pure: gets classified key events, returns Edits for the keyboard layer to send.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

# After these endings focus has often moved to another field (Tab) or the text
# was submitted (Enter), so the next word is treated as "first in the field".
_FIELD_ENDINGS = ("\n", "\t")

_SENTENCE_END = (".", "!", "?")
_CLOSERS = ('"', ")")  # may follow the end of a sentence: hi." Then
# A period after these doesn't end a sentence. Single letters (e.g., i.e.) too.
ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "eg", "ie", "inc", "ltd",
    "co", "no", "approx", "dept", "fig", "est", "jan", "feb", "mar", "apr", "jun", "jul",
    "aug", "sep", "sept", "oct", "nov", "dec", "mon", "tue", "tues", "wed", "thu", "thurs", "fri",
}


@dataclass(frozen=True)
class Fix:
    original: str
    fixed: str
    ending: str
    lead: str = ""
    trail: str = ""

    @property
    def spelling_changed(self) -> bool:
        """False when only the first letter was capitalized."""
        return self.original.lower() != self.fixed.lower()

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


POISON = "\0"  # stands in for a digit or symbol in the buffer, so lengths match the screen


class Tracker:
    def __init__(
        self,
        decide: Callable[[str], str | None],
        on_word: Callable[[str], None] = lambda w: None,
        on_correction: Callable[[str, str], None] = lambda typo, fix: None,
    ):
        self.decide = decide
        self.on_word = on_word
        self.on_correction = on_correction  # you fixed a finished word by hand: (what you typed, what it became)
        self.buf: list[str] = []
        self.poisoned = False  # the word's start isn't known (backspaced past what we tracked)
        self.last_fix: Fix | None = None
        self.fresh = False  # True right after a fix, until any other key
        self.since_reset = 0  # words finished since focus/cursor last changed
        # The previous word as it's shown on screen, what was typed after it
        # (space, punctuation) and what you originally typed, so backspacing
        # into it picks it up again.
        self._prev: tuple[str, str, str] | None = None
        self._editing: str | None = None  # you backspaced into a word you'd typed as this
        self.capitalize_sentences = True
        self._sentence_ended = False  # last word ended with . ! ? (waiting for a space)
        self._sentence_start = False  # the next word starts a sentence
        self._auto_capped = False  # we typed the word's first letter as a capital
        self._cap_declined = False  # you backspaced that capital: leave this word lowercase
        # Code mode (editors): only words in a # or // comment are corrected.
        self.code_mode = False
        self._line_known = False  # typed this line since a newline, no cursor jumps
        self._in_comment = False
        self._after_space = False  # last thing typed was whitespace or a line start
        self._slash_pending = False  # a "/" that could start "//"
        self._tight = False  # last boundary was . ( - : with no space after it

    def on_char(self, c: str) -> str | None:
        """Track a letter. Returns a replacement to type instead (a sentence's first capital)."""
        self.fresh = False
        self._after_space = self._slash_pending = False
        if (
            self.capitalize_sentences
            and self._sentence_start
            and not self.code_mode
            and not self.buf
            and not self.poisoned
            and not self._cap_declined
            and c.islower()
        ):
            self.buf.append(c.upper())
            self._auto_capped = True
            return c.upper()
        self.buf.append(c)
        return None

    def on_poison(self, c: str = "") -> None:
        self.fresh = False
        self.buf.append(POISON)
        if self._line_known and not self._in_comment:
            if (c == "#" and self._after_space) or (c == "/" and self._slash_pending):
                self._in_comment = True
        self._slash_pending = c == "/" and self._after_space
        self._after_space = False

    def on_reset(self) -> None:
        self.fresh = False
        self.buf.clear()
        self.poisoned = False
        self._prev = None
        self._editing = None
        self.since_reset = 0
        self._sentence_ended = self._sentence_start = False
        self._auto_capped = self._cap_declined = False
        self._line_known = self._in_comment = False
        self._after_space = self._slash_pending = self._tight = False

    def on_backspace(self) -> tuple[Edit, Fix] | None:
        if self.fresh and not self.buf:
            return self.revert_last()
        self.fresh = False
        if self.buf:
            self.buf.pop()
            if not self.buf and self._auto_capped:
                self._auto_capped = False
                self._cap_declined = True  # you deleted our capital: don't do it again here
        elif self._prev is not None:
            word, tail, typed = self._prev
            tail = tail[:-1]
            if tail:
                self._prev = (word, tail, typed)
            else:  # back at the end of the previous word
                self._prev = None
                self.buf = list(word)
                self.poisoned = False
                self._editing = typed
                self._sentence_ended = self._sentence_start = False
        else:
            self.poisoned = True  # deleting into text we never saw: contents unknown
            self._editing = None
        return None

    def revert_last(self) -> tuple[Edit, Fix] | None:
        fix = self.last_fix
        if not self.fresh or fix is None:
            return None
        self.fresh = False
        self.buf.clear()
        self.poisoned = False
        self._prev = (fix.typed, fix.ending, fix.original)
        return Edit(len(fix.shown) + len(fix.ending), fix.typed + fix.ending), fix

    def _update_sentence(self, core: str, ending: str) -> None:
        if core:
            self._sentence_start = False
            self._sentence_ended = (
                ending in _SENTENCE_END and len(core) > 1 and core.lower() not in ABBREVIATIONS
            )
        elif ending in (" ", "\n"):
            if self._sentence_ended:
                self._sentence_start = True
        elif ending in _CLOSERS or ending in "!?":
            pass  # hi." Then / what?! No
        else:
            self._sentence_ended = self._sentence_start = False  # "..." or other punctuation

    def _update_code_line(self, ending: str) -> None:
        if ending == "\n":
            self._line_known = True
            self._in_comment = False
        self._after_space = ending in (" ", "\t", "\n")
        self._slash_pending = False
        self._tight = ending in (".", "(", "-", ":")

    def _remember(self, shown: str, ending: str, unknown_start: bool, typed: str) -> None:
        # "a lot" shows as two words; only the last one can be backspaced into.
        last = shown.rsplit(" ", 1)[-1]
        if last != shown:
            typed = last
        self._prev = None if unknown_start or not last else (last, ending, typed)

    def on_boundary(self, ending: str) -> tuple[Edit, Fix] | None:
        word = "".join(self.buf)
        unknown_start = self.poisoned
        poisoned = unknown_start or POISON in word
        declined = self._cap_declined
        editing, self._editing = self._editing, None
        starts_sentence = self._sentence_start and not self.code_mode and not declined
        in_comment = self._in_comment
        after_tight = self._tight
        self._update_code_line(ending)
        self.buf.clear()
        self.poisoned = False
        self.fresh = False
        self._auto_capped = self._cap_declined = False
        core = word.strip("'")
        self._update_sentence(core, ending)
        if not word:
            if self._prev is not None:
                self._prev = (self._prev[0], self._prev[1] + ending, self._prev[2])
            return None
        self._remember(word, ending, unknown_start, core)
        first_in_field = self.since_reset == 0
        self.since_reset = 0 if ending in _FIELD_ENDINGS else self.since_reset + 1
        if poisoned or not core:
            return None
        if self.code_mode:
            if not in_comment or after_tight or ending == "(":
                return None  # code, or foo.bar / bar() inside a comment
        elif first_in_field and ending in _FIELD_ENDINGS:
            return None  # likely a username, password or one-word entry

        lead = word[: len(word) - len(word.lstrip("'"))]
        trail = word[len(word.rstrip("'")):]

        fixed = self.decide(core) or core
        if (
            self.capitalize_sentences
            and starts_sentence
            and core.islower()
            and fixed[0].islower()
        ):
            fixed = fixed[0].upper() + fixed[1:]
        if editing is not None and fixed.lower() != editing.lower():
            self.on_correction(editing, fixed)
        if fixed == core:
            self.on_word(core)
            return None
        fix = Fix(core, fixed, ending, lead, trail)
        self.last_fix = fix
        self.fresh = True
        self._remember(fix.shown, ending, unknown_start, core)
        self.on_word(fixed)
        return Edit(len(word), fix.shown + ending), fix
