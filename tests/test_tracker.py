from autofixer.tracker import Edit, Fix, Tracker

FIXES = {"teh": "the", "bceuase": "because", "Teh": "The", "pasword": "password"}


def make():
    words = []
    t = Tracker(lambda w: FIXES.get(w), words.append)
    t.on_boundary(" ")  # some text was typed before: not right after a reset
    t.since_reset = 1
    return t, words


def type_word(t, word):
    for c in word:
        t.on_char(c)


def test_fix_emits_edit():
    t, words = make()
    type_word(t, "bceuase")
    edit, fix = t.on_boundary(" ")
    assert edit == Edit(7, "because ")
    assert fix == Fix("bceuase", "because", " ")
    assert words == ["because"]


def test_no_fix_records_word():
    t, words = make()
    type_word(t, "hello")
    assert t.on_boundary(".") is None
    assert words == ["hello"]


def test_backspace_right_after_fix_is_a_normal_backspace():
    t, _ = make()
    type_word(t, "teh")
    t.on_boundary(",")  # shown as "the,"
    assert t.on_backspace() is None  # deletes the comma, nothing undone
    assert t.fresh is False
    type_word(t, "n")  # "then"
    assert t.on_boundary(" ") is None


def test_typing_after_fix_still_leaves_backspace_alone():
    t, _ = make()
    type_word(t, "teh")
    t.on_boundary(" ")
    t.on_char("a")
    assert t.on_backspace() is None


def test_revert_last_only_when_fresh():
    t, _ = make()
    type_word(t, "teh")
    t.on_boundary(" ")
    assert t.revert_last() == (Edit(4, "teh "), Fix("teh", "the", " "))
    assert t.revert_last() is None


def test_reset_clears_current_word():
    t, words = make()
    type_word(t, "xx")
    t.on_reset()
    type_word(t, "teh")
    # first word after a reset ended by space is still fixed
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "the ")


def test_backspace_into_previous_word_tracks_whole_word():
    t, words = make()
    type_word(t, "hello")
    t.on_boundary(" ")
    t.on_backspace()  # deletes the space
    t.on_backspace()  # deletes "o": the word on screen is now "hell"
    type_word(t, "teh")
    assert t.on_boundary(" ") is None  # "hellteh" is what's on screen: no bogus fix of "teh"
    assert words == ["hello", "hellteh"]


def test_backspace_within_word_edits_buffer():
    t, _ = make()
    type_word(t, "tehx")
    t.on_backspace()
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "the ")


def test_wrapping_apostrophes_kept():
    t, _ = make()
    type_word(t, "'teh'")
    edit, fix = t.on_boundary(" ")
    assert edit == Edit(5, "'the' ")
    assert fix == Fix("teh", "the", " ", "'", "'")


def test_digit_poisons_word():
    t, words = make()
    type_word(t, "te")
    t.on_poison()
    type_word(t, "h")
    assert t.on_boundary(" ") is None
    assert words == []


def test_first_word_after_reset_ended_by_enter_or_tab_is_not_fixed():
    for ending in ("\n", "\t"):
        t, words = make()
        t.on_reset()
        type_word(t, "pasword")
        assert t.on_boundary(ending) is None
        assert words == []  # not learned either: could be a username or password


def test_word_after_tab_counts_as_first_word():
    t, words = make()
    type_word(t, "teh")
    t.on_boundary(" ")
    type_word(t, "jonh")
    t.on_boundary("\t")  # moves to the next field
    type_word(t, "pasword")
    assert t.on_boundary("\n") is None


def test_second_word_ended_by_enter_is_fixed():
    t, _ = make()
    t.on_reset()
    type_word(t, "ok")
    t.on_boundary(" ")
    type_word(t, "teh")
    edit, _ = t.on_boundary("\n")
    assert edit == Edit(3, "the\n")


def test_empty_boundary_does_nothing():
    t, _ = make()
    assert t.on_boundary(" ") is None


# --- sentence capitalization -------------------------------------------------


def make_cap():
    t, words = make()
    t.capitalize_sentences = True
    return t, words


def test_capitalizes_after_period_space():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    assert t.on_char("t") == "T"
    type_word(t, "hanks")
    assert t.on_boundary(" ") is None  # capitalized as you typed it


def test_capitalizes_and_fixes_spelling_together():
    t, _ = make_cap()
    type_word(t, "done")
    t.on_boundary("!")
    t.on_boundary(" ")
    type_word(t, "teh")
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "The ")


def test_capitalizes_after_question_mark_and_newline():
    t, _ = make_cap()
    type_word(t, "why")
    t.on_boundary("?")
    t.on_boundary("\n")
    assert t.on_char("b") == "B"


def test_no_capital_mid_sentence_or_without_space():
    t, _ = make_cap()
    type_word(t, "hello")
    t.on_boundary(" ")
    type_word(t, "world")
    assert t.on_boundary(" ") is None
    type_word(t, "example")
    t.on_boundary(".")
    type_word(t, "com")  # no space after the dot: a URL or file name
    assert t.on_boundary(" ") is None


