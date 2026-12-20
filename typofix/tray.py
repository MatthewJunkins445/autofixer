"""System tray icon and menu."""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import pystray
from PIL import Image, ImageDraw, ImageFont

if TYPE_CHECKING:
    from typofix.app import Controller

GREEN, GREY = (46, 160, 67), (130, 138, 145)


def make_icon(color: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=color)
    try:
        font = ImageFont.truetype("segoeuib.ttf", 38)
    except OSError:
        font = ImageFont.load_default()
    d.text((32, 33), "T", fill="white", font=font, anchor="mm")
    return img


class Tray:
    def __init__(self, controller: "Controller"):
        self.c = controller
        self._icons = {True: make_icon(GREEN), False: make_icon(GREY)}
        self.icon = pystray.Icon("TypoFix", self._icons[True], "TypoFix", menu=self._menu())

    def start(self) -> None:
        threading.Thread(target=self.icon.run, name="typofix-tray", daemon=True).start()

    def stop(self) -> None:
        self.icon.stop()

    def refresh(self, active: bool) -> None:
        self.icon.icon = self._icons[active]
        app = self.c.last_app or "this app"
        state = "on" if active else "off"
        self.icon.title = f"TypoFix ({state} in {app})"
        try:
            self.icon.update_menu()
        except Exception:
            pass

    # menu -----------------------------------------------------------------
    def _menu(self) -> pystray.Menu:
        c = self.c
        Item = pystray.MenuItem
        return pystray.Menu(
            Item(lambda _i: "Resume" if c.paused else "Pause everywhere  (Ctrl+Alt+P)", lambda: c.toggle_pause()),
            Item(lambda _i: self._app_label(), lambda: c.toggle_last_app(), enabled=lambda _i: bool(c.last_app)),
            Item("Recent fixes", pystray.Menu(self._history_items)),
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

    def _app_label(self) -> str:
        app = self.c.last_app
        if not app:
            return "Disable for current app"
        verb = "Enable" if self.c.settings.is_app_disabled(app) else "Disable"
        return f"{verb} for {app}"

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
