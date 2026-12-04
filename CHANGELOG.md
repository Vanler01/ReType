# Changelog

All notable changes to **Retype** (called *ENTHswap* through v0.6.0)
are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/);
this project follows [Semantic Versioning](https://semver.org/).

## [0.8.1] — Unreleased (Swift app only)

### Added
- **Change the numbers shortcut** — Number Languages… now has a "Popup shortcut" row:
  Change… records the next key pressed in the window (Esc cancels), Reset goes back to
  Ctrl+Opt+N. The key must be held with Ctrl plus another modifier (Ctrl alone only
  for F-keys) or with Cmd+Opt, so it can't take over typing (Opt+letter), an app
  shortcut (Cmd+letter) or a terminal key (Ctrl+C); Ctrl+Opt+H (Swap History) and
  Ctrl+Opt+F (baht mode) are refused. Saved as `number_hotkey` in `settings.json`; an
  invalid value there falls back to Ctrl+Opt+N. Modifiers must match exactly, so
  Ctrl+Opt+Shift+N no longer opens the popup unless it is the chosen key.
- Smoke switch `RETYPE_SMOKE_HOTKEY=<keycode>:<mods>` (with `RETYPE_SMOKE_WINDOW=numbers`).

## [0.8.0] — Unreleased (Swift app only)

### Added
- **Numbers in words (Ctrl+Opt+N)** — num-to-text, moved into Retype. Type a number
  (or select one in any app), press Ctrl+Opt+N, and a popup below the caret reads it
  in every language you use at once, one line each with its tag
  (`th: เก้าร้อยยี่สิบ`, `en: nine hundred and twenty`). ↑↓ or a click picks a line;
  Enter/click copies that reading (without the tag); Tab (or Ctrl+Opt+F) switches to
  baht/satang; Esc or any other key closes it. The selection wins when it is a number;
  nothing is read in password fields or terminals, and nothing typed or selected is
  logged or stored.
- **Number Languages…** (menu bar): order the languages (↑ ↓), turn them on/off,
  remove them, or add them back. Saved as `number_languages` in `settings.json`; with
  nothing saved, the Mac's preferred languages are used (English if none is supported).
- Nine languages: th, en, de, ja, zh, fr, es, ko, ru, checked against num-to-text on
  24,102 cases (`golden/numbers.jsonl`, `tools/gen_numbers_golden.py`). Thai, Japanese,
  Chinese, English (British, as num2words) and Russian decimals match exactly (bar the
  fixes below); German,
  Spanish and French use macOS's spell-out rules, which fix num2words mistakes
  ("einhunderteintausend", "ciento un mil") and use the 1990 French hyphens.
- **Liquid Glass popups** (macOS 26+): the suggestion popup and the numbers popup sit
  on `NSGlassEffectView` (rounded, 14 pt) with system text colours that follow light and
  dark mode; older macOS keeps the dark panel.
- Smoke switches `RETYPE_SMOKE_NUMBERS=<value>[:baht]` and `RETYPE_SMOKE_NUMBERS_PNG=<path>`.

### Fixed (compared with num-to-text)
- Chinese 100001000 is 一亿零一千 (the 零 for a skipped group was missing).
- Japanese 11000 is 一万一千 and 1001000 is 百万一千 (一千 after a larger group; a bare
  千 only at the front: 千, 千万一千). num-to-text wrote 一万千.
- Korean 0 is 영; Russian 1000000.75 says "один миллион" (num2words: "одна миллион").
- Less than half a satang below zero is "zero baht", not "minus zero baht".

## [0.7.8] — Unreleased (Swift app only)

### Fixed
- **My Words / Swap History window could not be resized.** It is now resizable
  (minimum 460 × 280 for My Words, 600 × 280 for Swap History, which has four
  buttons per row) and remembers its size and place. The search field and the
  status line stretch with it; the list takes all the height in between and scrolls.
- **Long Thai "typed as" text was unreadable in My Words.** It wrapped under the
  English word with its vowel and tone marks cut off, while the row stayed the same
  height. Rows are now taller (38 pt) with labels as tall as the text needs, so Thai
  marks above and below the line show in full. The word sits in its own column; the
  "typed as" column takes the rest of the width and ends in "…" when it does not fit
  (hover for the full text). The tag and buttons stay at the right edge, each button
  as wide as its title. Columns are laid out again after a resize ends.

### Added
- Smoke switches `RETYPE_SMOKE_WINDOW=history|dictionary[:WxH]` (open that window,
  resized to that content size) and `RETYPE_SMOKE_WINDOW_PNG=<path>` (save what it
  draws, no Screen Recording permission needed).

## [0.7.7] — Unreleased (Swift app only)

### Fixed
- **A grant made while Retype was running was never picked up** (0.7.6, seen
  11 Oct): the app's own Accessibility answer stays frozen in *both*
  directions — still "yes" after a removal, still "no" after a grant. After
  launch the in-process answer is no longer used at all: the fresh check in a
  new process decides, every 2 s while waiting (a grant takes effect in ≤ 2 s
  after the 2 s settle) and every 5 s while the taps are up (was 10 s), plus
  right after any tap disable. The accessibility notification still tears the
  taps down at once. A disabled tap no longer reads the stale answer either.
- Install no longer blocks the main thread on the child process.

### Added
- Smoke switches `RETYPE_SMOKE_STALE_NO` (own answer stuck at "no": taps must
  come up) and `RETYPE_SMOKE_REMOVED` (fresh check says "no": taps must come
  down).

## [0.7.6] — Unreleased (Swift app only)

### Fixed
- **Removing Retype from the Accessibility list (−) could still freeze the Mac.**
  After a removal, the running app goes on reading its own permission as
  granted (macOS caches the answer per process), so 0.7.5 could put the taps
  back 2 s after taking them down. Now a new copy of the binary is asked
  (`RetypeSwift --probe-access`, answered by exit code) before any tap goes in,
  and every 10 s while the taps are up; a "no" takes them down and holds them
  for 5 s. The check while the taps are up runs off the main thread.
  A child that cannot answer (fails to start, times out, crashes) counts as
  no answer, not as "no": it never takes working taps down, and after 3 in a
  row an install trusts the in-process check. The `com.apple.accessibility.api`
  notification stays the fast path; the 10 s check is the backstop if it is
  missed. A smoke run (`RETYPE_SMOKE`) now spawns that child too.
- The Swift app reports its version as 0.7.6 (0.7.5 still said 0.7.4).

## [0.7.5] — Unreleased (Swift app only)

### Fixed
- **Turning Retype's Accessibility permission off froze the whole Mac.** The
  pointer still moved, but no click or key got through until a forced
  restart. Retype's one event tap could block input (it held back the Space
  that accepts a suggestion) and also caught mouse clicks, and nothing noticed
  the permission going away. Now clicks go to a separate tap that only
  watches, and both taps come down at once when macOS announces an
  Accessibility change or when a once-a-second access check fails. A disabled
  tap is turned back on only while access holds, and at most 3 times in 10 s.
  (`TapGuard`, `TapHost`; see `swift/docs/INTERFACES.md`.)
