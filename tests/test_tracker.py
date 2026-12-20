from typofix.tracker import Edit, Fix, Tracker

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


def test_backspace_right_after_fix_reverts():
    t, _ = make()
    type_word(t, "teh")
    t.on_boundary(",")
    edit, fix = t.on_backspace()
    assert edit == Edit(len("the,"), "teh,")
    assert fix.original == "teh"
    # a second backspace is a normal backspace
    assert t.on_backspace() is None


def test_typing_after_fix_disables_backspace_revert():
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


def test_backspace_past_word_start_poisons():
    t, words = make()
    type_word(t, "hello")
    t.on_boundary(" ")
    t.on_backspace()  # deletes the space
    t.on_backspace()  # now inside "hello": we don't know the word anymore
    type_word(t, "teh")
    assert t.on_boundary(" ") is None
    assert words == ["hello"]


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
    type_word(t, "thanks")
    edit, fix = t.on_boundary(" ")
    assert edit == Edit(6, "Thanks ")
    assert fix.original == "thanks" and fix.fixed == "Thanks"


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
    type_word(t, "because")
    edit, _ = t.on_boundary(" ")
    assert edit == Edit(7, "Because ")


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


def test_capital_revert_with_backspace():
    t, _ = make_cap()
    type_word(t, "ok")
    t.on_boundary(".")
    t.on_boundary(" ")
    type_word(t, "thanks")
    t.on_boundary(" ")
    edit, fix = t.on_backspace()
    assert edit == Edit(7, "thanks ")
    assert fix.spelling_changed is False


def test_closing_quote_keeps_sentence_end():
    t, _ = make_cap()
    type_word(t, "hi")
    t.on_boundary(".")
    t.on_boundary('"')
    t.on_boundary(" ")
    type_word(t, "then")
    edit, _ = t.on_boundary(" ")
    assert edit.text == "Then "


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
