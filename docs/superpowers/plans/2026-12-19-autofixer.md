# AutoFixer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Windows tray app that autocorrects clear typos system-wide, learns the user's habits, offers undo (Backspace, popup, Ctrl+Alt+Z, history) and can be disabled per app.

**Architecture:** Pure, unit-tested core (`engine`, `learning`, `tracker`, `keys`, `settings`) with a thin Windows layer (`keyboard` hooks + SendInput, `apps`, `uia_undo`, `popup`, `tray`) wired by `app.Controller`. The hook thread calls into the controller under one lock; tkinter owns the main thread; pystray and the UIA poller run on their own threads.

**Tech Stack:** Python 3.14, ctypes (Win32), pyspellchecker (dictionary data), uiautomation, pystray + Pillow, tkinter, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-autofixer-design.md`

## Global Constraints

- Never store typed text other than word counts, typo→fix pairs, never-fix list (`%APPDATA%\AutoFixer\learned.json`, `settings.json`).
- Never correct: password fields, disabled apps, words of 1–2 letters, ALL-CAPS, mixed case other than Titlecase, words with digits, unknown words with an apostrophe.
- Unknown word becomes "mine" after 3 uses; 2 undos of a typo → never-fix.
- Popup 4 s, non-activating. Hotkeys: Ctrl+Alt+P pause, Ctrl+Alt+Z undo last.
- Injected input carries marker `dwExtraInfo = 0x7F1C0DE5`; only marked events are ignored by the hook.
- Default disabled apps: `code.exe, code - insiders.exe, cursor.exe, devenv.exe, windowsterminal.exe, powershell.exe, pwsh.exe, cmd.exe, conhost.exe, idea64.exe, pycharm64.exe, notepad++.exe, sublime_text.exe, mintty.exe`.
- Lookup per word must stay well under 100 ms (hook timeout); distance-2 search only for 5–12 letter words.

## Review Focus

1. Single-word field submitted with Enter/Tab right after focus/click (login, password, username): must NOT be corrected. → tracker test `test_first_word_after_reset_ended_by_enter_or_tab_is_not_fixed`.
2. Backspacing into the previous word then typing: partial word must not be corrected. → tracker test `test_backspace_past_word_start_poisons`.
3. Word wrapped in quotes/parentheses/apostrophes (`"teh"`, `'teh'`): fix the core, keep the wrapping. → tracker test `test_wrapping_apostrophes_kept`.
4. Close calls between two common words (e.g. `form`/`from`, real words): never changed. → engine test `test_real_words_never_changed`.
5. Clicking the popup must not count as a cursor move (undo stays "fresh"). → controller handles via `ignore_click(x, y)`; manual check.

---

### Task 1: Scaffold + settings

**Files:** Create `pyproject.toml`, `autofixer/__init__.py`, `autofixer/__main__.py`, `autofixer/settings.py`, `tests/test_settings.py`, `.gitignore`

**Produces:** `Settings` dataclass (`enabled: bool=True`, `disabled_apps: list[str]`, `popup_seconds: float=4.0`, `start_with_windows: bool=False`), `load_settings(path) -> Settings` (missing/corrupt file → defaults), `save_settings(s, path)`, `data_dir() -> Path` (`%APPDATA%\AutoFixer`, created). `Settings.is_app_disabled(name)` case-insensitive.

- [ ] Tests: round-trip, missing file → defaults, corrupt JSON → defaults, case-insensitive app check.
- [ ] Implement, `pip install -e .`, tests pass, commit.

### Task 2: Correction engine

**Files:** `autofixer/engine.py`, `tests/test_engine.py`

**Consumes:** `Learned` (Task 3) via duck-typed `is_known_to_user(w)`, `user_count(w)`, `pair_strength(typo, fix)`, `is_never(typo)`.
**Produces:** `Engine(freq: dict[str,int], learned)`, `Engine.suggest(word: str) -> str | None`; `load_default_freq() -> dict[str,int]`.

Rules: case-normalise (lower / Titlecase only), known → None, distance-1 Damerau candidates, distance-2 only if none and 5 ≤ len ≤ 12. Score = log10(freq) + 0.5·log10(user_count+1) + 1.0 swap bonus + 0.4 QWERTY-adjacent substitution bonus; candidates with negative pair strength dropped; pair strength ≥ 2 wins outright; fix only if best − runner-up ≥ 1.0.

- [ ] Tests: `bceuase→because`, `teh→the`, `Teh→The`, `recieve→receive`, `adn→and`, `definately→definitely`; None for `the`, `TEH`, `iPhone`, `x2`, `ok`, `don't`-style unknown (`dnt'x`); `test_real_words_never_changed` (`form`, `quiet`, `loose`); learned vocab word not touched; never-fix respected; pair strength 2 overrides.
- [ ] Implement, pass, commit.

### Task 3: Learning store

**Files:** `autofixer/learning.py`, `tests/test_learning.py`

**Produces:** `Learned` with `record_word(w)`, `is_known_to_user(w)` (count ≥ 3), `user_count(w)`, `record_fix(typo, fix)` (+1), `record_undo(typo, fix) -> bool` (−2; returns True when typo reaches 2 undos and is added to never), `never_fix(typo)`, `is_never(typo)`, `pair_strength(typo, fix)`, `to_json()/from_json()`, `save(path)`, `load(path)` (corrupt → empty). Lower-cased keys. Thread-safety left to controller.

- [ ] Tests for each threshold and round-trip; implement; commit.

### Task 4: Key classification + word tracker

**Files:** `autofixer/keys.py`, `autofixer/tracker.py`, `tests/test_keys.py`, `tests/test_tracker.py`

**Produces:**
- `classify(vk, shift, caps, ctrl, alt, win) -> KeyKind` where `KeyKind` is one of `Char(c)`, `Boundary(s)`, `Backspace()`, `Poison()`, `Reset()`, `Hotkey(name)`, `Ignore()`. US layout. Boundaries: space, `\n`, `\t`, `. , ; : ! ? - " ( )`. Ctrl+Alt+P/Z → `Hotkey('pause'|'undo')`. Other ctrl/alt/win combos, arrows, Home/End/PgUp/PgDn/Delete/Escape → `Reset`. Modifiers alone → `Ignore`.
- `Fix(original, fixed, ending, lead, trail)`, `Edit(delete: int, text: str)`.
- `Tracker(decide: Callable[[str], str|None], on_word: Callable[[str], None])` with `on_char`, `on_backspace() -> (Edit, Fix) | None` (revert if fix fresh), `on_boundary(ending) -> (Edit, Fix) | None`, `on_poison()`, `on_reset()`, `revert_last() -> (Edit, Fix) | None` (only if fresh), `last_fix`.

