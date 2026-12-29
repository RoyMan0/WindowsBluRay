# Third update: discs that are ready when you press Play

Two logs from a real Windows PC show where the wait before a movie comes from. This update hides most of it, removes a freeze, and makes test reports easier.

**How to work**

- Do the phases in order: 23 to 27 in `PLAN.md` section 12. For each item: write a failing test first, change the code, then tick the box here.
- An existing test may be changed only where an item says the behavior changes. Never weaken any other test.
- After each phase, `.venv/bin/python tools/check.py` must pass.
- All rules in `AGENTS.md` still apply. Where this file and `PLAN.md` or `UPDATE2.md` differ, this file wins.
- The tests also run on real Windows in CI. A test must not depend on Linux paths, on `sys.platform` being `linux`, or on an invented DLL that cannot be loaded there. Fake `ctypes.WinDLL` and `winapi` functions instead.
- Items marked **Fact** were checked in the source of the pinned mpv or in real logs. Do not "correct" them from memory.

**What was measured**

| Step after a click on Play or Disc menu | 4K disc | TV disc, 38 titles |
|---|---|---|
| The user's unlocking library opens the disc | 16.4 s | 19 s |
| mpv reads the details of every title | under 0.4 s | 16 s |
| First picture | under 0.5 s | 2 s |

---

## Part A: the player never blocks while a disc opens (phase 23)

**Facts**

- mpv opens a disc on its own thread. While that runs, mpv still answers property changes. But `stop`, a second `loadfile` and `terminate` cancel the opening, and mpv then waits for that thread to end. The disc library cannot be interrupted, so this wait can last 40 seconds.
- python-mpv calls are synchronous. Any call made during that wait blocks the UI thread. Today the window freezes when the user presses Back while a disc opens and then presses Play.
- After `stop` on a loaded file, mpv sends `END_FILE`. It sends `FILE_LOADED` or `END_FILE` when an opening ends.

- [x] **A1. One state for the file in mpv.** Give `MpvPlayer` a private state with four values: `idle`, `opening`, `open`, `closing`.
  - `loadfile` is called only in `idle`. It sets `opening`.
  - `FILE_LOADED` sets `open`. `END_FILE`, for any reason, sets `idle`.
  - `stop` is sent to mpv only in `open`. It sets `closing`.
  - So a new disc or title is always: `stop`, wait for `END_FILE`, then `loadfile`. `END_FILE` events can then never belong to an older file.
- [x] **A2. One waiting request.** A request that cannot run now is stored in a single slot; a newer request replaces it.
  - `load_disc` in `idle` runs at once. In `opening` or `closing` it is stored. In `open` it is stored, and `stop` is sent.
  - `stop()` in `opening` empties the slot and stores "stop". In `closing` it empties the slot. In `idle` it does nothing.
  - When a file finishes opening while a stop or a load is waiting, send `stop`. When the state becomes `idle`, run a waiting load.
  - mpv events arrive on another thread. Waiting requests must run on the UI thread: emit a private signal and connect it with `Qt.ConnectionType.QueuedConnection`.
- [x] **A3. A replaced opening is silent.** Add a private flag `_quiet`. While it is set, `MpvPlayer` still updates its cached state but emits no public signal at all, `log_line` and `failed` included. It is set when a request replaces a file that is opening or open, or when `stop()` is called, and cleared when a load that the user asked for starts. An `END_FILE` with an error in a quiet file is logged as a warning, without a path, and nothing else happens.
- [x] **A4. No mpv calls in `closing`.** In that state, `_set_property` stores the value and applies it when the state becomes `idle`; the last value for a name wins. `_command` does nothing and `_get` returns `None`.
- [x] **A5. Closing the window looks immediate.** In `MainWindow.shutdown`, hide the window after everything is saved and before the player is stopped. The watchdog from `UPDATE2.md` D5 stays as it is: it ends the process when a disc is still opening.

Existing tests that load a second disc without firing the events of the first one describe the old behavior; make them fire `FILE_LOADED` or `END_FILE`. Write tests for: Back while opening, then Play; Disc menu while opening; two quick requests, where only the last one runs; an opening that fails after Back.

## Part B: open the disc in the background (phase 24)

When a disc from a drive appears on the home page, open it at once, paused and hidden. If the user then presses the button the app expected, playback starts immediately.

**Facts**

- mpv decides when it opens a disc whether the disc menu is available. A disc opened with `bd://longest` cannot switch to the menu later. It must be opened again.
- While mpv is paused, it reads ahead until its cache is full and then stops reading.
- A Java menu runs its program as soon as it is opened. It must not run behind the user's back.

