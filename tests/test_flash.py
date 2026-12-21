from autofixer.flash import FADE_MS, HOLD_MS, PEAK, alpha_at, estimate_rect
from autofixer.uia_undo import union_rect


def ten_px(text, line_height):  # every character 10px wide
    return 10 * len(text)


def test_flash_holds_then_fades_out():
    assert alpha_at(0) == PEAK
    assert alpha_at(HOLD_MS) == PEAK
    assert 0 < alpha_at(HOLD_MS + FADE_MS // 2) < PEAK
    assert alpha_at(HOLD_MS + FADE_MS) == 0
    assert alpha_at(HOLD_MS + FADE_MS + 500) == 0


def test_estimate_from_caret_just_past_the_word():
    # caret at x=300, one space typed after "because"
    assert estimate_rect((300, 100, 301, 120), "because", " ", ten_px) == (220, 100, 290, 120)


def test_estimate_accounts_for_letters_typed_since():
    assert estimate_rect((300, 100, 301, 120), "the", " ca", ten_px) == (240, 100, 270, 120)


def test_estimate_uses_real_letter_widths():
    narrow = lambda text, h: sum(4 if c in "ilt" else 10 for c in text)
    assert estimate_rect((300, 100, 301, 120), "lit", "", narrow) == (288, 100, 300, 120)


def test_estimate_needs_a_caret():
    assert estimate_rect(None, "word", " ", ten_px) is None
    assert estimate_rect((300, 100, 301, 100), "word", " ", ten_px) is None  # zero height


def test_union_of_word_rects():
    assert union_rect([(10, 5, 50, 25), (0, 30, 20, 50)]) == (0, 5, 50, 50)
    assert union_rect([(10, 5, 10, 25)]) is None  # empty (off screen)
    assert union_rect([]) is None
