# AutoFixer

Adaptive autocorrect for Windows that works in every app. It fixes clear typos
as you type (`bceuase` + space becomes `because `) with no approval step, learns
how you type, and lets you undo any fix. Turn it off per app so it never
touches code in VS Code or commands in a terminal.

## Install

Needs Windows and [Python](https://www.python.org/downloads/) 3.11 or newer.

```bash
pip install git+https://github.com/MatthewJunkins445/autofixer.git
```

Then start it without a console window:

```bash
pythonw -m autofixer
```

A green **A** appears in the system tray. Tick **Start with Windows** in the
tray menu to have it start when you sign in. It starts with an empty memory:
what it learns about your typing stays on your PC, in `%APPDATA%\AutoFixer`.

To update to the latest version:

```bash
pip install --force-reinstall --no-deps git+https://github.com/MatthewJunkins445/autofixer.git
```

To remove it, untick **Start with Windows**, quit from the tray, then run
`pip uninstall autofixer` and delete `%APPDATA%\AutoFixer`.

**Used it when it was called TypoFix?** Quit TypoFix from the tray, run
`pip uninstall typofix`, then install AutoFixer as above. On its first start
it copies what TypoFix learned and your settings, and replaces the old Start
with Windows entry. You can then delete `%APPDATA%\TypoFix`.

## What it fixes

- **Typos:** `bceuase` → `because`, `teh` → `the`, `alot` → `a lot`. Short
  words too, when it's a clear finger slip into a very common word: `thw` →
  `the`, `fo` → `of`. Other 2- and 3-letter words are left alone, because
  they're often slang or abbreviations.
- **Contractions:** `dont` → `don't`, `im` → `I'm`, `youre` → `you're`. Forms
  that are also real words (`its`, `lets`, `well`, `were`, `ill`, `wed`, `id`)
  are left alone.
- **Capitals:** a lone `i` → `I`, and the first letter of a sentence after
  `. ! ?` plus a space or new line, as soon as you type it (`ok. thanks` →
  `ok. Thanks`). Backspace that capital and the word stays lowercase. Not after
  abbreviations like `e.g.`, `etc.`, `Mr.` or an ellipsis `...`, and not right
  after you click somewhere, because it can't tell where in a sentence you are.
- **Backspacing is fine:** Backspace is always just Backspace (it never undoes
  a fix). Fix a letter mid-word, or backspace into the word you just finished,
  and the word is still checked when you finish it again.

Contractions and capitals each have an on/off switch in the tray menu.

## Seeing a fix

When AutoFixer corrects a word, the word flashes blue for a moment, then
fades. Nothing pops up and nothing takes focus; clicks pass straight through
the flash. In apps whose text Windows can read (Notepad, Word, most browsers,
standard text boxes) it lands exactly on the word. Elsewhere it's placed from
the text cursor, which is close but can be a little off, and in apps that
expose neither there's no flash.

## Undo a fix

| How | When it works |
| --- | --- |
| **Alt+Z** | Undoes the latest fix in the window you're in, up to 2 minutes old. Works in every app while the fix is the last thing you typed; after you've kept typing, in apps whose text Windows can edit (Notepad, Word, most browsers, standard text boxes). When there's nothing to undo, Alt+Z goes to the app as normal. |
| Tray ▸ **Recent fixes** | The last 20 fixes: *Undo* or *Never fix this word*. |

When an older fix can't be edited in that app, AutoFixer says so and stops
fixing that word instead.

## How it learns

- A word it doesn't know that you type and keep **3 times** becomes yours
  (names, slang, jargon) and is never corrected.
- Words you use often win close calls.
- Undo the same typo **twice** and it's never fixed again.
  Capital-letter-only fixes aren't learned this way: switch capitals off in the
  tray if you don't want them.
- A fix you've kept twice is applied even when the dictionary alone would be unsure.
- **It learns your own typos from your corrections.** Finish a word, notice
  it's wrong, backspace into it and fix it yourself: AutoFixer records "you typed
  `becuz`, you meant `because`". After you've made the same correction twice
  it fixes that typo for you (and says so in a small notice), even typos too far
  off for the built-in rules. Only real typo fixes are learned: changing one
  real word into another (`cat` → `dog`) is you changing your mind, and is
  ignored. Corrections made by clicking elsewhere in the text aren't seen,
  because AutoFixer can't tell where the cursor went.

## When it stays out of the way

- **Turn off / Turn on:** first item in the tray menu. *Turn off* stops AutoFixer
  completely (the keyboard hook is removed). *Turn on* starts it fresh, and it
  doubles as a **reset**: it reinstalls the hook, clears anything it was in
  the middle of, and reloads `settings.json` and `learned.json` from disk, so
  edits you made to them by hand apply. Use it if AutoFixer ever seems stuck.
- **Quick pause:** **Ctrl+Alt+P** pauses and resumes without unhooking.
- **Self-healing:** Windows silently removes a keyboard hook it thinks is too
  slow. AutoFixer checks every 2 seconds and reinstalls it if that happened (and
  notes it in `autofixer.log`).
- **Per app:** tray ▸ *In code.exe* ▸ **Normal**, **Code mode** or **Off** (for
  whatever app you were last in). Terminals (Windows Terminal, PowerShell, cmd,
  Git Bash) and File Explorer (so renaming files is never "corrected") are off
  by default.
- **Code mode** (blue icon) is on by default in code editors: VS Code, Cursor,
  Windsurf, Zed, Visual Studio, JetBrains IDEs, Android Studio, Notepad++ and
  Sublime. Only words in a comment are fixed: text after `#` or `//` on the
  line you're typing (`# retrun teh value` → `# return the value`). Code,
  variable names and strings are never touched, `foo.bar` and `bar(` inside a
  comment are skipped, and there are no capitals. After you click or use the
  arrow keys it can't tell whether you're in a comment, so it waits until you
  start a new line. Words typed in code aren't learned.
- **Password fields** are never touched.
- **One-word entries** ended with Enter or Tab right after you click into a
  field (usernames, passwords, search boxes) are left alone.
- Short words (3 letters) are only changed by swapping two letters into a very
  common word (`teh` → `the`), so `app`, `alt` and the like are safe.
- Words with digits, ALL-CAPS, mixed case like `iPhone`, words of 1–2 letters,
  and anything it's unsure about (`wierd` could be *weird* or *wired*).
- Chat slang and tech words the dictionary lacks (`lol`, `btw`, `wifi`, `json`,
  `async`, `oauth`, `kubectl`…). Three-letter words are only fixed when two
  letters are swapped (`teh` → `the`), never otherwise. Add your own words from
  tray ▸ **Add word to dictionary…**
- **Admin windows:** apps running as administrator are treated as Off (grey
  icon), because Windows blocks AutoFixer's keystrokes there.

## Privacy

Everything stays on your PC in `%APPDATA%\AutoFixer\`:

- `settings.json`: your settings.
- `learned.json`: word counts, typo→fix counts and the never-fix list. There's
  no keystroke log and no sentences, and nothing is sent anywhere.
- `autofixer.log`: errors only, never the words you type.

Because it watches the keyboard system-wide, some antivirus tools may warn
about it. That's the same kind of hook autocorrect and hotkey tools use.

## Limits

- English and the US keyboard layout only.
- Apps running as administrator are skipped unless AutoFixer also runs as
  administrator.
- Fixes single words only; there's no grammar checking.
