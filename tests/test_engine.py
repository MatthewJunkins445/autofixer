import time

import pytest

from autofixer.engine import Engine, load_default_freq
from autofixer.learning import Learned


@pytest.fixture(scope="module")
def freq():
    return load_default_freq()


@pytest.fixture
def engine(freq):
    return Engine(freq, Learned())


@pytest.mark.parametrize(
    "typo, fix",
    [
        ("bceuase", "because"),
        ("becuase", "because"),
        ("teh", "the"),
        ("Teh", "The"),
        ("recieve", "receive"),
        ("adn", "and"),
        ("definately", "definitely"),
        ("taht", "that"),
        ("tommorow", "tomorrow"),
        ("thier", "their"),
        ("alot", "a lot"),
        ("jsut", "just"),
        ("seperate", "separate"),
        ("knwon", "known"),
    ],
)
def test_fixes_clear_typos(engine, typo, fix):
    assert engine.suggest(typo) == fix


@pytest.mark.parametrize("word", ["the", "because", "TEH", "iPhone", "x2", "ok", "dnt'x", "a", "hi", "OK", "wierd"])  # wierd: weird vs wired is a genuine tie
def test_leaves_alone(engine, word):
    assert engine.suggest(word) is None


@pytest.mark.parametrize("word", ["form", "quiet", "loose", "there", "their", "lose"])
def test_real_words_never_changed(engine, word):
    assert engine.suggest(word) is None


def test_learned_vocabulary_not_touched(freq):
    l = Learned()
    e = Engine(freq, l)
    assert e.suggest("thier") == "their"
    for _ in range(3):
        l.record_word("thier")  # e.g. a name or handle the user really types
    assert e.suggest("thier") is None


def test_never_fix_respected(freq):
    l = Learned()
    e = Engine(freq, l)
    assert e.suggest("teh") == "the"
    l.never_fix("teh")
    assert e.suggest("teh") is None


def test_undone_pair_not_suggested(freq):
    l = Learned()
    e = Engine(freq, l)
    l.record_fix("teh", "the")
    l.record_undo("teh", "the")
    assert e.suggest("teh") == "the"  # one undo: still fixed (spec: two undos to stop)
    l.record_fix("teh", "the")
    l.record_undo("teh", "the")
    assert e.suggest("teh") is None


def test_accepted_pair_wins_close_call(freq):
    l = Learned()
    e = Engine(freq, l)
    # "thsi" -> "this" normally; teach it something else to prove pairs win
    l.record_fix("thsi", "thus")
    l.record_fix("thsi", "thus")
    assert e.suggest("thsi") == "thus"


def test_lookup_is_fast(engine):
    words = ["acommodate", "definately", "bceuase", "zzzzzzzzzzzz", "abcdefghijk"]
    t = time.perf_counter()
    for w in words:
        engine.suggest(w)
    per_word = (time.perf_counter() - t) / len(words)
    assert per_word < 0.1


def test_last_whole_word():
    from autofixer.uia_undo import _last_whole_word

    assert _last_whole_word("and band and. sand", "and") == 9
    assert _last_whole_word("android", "and") == -1
    assert _last_whole_word("a lot of a lot", "a lot") == 9


@pytest.mark.parametrize(
    "typed, fixed",
    [
        ("dont", "don't"),
        ("Dont", "Don't"),
        ("cant", "can't"),
        ("youre", "you're"),
        ("im", "I'm"),
        ("Im", "I'm"),
        ("ive", "I've"),
        ("i", "I"),
        ("i'm", "I'm"),
        ("theyre", "they're"),
        ("wouldnt", "wouldn't"),
    ],
)
def test_contractions(engine, typed, fixed):
    assert engine.suggest(typed) == fixed


@pytest.mark.parametrize("word", ["its", "lets", "well", "were", "wed", "ill", "id", "shell", "I", "I'm", "DONT"])
def test_contraction_lookalikes_left_alone(engine, word):
    assert engine.suggest(word) is None


def test_contractions_can_be_turned_off(freq):
    e = Engine(freq, Learned(), fix_contractions=False)
    assert e.suggest("dont") is None
    assert e.suggest("i") is None


def test_contraction_respects_never_fix(freq):
    l = Learned()
    l.never_fix("hes")
    assert Engine(freq, l).suggest("hes") is None