- **A new grant now takes effect within about a second** (was up to 30 s).
- The spell-check dictionaries are loaded before the tap exists, and with
  the tap paused when the language list changes, so no keystroke waits on them.

### Added
- `retype.log` notes tap callbacks slower than 50 ms (count and worst time
  only), and says why the taps were taken down.
- `retype-bench --warmup` times the dictionary warm-up per language.

## [0.7.4] — Unreleased

### Fixed
- **English words were offered French or German accents.** With French on,
  typing "thai" popped up "thaï" (and "facade" became "façade"): the accent
  offer only checked that the word was not French, never that it was English.
  A word in the English word list is now left alone in every language
  (Python `main._maybe_accent`, Swift `Engine.maybeAccent`, C#
  `Engine.MaybeAccent`). Words that are not English ("etre" → "être") still
  get their accents. bench_fp unchanged, recall_acc 100%.
  Known trade-off: an accent is no longer offered when the plain spelling is
  also English — German für/spät/Tür/grün (fur, spat, tur, grun) and French
  façade/rôle/côté/pâté. C# is changed to match but not compiled here.

### Tests
- The `bench` fixture closes benches newest first; closing in creation order
  left an earlier bench's fakes installed for the next test.

## [0.7.3] — Unreleased

### Fixed
- **Accepting a word in Zed ate the characters before it.** Zed removes a
  whole letter with its vowel and tone marks per Backspace, while TextEdit and
  Safari remove one character (measured on 2026-10-02). `python` typed on the
  Thai layout is `ยัะ้นื`: 6 characters but 3 letters, so the 6 Backspaces
  took 3 more characters with them. Retype now counts letters in Zed
  (`erase.py`) and characters everywhere else, which is unchanged
