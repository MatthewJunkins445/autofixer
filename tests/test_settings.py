from typofix.settings import Settings, load_settings, save_settings, DEFAULT_DISABLED_APPS


def test_round_trip(tmp_path):
    p = tmp_path / "settings.json"
    s = Settings(enabled=False, disabled_apps=["foo.exe"], popup_seconds=2.5, start_with_windows=True)
    save_settings(s, p)
    assert load_settings(p) == s


def test_missing_file_gives_defaults(tmp_path):
    s = load_settings(tmp_path / "nope.json")
    assert s.enabled is True
    assert s.popup_seconds == 4.0
    assert "code.exe" in s.disabled_apps
    assert s.disabled_apps == list(DEFAULT_DISABLED_APPS)


def test_corrupt_file_gives_defaults(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{not json", encoding="utf-8")
    assert load_settings(p) == Settings()


def test_unknown_keys_ignored(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text('{"enabled": false, "bogus": 1}', encoding="utf-8")
    assert load_settings(p).enabled is False


def test_app_check_is_case_insensitive():
    s = Settings(disabled_apps=["Code.exe"])
    assert s.is_app_disabled("CODE.EXE")
    assert not s.is_app_disabled("notepad.exe")


def test_toggle_app():
    s = Settings(disabled_apps=[])
    s.set_app_disabled("Notepad.exe", True)
    assert s.is_app_disabled("notepad.exe")
    s.set_app_disabled("notepad.exe", False)
    assert not s.is_app_disabled("notepad.exe")


def test_save_falls_back_when_rename_fails(tmp_path, monkeypatch):
    import os

    def broken_replace(a, b):
        raise OSError(17, "The system cannot move the file to a different disk drive")

    monkeypatch.setattr(os, "replace", broken_replace)
    p = tmp_path / "settings.json"
    save_settings(Settings(popup_seconds=7.0), p)
    assert load_settings(p).popup_seconds == 7.0
    assert not (tmp_path / "settings.tmp").exists()
