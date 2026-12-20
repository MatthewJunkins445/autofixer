import pytest

from autofixer.keys import Backspace, Boundary, Char, Hotkey, Ignore, Poison, Reset, classify


def k(vk, shift=False, caps=False, ctrl=False, alt=False, win=False):
    return classify(vk, shift, caps, ctrl, alt, win)


def test_letters_and_case():
    assert k(ord("A")) == Char("a")
    assert k(ord("A"), shift=True) == Char("A")
    assert k(ord("A"), caps=True) == Char("A")
    assert k(ord("A"), shift=True, caps=True) == Char("a")


def test_apostrophe_is_part_of_word_but_quote_ends_it():
    assert k(0xDE) == Char("'")
    assert k(0xDE, shift=True) == Boundary('"')


@pytest.mark.parametrize(
    "vk, shift, ending",
    [
        (0x20, False, " "),
        (0x0D, False, "\n"),
        (0x09, False, "\t"),
        (0xBE, False, "."),
        (0xBC, False, ","),
        (0xBA, False, ";"),
        (0xBA, True, ":"),
        (ord("1"), True, "!"),
        (0xBF, True, "?"),
        (0xBD, False, "-"),
        (ord("9"), True, "("),
        (ord("0"), True, ")"),
    ],
)
def test_boundaries(vk, shift, ending):
    assert k(vk, shift=shift) == Boundary(ending)


@pytest.mark.parametrize("vk, shift", [(ord("5"), False), (0xBD, True), (0x61, False), (0xBB, False)])
def test_poison(vk, shift):
    assert k(vk, shift=shift) == Poison()


def test_comment_characters_are_reported():
    assert k(ord("3"), shift=True) == Poison("#")
    assert k(0xBF) == Poison("/")


def test_backspace():
    assert k(0x08) == Backspace()


@pytest.mark.parametrize("vk", [0x25, 0x26, 0x27, 0x28, 0x24, 0x23, 0x2E, 0x1B, 0x21, 0x22, 0x70])
def test_navigation_resets(vk):
    assert k(vk) == Reset()


def test_ctrl_combos_reset_and_shift_tab_resets():
    assert k(ord("V"), ctrl=True) == Reset()
    assert k(0x08, ctrl=True) == Reset()
    assert k(0x09, shift=True) == Reset()
    assert k(ord("A"), win=True) == Reset()


def test_hotkeys():
    assert k(ord("P"), ctrl=True, alt=True) == Hotkey("pause")
    assert k(ord("Z"), alt=True) == Hotkey("undo")
    assert k(ord("Z"), ctrl=True, alt=True) == Reset()  # old undo hotkey: now just a combo
    assert k(ord("Z"), alt=True, shift=True) == Reset()


@pytest.mark.parametrize("vk", [0x10, 0xA0, 0xA1, 0x11, 0xA2, 0x12, 0xA4, 0x14, 0x5B, 0x90])
def test_modifiers_ignored(vk):
    assert k(vk) == Ignore()