- Swift and C# ports follow the same rule (`golden/erase.jsonl`, 3,000 rows)

## [0.7.2] — Unreleased

### Fixed
- **Short Thai phrases typed on the wrong layout were never offered.** A run
  of several words was only read as a phrase past 10 keys, so the ones typed
  all day — `0t;jkwx` (จะว่าไป), `;yoouh0t` (วันนี้จะ) — came back as nothing.
  Now from 5 keys: 99.1% of 3,000 two- and three-word phrases come back
  (`recall_phrase`, new), for 1.40 random typos per 1000 offered something
  (`fp_typo`, new); every other number is unchanged
- The native macOS port (swift/) follows the same rule and passes the
  updated golden set

## [0.7.1] — Unreleased

Every Latin layout gets a pair of its own: **French AZERTY** and **Italian**
(QZERTY and Italian-Pro) beside German QWERTZ, several of them working at
once, each switched on by itself once its layout is in the input menu.

### Added
- `en-fr` (French, French-PC) and `en-it` (Italian, Italian-Pro), with the
  German pair's rules: `qvec` → `avec` and `d2j0` → `déjà` typed on US with
  AZERTY habits, `zhqt` → `what` typed on AZERTY with US habits, `piwwa` →
  `pizza`, `perch{` → `perché`. Tables are generated from the installed
  layouts (`keyboard_map.latin_swaps`, the rule that also reproduces the
  German table exactly) and checked against them by the test suite
- A pair is on when its layout is in the input menu — nothing to set up.
  `retype --pair disable en-fr` keeps one off; `--pair list` says why each is
  on or off
- On US/ABC every pair that is on has its say; the language whose layout was
  used last goes first, since that is where the habit comes from
- `tools/bench_fp.py`: every Latin pair measured the same way per layout,
  a new random-typo false-positive count per pair (`fp_*_random`, 0.00–1.33
  per 1000), and `recall_th on <layout>`

### Fixed
- **Thai typed on a foreign Latin layout was mostly lost.** Kedmanee sits on
  the US keys; on AZERTY the same keys type other characters (`c]t`, และ,
  arrives as `c$t`) and en-th read them as they came. It now reads the keys
  back through the active layout: 93.1–97.1% of Thai recovered on German,
  French and Italian layouts, from 21.8–51.9%
- Reading the active keyboard layout leaked one small system object every
  time — on every layout switch and every 5 s poll, for as long as the daemon
  ran
- Turning en-de on switched off words typed across a Thai/English switch
  (v0.5.0) on US/ABC; they are only skipped now when a Latin pair actually
  answered
- **Swap History / My Words opened behind the app in front**, and the key that
  switches input source (Globe / Ctrl+Space) did nothing in its text field —
  only the menu-bar input menu changed the language. The window was a
  non-activating panel, so Retype never became the active app. It is now an
  ordinary window: opening it brings Retype to the front, with a Dock icon and
  a place in Cmd+Tab until it closes, and Cmd+C/V/X/A/Z and Cmd+W work in it
- Left open behind another app, that window no longer switches Retype off
  everywhere; the daemon steps aside only while you are typing in it
- **A Thai word typed through a symbol key was lost whenever another language
  was on** — `c]t` (และ) needed adding to My Words by hand. macOS splits a
  string at punctuation and checks the pieces, so `c]t` is "c" + "t" and
  passes as French and German. Only letters, apostrophes and hyphens are put
  to the spell checker now: with French and German on, 99.3% of such words are
  offered, from 72.1% (`recall_th_langs` 93.1% → 96.4%)

## [0.7.0] — Unreleased

A second keyboard layout pair: **German QWERTZ ↔ English QWERTY**. Thai says
which layout produced it by its own script; two Latin layouts do not, so the
daemon now reads the active input source (`TISCopyCurrentKeyboardInputSource`)
and lets that decide which direction to offer.

### Added
- `retype --pair list / enable en-de / disable en-de`. The pair is **off by
  default** — turn it on when you want it
- `inputsource.py` watches the active keyboard layout: cached, refreshed from
  macOS's own switch notification, never read inside the event-tap callback
