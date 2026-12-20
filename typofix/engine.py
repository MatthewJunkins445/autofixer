"""Decides whether a finished word is a typo, and what it should be.

Pure Python: no Windows calls, so it can be unit-tested on its own.
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Protocol

LETTERS = "abcdefghijklmnopqrstuvwxyz"

SWAP_BONUS = 1.0        # two neighbouring letters swapped: the classic typo
ADJACENT_BONUS = 0.4    # substituted a key next to the right one
USER_WEIGHT = 0.5       # how much your own usage tips close calls
MARGIN = 1.0            # best must beat runner-up by this (log10 => ~10x)
PAIR_WINS_AT = 2        # a typo->fix you've accepted this often is applied directly
FIRST_LETTER_PENALTY = 0.5  # people rarely mistype the first letter
SPLIT_BONUS = 0.5       # "alot" -> "a lot": a missing space
SPLIT_MIN_FREQ = 10_000 # both halves of a split must be common words
MIN_FREQ = 50           # words below this count are treated as unknown
DIST2_MIN_LEN, DIST2_MAX_LEN = 5, 12

_QWERTY_ROWS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]

# Missing-apostrophe forms. Left out on purpose because they're real words:
# its, lets, well, were, wed, ill, id, shell, hell, whys, whens.
CONTRACTIONS = {
    "i": "I", "im": "I'm", "ive": "I've", "i'm": "I'm", "i've": "I've", "i'll": "I'll", "i'd": "I'd",
    "dont": "don't", "doesnt": "doesn't", "didnt": "didn't", "cant": "can't", "wont": "won't",
    "isnt": "isn't", "arent": "aren't", "wasnt": "wasn't", "werent": "weren't",
    "hasnt": "hasn't", "havent": "haven't", "hadnt": "hadn't",
    "wouldnt": "wouldn't", "couldnt": "couldn't", "shouldnt": "shouldn't",
    "mustnt": "mustn't", "neednt": "needn't", "aint": "ain't",
    "youre": "you're", "youve": "you've", "youll": "you'll", "youd": "you'd",
    "theyre": "they're", "theyve": "they've", "theyll": "they'll", "theyd": "they'd",
    "weve": "we've", "shes": "she's", "hes": "he's", "whos": "who's",
    "thats": "that's", "whats": "what's", "theres": "there's", "heres": "here's",
    "wheres": "where's", "hows": "how's", "itll": "it'll", "thatll": "that'll",
    "wouldve": "would've", "couldve": "could've", "shouldve": "should've", "yall": "y'all",
}


def _build_adjacency() -> dict[str, set[str]]:
    pos = {c: (r, i) for r, row in enumerate(_QWERTY_ROWS) for i, c in enumerate(row)}
    adj: dict[str, set[str]] = {c: set() for c in pos}
    for a, (ra, ia) in pos.items():
        for b, (rb, ib) in pos.items():
            # rows are staggered by about half a key
            if a != b and abs(ra - rb) <= 1 and abs((ia + ra * 0.5) - (ib + rb * 0.5)) <= 1.0:
                adj[a].add(b)
    return adj


ADJACENT = _build_adjacency()


class LearnedLike(Protocol):
    def is_known_to_user(self, word: str) -> bool: ...
    def user_count(self, word: str) -> int: ...
    def pair_strength(self, typo: str, fix: str) -> int: ...
    def is_never(self, typo: str) -> bool: ...


def load_default_freq() -> dict[str, int]:
    from spellchecker import SpellChecker

    from typofix.vocab import EXTRA_COUNT, EXTRA_WORDS

    freq = dict(SpellChecker(distance=1).word_frequency.dictionary)
    for w in EXTRA_WORDS:
        freq[w] = max(freq.get(w, 0), EXTRA_COUNT)
    return freq


def _edits1(word: str) -> dict[str, float]:
    """All strings one edit away, mapped to the edit's bonus."""
    out: dict[str, float] = {}
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]

    def put(cand: str, bonus: float) -> None:
        if cand not in out or bonus > out[cand]:
            out[cand] = bonus

    for a, b in splits:
        first = -FIRST_LETTER_PENALTY if not a else 0.0
        if b:
            put(a + b[1:], first)  # delete
            for c in LETTERS:  # substitute
                if c != b[0]:
                    adj = ADJACENT_BONUS if c in ADJACENT.get(b[0], ()) else 0.0
                    put(a + c + b[1:], adj + first)
        if len(b) > 1 and b[0] != b[1]:  # swap
            put(a + b[1] + b[0] + b[2:], SWAP_BONUS)
        for c in LETTERS:  # insert
            put(a + c + b, first)
    out.pop(word, None)
    return out