- [ ] Tests: fix emits `Edit(len(word), fixed+ending)`; backspace right after fix → `Edit(len(fixed)+len(ending), original+ending)`; any char after fix → no revert; reset poisons current word; `test_backspace_past_word_start_poisons`; `test_wrapping_apostrophes_kept`; `test_first_word_after_reset_ended_by_enter_or_tab_is_not_fixed`; digit poisons; `on_word` called with final word (fixed word if fixed, never for poisoned).
- [ ] Implement, pass, commit.

### Task 5: Windows layer

**Files:** `autofixer/keyboard.py`, `autofixer/apps.py`, `autofixer/uia_undo.py`

**Produces:**
- `KeyboardHook(on_key: Callable[[KeyKind], bool], on_click: Callable[[int,int], None])` — `on_key` returns True to swallow; `start()`/`stop()` on own thread with message loop; tracks Shift/Ctrl/Alt/Win itself; ignores events with marker.
- `send_edit(edit: Edit)`: Backspace × delete, then text (`\n`→VK_RETURN, `\t`→VK_TAB, else KEYEVENTF_UNICODE), all marked.
- `apps.foreground_process() -> str` (lower basename, cached per hwnd), `apps.caret_screen_pos() -> (x,y)|None`, `apps.foreground_rect()`, `PasswordWatcher` thread (Win32 ES_PASSWORD + UIA IsPassword every 300 ms) with `.is_password: bool`.
- `uia_undo.undo_in_focused(original: str, fixed: str) -> bool` — find fixed word as whole word backwards from caret, select, type original, restore caret offset from document end.

- [ ] Smoke check: `python -c "import autofixer.keyboard, autofixer.apps, autofixer.uia_undo"`; commit.

### Task 6: Popup, tray, controller

**Files:** `autofixer/popup.py`, `autofixer/tray.py`, `autofixer/app.py`, `README.md`

**Produces:** `Popup(root).show(fix, x, y, on_undo)`, `.contains(x,y)`, `.message(text)`; `Tray(controller)` menu per spec; `Controller` holding settings, learned, engine, tracker, history (deque 20), lock; `main()`.

- [ ] Wire; autosave learned every 30 s and on quit; Start-with-Windows via HKCU Run (`pythonw -m autofixer`).
- [ ] Manual verification in Notepad (fix, Backspace undo, popup Undo after more typing, Ctrl+Alt+Z, pause), disabled in VS Code; commit.