def test_no_capital_after_abbreviation_or_ellipsis():
    t, _ = make_cap()
    for abbr in ("e", "g"):
        type_word(t, abbr)
        t.on_boundary(".")
    t.on_boundary(" ")
    type_word(t, "this")
    assert t.on_boundary(" ") is None
    type_word(t, "etc")
    t.on_boundary(".")
    t.on_boundary(" ")
    type_word(t, "and")
    assert t.on_boundary(" ") is None
    type_word(t, "wait")
    t.on_boundary(".")
    t.on_boundary(".")
    t.on_boundary(".")
    t.on_boundary(" ")
    type_word(t, "what")
    assert t.on_boundary(" ") is None


def test_no_capital_after_reset_or_when_off():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    t.on_reset()  # cursor moved: we don't know where we are
    type_word(t, "thanks")
    assert t.on_boundary(" ") is None
    t2, _ = make()
    t2.capitalize_sentences = False
    type_word(t2, "ok")
    t2.on_boundary(".")
    t2.on_boundary(" ")
    type_word(t2, "thanks")
    assert t2.on_boundary(" ") is None


def test_mixed_case_word_not_capitalized():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    type_word(t, "iPhone")
    assert t.on_boundary(" ") is None


def test_capital_at_word_end_when_not_done_while_typing():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    t._sentence_start = False  # e.g. first letter typed before we knew
    type_word(t, "thanks")
    t._sentence_start = True
    edit, fix = t.on_boundary(" ")
    assert edit == Edit(6, "Thanks ")
    assert fix.spelling_changed is False
    edit, _ = t.revert_last()  # and undo puts it back
    assert edit == Edit(7, "thanks ")


def test_closing_quote_keeps_sentence_end():
    t, _ = make_cap()
    type_word(t, "hi")
    t.on_boundary(".")
    t.on_boundary('"')
    t.on_boundary(" ")
    assert t.on_char("t") == "T"


# --- code mode -----------------------------------------------------------------


def make_code():
    t, words = make()
    t.code_mode = True
    t.on_reset()
    t.on_boundary("\n")  # a fresh line: we know where we are
    return t, words


def test_code_mode_ignores_code():
    t, words = make_code()
    type_word(t, "x")
    t.on_boundary(" ")
    t.on_poison()  # "="
    t.on_boundary(" ")
    type_word(t, "teh")
    assert t.on_boundary("\n") is None
    assert words == []  # identifiers aren't learned


def test_code_mode_fixes_hash_comment():
    t, words = make_code()
    t.on_poison("#")
    t.on_boundary(" ")
    type_word(t, "fix")
    t.on_boundary(" ")
    type_word(t, "teh")
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "the ")


def test_code_mode_fixes_slash_comment_after_code():
    t, _ = make_code()
    type_word(t, "foo")
    t.on_boundary("(")
    t.on_boundary(")")
    t.on_boundary(";")
    t.on_boundary(" ")
    t.on_poison("/")
    t.on_poison("/")
    t.on_boundary(" ")
    type_word(t, "teh")
    edit, _ = t.on_boundary("\n")  # single word then Enter is fine inside a comment
    assert edit == Edit(3, "the\n")


def test_code_mode_comment_ends_at_newline():
    t, _ = make_code()
    t.on_poison("#")
    t.on_boundary(" ")
    type_word(t, "ok")
    t.on_boundary("\n")
    type_word(t, "teh")
    assert t.on_boundary(" ") is None


def test_code_mode_url_is_not_a_comment():
    t, _ = make_code()
    type_word(t, "http")
    t.on_boundary(":")
    t.on_poison("/")
    t.on_poison("/")
    type_word(t, "exmaple")
    assert t.on_boundary(".") is None


def test_code_mode_hash_inside_word_is_not_a_comment():
    t, _ = make_code()
    t.on_boundary('"')
    t.on_poison("#")
    type_word(t, "fff")
    t.on_boundary('"')
    t.on_boundary(" ")
    type_word(t, "teh")
    assert t.on_boundary(" ") is None


def test_code_mode_unknown_line_after_reset():
    t, _ = make_code()
    t.on_reset()  # clicked somewhere: might be inside a comment or not
    t.on_poison("#")
    t.on_boundary(" ")
    type_word(t, "teh")
    assert t.on_boundary(" ") is None


def test_code_mode_skips_attribute_and_call_words_in_comments():
    t, _ = make_code()
    t.on_poison("#")
    t.on_boundary(" ")
    type_word(t, "see")
    t.on_boundary(" ")
    type_word(t, "foo")
    t.on_boundary(".")
    type_word(t, "teh")  # foo.teh: an attribute
    assert t.on_boundary(" ") is None
    type_word(t, "teh")
    assert t.on_boundary("(") is None  # teh(): a call


def test_code_mode_no_capitals_in_comments():
    t, _ = make_code()
    t.capitalize_sentences = True
    t.on_poison("#")
    t.on_boundary(" ")
    type_word(t, "done")
    t.on_boundary(".")
    t.on_boundary(" ")
    type_word(t, "next")
    assert t.on_boundary(" ") is None


# --- backspacing into the previous word -----------------------------------------


