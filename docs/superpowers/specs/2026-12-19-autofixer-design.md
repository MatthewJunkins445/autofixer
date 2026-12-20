# AutoFixer: adaptive system-wide autocorrect for Windows

Date: 2026-12-19 · Status: draft, waiting for approval

## Intent

A background Windows app that fixes typos as you type, in any app, without
asking first (`bceuase` + space becomes `because `). It gets better the more
you use it: it learns your own typos, your vocabulary (names, slang, jargon)
and what you undo. Like Grammarly, every fix can be undone. It can be turned
off for chosen apps (VS Code, terminals) so it never touches code, variable
names or commands.

It's for the owner's daily typing: chat, email, docs, browser.

## Goals

- Fix clear typos instantly, with no approval step.
- Never get in the way: when unsure, do nothing.
- Undo is always within reach: Backspace right after a fix, a popup with an
  Undo button, Ctrl+Alt+Z, and a tray history.
- Adapt: words you use often are never "corrected"; your repeated typos are
  fixed with more confidence; a word you undo twice is left alone forever.
- Per-app on/off, with code editors and terminals off by default.

## Non-goals

- Grammar or style suggestions (only spelling of single words).
- Languages other than English (v1).
- Correcting inside apps running as administrator (Windows blocks this unless
  AutoFixer also runs as administrator; documented, not worked around).
- Cloud sync, accounts, AI models.

## Anti-goals (a failure even if it "works")

- Stores or sends what you type. Only word counts and typo→fix pairs are kept,
  on disk, on this PC. No keystroke log, no sentence text, ever.
- Changes text in password fields.
- Corrects code, commands or identifiers in disabled apps.
- Adds noticeable lag to typing.
- Corrupts text (wrong number of backspaces, edits in the wrong place).

## Constraints

- Windows 11, Python 3.14 (installed). Runs as a standard user.
- Watching the keyboard system-wide uses a low-level keyboard hook. Some
  antivirus tools flag this pattern. README explains what is and isn't stored.
- The hook callback must return quickly (Windows drops slow hooks, ~300 ms).
  The lookup must take well under 50 ms per word.
