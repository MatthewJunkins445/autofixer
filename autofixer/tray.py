"""System tray icon and menu."""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import pystray
from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from autofixer.app import Controller

GREEN, BLUE, GREY = (46, 160, 67), (56, 132, 230), (130, 138, 145)
STATE_TEXT = {"normal": "on", "code": "code mode, comments only", "off": "off"}


def make_icon(color: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=color)
    try:
        font = ImageFont.truetype("segoeuib.ttf", 38)
    except OSError:
        font = ImageFont.load_default()
    d.text((32, 33), "A", fill="white", font=font, anchor="mm")
    return img


class Tray:
    def __init__(self, controller: "Controller"):
        self.c = controller
        self._icons = {"normal": make_icon(GREEN), "code": make_icon(BLUE), "off": make_icon(GREY)}
        self.icon = pystray.Icon("AutoFixer", self._icons["normal"], "AutoFixer", menu=self._menu())

    def start(self) -> None:
        threading.Thread(target=self.icon.run, name="autofixer-tray", daemon=True).start()

    def stop(self) -> None:
        self.icon.stop()

    def refresh(self) -> None:
        state = self.c.icon_state()
        self.icon.icon = self._icons[state]
        if self.c.paused:
            self.icon.title = "AutoFixer (off)"
        elif self.c.last_app_elevated:
            self.icon.title = f"AutoFixer (off: {self.c.last_app} runs as administrator)"
        else:
            self.icon.title = f"AutoFixer ({STATE_TEXT[state]} in {self.c.last_app or 'this app'})"
        try:
            self.icon.update_menu()
        except Exception:
            pass

    # menu -----------------------------------------------------------------
    def _menu(self) -> pystray.Menu:
        c = self.c
        Item = pystray.MenuItem
        return pystray.Menu(
            Item(
                lambda _i: "Turn on AutoFixer" if c.paused or not c.hook.running else "Turn off AutoFixer",
                lambda: c.toggle_power(),
            ),
            pystray.Menu.SEPARATOR,
            Item(lambda _i: f"In {c.last_app or 'current app'}", pystray.Menu(
                self._mode_item("Normal", "normal"),
                self._mode_item("Code mode (comments only)", "code"),
                self._mode_item("Off", "off"),
            ), enabled=lambda _i: bool(c.last_app)),
            Item("Recent fixes", pystray.Menu(self._history_items)),
            Item("Add word to dictionary…", lambda: c.add_word()),
            pystray.Menu.SEPARATOR,
            Item("Fix contractions (dont → don't)", lambda: c.toggle_contractions(),
                 checked=lambda _i: c.settings.fix_contractions),
            Item("Capitalize sentences and I", lambda: c.toggle_capitalize(),
                 checked=lambda _i: c.settings.capitalize_sentences),
            pystray.Menu.SEPARATOR,
            Item("Start with Windows", lambda: c.toggle_startup(), checked=lambda _i: c.settings.start_with_windows),
            Item("Open data folder", lambda: c.open_data_folder()),
            Item("Quit", lambda: c.quit()),
        )

    def _mode_item(self, label: str, mode: str) -> pystray.MenuItem:
        c = self.c
        return pystray.MenuItem(
            label,
            lambda: c.set_last_app_mode(mode),
            checked=lambda _i: bool(c.last_app) and c.settings.app_mode(c.last_app) == mode,
            radio=True,
        )

    def _history_items(self) -> tuple:
        Item = pystray.MenuItem
        items = list(self.c.history)
        if not items:
            return (Item("(no fixes yet)", None, enabled=False),)
        out = []
        for h in items:
            label = f"{h.fix.typed} → {h.fix.shown}" + ("  (undone)" if h.undone else "")
            out.append(
                Item(
                    label,
                    pystray.Menu(
                        Item("Undo", self._action(self.c.undo_item, h, from_tray=True), enabled=not h.undone),
                        Item("Never fix this word", self._action(self.c.never_fix, h)),
                    ),
                )
            )
        return tuple(out)

    @staticmethod
    def _action(fn, *args, **kwargs):
        # pystray passes (icon, item) to callbacks that take arguments; this one takes none
        return lambda: fn(*args, **kwargs)