def test_backspace_into_previous_word_restores_it():
    t, words = make()
    type_word(t, "the")
    t.on_boundary(" ")
    t.on_backspace()  # removes the space: now at the end of "the"
    t.on_backspace()  # removes "e"
    t.on_backspace()  # removes "h"
    type_word(t, "eh")  # "teh"
    edit, fix = t.on_boundary(" ")
    assert edit == Edit(3, "the ")
    assert fix.original == "teh"


def test_backspace_into_previous_word_after_punctuation():
    t, _ = make()
    type_word(t, "ok")
    t.on_boundary(" ")
    type_word(t, "thx")
    t.on_boundary(".")
    t.on_boundary(" ")
    for _ in range(3):  # " ", ".", "x"
        t.on_backspace()
    type_word(t, "e")  # "the"... typed as "teh" below
    t.on_backspace()
    t.on_backspace()
    type_word(t, "eh")
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "the ")


def test_backspace_into_fixed_word_uses_the_fixed_text():
    t, _ = make()
    type_word(t, "teh")
    t.on_boundary(" ")  # shown as "the "
    t.on_char("x")
    t.on_backspace()  # removes x
    t.on_backspace()  # removes the space: back at the end of "the"
    type_word(t, "y")  # "they"
    assert t.on_boundary(" ") is None  # "they" is a word: nothing to fix, nothing broken


def test_backspacing_away_a_digit_makes_word_fixable_again():
    t, _ = make()
    type_word(t, "te")
    t.on_poison()  # "te3"
    t.on_boundary(" ")
    t.on_backspace()  # space
    t.on_backspace()  # the "3"
    type_word(t, "h")  # "teh"
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "the ")  # the digit is gone, so the word is plain letters again


def test_backspace_two_words_back_is_unknown():
    t, words = make()
    type_word(t, "one")
    t.on_boundary(" ")
    type_word(t, "two")
    t.on_boundary(" ")
    for _ in range(5):  # " ", "o", "w", "t", " "  -> now inside "one": not tracked
        t.on_backspace()
    t.on_backspace()
    type_word(t, "teh")
    assert t.on_boundary(" ") is None


# --- capital letter as soon as you type it ------------------------------------


def test_first_letter_of_sentence_capitalized_immediately():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    assert t.on_char("t") == "T"  # the keyboard layer types "T" instead of "t"
    assert t.on_char("h") is None
    type_word(t, "anks")
    assert t.on_boundary(" ") is None  # already "Thanks": nothing left to fix


def test_immediate_capital_combines_with_spelling_fix():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    assert t.on_char("t") == "T"
    type_word(t, "eh")
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(3, "The ")


def test_backspacing_the_capital_keeps_lowercase():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    assert t.on_char("t") == "T"
    t.on_backspace()  # you didn't want it
    assert t.on_char("t") is None
    type_word(t, "hanks")
    assert t.on_boundary(" ") is None  # stays "thanks"


def test_no_immediate_capital_mid_sentence_or_in_code_mode():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(" ")
    assert t.on_char("t") is None
    t2, _ = make_code()
    t2.capitalize_sentences = True
    t2.on_poison("#")
    t2.on_boundary(" ")
    type_word(t2, "done")
    t2.on_boundary(".")
    t2.on_boundary(" ")
    assert t2.on_char("n") is None


# --- noticing corrections you make by hand --------------------------------------------


def make_learning():
    corrections = []
    t = Tracker(lambda w: FIXES.get(w), lambda w: None, lambda typo, fix: corrections.append((typo, fix)))
    t.on_boundary(" ")
    t.since_reset = 1
    return t, corrections


def test_hand_correction_after_backspacing_into_word_is_reported():
    t, corrections = make_learning()
    type_word(t, "becuz")
    t.on_boundary(" ")
    for _ in range(3):  # space, z, u
        t.on_backspace()
    type_word(t, "ause")
    t.on_boundary(" ")
    assert corrections == [("becuz", "because")]


def test_correcting_our_fix_reports_what_you_originally_typed():
    t, corrections = make_learning()
    type_word(t, "teh")
    t.on_boundary(" ")  # we showed "the"
    t.on_char("x")
    t.on_backspace()
    t.on_backspace()  # space: back in "the"
    t.on_backspace()
    t.on_backspace()  # now "t"
    type_word(t, "en")  # you meant "ten"
    t.on_boundary(" ")
    assert corrections == [("teh", "ten")]


def test_no_report_when_word_unchanged_or_unknown_start():
    t, corrections = make_learning()
    type_word(t, "hello")
    t.on_boundary(" ")
    t.on_backspace()  # remove the space
    t.on_boundary(" ")  # type it again: same word
    assert corrections == []
    t.on_reset()
    t.on_backspace()  # into text we never saw
    type_word(t, "abc")
    t.on_boundary(" ")
    assert corrections == []


def test_no_report_for_new_words_typed_after_a_space():
    t, corrections = make_learning()
    type_word(t, "becuz")
    t.on_boundary(" ")
    type_word(t, "because")  # a new word, not an edit of the old one
    t.on_boundary(" ")
    assert corrections == []
