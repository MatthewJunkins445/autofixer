"""Wires the pieces together and runs AutoFixer."""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import sys
import threading
import time
import tkinter as tk
from collections import deque
from dataclasses import dataclass, field

from autofixer import apps, keyboard, uia_undo
from autofixer.engine import PAIR_WINS_AT, Engine, load_default_freq
from autofixer.keys import Backspace, Boundary, Char, Hotkey, KeyKind, Poison, Reset
from autofixer.learning import Learned
from autofixer.flash import Flash, estimate_rect
from autofixer.popup import Popup
from autofixer.settings import Settings, data_dir, load_settings, save_settings
from autofixer.tracker import POISON, Fix, Tracker

log = logging.getLogger("autofixer")

HISTORY_SIZE = 20
AUTOSAVE_MS = 30_000
WATCHDOG_MS = 2_000
HOOK_STALE_MS = 2_000  # Windows saw input this long after our hook last did: the hook was dropped
UNDO_HOTKEY_SECONDS = 120  # Alt+Z only reaches back this far; after that the app gets the key
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
FLASH_DELAY_S = 0.06  # give the app time to draw the fixed word before looking for it


@dataclass
class HistoryItem:
    fix: Fix
    hwnd: int
    app: str
    when: float = field(default_factory=time.time)
    undone: bool = False


