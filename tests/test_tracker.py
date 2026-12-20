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