- `pairs.py` holds each pair's policy. en-th's is the v0.6.5 logic moved
  across unchanged; en-de recovers both directions — `yeit` → `zeit` (US
  layout, QWERTZ muscle memory) and `zes` → `yes` (German layout, US muscle
  memory) — and learns its own exclusion list, separate from en-th's
- `US_TO_GERMAN` in `keyboard_map.py`, generated from the installed German
  layout, and `ü ö ä ß Ü Ö Ä Z` accepted into the buffer while that pair is
  active, so a German word is never cut in half at its own umlaut
- A whole short Thai sentence typed on the wrong layout is corrected, not just
  one word (`;yoouh0twxdbos,k]jk` → `วันนี้จะไปกินหมาล่า`)
- `tools/bench_fp.py --pair en-de / --all`, and `recall_th_langs` — Thai
  recall measured with French and German turned on

### Fixed
- **Turning on any extra language quietly cost Direction B most of its reach.**
  macOS's French and German dictionaries accept a third of all two-letter runs
  (fr 202/676, de 177/676), and "macOS can spell it" was taken as proof the
  user meant it — Thai recall fell from 96.6% to 56.6% with French alone.
  A Thai reading that is a real *common* word now outweighs that: 93.1% with
  both languages on, while flagging *fewer* real French/German words than
  before (17.32 against 25.97 per 1000). Four two-letter words are the known
  cost — fr `il`/`ri`, de `ob`/`zu` — and two dismissals retire any of them
  for good, as with every other suggestion
- **macOS calls every ALL-CAPS run correctly spelled** — it reads them as
  acronyms, so `ZZZZZ` is "German". Taken at face value that made `QWERTY` a
  real German word and offered to rewrite it as `QWERTZ`. Capitals are asked
  about in their capitalised spelling instead
- A word already real in English is left alone while the German layout is
  active, the mirror of the guard the other direction always had — `zed` was
  being offered `yed`, and `plz` was being offered `ply`
- The German pair honours your own words (`retype --dict add`) the way every
  other suggestion path does
- A word typed in capitals gets its accents back (`GRUN` → `GRÜN`): asked
  about as written, macOS answers a shouted word with `GRUS`/`BRUN` and never
  `GRÜN`
- Turning on a layout pair now implies its language, so a German word typed on
  the German layout is no longer a candidate for a Thai swap (`auf` → `ฟีด`)
- `tools/bench_fp.py` read this machine's own settings, so its published
  numbers moved whenever a language was turned on; it measures the shipped
  rules again

### Accepting a suggestion
- Accepting no longer always appends a space: Thai is written without spaces
  between words, and one was being inserted into the middle of a Thai sentence

## [0.6.5] — Unreleased

The program knows five languages now, so a name that says only *EN* and *TH*
was telling users something untrue. Renaming it is also the last quiet moment
before v0.7 rebuilds the layout machinery underneath.

**ENTHswap is now Retype.** Command `retype`, `Retype.app`,
`com.user.retype`, `~/Library/Logs/retype.log`, `RETYPE_DATA_DIR`.

### Changed
- The menu-bar item is an icon instead of the text badge `ก⇄A` — the `keyboard`
  SF Symbol, drawn as a template so it follows the menu bar's own tint in light
  mode, dark mode and while the menu is open. Paused dims the same symbol
  rather than swapping it, which is the usual menu-bar idiom for "off"
- The app has an icon of its own, rendered from that same symbol by
  `tools/make_icon.py` during `build_app.sh` (generated, not checked in)
- `install.sh` finds the old LaunchAgent and symlink, takes them down, and says
  in advance that macOS will ask for Accessibility again
- `setup_app.py`'s `VERSION` had been stuck at 0.3.0 since that release; it is
  read from one place now

### Upgrading
- **Accessibility has to be granted again.** The bundle identifier changed, so
  macOS treats Retype as a different app from ENTHswap. The old entry in
  System Settings can be deleted
- Nothing else is lost: history, your own words, learned exclusions and
  settings are all found where they were, and an Application Support directory
  written by the old app is moved across once — never over data already there
- A daemon still running under the old name is recognised and stopped, so an
  upgrade cannot leave two event taps rewriting the same word — `retype --stop`
  unloads the LaunchAgent under either label, or its `KeepAlive` would restart
  the daemon it had just reported as stopped (code review)

### Unchanged
- Every measurement: recall_th 96.6%, recall_en 99.9%, fp_short 76.63/1000,
  fp_tokens 0, recall_mix 100%, fp_mix 0.50/1000, fp_foreign 0, recall_acc 100%