class Engine:
    def __init__(self, freq: dict[str, int], learned: LearnedLike, fix_contractions: bool = True) -> None:
        self.freq = freq
        self.learned = learned
        self.fix_contractions = fix_contractions

    def _is_known(self, w: str) -> bool:
        return self.freq.get(w, 0) >= MIN_FREQ or self.learned.is_known_to_user(w)

    def suggest(self, word: str) -> str | None:
        if not word or not all(c.isalpha() or c == "'" for c in word):
            return None
        if word.islower():
            style = "lower"
        elif word[0].isupper() and (len(word) == 1 or word[1:].islower()):
            style = "title"
        else:
            return None  # ALL CAPS, iPhone, etc.
        w = word.lower()
        if self.learned.is_never(w):
            return None
        if w in CONTRACTIONS:
            if not self.fix_contractions:
                return None  # never "fix" dont into done
            fixed = CONTRACTIONS[w]
            if style == "title":
                fixed = fixed[0].upper() + fixed[1:]
            return fixed if fixed != word else None
        if len(word) < 3 or self._is_known(w) or "'" in w:
            return None
        best = self._best(w)
        if best is None:
            return None
        best = " ".join("I" if part == "i" else part for part in best.split(" "))  # "ilike" -> "I like"
        return best[0].upper() + best[1:] if style == "title" else best

    def _splits(self, w: str) -> dict[str, float]:
        out = {}
        for i in range(1, len(w)):
            a, b = w[:i], w[i:]
            if len(a) == 1 and a not in ("a", "i"):
                continue
            if len(b) == 1 and b not in ("a", "i"):
                continue
            if self.freq.get(a, 0) >= SPLIT_MIN_FREQ and self.freq.get(b, 0) >= SPLIT_MIN_FREQ:
                out[f"{a} {b}"] = SPLIT_BONUS
        return out

    def _score_freq(self, cand: str) -> int:
        if " " in cand:
            return min(self.freq.get(p, 0) for p in cand.split(" "))
        return self.freq.get(cand, 0)

    def _best(self, w: str) -> str | None:
        learned = self.learned.strongest_fix(w)
        if learned is not None and learned[1] >= PAIR_WINS_AT:
            return learned[0]
        e1 = _edits1(w)
        cands = {c: b for c, b in e1.items() if self._is_known(c)}
        if len(w) <= 3:
            # Short words are often slang or abbreviations (lol, btw, jwt):
            # only fix two swapped letters, like teh -> the.
            cands = {c: b for c, b in cands.items() if b >= SWAP_BONUS}
        else:
            cands.update(self._splits(w))
        if not cands and DIST2_MIN_LEN <= len(w) <= DIST2_MAX_LEN:
            for mid, b1 in e1.items():
                for c, b2 in _edits1_cached(mid).items():
                    if c != w and self._is_known(c):
                        cands[c] = max(cands.get(c, 0.0), (b1 + b2) / 2)
        if not cands:
            return None

        scored: list[tuple[float, str]] = []
        for c, bonus in cands.items():
            base = math.log10(max(self._score_freq(c), 1))
            user = USER_WEIGHT * math.log10(self.learned.user_count(c) + 1)
            scored.append((base + user + bonus, c))
        scored.sort(reverse=True)
        if len(scored) > 1 and scored[0][0] - scored[1][0] < MARGIN:
            return None
        best = scored[0][1]
        if self.learned.pair_strength(w, best) <= -2:
            return None  # you've undone this exact fix more often than you kept it
        return best


@lru_cache(maxsize=4096)
def _edits1_cached(word: str) -> dict[str, float]:
    return _edits1(word)