- Undoing a fix *after you've kept typing* needs the app to expose its text to
  Windows UI Automation (Word, Notepad, most browsers and modern apps do; some
  don't). Undoing the word you just finished works everywhere.

## Approaches considered

1. **Python tray app with its own keyboard hook (picked).** Python is the
   owner's main language; full control over learning, popup and per-app rules.
   Cost: needs Python installed (or a PyInstaller build later), a bit heavier
   than native.
2. **AutoHotkey script with hotstrings.** Fast to write, AHK has ready-made
   autocorrect lists. But it can only replace fixed strings: no fuzzy matching,
   no learning, and the popup/undo/history would be awkward. Doesn't meet
   "adapts to how I type".
3. **C# / .NET tray app.** Single native exe, best performance and UI. More
   code and slower to iterate; the owner works less in C#. Worth it later if
   Python is too slow, which isn't expected.

The owner talked about outcomes, not tools, so approach 1 is my call.

## How it works

### What you see

- **Tray icon:** green = on, grey = paused or disabled for the current app.
  Menu:
  - Pause everywhere (also **Ctrl+Alt+P**)
  - Disable for *<current app>* / Enable for *<current app>*
  - Recent fixes ▸ (last 20, newest first; each opens: *Undo* · *Never fix
    this word*)
  - Start with Windows (toggle)
  - Open data folder · Quit
- **Popup** after each fix, near the text cursor (falls back to the
  lower-right of the active window when the cursor position isn't available):

  ```
  ┌─────────────────────────────┐
  │ bceuase → because    [Undo] │
  └─────────────────────────────┘
  ```

  Stays 4 s (longer while the mouse is over it), never takes focus away from
  what you're typing in, and a newer fix replaces it.

### Typing pipeline

1. A low-level keyboard hook (ctypes, `WH_KEYBOARD_LL`) and mouse hook run on
   their own thread.
2. Letters A–Z (case from Shift/Caps Lock) and apostrophe build the current
   word. Backspace removes the last letter.
3. Anything that might move the cursor or means "not plain typing" clears the
   word: mouse clicks, arrows, Home/End, Ctrl/Alt/Win combos, Delete, digits
   inside a word (the word is then marked "don't touch"), focus changes.
4. When a word ends with space, Enter, Tab or `. , ; : ! ?`, and the current
   app is enabled and the field isn't a password field, the word goes to the
   engine.
5. If the engine returns a fix: the hook swallows the ending key, sends
   Backspace × word length, types the fix, then re-sends the ending key. All
   injected keys carry an AutoFixer marker so the hook ignores its own input
   (other injected input, like on-screen keyboards, still counts).

### Correction engine (pure Python, no Windows calls, unit-tested)

- Base dictionary: English word frequencies from `pyspellchecker`'s bundled
  data (MIT). Words below a frequency floor are treated as unknown.
- A word is **known** (never corrected) if it's in the dictionary above the
  floor, in your learned vocabulary, or on your "never fix" list. Words of
  1–2 letters, ALL-CAPS words, and words with digits are never corrected.
- Candidates: known words 1 edit away (insert, delete, substitute, swap two
  neighbours), then 2 edits away for words of 5+ letters only if nothing was 1
  away. `bceuase` → `because` is two swaps.
- Score = word frequency (boosted by how often *you* type it) + bonus for
  swaps and for neighbouring keys on a QWERTY keyboard + bonus for typo→fix
  pairs you've accepted before.
- **Only fix when confident:** the best candidate must clearly beat the
  runner-up (score margin threshold). A learned pair you've accepted 2+ times
  is fixed directly.
- Capitalization is kept: `Teh` → `The`, `TEh` is left alone.

### Learning

- **Your vocabulary:** an unknown word that isn't corrected and that you keep
  (finish typing it) 3 times becomes known. This is how names and slang stop
  getting touched.
- **Your frequencies:** every finished known word adds to your own count,
  which tips close calls toward words you actually use.
- **Accepted fixes:** a fix you don't undo strengthens that typo→fix pair.
- **Undone fixes:** one undo weakens the pair; two undos of the same word put
  it on the "never fix" list. Also available directly from history.
- Stored in `%APPDATA%\AutoFixer\learned.json` (word → count, pair → count,
  never-fix list), saved every 30 s and on quit. Settings in
  `settings.json` next to it. Both are plain JSON you can edit.

### Undo

- **Backspace right after a fix** (no other key in between): the Backspace is
  swallowed, and the fix is reverted, keeping the ending space/punctuation.
  Works in every app.
- **Ctrl+Alt+Z:** reverts the most recent fix (same way if nothing was typed
  since, otherwise as below).
- **Popup Undo / history Undo after you've kept typing:** uses UI Automation
  on the focused text field: find the fixed word, searching backwards from
  the cursor, as a whole word; select it; type the original; put the cursor
  back where it was. If the app doesn't support this, AutoFixer says so in the
  popup ("Can't edit text here – put on never-fix list instead") and adds the
  word to never-fix.
- Every undo counts as an "undone fix" for learning.

### Per-app rules

- The active app is identified by its process name (e.g. `code.exe`).
- Off by default: `code.exe`, `code - insiders.exe`, `cursor.exe`,
  `devenv.exe`, `windowsterminal.exe`, `powershell.exe`, `pwsh.exe`,
  `cmd.exe`, `conhost.exe`, `idea64.exe`, `pycharm64.exe`, `notepad++.exe`,
  `sublime_text.exe`, `mintty.exe`. All editable from the tray or settings.
- Password fields: skipped using the Win32 password style and UI Automation's
  `IsPassword`, checked by a small background poller so the hook never waits
  on another app.

## Project layout

```
autofixer/
  autofixer/
    engine.py      # dictionary, candidates, scoring (pure)
    learning.py    # learned data, persistence (pure + file I/O)
    tracker.py     # word buffer state machine: keys in, events out (pure)
    keyboard.py    # ctypes hooks + SendInput
    apps.py        # foreground process, password-field check
    uia_undo.py    # UI Automation undo for older fixes
    popup.py       # tkinter non-activating popup
    tray.py        # pystray menu
    settings.py
    app.py         # wires it together; entry point
  tests/           # pytest for engine, learning, tracker, settings
  README.md
```

Dependencies: `pyspellchecker`, `pystray`, `pillow`, `uiautomation`, `pytest`
(dev). tkinter ships with Python.

## Testing

- Unit tests (pytest) for everything pure: engine decisions (fixes
  `bceuase`, `teh`, `recieve`; leaves `the`, `Kubernetes` after learning,
  `iPhone`, `x2`, `OK` alone), tracker key sequences (backspace, clicks,
  digits, undo-after-fix), learning thresholds, settings round-trip.
- Manual check in Notepad and a browser text box: live fix, Backspace undo,
  popup Undo after typing more, Ctrl+Alt+Z, disabled in VS Code, password
  field ignored.

## Calls I made (check these)

- Name: **AutoFixer**, folder `F:\Personal_Projects\autofixer`.
- Backspace-right-after reverts the fix but keeps the ending space.
- Popup shows for 4 s, Undo only (no "Never" button there; that's in history,
  and two undos get there anyway).
- An unknown word becomes "yours" after 3 uses; a word is never-fix after 2
  undos.
- English only; US QWERTY layout assumed (letters read from key codes, so
  other layouts and dead keys aren't supported in v1).
- Hyphen also ends a word, so `well-knwon` fixes `knwon`.
- Unknown words containing an apostrophe are left alone.
- Runs from source with `python -m autofixer`; a PyInstaller exe can come later.

## Left to the builder

- Exact score weights and the confidence margin (tune with the tests).
- Frequency floor for "known" words.
- Popup styling.