class Controller:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.dir = data_dir()
        self.settings_path = self.dir / "settings.json"
        self.learned_path = self.dir / "learned.json"
        self.settings: Settings = load_settings(self.settings_path)
        self.learned = Learned.load(self.learned_path)
        self.engine = Engine(
            load_default_freq(), self.learned, self.settings.fix_contractions, background_index=True
        )
        self.tracker = Tracker(self.engine.suggest, self._record_word, self._learn_correction)
        self.tracker.capitalize_sentences = self.settings.capitalize_sentences
        self.history: deque[HistoryItem] = deque(maxlen=HISTORY_SIZE)
        self.lock = threading.RLock()
        self.ui: queue.Queue = queue.Queue()

        self.fg_hwnd = 0
        self.current_app = ""
        self.last_app = ""  # last app in front that isn't AutoFixer itself (for the tray)
        self.last_app_hwnd = 0
        self.current_elevated = False
        self.last_app_elevated = False
        self._icon_state: str | None = None

        self.popup = Popup(root, self.settings.popup_seconds)  # notices like "Learned: ..."
        self.flash = Flash(root)
        self._flash_q: queue.Queue = queue.Queue()
        self.password = apps.PasswordWatcher()
        self.hook = keyboard.KeyboardHook(self.on_key, self.on_click)
        from autofixer.tray import Tray

        self.tray = Tray(self)

    # lifecycle --------------------------------------------------------------
    def start(self) -> None:
        try:
            # Drops the entry left by the old name (TypoFix), and keeps ours
            # pointing at the Python that's running now.
            _set_startup_entry(self.settings.start_with_windows, keep_ours=True)
        except OSError:
            log.warning("could not update the Start with Windows entry", exc_info=True)
        self.password.start()
        threading.Thread(target=self._flash_worker, name="autofixer-flash", daemon=True).start()
        self.hook.start()
        self.tray.start()
        self.root.after(30, self._pump_ui)
        self.root.after(AUTOSAVE_MS, self._autosave)
        self.root.after(WATCHDOG_MS, self._watchdog)
        self.ui.put(self.tray.refresh)

    def quit(self) -> None:
        self.ui.put(self._shutdown)

    def _shutdown(self) -> None:
        self.hook.stop()
        self.password.stop()
        self._save()
        try:
            self.tray.stop()
        finally:
            self.root.quit()

    @property
    def paused(self) -> bool:
        return not self.settings.enabled

    # called on the hook thread -------------------------------------------------
    def on_key(self, kind: KeyKind) -> bool:
        with self.lock:
            self._check_foreground()
            if isinstance(kind, Hotkey):
                if kind.name == "undo":
                    item = self._undoable_here()
                    if item is None:
                        # Nothing to undo: let the app have Alt+Z (VS Code word wrap,
                        # NVIDIA overlay, ...).
                        self.tracker.on_reset()
                        return False
                    keyboard.send_mask_key()
                    threading.Thread(target=self._hotkey_undo, args=(item,), daemon=True).start()
                    return True
                keyboard.send_mask_key()
                self.ui.put(self.toggle_pause)
                return True
            state = self.icon_state()
            if state != self._icon_state:
                self._icon_state = state
                self.ui.put(self.tray.refresh)
            if not self._active():
                self.tracker.on_reset()
                return False
            if isinstance(kind, Char):
                replacement = self.tracker.on_char(kind.c)
                if replacement:  # first letter of a sentence: type the capital instead
                    keyboard.send_text(replacement)
                    return True
            elif isinstance(kind, Poison):
                self.tracker.on_poison(kind.c)
            elif isinstance(kind, Reset):
                self.tracker.on_reset()
            elif isinstance(kind, Backspace):
                self.tracker.on_backspace()
            elif isinstance(kind, Boundary):
                result = self.tracker.on_boundary(kind.ending)
                if result:
                    edit, fix = result
                    keyboard.send_edit(edit)
                    item = HistoryItem(fix, self.fg_hwnd, self.current_app)
                    self.history.appendleft(item)
                    if fix.spelling_changed:
                        self.learned.record_fix(fix.original, fix.fixed)
                    self._flash_q.put((item, time.monotonic()))
                    self.ui.put(self.tray.refresh)
                    return True
            return False

    def on_click(self, x: int, y: int) -> None:
        if self.popup.contains(x, y):
            return  # clicking our popup doesn't move the text cursor
        with self.lock:
            self.tracker.on_reset()

    def _check_foreground(self) -> None:
        hwnd = apps.foreground_hwnd()
        if hwnd == self.fg_hwnd:
            return
        self.fg_hwnd = hwnd
        self.tracker.on_reset()
        self.current_app = apps.process_name(hwnd)
        self.current_elevated = apps.is_elevated_beyond_us(hwnd)
        if hwnd and not apps.is_own_window(hwnd):
            self.last_app = self.current_app
            self.last_app_hwnd = hwnd
            self.last_app_elevated = self.current_elevated
        self._apply_mode()

    def _apply_mode(self) -> None:
        self.tracker.code_mode = self.settings.app_mode(self.current_app) == "code"

    def icon_state(self) -> str:
        """'normal', 'code' or 'off' for the app last in front (drives the tray icon)."""
        if not self.settings.enabled or self.last_app_elevated:
            return "off"
        return self.settings.app_mode(self.last_app) if self.last_app else "normal"

    def _active(self) -> bool:
        return (
            self.settings.enabled
            and bool(self.current_app)
            and not apps.is_own_window(self.fg_hwnd)
            and self.settings.app_mode(self.current_app) != "off"
            and not self.current_elevated
            and not self.password.is_password
        )

    def _record_word(self, word: str) -> None:
        for part in word.split(" "):
            self.learned.record_word(part)

    def _learn_correction(self, typo: str, fix: str) -> None:
        """You fixed a word by hand. Caller (the hook, via the tracker) holds the lock."""
        if not self.engine.is_plausible_correction(typo, fix):
            return
        self.learned.record_correction(typo, fix)
        strength = self.learned.pair_strength(typo, fix)
        if strength >= PAIR_WINS_AT:
            self.learned.never.discard(typo.lower())  # you've shown (again) what you want
        if strength == PAIR_WINS_AT:
            shown_fix = fix if fix.startswith("I") else fix.lower()
            self.ui.put(
                lambda: self._message(f"Learned: “{typo.lower()}” → “{shown_fix}”. I'll fix it from now on.")
            )

    def _after_undo(self, item: HistoryItem | None) -> None:
        """Learning + UI after a fix was reverted. Caller holds the lock."""
        if item is None or item.undone:
            return
        item.undone = True
        self.ui.put(self.flash.hide)
        # Capital-letter-only fixes aren't learned; turn them off in the tray instead.
        never = item.fix.spelling_changed and self.learned.record_undo(item.fix.original, item.fix.fixed)
        if never:
            self.ui.put(lambda: self._message(f"OK, I won't fix “{item.fix.original}” again."))
        self.ui.put(self.tray.refresh)

    # UI thread ----------------------------------------------------------------
    def _pump_ui(self) -> None:
        try:
            while True:
                fn = self.ui.get_nowait()
                try:
                    fn()
                except Exception:
                    log.exception("UI task failed")
        except queue.Empty:
            pass
        self.root.after(30, self._pump_ui)

    def _popup_anchor(self) -> tuple[int, int]:
        pos = apps.caret_screen_pos()
        if pos:
            return pos
        rect = apps.window_rect(self.fg_hwnd)
        if rect:
            return rect[2] - 320, rect[3] - 90
        return self.root.winfo_screenwidth() - 340, self.root.winfo_screenheight() - 120

    def _flash_worker(self) -> None:
        """Finds each fixed word on screen and flashes it blue. Runs on its own
        thread because looking through an app's text can take a while."""
        while True:
            item, queued = self._flash_q.get()
            while not self._flash_q.empty():  # typing fast: only the newest fix flashes
                item, queued = self._flash_q.get()
            wait = FLASH_DELAY_S - (time.monotonic() - queued)
            if wait > 0:
                time.sleep(wait)
            with self.lock:
                if item.undone or not self.history or self.history[0] is not item or item.hwnd != self.fg_hwnd:
                    continue
                after = item.fix.ending + "".join(self.tracker.buf).replace(POISON, "0")
            try:
                rect = uia_undo.word_rect(item.fix.shown)
                caret = None if rect or item.fix.ending in ("\n", "\t") else apps.caret_rect()
            except Exception:
                log.info("could not find the fixed word to flash", exc_info=True)
                continue
            if rect:
                self.ui.put(lambda r=rect: self.flash.show(r))
            elif caret:  # the app doesn't expose its text: place it from the caret
                self.ui.put(lambda c=caret, w=item.fix.shown, a=after: self._flash_estimate(c, w, a))

    def _flash_estimate(self, caret, word: str, after: str) -> None:
        rect = estimate_rect(caret, word, after, self.flash.measure)
        if rect:
            self.flash.show(rect)

    def _message(self, text: str) -> None:
        x, y = self._popup_anchor()
        self.popup.show_message(text, x, y)

    # actions (UI / tray threads) ---------------------------------------------
    def _undoable_here(self) -> HistoryItem | None:
        """The latest fix in the window in front that Alt+Z can still undo. Caller holds the lock."""
        if not self._active():
            return None
        cutoff = time.time() - UNDO_HOTKEY_SECONDS
        for item in self.history:
            if item.hwnd == self.fg_hwnd and item.when >= cutoff:
                return None if item.undone else item
        return None

    def _hotkey_undo(self, item: HistoryItem) -> None:
        # Alt is still held down; typing now would send Alt+Backspace (undo in many apps).
        keyboard.wait_for_modifiers_released()
        self.undo_item(item)

    def undo_item(self, item: HistoryItem, from_tray: bool = False) -> None:
        with self.lock:
            if item.undone:
                return
            # Still right after the fix: undo with keystrokes, works in every app.
            if (
                self.history
                and self.history[0] is item
                and self.tracker.fresh
                and apps.foreground_hwnd() == item.hwnd
            ):
                result = self.tracker.revert_last()
                if result:
                    keyboard.send_edit(result[0])
                    self._after_undo(item)
                    return
        threading.Thread(target=self._undo_with_uia, args=(item,), daemon=True).start()

    def _undo_with_uia(self, item: HistoryItem) -> None:
        if not apps.bring_to_front(item.hwnd):
            ok = False
        else:
            ok = uia_undo.undo_in_focused(item.fix.typed, item.fix.shown)
        with self.lock:
            if ok:
                self._after_undo(item)
            else:
                self.learned.never_fix(item.fix.original)
                item.undone = True
                self.ui.put(
                    lambda: self._message(
                        f"Can't edit text here. I won't fix “{item.fix.original}” again."
                    )
                )

    def never_fix(self, item: HistoryItem) -> None:
        with self.lock:
            self.learned.never_fix(item.fix.original)
        self.ui.put(lambda: self._message(f"I won't fix “{item.fix.original}” again."))

    def add_word(self) -> None:
        self.ui.put(self._add_word_dialog)

    def _add_word_dialog(self) -> None:
        from tkinter import simpledialog

        word = simpledialog.askstring(
            "AutoFixer", "Word to add to your dictionary (it will never be corrected):", parent=self.root
        )
        word = (word or "").strip()
        if not word:
            return
        if " " in word or not all(c.isalpha() or c == "'" for c in word):
            self._message("Only single words made of letters can be added.")
            return
        with self.lock:
            self.learned.add_word(word)
        self._save()
        self._message(f"Added “{word}” to your dictionary.")

    def turn_off(self) -> None:
        """Stop completely: save, unhook the keyboard and mouse."""
        with self.lock:
            self.settings.enabled = False
            self.tracker.on_reset()
            self._save()
        self.hook.stop()  # outside the lock: the hook callback takes it
        self.ui.put(self.popup.hide)
        self.ui.put(self.flash.hide)
        self.ui.put(self.tray.refresh)
        self.ui.put(lambda: self._message("AutoFixer is off. Turn it back on from the tray."))

    def turn_on(self) -> None:
        """Start fresh. This is also the reset: hooks reinstalled, state cleared,
        settings and learned words reloaded from disk (so hand edits apply)."""
        was_running = self.hook.running
        if was_running:
            with self.lock:
                self._save()  # keep what was learned since the last autosave
        self.hook.stop()
        with self.lock:
            self.settings = load_settings(self.settings_path)
            self.settings.enabled = True
            self.learned = Learned.load(self.learned_path)
            self.engine.learned = self.learned
            self.engine.fix_contractions = self.settings.fix_contractions
            self.tracker = Tracker(self.engine.suggest, self._record_word, self._learn_correction)
            self.tracker.capitalize_sentences = self.settings.capitalize_sentences
            self.popup.seconds = self.settings.popup_seconds
            self.fg_hwnd = 0  # re-detect the app in front on the next key
            self._icon_state = None
            apps.clear_caches()
            self._save_settings()
        self.hook.start()
        self.ui.put(self.tray.refresh)
        self.ui.put(lambda: self._message("AutoFixer is on."))

    def toggle_power(self) -> None:
        if self.settings.enabled and self.hook.running:
            self.turn_off()
        else:
            self.turn_on()

    def toggle_pause(self) -> None:
        with self.lock:
            self.settings.enabled = not self.settings.enabled
            self.tracker.on_reset()
            self._save_settings()
        self.ui.put(self.tray.refresh)
        self.ui.put(lambda: self._message("AutoFixer paused" if self.paused else "AutoFixer on"))

    def toggle_contractions(self) -> None:
        with self.lock:
            self.settings.fix_contractions = not self.settings.fix_contractions
            self.engine.fix_contractions = self.settings.fix_contractions
            self._save_settings()
        self.ui.put(self.tray.refresh)

    def toggle_capitalize(self) -> None:
        with self.lock:
            self.settings.capitalize_sentences = not self.settings.capitalize_sentences
            self.tracker.capitalize_sentences = self.settings.capitalize_sentences
            self._save_settings()
        self.ui.put(self.tray.refresh)

    def set_last_app_mode(self, mode: str) -> None:
        with self.lock:
            app = self.last_app
            if not app:
                return
            self.settings.set_app_mode(app, mode)
            self._save_settings()
            self.tracker.on_reset()
            self._apply_mode()
        self.ui.put(self.tray.refresh)

    def toggle_startup(self) -> None:
        with self.lock:
            on = not self.settings.start_with_windows
            _set_startup_entry(on)
            self.settings.start_with_windows = on
            self._save_settings()
        self.ui.put(self.tray.refresh)

    def open_data_folder(self) -> None:
        os.startfile(self.dir)

    # persistence ---------------------------------------------------------------
    def _save_settings(self) -> None:
        try:
            save_settings(self.settings, self.settings_path)
        except OSError:
            log.exception("could not save settings")

    def _save(self) -> None:
        with self.lock:
            try:
                self.learned.save(self.learned_path)
            except OSError:
                log.exception("could not save learned data")
            self._save_settings()

    def _watchdog(self) -> None:
        """Windows silently removes a keyboard hook that's too slow. Notice and reinstall."""
        try:
            if (
                self.settings.enabled
                and self.hook.running
                # input to admin windows never reaches our hook: that's not a dead hook
                and not apps.is_elevated_beyond_us(apps.foreground_hwnd())
            ):
                gap = (keyboard.last_input_tick() - self.hook.last_event_tick) & 0xFFFFFFFF
                if HOOK_STALE_MS < gap < 0x80000000:
                    log.warning("keyboard hook missed input for %d ms; reinstalling it", gap)
                    threading.Thread(target=self._reinstall_hook, daemon=True).start()
        except Exception:
            log.exception("watchdog failed")
        self.root.after(WATCHDOG_MS, self._watchdog)

    def _reinstall_hook(self) -> None:
        self.hook.stop()
        with self.lock:
            self.tracker.on_reset()
        self.hook.start()

    def _autosave(self) -> None:
        threading.Thread(target=self._save, daemon=True).start()
        self.root.after(AUTOSAVE_MS, self._autosave)


