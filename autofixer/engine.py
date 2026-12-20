"""Decides whether a finished word is a typo, and what it should be.

Pure Python: no Windows calls, so it can be unit-tested on its own.
"""
from __future__ import annotations

import math
import threading
from typing import Protocol

LETTERS = "abcdefghijklmnopqrstuvwxyz"

SWAP_BONUS = 1.0        # two neighbouring letters swapped: the classic typo
ADJACENT_BONUS = 0.4    # substituted a key next to the right one
USER_WEIGHT = 0.5       # how much your own usage tips close calls
MARGIN = 1.0            # best must beat runner-up by this (log10 => ~10x)
PAIR_WINS_AT = 2        # a typo->fix you've accepted this often is applied directly
FIRST_LETTER_PENALTY = 0.5  # people rarely mistype the first letter
FIRST_LETTER_FAR_PENALTY = 1.5  # ...and when they do, it's a neighbouring key (qhen -> when, not then)
SPLIT_BONUS = 0.5       # "alot" -> "a lot": a missing space
SPLIT_MIN_FREQ = 10_000 # both halves of a split must be common words
MIN_FREQ = 50           # words below this count are treated as unknown
SHORT_SWAP_MIN_FREQ = 200_000  # a 3-letter word is only fixed into a very common word (teh -> the)
TWO_LETTER_MIN_FREQ = 1_000_000  # a 2-letter word is only swapped into a top word (fo -> of)
COMMON_FREQ = 1_000_000  # a slip into a word this common...
CLOSE_MARGIN = 0.3       # ...only needs to be ~2x likelier than the runner-up (yoi -> you)
DIST2_PENALTY = 2.0     # two edits away must be ~100x more common to beat one edit away
DIST2_TARGET_MIN_FREQ = 1000  # only common words are worth jumping two edits for
DIST2_IF_BEST_BELOW = 20_000  # look two edits away only if the best one-edit match is rarer (acutaly)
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

    from autofixer.vocab import EXTRA_COUNT, EXTRA_WORDS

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
                    if c in ADJACENT.get(b[0], ()):
                        put(a + c + b[1:], ADJACENT_BONUS + first)
                    else:
                        put(a + c + b[1:], -FIRST_LETTER_FAR_PENALTY if not a else 0.0)
        if len(b) > 1 and b[0] != b[1]:  # swap
            put(a + b[1] + b[0] + b[2:], SWAP_BONUS)
        for c in LETTERS:  # insert
            put(a + c + b, first)
    out.pop(word, None)
    return out


def _slips(word: str) -> set[str]:
    """Strings one finger-slip away: two neighbours swapped, or a key next to the right one."""
    out = set()
    for i in range(len(word)):
        for c in ADJACENT.get(word[i], ()):
            out.add(word[:i] + c + word[i + 1:])
        if i + 1 < len(word) and word[i] != word[i + 1]:
            out.add(word[:i] + word[i + 1] + word[i] + word[i + 2:])
    out.discard(word)
    return out


def _deletes(word: str, depth: int = 2) -> set[str]:
    out, frontier = {word}, {word}
    for _ in range(depth):
        frontier = {s[:i] + s[i + 1:] for s in frontier for i in range(len(s))}
        out |= frontier
    return out