- All 318 tests from v0.6.0, plus 16 for the rename and the menu bar

## [0.6.0] — Unreleased

Thai and English were never the whole story: a French or German word typed on
the same QWERTY keyboard looked like nonsense to the daemon, and an accent
skipped in a hurry stayed missing.

| | 0.5.0 | 0.6.0 |
|---|---|---|
| French/German words wrongly offered a Thai swap (per 1000) | — | 0.00 |
| Words typed without accents that get them back | — | 100% (11 cases) |
| Everything measured before | unchanged | unchanged |

### Added
- **Other languages you turn on** — `ENTHswap --lang add fr`, `--lang add de`,
  `--lang list`, `--lang remove`. macOS has 33 dictionaries on this Mac; any
  of them can be switched on
- Words in those languages count as intentional, so `bonjour` and `Zwiebel`
  are never offered a Thai swap (German nouns are tried capitalised too)
- **Missing accents are offered back**: `etre` → `être`, `facade` → `façade`,
  `konnen` → `können`, `uber` → `über`. Only when the word is actually
  misspelled and a guess is the very same letters with accents added — so
  `schon` (already) is never turned into `schön` (beautiful), and `uber` never
  becomes `aber`
- The accent check runs on the run loop after the space is through, never
  inside the event-tap callback, and does nothing if anything has been typed
  since. Refusing one teaches the daemon nothing about Thai swaps — an accent
  is its own kind of offer, kept out of the learned-exclusion lists
- Turning a language on or off reaches a running daemon within a few seconds;
  no restart. `--lang add en` is refused: English keeps coming from the system
  word list, because the spell checker accepts `df` and `vs`

### Changed
- `lexicon.py` gained the macOS spelling service behind a memoised wrapper
  (0.15 ms per new word, nothing once cached) and `unaccented()`
- `tools/bench_fp.py` measures the two new numbers and runs against real
  PyObjC, since the accent figures need macOS's own dictionaries

### Privacy
- Words are sent to macOS's local spelling service only for languages the user
  turned on; nothing is stored, and nothing leaves the machine

## [0.5.0] — Unreleased

One word, two layouts. The layout often switches in the middle of a word —
after the first letter, before the last, more than once — and until now the
daemon threw away everything typed before the switch.

| | 0.4.0 | 0.5.0 |
|---|---|---|
| English words typed across a layout switch, read back correctly | — | 100% |
| Letter runs that are not words, typed across a switch, wrongly offered | — | 0.5 per 1000 |
| Thai recall (TNC-weighted) · English recall · short-pair noise | 96.6% · 99.9% · 76.6/1000 | unchanged |

### Added
- `mixed.py` reads a whole run as one word: Thai characters become their keys,
  ASCII is tried both as itself and as what the Thai layout prints for some key
  (Shift+M types `?`). `vำพหรนื` → `version`, `อำพหรนn` → `version`,
  `veพหion` → `version`, `8รับ` → `ครับ`
- Your own words work the same way, which is what makes `?ฟแแั` → `Maccy`
  work while typing, not only in the dictionary file
- `tools/typebench.py` — type a line into a make-believe document and see what
  the daemon leaves behind. No permissions, no real keyboard; the scenario
  tests in `tests/test_typebench.py` run on it
- `tools/bench_fp.py` — the numbers above, measured on the spot, with
  `--check` to fail when a change makes any of them worse

### Changed
- The buffer keeps the whole run instead of dropping what came before a layout
  switch. Two readings then compete — the text since the switch, and the whole
  run — and the mixed one has to be clearly better (it replaces more)
- A switch only counts as a word boundary when **both** sides are words on
  their own, so `helloดนสกำพ` stays two words
- A run with a digits-or-symbols-only piece is left alone unless the result is
  a word you added yourself: `8รับ` is a number next to Thai (a price, a list
  item) far more often than it is `ครับ` mistyped, and `ครับ` is common enough
  that it would otherwise interrupt constantly (Thai validator review). With a
  letter in the piece it works again: `8iับ` → `ครับ`, `lวัสดี` → `สวัสดี`
- After a backspace inside a run, the daemon still knows what is in front of
  the caret and keeps separating the suggestion from it

## [0.4.0] — Unreleased

Until now the daemon forgot every swap the moment it made it, and only knew
words that some dictionary already had.