OLD_RUN_VALUE = "TypoFix"  # Start with Windows entry from before the rename


def _set_startup_entry(on: bool, keep_ours: bool = False) -> None:
    """Add or remove our Start with Windows entry; the old name's entry always goes.

    keep_ours: when off, leave our own entry alone (used at startup, where
    only the old entry needs cleaning up).
    """
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        for name in (OLD_RUN_VALUE,) if on or keep_ours else (OLD_RUN_VALUE, "AutoFixer"):
            try:
                winreg.DeleteValue(k, name)
            except FileNotFoundError:
                pass
        if on:
            exe = sys.executable
            pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
            if os.path.exists(pythonw):
                exe = pythonw
            winreg.SetValueEx(k, "AutoFixer", 0, winreg.REG_SZ, f'"{exe}" -m autofixer')


def _single_instance() -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    old = kernel32.OpenMutexW(0x00100000, False, "Local\\TypoFix_single_instance")  # SYNCHRONIZE
    if old:  # the same app under its old name is running: two would fix every word twice
        kernel32.CloseHandle(ctypes.c_void_p(old))
        log.warning("TypoFix (the old name) is still running; quit it first")
        return False
    handle = kernel32.CreateMutexW(None, False, "Local\\AutoFixer_single_instance")
    _single_instance.handle = handle  # keep it open for the process lifetime
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if sys.platform != "win32":
        sys.exit("AutoFixer only runs on Windows.")
    logging.basicConfig(
        filename=str(data_dir() / "autofixer.log"),
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if not _single_instance():
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except Exception:
        pass
    root = tk.Tk()
    root.withdraw()
    root.title("AutoFixer")
    controller = Controller(root)
    controller.start()
    try:
        root.mainloop()
    finally:
        controller._save()


if __name__ == "__main__":
    main()