def _osa_distance(a: str, b: str, limit: int = 2) -> int:
    """Edit distance counting a swap of neighbours as one edit; stops early past `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def _has_swap(typo: str, word: str) -> bool:
    """Is one of the (two) edits from typo to word a swap of neighbours? (bceuase, acutaly)"""
    for i in range(len(typo) - 1):
        if typo[i] != typo[i + 1]:
            swapped = typo[:i] + typo[i + 1] + typo[i] + typo[i + 2:]
            if _osa_distance(swapped, word, 1) <= 1:
                return True
    return False


# The two-edit index (common words keyed by every way of deleting up to two
# letters) takes ~1.5 s and ~75 MB to build, so it's built once per dictionary.
_INDEXES: dict[int, dict[str, list[str]]] = {}
_INDEX_LOCK = threading.Lock()


def _build_index(freq: dict[str, int]) -> dict[str, list[str]]:
    with _INDEX_LOCK:
        idx = _INDEXES.get(id(freq))
        if idx is None:
            idx = {}
            for w, c in freq.items():
                if c >= DIST2_TARGET_MIN_FREQ and w.isalpha():
                    for d in _deletes(w):
                        idx.setdefault(d, []).append(w)
            _INDEXES[id(freq)] = idx
        return idx


_CONTRACTION_FORMS = {v.lower() for v in CONTRACTIONS.values()}


class Engine:
    def __init__(
        self,
        freq: dict[str, int],
        learned: LearnedLike,
        fix_contractions: bool = True,
        background_index: bool = False,
    ) -> None:
        self.freq = freq
        self.learned = learned
        self.fix_contractions = fix_contractions
        self._index: dict[str, list[str]] | None = _INDEXES.get(id(freq))
        if self._index is None:
            if background_index:
                # Until it's built, two-edit fixes are skipped rather than guessed.
                threading.Thread(target=self._load_index, name="autofixer-index", daemon=True).start()
            else:
                self._load_index()

    def is_plausible_correction(self, typo: str, fix: str) -> bool:
        """Was changing `typo` into `fix` by hand fixing a typo (worth learning)?

        Not if typo was already a real word (you changed your mind), if the
        result isn't a word, or if the two are too different.
        """
        t, f = typo.lower(), fix.lower()
        if len(t) < 3 or t == f or " " in t or " " in f:
            return False
        if not all(c.isalpha() or c == "'" for c in t + f):
            return False
        if self._is_known(t):
            return False
        if not (self._is_known(f) or f in _CONTRACTION_FORMS):
            return False
        return _osa_distance(t, f, 3) <= 3

    def _load_index(self) -> None:
        self._index = _build_index(self.freq)

    def _two_edits_away(self, w: str) -> list[str]:
        idx = self._index
        if idx is None:
            return []
        seen: set[str] = set()
        out = []
        for d in _deletes(w):
            for c in idx.get(d, ()):
                if c not in seen:
                    seen.add(c)
                    if c != w and _osa_distance(w, c) == 2:
                        out.append(c)
        return out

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
        if len(word) < 2 or self._is_known(w) or "'" in w:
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
        if len(w) == 2:
            # Only two swapped letters into a top word: fo -> of, ym -> my.
            cands = {
                c: b for c, b in cands.items()
                if b >= SWAP_BONUS and self.freq.get(c, 0) >= TWO_LETTER_MIN_FREQ
            }
        elif len(w) == 3:
            # Short words are often slang or abbreviations (lol, btw, app): only
            # fix a finger slip into a very common word, like teh -> the, thw -> the.
            slips = _slips(w)
            cands = {
                c: b for c, b in cands.items()
                if c in slips and self.freq.get(c, 0) >= SHORT_SWAP_MIN_FREQ
            }
        else:
            cands.update(self._splits(w))
        best1 = max((self._score_freq(c) for c in cands), default=0)
        if DIST2_MIN_LEN <= len(w) <= DIST2_MAX_LEN and best1 < DIST2_IF_BEST_BELOW:
            # Also look two edits away, so a common word (actually) can beat a
            # rare one that happens to be one edit away (acutely).
            penalty = DIST2_PENALTY if cands else 0.0
            for c in self._two_edits_away(w):
                if c not in cands:
                    cands[c] = (SWAP_BONUS / 2 if _has_swap(w, c) else 0.0) - penalty
        if not cands:
            return None

        scored: list[tuple[float, str]] = []
        for c, bonus in cands.items():
            base = math.log10(max(self._score_freq(c), 1))
            user = USER_WEIGHT * math.log10(self.learned.user_count(c) + 1)
            scored.append((base + user + bonus, c))
        scored.sort(reverse=True)
        best = scored[0][1]
        if len(scored) > 1:
            lead = scored[0][0] - scored[1][0]
            close_ok = best in _slips(w) and self.freq.get(best, 0) >= COMMON_FREQ
            if lead < (CLOSE_MARGIN if close_ok else MARGIN):
                return None
        if self.learned.pair_strength(w, best) <= -2:
            return None  # you've undone this exact fix more often than you kept it
        return best