### Added
- **Swap History** — every suggestion you answer is remembered (accepted or
  dismissed), searchable in a window from the menu bar or **Ctrl+Opt+H**.
  Copy the swapped word or the original, add a word to your dictionary, or
  tell it never to suggest that again. "Clear all" empties it
- **My Words** — your own dictionary, for words no corpus has: names, brands,
  loanwords. You type the word as you write it and the daemon works out what
  it looks like on the other layout: `Maccy` → `?ฟแแั`, `หมาล่า` → `s,k]jk`
  (upper, lower and Title spellings are all matched). Words you add are also
  treated as intentional, so they are never flagged themselves
  - `ENTHswap --dict list | add <word> [-f] | remove <word>`
  - `ENTHswap --history [n] | clear`
  - A word whose twin is an everyday word ("it" types as ระ) is refused until
    you insist with `-f`; a rarer collision ("so" types as หน) is added with a
    warning
- `tools/dump_layout.py` — prints what any installed layout types, key by key;
  the Kedmanee tables are generated from it rather than typed by hand

### Changed
- `keyboard_map.KEDMANEE_FULL` covers every printable key, including those the
  Thai layout maps to ASCII (Shift+M → `?`), Thai digits or ฿. `EN_TO_THAI` is
  unchanged and still drives both suggestion directions
- Data files are written atomically and 0600 (`jsonstore.py`); `user_learned.json`
  gets this too
- Settings gain `history_enabled` (default on)

### Privacy
- The history is a record of words you typed. It lives in DATA_DIR at 0600,
  holds at most 300 entries, never reaches the log, and can be cleared or
  switched off

## [0.3.0] — Unreleased

Makes the daemon something to live with rather than a script to babysit.

### Added
- **ENTHswap.app** (`build_app.sh`): a py2app bundle with its own Python,
  ad-hoc signed, no Dock icon. The Accessibility grant now belongs to the app,
  so a `brew upgrade` of Python no longer silently revokes it (the v0.1 log
  showed ~11 hours spent waiting for a lost grant). `install.sh` runs the app
  when it has been built, and falls back to `main.py` otherwise
- **Menu-bar item** `ก⇄A`: shows running / paused / needs-permission; Pause and
  Resume; Open Accessibility Settings; Open Log; Quit. Quit stays quit — the
  LaunchAgent only restarts a crash
- **Popup at the caret**: placed just below the text being typed when the app
  reports its caret through Accessibility (TextEdit, most native apps), flipped
  above near the screen bottom, and back at the old position otherwise (Zed,
  terminals, some Electron apps)
- macOS's own Accessibility prompt appears when permission is missing

### Changed
- Logging: timestamped lines, rotated at 512 KB × 3 files, written by the
  daemon to `~/Library/Logs/en-th-word-swap.log`; launchd's own output moves to
  `en-th-word-swap.launchd.log`
- Waiting for Accessibility permission no longer blocks the main thread, so
  the menu bar works while waiting
- Data (settings, learned words, slang cache, PID file) is located through
  `paths.DATA_DIR`; the LaunchAgent keeps it in the project's `cache/`

### Upgrade notes
- Re-run `install.sh` to get the new LaunchAgent (KeepAlive, log file, data
  directory). After each `build_app.sh`, grant Accessibility to ENTHswap.app
  again — an ad-hoc signature changes with every build

## [0.2.0] — Unreleased

Most Thai words were impossible to catch before: the keyboard map covered only
the letter keys, so any word needing the number row (ค ต จ ข ช ภ ถ ุ ึ) or
Shift (เป็น, ธนาคาร) was invisible to Direction B. Measured against the
PyThaiNLP word list, weighted by Thai National Corpus frequency:

| | 0.1.1 | 0.2.0 |
|---|---|---|
| Thai words typed on the EN layout that are suggested back | 52.8% | 96.4% |
| English tokens wrongly offered a Thai word (per 1000) | 1.89 | 0.55 |
| English words typed on the Thai layout that are suggested | 66.6% | 76.7% |
| … of which Capitalised | 0% | 63.5% |

### Added
- Number row and Shift layer in the Kedmanee map, checked against the
  installed macOS "Thai" layout. คน, จะ, ขอ, ต้อง, ครับ, ค่ะ, เป็น, ขอบคุณ,
  ธนาคาร and most everyday words are now caught