- [x] **B1. `PlayerBase.prepare_disc(device, target)`.** `MpvPlayer` opens the disc as `load_disc` does, with two differences: `pause` is `yes`, and `_quiet` is set. It remembers the session: device, target, and the settings used. `load_disc` remembers the same for every file it opens; B6 needs that. If a file is open for the same device and target, do nothing. In any other state than `idle`, it uses the slot from A2, but never replaces a waiting `load_disc`. `FakePlayer` records the call.
- [x] **B2. `load_disc` takes over a prepared disc.** Taking over is possible when the file was prepared or parked (or is still opening and was not stopped), the state is `open`, the device is the same (ignore case and a trailing slash), the settings from B5 have not changed, and one of these is true:
  - the requested target equals the session's target;
  - the session's target is not `menu`, the requested target is `mpls/NNNNN`, and that number is the session's `current_playlist()`.

  If `load_disc` arrives in `opening` and a session is being prepared, store the request and decide when `FILE_LOADED` arrives. If taking over is not possible then, use the normal way: `stop`, then load.
- [x] **B3. What taking over does**, in this order: clear `_quiet`; for a target other than `menu`, seek with `absolute` to `start` if the position differs by more than 1 second; set `sid` as `load_disc` does today; set `pause` to `no`; emit the cached state again, because the page was reset: editions, tracks, chapters, duration, video information, menu active, paused (`False`), and position; emit `file_loaded` last. Keep the last chapter list in the cache for this. Setting `sid` must not undo a track that is already right.
- [x] **B4. When the app prepares.** In `MainWindow`, after a scan has put a disc on the home page:
  - Only for `SourceKind.DRIVE`, only when the setting `prepare_discs` is on, and only while the home page is shown.
  - The target is what the user is expected to press. Add `last_start: str = "movie"` to `Settings`: `Play movie`, `Resume` and `Start over` store `"movie"`, and `Disc menu` on the home page stores `"menu"`. With `start_with_menu` on, the expectation is `"menu"` too, unless a resume position exists: Resume starts the movie.
  - For `"movie"`: `longest`, or `mpls/NNNNN` when a resume position exists.
  - For `"menu"`: `menu`, but only for `MenuKind.HDMV`. For a Java menu, prepare nothing.
  - Create the player first if needed; move that code out of `_play` into one helper. If it raises, log it and prepare nothing. `Play` tries again.
  - Preparing never calls `keep_awake`, never pauses drive detection, and never leaves the home page.
- [x] **B5. Settings.** Compare `audio_language`, `subtitle_language`, `hardware_decoding` and `key_file` between preparing and taking over. If any changed, do not take over. Before every `loadfile`, also set `alang` and `slang`, because mpv is now created earlier than the first Play and a language changed on the home page must still count.
- [x] **B6. Going back keeps the disc open.** Add `PlayerBase.park()`. `MainWindow._go_home` calls it instead of `stop()` when the disc is a `DRIVE`, the setting is on, and the playback was not started with `menu`. In `open` it pauses and sets `_quiet`; the session stays and can be taken over. In `opening` it empties the slot, sets `pause` to `yes` and `_quiet`, and the opening goes on as a prepared one. In every other case `_go_home` calls `stop()` as today. After the movie has ended, nothing is prepared again.
- [x] **B7. Letting go.** Call `stop()` when the disc is removed, when another source is scanned, and when the setting is turned off. An ejected disc can make a prepared file fail; that is not an error for the user. A disc inserted while the old one is still opening is prepared afterwards.
- [x] **B8. Tell the user.** Add a signal `prepared_changed(str)` with `"opening"`, `"ready"` or `""`. It is the one signal that is sent while `_quiet` is set. The home page shows a secondary line below the buttons: `Getting the disc ready...`, `Ready to play`, or nothing. The line keeps its height when empty, so that nothing jumps. All buttons stay enabled.
- [x] **B9. The setting.** `prepare_discs: bool = True`, on the Playback tab: "Get discs ready in the background". Off means exactly the behavior after phase 23.
- [x] **B10. Log it** at INFO, seconds to one decimal: `preparing E: (longest)`, `disc prepared in 17.2 s`, `using the prepared disc`, `the prepared disc does not fit (menu requested), opening again`.

Tests must cover each button in each state (nothing prepared, opening, ready, parked), a resume position, eject while opening and while ready, a disc swap, a folder and an ISO (never prepared), a failed preparation followed by Play, and the setting turned off.

## Part C: disc menus (phase 25)

**Facts**

