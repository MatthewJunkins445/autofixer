"""User settings, stored as JSON in %APPDATA%\\AutoFixer\\settings.json."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

# Code editors get "code mode": only comments are corrected.
DEFAULT_CODE_APPS = (
    "code.exe",
    "code - insiders.exe",
    "cursor.exe",
    "windsurf.exe",
    "zed.exe",
    "devenv.exe",
    "idea64.exe",
    "pycharm64.exe",
    "webstorm64.exe",
    "phpstorm64.exe",
    "rider64.exe",
    "clion64.exe",
    "goland64.exe",
    "rustrover64.exe",
    "studio64.exe",
    "notepad++.exe",
    "sublime_text.exe",
)

# Terminals and File Explorer (renaming files): fully off.
DEFAULT_DISABLED_APPS = (
    "explorer.exe",
    "windowsterminal.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "conhost.exe",
    "mintty.exe",
)

SETTINGS_VERSION = 3
AppMode = str  # "normal" | "code" | "off"


def write_file_safely(path: Path, text: str) -> None:
    """Write via a temp file and swap it in, so a crash never leaves half a file.

    Some AppData folders are redirected (e.g. to a WpSystem folder), where a rename
    fails with "cannot move the file to a different disk drive"; then copy.
    """
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        os.replace(tmp, path)
    except OSError:
        shutil.copyfile(tmp, path)
        try:
            tmp.unlink()
        except OSError:
            pass


OLD_DATA_FOLDER = "TypoFix"  # the app's name before it was AutoFixer
CARRIED_OVER = ("learned.json", "settings.json")


def data_dir() -> Path:
    base = Path(os.environ.get("APPDATA") or str(Path.home()))
    path = base / "AutoFixer"
    if not path.exists():
        old = base / OLD_DATA_FOLDER
        path.mkdir(parents=True, exist_ok=True)
        for name in CARRIED_OVER:  # keep what it learned under the old name
            if (old / name).is_file():
                shutil.copyfile(old / name, path / name)
    return path


@dataclass
class Settings:
    enabled: bool = True
    disabled_apps: list[str] = field(default_factory=lambda: list(DEFAULT_DISABLED_APPS))
    popup_seconds: float = 4.0
    start_with_windows: bool = False
    fix_contractions: bool = True
    capitalize_sentences: bool = True
    code_apps: list[str] = field(default_factory=lambda: list(DEFAULT_CODE_APPS))
    version: int = SETTINGS_VERSION

    def app_mode(self, name: str) -> AppMode:
        name = name.lower()
        if any(name == a.lower() for a in self.disabled_apps):
            return "off"
        if any(name == a.lower() for a in self.code_apps):
            return "code"
        return "normal"

    def set_app_mode(self, name: str, mode: AppMode) -> None:
        name = name.lower()
        self.disabled_apps = [a for a in self.disabled_apps if a.lower() != name]
        self.code_apps = [a for a in self.code_apps if a.lower() != name]
        if mode == "off":
            self.disabled_apps.append(name)
        elif mode == "code":
            self.code_apps.append(name)

    def is_app_disabled(self, name: str) -> bool:
        return self.app_mode(name) == "off"

    def set_app_disabled(self, name: str, disabled: bool) -> None:
        self.set_app_mode(name, "off" if disabled else "normal")


def load_settings(path: Path) -> Settings:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return Settings()
    except (OSError, ValueError):
        return Settings()
    known = {f.name for f in fields(Settings)}
    try:
        settings = Settings(**{k: v for k, v in raw.items() if k in known})
    except TypeError:
        return Settings()
    version = raw.get("version", 1)
    if version < 2:
        # Version 1 had editors in the "off" list; they now get code mode.
        for app in DEFAULT_CODE_APPS:
            if settings.is_app_disabled(app):
                settings.set_app_mode(app, "code")
    if version < 3 and settings.app_mode("explorer.exe") == "normal":
        settings.set_app_mode("explorer.exe", "off")  # File Explorer is off from version 3
    settings.version = SETTINGS_VERSION
    return settings


def save_settings(settings: Settings, path: Path) -> None:
    write_file_safely(path, json.dumps(asdict(settings), indent=2))
