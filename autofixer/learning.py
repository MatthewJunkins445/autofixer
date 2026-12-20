"""What AutoFixer has learned about how you type.

Only word counts, typo->fix pair strengths and a never-fix list are kept.
No sentences, no keystroke log.
"""
from __future__ import annotations

import json
from pathlib import Path

KNOWN_AFTER = 3   # uses before an unknown word counts as yours
NEVER_AFTER = 2   # undos of the same typo before it's never fixed again


def _pair_key(typo: str, fix: str) -> str:
    return f"{typo.lower()}>{fix.lower()}"


class Learned:
    def __init__(self) -> None:
        self.words: dict[str, int] = {}
        self.pairs: dict[str, int] = {}
        self.undos: dict[str, int] = {}
        self.never: set[str] = set()

    # vocabulary -----------------------------------------------------------
    def record_word(self, word: str) -> None:
        w = word.lower()
        self.words[w] = self.words.get(w, 0) + 1

    def user_count(self, word: str) -> int:
        return self.words.get(word.lower(), 0)

    def add_word(self, word: str) -> None:
        """Add a word to your dictionary straight away."""
        w = word.lower()
        self.words[w] = max(self.words.get(w, 0), KNOWN_AFTER)

    def is_known_to_user(self, word: str) -> bool:
        return self.user_count(word) >= KNOWN_AFTER

    # fixes ----------------------------------------------------------------
    def record_fix(self, typo: str, fix: str) -> None:
        k = _pair_key(typo, fix)
        self.pairs[k] = self.pairs.get(k, 0) + 1

    def record_correction(self, typo: str, fix: str) -> None:
        """You changed `typo` into `fix` by hand: learn it, and count it against
        any other fix AutoFixer made for the same typo."""
        t, f = typo.lower(), fix.lower()
        prefix = t + ">"
        for k, v in list(self.pairs.items()):
            if k.startswith(prefix) and k != prefix + f and v > 0:
                self.pairs[k] = v - 1
        self.record_fix(t, f)

    def record_undo(self, typo: str, fix: str) -> bool:
        """Weaken the pair (cancel the +1 and penalise). True if typo is now never-fix."""
        k = _pair_key(typo, fix)
        self.pairs[k] = self.pairs.get(k, 0) - 2
        t = typo.lower()
        self.undos[t] = self.undos.get(t, 0) + 1
        if self.undos[t] >= NEVER_AFTER and t not in self.never:
            self.never.add(t)
            return True
        return False

    def pair_strength(self, typo: str, fix: str) -> int:
        return self.pairs.get(_pair_key(typo, fix), 0)

    def strongest_fix(self, typo: str) -> tuple[str, int] | None:
        """The fix you've accepted most often for this typo, if any."""
        prefix = typo.lower() + ">"
        best = None
        for k, v in self.pairs.items():
            if k.startswith(prefix) and v > 0 and (best is None or v > best[1]):
                best = (k[len(prefix):], v)
        return best

    def never_fix(self, typo: str) -> None:
        self.never.add(typo.lower())

    def is_never(self, typo: str) -> bool:
        return typo.lower() in self.never

    # persistence ------------------------------------------------------------
    def to_json(self) -> dict:
        return {
            "version": 1,
            "words": self.words,
            "pairs": self.pairs,
            "undos": self.undos,
            "never": sorted(self.never),
        }

    @classmethod
    def from_json(cls, data: dict) -> "Learned":
        l = cls()
        l.words = {str(k): int(v) for k, v in data.get("words", {}).items()}
        l.pairs = {str(k): int(v) for k, v in data.get("pairs", {}).items()}
        l.undos = {str(k): int(v) for k, v in data.get("undos", {}).items()}
        l.never = {str(w) for w in data.get("never", [])}
        return l

    def save(self, path: Path) -> None:
        from autofixer.settings import write_file_safely

        write_file_safely(path, json.dumps(self.to_json()))

    @classmethod
    def load(cls, path: Path) -> "Learned":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return cls()
            return cls.from_json(data)
        except (OSError, ValueError, TypeError, AttributeError):
            return cls()