- mpv's `discnav prev` acts as the pop-up button. Many menus ignore it. In a real test, Esc seemed dead and the user could not leave full screen with it.
- When playback started with `bd://menu`, `discnav menu` goes back to the disc menu without opening the disc again. When it started with another target, that command does nothing.
- In four minutes, one user's mouse caused 6372 `mouse-move` commands. Each is a synchronous call on the UI thread.

- [x] **C1. Esc leaves full screen first.** In `keymap.resolve`, with a menu active: Esc in full screen gives `EXIT_FULLSCREEN`; otherwise it stays menu `prev`. Backspace does not change. Correct the tests of this key, `PLAN.md` 8.6 and `README.md`.
- [x] **C2. Back to the disc menu without waiting.** In `_on_disc_menu_during_play`, when the current playback started with `menu` and its file has loaded, save the position and send `menu_command("menu")`. If after 5 seconds no menu is active and `current_playlist()` is still the same, load `menu` as today. Leaving the page or starting something else cancels this check.
- [x] **C3. Fewer mouse messages.** In `VideoPage`, forward at most one `mouse-move` every 30 ms while a menu is active. The last position must always arrive: a timer sends it. A click first sends a waiting move, then the click. Drop a waiting move when the menu closes.

## Part D: reports from testers (phase 26)

The person who tests is not the person who reads the logs. Both logs contain the Windows user name.

- [x] **D1. A "Save logs..." button** on the About tab, next to "Open log folder". It asks where to save, with the suggestion `WindowsBluRay-logs-YYYYMMDD-HHMM.zip` on the desktop, and writes a ZIP. A failure shows a plain message and never crashes. The work is in a new file `src/windowsbluray/log_export.py`, without Qt.
- [x] **D2. Contents.** `app.log`, `mpv.log`, `mpv.previous.log` if present, and `info.txt` with: app version, Windows version, the names from `runtime.status()` with found, not found or "could not be loaded" but without paths, whether `libmmbd64.dll` is beside the exe or in the `libs` folder (its presence only), and the settings except `key_file` and `window_geometry`. Read the logs while they are in use; a missing or locked one is named in `info.txt`.
- [x] **D3. Remove personal details** with a pure function `redact(text, user, computer, home)`. Tests use invented names only.
  - Replace the home folder with `[home]`, ignoring case, with `\`, `\\` and `/` as separators.
  - Replace the user name and the computer name with `[user]` and `[computer]`, ignoring case, only as whole words and only when they have at least 3 characters.
  - Replace the folder name that follows `Users` in any Windows path with `[user]`, also when it is not the current user or has spaces. `tools/check_public.py` rejects such paths in any file, so tests build them from parts.
  - Replace the drive number in `id=7F00AA11BB22` (8 or more hexadecimal digits) with `id=[drive]`.
  - File names in the ZIP and `info.txt` contain no user name either.
- [x] **D4. Keep the log of the last run.** mpv empties `mpv.log` at every start, so the log of a crash is lost when the user starts the app again. In `configure_logging`, before mpv exists, rename `mpv.log` to `mpv.previous.log` and replace an older one. An error is logged and ignored. Apply the size limit after the rename to `app.log` only. `--self-test` renames nothing.
- [x] **D5. Log the session** at INFO in `app.log`, without paths: app version and Windows version at start; Java menus ready, or the reason why not; disc found and disc removed, with the drive letter; what the user started (movie, resume, start over, menu, title number); disc menu active and not active; back to the home page; errors shown, with their title.

## Finish (phase 27)

- [x] Confirm in the code that every ticked item above is done and has a test.
- [x] Read parts A and B once more against `mpv_player.py`: no path may call `loadfile`, `stop` or `terminate` in `opening`, except `shutdown`.
- [x] Set the version to `0.2.0` in `pyproject.toml`, `src/windowsbluray/__init__.py` and `PLAN.md` section 4, so that a tester can see which build is running.
- [x] Run `tools/screenshots.py`. The home page with the new line and the settings dialog must fit at their minimum sizes.
- [x] Update the parts of `PLAN.md` that are no longer true (sections 3, 4, 6.1, 6.5, 7.1, 7.4, 8.4, 8.6, 8.8), `README.md`, and `docs/WINDOWS_TESTING.md`: background opening with Play and with Disc menu; Back and Play again; eject, by the button on the drive and in Windows, while a disc is being prepared and when it is ready; a disc swap; closing the app while a disc opens; Esc in a menu in full screen; saving the logs.
- [x] Update `PROGRESS.md`, including "Needs Windows check": the picture appears when the prepared, hidden video page is shown; the drive's eject button works while a disc is ready; how much time a second opening of the same disc takes.
- [x] `tools/check.py` passes, everything is committed locally, nothing is pushed.
