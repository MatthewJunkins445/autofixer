"""User settings, stored as JSON in %APPDATA%\\TypoFix\\settings.json."""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

DEFAULT_DISABLED_APPS = (
    "code.exe",
    "code - insiders.exe",
    "cursor.exe",
    "devenv.exe",
    "windowsterminal.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "conhost.exe",
    "idea64.exe",
    "pycharm64.exe",
    "notepad++.exe",
    "sublime_text.exe",
    "mintty.exe",
)


def write_file_safely(path: Path, text: str) -> None:
    """Write via a temp file and swap it in, so a crash never leaves half a file.

    Some AppData folders are redirected (e.g. to C:\WpSystem), where a rename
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


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / "TypoFix"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Settings:
    enabled: bool = True
    disabled_apps: list[str] = field(default_factory=lambda: list(DEFAULT_DISABLED_APPS))
    popup_seconds: float = 4.0
    start_with_windows: bool = False
    fix_contractions: bool = True
    capitalize_sentences: bool = True

    def is_app_disabled(self, name: str) -> bool:
        name = name.lower()
        return any(name == a.lower() for a in self.disabled_apps)

    def set_app_disabled(self, name: str, disabled: bool) -> None:
        name = name.lower()
        self.disabled_apps = [a for a in self.disabled_apps if a.lower() != name]
        if disabled:
            self.disabled_apps.append(name)


def load_settings(path: Path) -> Settings:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return Settings()
    except (OSError, ValueError):
        return Settings()
    known = {f.name for f in fields(Settings)}
    try:
        return Settings(**{k: v for k, v in raw.items() if k in known})
    except TypeError:
        return Settings()


def save_settings(settings: Settings, path: Path) -> None:
    write_file_safely(path, json.dumps(asdict(settings), indent=2))