- Direction A suggests Capitalised and UPPERCASE English (`Folder`, `HELLO`),
  keeping the case typed

### Changed
- Two-key inputs are suggested only when the Thai word is common (Thai National
  Corpus frequency ≥ 2000, plus the chat particles ปะ งง ฮะ). `vs` → อห, `ll` →
  สส and `ir` → รพ no longer interrupt; `df` → กด and `0t` → จะ still do
- Input made only of number-row keys (`85`, `2024`) is a number, never Thai
- Number + unit and model tokens (`8k`, `mp4`, `1080p`, `i5`, `i7`, `g8`, …) count
  as intentional English — each of these otherwise lands on a common Thai word

### Known limits
- `df` → กด (the example in CLAUDE.md) is still not offered on machines whose
  Wiktionary slang cache lists `df`; it counts as intentional English there

## [0.1.1] — Unreleased

Bug-fix release from the 2026-09-19 review. No new features.

### Fixed
- The daemon could keep running but stop seeing keys: macOS disables an event
  tap whose callback stalls. The callback now re-enables the tap when told it
  was disabled, and Accessibility queries time out after 0.25 s instead of ~6 s
- A mouse click now resets the word being typed, so accepting a suggestion can
  no longer delete characters in a different field or position
- Accepting a suggestion no longer inserts a space before the word at the start
  of a line or after punctuation; a Thai result never gets a leading space
- A stale PID file can no longer make the daemon or `ENTHswap --stop` /
  `--status` signal or report an unrelated app that reused the PID
- Turning auto-start off (`--setting`, or option 2 in `install.sh`) now survives
  a logout; previously the agent started again at the next login
- The daily updater no longer reports a Thai corpus update that never happened
  (PyThaiNLP has no downloadable `words_th`), and a failed slang fetch is
  reported as failed. A fresh slang list is used without restarting

### Security
- `[learned]` log lines no longer contain the dismissed or accepted word
- An app too slow to answer Accessibility is treated as a password field, so
  the daemon stays silent rather than guessing it is safe

## [0.1.0] — 2026-06-03

First stable release (supersedes the `v0.1.0-beta` pre-release). A macOS
background daemon that fixes accidental wrong-language typing in both
directions, using the Kedmanee EN↔TH keyboard mapping.

### Added
- Bidirectional word-swap suggestions:
  - **Direction A** — Thai typed by mistake → suggests the English word
    (e.g. `ดนสกำพ` → `folder`)
  - **Direction B** — English typed by mistake → suggests the Thai word
    (e.g. `df` → `กด`)
- Floating `SuggestionOverlay` (non-activating `NSPanel`, never steals focus,
  shows on every Space/Desktop)
- Configurable accept key (Space / Enter) and dismiss behaviour
  (Esc, optional Backspace) via the `ENTHswap --setting` wizard
- `ENTHswap` CLI: run, `--stop`, `--status`, `--setting`, `--install`,
  `--uninstall`, `--update`
- Auto-start on login through a LaunchAgent
- Thai validation via the PyThaiNLP corpus with a structural fallback when the
  package is absent; `UserTracker` learns per-user dismissals as exclusions
- Daily Wiktionary corpus updater (network limited to once per 24h)
- Test suite (94 tests; CGEventTap always mocked)

### Fixed
- **BUG-1** — suppress suggestions while a terminal app is frontmost, so a
  suggestion can no longer be injected into a `sudo`/`ssh`/`mysql` password
  prompt (terminals hide secure fields from Accessibility)
- **BUG-2** — a brand-new word typed immediately after a dismiss is eligible
  for suggestions again (the dismiss no longer swallows its Space)
- **BUG-3** — words beginning with `ๆ` (maiyamok) are rejected by the no-corpus
  structural fallback
- **BUG-9** — synthetic (injected) events are identified by a source tag
  (`kCGEventSourceUserData`) instead of a counter, removing a race with async
  `CGEventPost` that could suppress a real keystroke or re-process an injected one
- **BUG-10** — the PID takeover (kill previous instance + write PID) is
  serialized with an exclusive file lock, so two simultaneous starts can't both
  survive as duplicate daemons

### Security
- Never logs raw keystrokes
- Silent pass-through in password fields (`AXSecureTextField`) and terminal apps

[0.1.0]: https://github.com/Vanler01/en-th-word-swap/releases/tag/v0.1.0
