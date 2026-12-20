from autofixer.learning import Learned


def test_word_becomes_known_after_three_uses():
    l = Learned()
    for _ in range(2):
        l.record_word("Kubernetes")
    assert not l.is_known_to_user("kubernetes")
    l.record_word("kubernetes")
    assert l.is_known_to_user("Kubernetes")
    assert l.user_count("kubernetes") == 3


def test_fix_strengthens_pair():
    l = Learned()
    l.record_fix("teh", "the")
    l.record_fix("Teh", "The")
    assert l.pair_strength("teh", "the") == 2


def test_two_undos_put_word_on_never_list():
    l = Learned()
    l.record_fix("bmw", "bow")
    assert l.record_undo("bmw", "bow") is False
    assert l.pair_strength("bmw", "bow") == -1
    assert not l.is_never("bmw")
    assert l.record_undo("BMW", "bow") is True
    assert l.is_never("bmw")


def test_never_fix_direct():
    l = Learned()
    l.never_fix("Grokking")
    assert l.is_never("grokking")


def test_round_trip(tmp_path):
    l = Learned()
    l.record_word("hello")
    l.record_fix("teh", "the")
    l.never_fix("zzz")
    l.record_undo("abc", "abd")
    p = tmp_path / "learned.json"
    l.save(p)
    m = Learned.load(p)
    assert m.user_count("hello") == 1
    assert m.pair_strength("teh", "the") == 1
    assert m.is_never("zzz")
    assert m.to_json() == l.to_json()


def test_load_corrupt_gives_empty(tmp_path):
    p = tmp_path / "learned.json"
    p.write_text("garbage", encoding="utf-8")
    assert Learned.load(p).to_json() == Learned().to_json()


def test_load_missing_gives_empty(tmp_path):
    assert Learned.load(tmp_path / "x.json").user_count("a") == 0


def test_strongest_fix():
    l = Learned()
    assert l.strongest_fix("thsi") is None
    l.record_fix("thsi", "this")
    l.record_fix("thsi", "thus")
    l.record_fix("thsi", "thus")
    assert l.strongest_fix("thsi") == ("thus", 2)


def test_add_word_is_known_immediately():
    l = Learned()
    l.add_word("Wazuh")
    assert l.is_known_to_user("wazuh")


def test_hand_correction_beats_the_fix_you_rejected():
    l = Learned()
    for _ in range(2):
        l.record_fix("becuz", "begun")  # AutoFixer's own (wrong) fix...
        l.record_correction("becuz", "because")  # ...which you corrected by hand
    assert l.strongest_fix("becuz") == ("because", 2)
    assert l.pair_strength("becuz", "begun") <= 0