@pytest.mark.parametrize(
    "word", ["lol", "btw", "wifi", "json", "async", "oauth", "jwt", "regex", "ollama", "figma", "lmao", "kubectl", "bae", "idek", "ddos"]
)
def test_slang_and_tech_words_left_alone(engine, word):
    assert engine.suggest(word) is None


@pytest.mark.parametrize("typo, fix", [("teh", "the"), ("adn", "and"), ("hte", "the"), ("nad", "and")])
def test_three_letter_swaps_still_fixed(engine, typo, fix):
    assert engine.suggest(typo) == fix


@pytest.mark.parametrize("word", ["lok", "jsk", "gor"])
def test_three_letter_non_slips_left_alone(engine, word):
    assert engine.suggest(word) is None


@pytest.mark.parametrize("typo, fix", [("thw", "the"), ("yoi", "you"), ("rhe", "the")])
def test_three_letter_neighbour_key_slips_fixed(engine, typo, fix):
    assert engine.suggest(typo) == fix


@pytest.mark.parametrize("typo, fix", [("fo", "of"), ("ym", "my"), ("eb", "be")])
def test_two_letter_swaps_fixed(engine, typo, fix):
    assert engine.suggest(typo) == fix


@pytest.mark.parametrize("word", ["og", "ew", "rn", "ty", "np", "zq", "xj"])
def test_two_letter_slang_and_junk_left_alone(engine, word):
    assert engine.suggest(word) is None


@pytest.mark.parametrize("typo, fix", [("qhen", "when"), ("qould", "would")])
def test_wrong_first_letter_is_a_neighbouring_key(engine, typo, fix):
    # qhen is one letter from both "when" and "then", but q sits next to w
    assert engine.suggest(typo) == fix


@pytest.mark.parametrize("word", ["alt", "app", "apps", "itt", "bne", "ctrl"])
def test_short_words_not_swapped_into_rare_words(engine, word):
    # a swap must not turn these into rare words (alt -> lat, app -> pap, ...)
    assert engine.suggest(word) is None


def test_two_edit_common_word_beats_one_edit_rare_word(engine):
    # acutaly is 1 edit from "acutely" (rare) and 2 from "actually" (common)
    assert engine.suggest("acutaly") == "actually"


def test_osa_distance():
    from autofixer.engine import _osa_distance

    assert _osa_distance("teh", "the") == 1
    assert _osa_distance("bceuase", "because") == 2
    assert _osa_distance("acutaly", "actually") == 2
    assert _osa_distance("abc", "xyzw") == 3


def test_background_index_skips_two_edit_fixes_until_ready(freq):
    from autofixer import engine as eng

    e = eng.Engine(freq, Learned())
    e._index = None  # as if still building
    assert e.suggest("teh") == "the"  # one edit: still works
    assert e.suggest("bceuase") is None  # two edits: skipped, not guessed


def test_common_one_edit_fix_not_blocked_by_two_edit_words(freq):
    # Typing "the" a lot must not make "thier" a tie between "their" and "the".
    l = Learned()
    for _ in range(6):
        l.record_word("the")
    assert Engine(freq, l).suggest("Thier") == "Their"


@pytest.mark.parametrize(
    "typo, fix",
    [("becuz", "because"), ("Becuz", "Because"), ("thnx", "thanks"), ("wnated", "wanted"), ("dont", "don't")],
)
def test_plausible_hand_corrections(engine, typo, fix):
    assert engine.is_plausible_correction(typo, fix)


@pytest.mark.parametrize(
    "typo, fix",
    [
        ("cat", "dog"),  # both real words: you changed your mind, not a typo
        ("becuz", "becuz"),  # no change
        ("becuz", "xylophone"),  # too different
        ("qwrtz", "zzqqx"),  # the "fix" isn't a word either
        ("ab", "an"),  # too short to learn
    ],
)
def test_implausible_hand_corrections(engine, typo, fix):
    assert not engine.is_plausible_correction(typo, fix)


def test_hand_correction_learned_after_two_times(freq):
    l = Learned()
    e = Engine(freq, l)
    assert e.suggest("becuz") != "because"  # too far for the built-in rules
    l.record_fix("becuz", "because")
    assert e.suggest("becuz") != "because"  # once could be a one-off
    l.record_fix("becuz", "because")
    assert e.suggest("becuz") == "because"
    assert e.suggest("Becuz") == "Because"
