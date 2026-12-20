from autofixer.settings import DEFAULT_CODE_APPS, DEFAULT_DISABLED_APPS, Settings, load_settings, save_settings


def test_round_trip(tmp_path):
    p = tmp_path / "settings.json"
    s = Settings(enabled=False, disabled_apps=["foo.exe"], popup_seconds=2.5, start_with_windows=True)
    save_settings(s, p)
    assert load_settings(p) == s


def test_missing_file_gives_defaults(tmp_path):
    s = load_settings(tmp_path / "nope.json")
    assert s.enabled is True
    assert s.popup_seconds == 4.0
    assert s.disabled_apps == list(DEFAULT_DISABLED_APPS)
    assert "code.exe" in s.code_apps and "code.exe" not in s.disabled_apps
    assert "windowsterminal.exe" in s.disabled_apps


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


def test_app_modes():
    s = Settings()
    assert s.app_mode("Code.exe") == "code"
    assert s.app_mode("pwsh.exe") == "off"
    assert s.app_mode("notepad.exe") == "normal"
    s.set_app_mode("notepad.exe", "code")
    assert s.app_mode("notepad.exe") == "code"
    s.set_app_mode("code.exe", "off")
    assert s.app_mode("code.exe") == "off"
    assert "code.exe" not in s.code_apps
    s.set_app_mode("code.exe", "normal")
    assert s.app_mode("code.exe") == "normal"


def test_old_settings_move_ides_from_off_to_code_mode(tmp_path):
    p = tmp_path / "settings.json"
    old = {"enabled": True, "disabled_apps": ["code.exe", "pycharm64.exe", "cmd.exe", "myeditor.exe"]}
    import json

    p.write_text(json.dumps(old), encoding="utf-8")
    s = load_settings(p)
    assert s.app_mode("code.exe") == "code"
    assert s.app_mode("pycharm64.exe") == "code"
    assert s.app_mode("cmd.exe") == "off"
    assert s.app_mode("myeditor.exe") == "off"  # added by the user: kept off
    assert s.version == 3
    assert s.app_mode("explorer.exe") == "off"


def test_version_2_settings_turn_file_explorer_off(tmp_path):
    import json

    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"version": 2, "disabled_apps": ["cmd.exe"], "code_apps": ["code.exe"]}), encoding="utf-8")
    s = load_settings(p)
    assert s.app_mode("explorer.exe") == "off"
    assert s.app_mode("code.exe") == "code"
    assert s.version == 3


def test_file_explorer_off_by_default():
    assert Settings().app_mode("Explorer.EXE") == "off"


def test_data_from_old_typofix_folder_is_carried_over(tmp_path, monkeypatch):
    from autofixer.settings import data_dir

    old = tmp_path / "TypoFix"
    old.mkdir()
    (old / "learned.json").write_text('{"words": {"zorbly": 3}}', encoding="utf-8")
    (old / "settings.json").write_text('{"enabled": false}', encoding="utf-8")
    (old / "typofix.log").write_text("old log", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    new = data_dir()
    assert new == tmp_path / "AutoFixer"
    assert (new / "learned.json").read_text(encoding="utf-8") == '{"words": {"zorbly": 3}}'
    assert load_settings(new / "settings.json").enabled is False
    assert not (new / "typofix.log").exists()  # the old log isn't worth keeping


def test_old_folder_ignored_once_new_one_exists(tmp_path, monkeypatch):
    from autofixer.settings import data_dir

    (tmp_path / "TypoFix").mkdir()
    (tmp_path / "TypoFix" / "learned.json").write_text("old", encoding="utf-8")
    (tmp_path / "AutoFixer").mkdir()
    (tmp_path / "AutoFixer" / "learned.json").write_text("new", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert (data_dir() / "learned.json").read_text(encoding="utf-8") == "new"
