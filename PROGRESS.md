# Progress

The build follows `PLAN.md` section 12. A phase is ticked only when
`.venv/bin/python tools/check.py` exits 0 and the phase is committed.

## Phases

- [x] Phase 0, setup
- [x] Phase 1, disc parsing
- [x] Phase 2, support code
- [x] Phase 3, player
- [x] Phase 4, home screen
- [x] Phase 5, playback screen
- [x] Phase 6, info and settings
- [x] Phase 7, visual check
- [x] Phase 8, packaging
- [x] Phase 9, final review
- [x] Phase 10, fixes A
- [x] Phase 11, fixes B1 to B6
- [x] Phase 12, fixes B7 to B11
- [x] Phase 13, fixes C
- [x] Phase 14, fixes D
- [x] Phase 15, fixes E
- [x] Phase 16, fixes final check
- [x] Phase 17, update A
- [x] Phase 18, update B
- [x] Phase 19, update C
- [x] Phase 20, update D
- [x] Phase 21, update E
- [x] Phase 22, update final check
- [x] Phase 23, ready discs A
- [x] Phase 24, ready discs B
- [x] Phase 25, ready discs C
- [x] Phase 26, ready discs D
- [x] Phase 27, ready discs final check

## Decisions

- Review of phases 23 to 27. Fixed, each with a test that failed before:
  (1) `END_FILE` arriving before the `stop` call returned left the player in
  `closing` for ever; the state now changes before the call, under a lock.
  (2) A disc swapped while the old one was opening was taken for the old one;
  `stop()` during an opening now drops the session. (3) The fallback of C2
  took over the playing file instead of loading the menu; only prepared or
  parked files are taken over in `open`. (4) Turning off "Get discs ready"
  during a movie stopped it. (5) Starting the same movie from the menu within
  5 seconds loaded the menu again. (6) "Disc menu" while paused stayed paused.
  (7) A title picked while the disc was opening could cause a second opening,
  because the title list arrives after `FILE_LOADED`. (8) With a resume
  position and "start with disc menu", the menu was prepared although Play
  resumes the movie. (9) Subtitles turned off after preparing stayed on, and
  a finished "Buffering" could stay on screen. (10) The log cleaner could
  swallow lines after a user folder at the end of a line. The state machine
  was also run with random requests against a real libmpv on Linux, with slow
  and failing sources instead of discs: about 380 openings, never stuck.

- Phase 27 plan, decided up front: `UPDATE3.md` section Finish only, seven
  items. (1) Confirm in the code that every ticked item of Parts A to D is
  done and has a test: two parallel read-only audits (A+B, C+D), each citing
  the implementation site and the covering test per item, followed by direct
  spot checks of the cited test names and code sites. (2) Re-read Parts A
  and B against `mpv_player.py`: no path may call `loadfile`, `stop` or
  `terminate` in `opening`, except `shutdown`; the result is recorded here,
  and a pinning test locks the rule so a future change cannot break it.
  (3) The version becomes `0.2.0` in `pyproject.toml`,
  `src/windowsbluray/__init__.py` and `PLAN.md` section 4. (4) Run
  `tools/screenshots.py`; the home page gains the UPDATE3 B8 prepared-line
  states (`Getting the disc ready...`, `Ready to play`) so the new line is
  rendered and the geometry pass of `tests/test_visual.py` covers it at the
  800 x 500 minimum, and the settings-about state is regenerated with the
  Phase 26 "Save logs..." button (the PNGs on disk predate it). The PNGs are
  verified non-blank by pixel analysis, since this session cannot view
  images. (5) The stale parts of `PLAN.md` (sections 3, 4, 6.1, 6.5, 7.1,
  7.4, 8.4, 8.6, 8.8, plus any other section found stale) are updated, with
  `README.md` and `docs/WINDOWS_TESTING.md` gaining the named scenarios:
  background opening with Play and with Disc menu; Back and Play again;
  eject, by the button on the drive and in Windows, while a disc is being
  prepared and when it is ready; a disc swap; closing the app while a disc
  opens; Esc in a menu in full screen (the Phase 25 hold-over); saving the
  logs. `UPDATE3.md` wins over `PLAN.md`, so the Finish section explicitly
  asks for these edits; no edit reformats untouched text and `ruff` is never
  run on `PLAN.md`. (6) `PROGRESS.md` gains the Phase 27 notes and the
  three named "Needs Windows check" items. (7) `tools/check.py` passes;
  the commit belongs to the runner (this session must not touch git), like
  Phases 9, 16 and 22.
- Phase 27 implementation notes, recorded as the work landed. (1) The audit:
  two read-only subagent audits covered all 23 ticked `UPDATE3.md` items —
  Parts A+B (15 items) and C+D (8 items) — each citing the implementation
  site and the covering test per item. Every item came back OK; no test
  contradicts the new behaviour, and the cited test names and code sites
  were spot-checked directly. Four minor observations remained: the A2
  `QueuedConnection` is exercised through `processEvents()` rather than
  asserted directly; the B5 settings signature covers four settings but
  only `hardware_decoding` is exercised as a changed one; `stop()` in idle
  also clears an undelivered request — a deliberate, tested refinement of
  the spec's "does nothing"; and `_begin_prepare` did not apply the menu
  target's `sid auto` rule. The last was a real deviation from B1 ("opens
  the disc as `load_disc` does"), so `_begin_prepare` now sets `sid` to
  `auto` for the menu target like `_begin_load`, pinned by
  `test_prepare_disc_menu_target_uses_auto_sid`; the other three are
  harmless and stay as they are. (2) The opening invariant, re-read against
  `mpv_player.py`: `loadfile` runs only in `_begin_load` and
  `_begin_prepare`, both called only from idle branches and both setting
  `opening` right before the call; all four `_command("stop")` sites are
  guarded by `state == open`; `terminate` runs only in `shutdown()`;
  `_run_pending` branches only on open and idle. The new
  `test_nothing_calls_loadfile_stop_or_terminate_while_opening` pins it:
  every public method is called while the state is `opening`, the stub sees
  no `loadfile`, no `command:stop` and no `terminate`, and then
  `shutdown()` terminates exactly once. (3) The version is `0.2.0` in
  `pyproject.toml`, `src/windowsbluray/__init__.py` and `PLAN.md` section
  4; no test pinned the old number. (4) Screenshots: `_home_state` gained
  a `prepared` parameter and `build()` the `home-preparing` and
  `home-ready` states, so the UPDATE3 B8 line is rendered and
  geometry-checked at the 800 x 500 minimum; all 26 states at both scales
  were regenerated — the settings-about PNG now carries the Phase 26
  "Save logs..." button — and all 52 PNGs were verified non-blank by pixel
  analysis. The analysis found a real tool bug: `capture()` multiplied the
  overlay positions by the device pixel ratio although the painter on a
  grabbed image already scales by it, so at 125 percent every overlay but
  the top bar landed outside the image and was clipped — the video
  screenshots had lost their bottom bar. `capture()` now passes the logical
  positions unscaled, and
  `test_the_tool_composites_overlays_at_125_percent` renders the tool in a
  child process and pins the composited bottom bar; at 100 percent the
  behaviour is unchanged. (5) Docs: `PLAN.md` sections 3 (fact 3 now names
  the C2 fast path), 4 (`log_export.py` in the layout), 6.1
  (`prepared_changed`, `prepare_disc`, `park`), 6.5 (the file state
  machine, preparing and taking over, `alang`/`slang`, the quiet file),
  7.1 (`mpv.previous.log`, the rename-then-trim order), 7.4
  (`prepare_discs`, `last_start`), 8.4 (the prepared line), 8.5 (the C2
  Disc-menu path — stale although the Finish list did not name it), 8.6
  (the C3 mouse throttle) and 8.8 (the prepare checkbox, "Save logs...")
  are updated. `README.md` gained the background opening, the no-freeze
  promise and the log saving. `docs/WINDOWS_TESTING.md` gained "##
  Background preparation" — background opening with Play and with Disc
  menu, Back and Play again, eject by the drive button and in Windows
  while preparing and when ready, a disc swap, closing the app while a
  disc opens — the Esc-in-full-screen checkbox the Phase 25 hold-over left
  here, and "## Saving logs";
  `test_windows_testing_covers_the_ready_disc_scenarios` and
  `test_readme_documents_background_opening_and_saving_logs` pin the new
  coverage. (6) The three "Needs Windows check" items the Finish names —
  the picture when the prepared, hidden video page is shown, the drive's
  eject button while a disc is ready, and how long a second opening of the
  same disc takes — already sit in the Phase 24 entry and stay open. (7)
  `tools/check.py` passes with 1097 tests; the commit belongs to the
  runner.
- Phase 26 plan, decided up front: `UPDATE3.md` Part D items D1 to D5 only,
  each with a failing test first, then the fix, then the box in `UPDATE3.md`
  is ticked. Work order follows the dependencies: D3 first (the pure
  `redact(text, user, computer, home)` in the new Qt-free
  `src/windowsbluray/log_export.py`), then D2 (the `info.txt` contents),
  then D1 (the "Save logs..." button on the About tab next to "Open log
  folder", suggesting `WindowsBluRay-logs-YYYYMMDD-HHMM.zip` on the
  desktop, writing the ZIP, a plain message on failure, never a crash),
  then D4 (the `mpv.log` to `mpv.previous.log` rename in
  `configure_logging`), then D5 (the session lines in `app.log`).
  Decisions inside the items: the redaction replaces the home folder
  first (case-insensitive, `\`, `\\` and `/` all separators, with a
  boundary so a longer folder name is not matched partly), then the user
  and computer names as whole words of at least 3 characters, then the
  folder after `Users` in any Windows path — drive-letter and UNC —
  whether it is the current user or has spaces, then `id=` plus 8 or more
  hex digits as `id=[drive]`; everything written into the ZIP (the log
  contents and `info.txt`) is redacted, and the ZIP entry names and the
  suggested ZIP name are fixed and carry no user name. `info.txt` holds
  the app version, the platform/Windows version, one row per
  `runtime.status()` component reading found, not found or "could not be
  loaded" without any path, whether `libmmbd64.dll` is beside the exe or
  in the `libs` folder (presence only), the settings except `key_file`
  and `window_geometry`, and a status line per log — a log read while
  the app or mpv still holds it open is included, a missing or locked one
  is named (`app.log`/`mpv.log` always get a line; `mpv.previous.log`
  only when present). D4: the rename happens in `configure_logging`
  before the size limit, replacing an older `mpv.previous.log`, an error
  is logged and ignored, and the size limit then applies to `app.log`
  only because `mpv.log` is gone by then; `--self-test` never calls
  `configure_logging`, so it renames nothing. D5: the start line (app
  version and platform), the Java-menus line and the error-title line
  live in `run_ui`/`MainWindow`; a new `runtime.java_not_ready_reason()`
  gives a path-free reason (the files missing, a non-ASCII path, a
  `jvm.dll` load failure, the data folder); "disc found"/"disc removed"
  use `scanner.short_source()` — a drive letter for a drive, the last
  name otherwise, never a full path; the five start kinds are movie,
  resume, start over, menu and a title number; the disc-menu active and
  not-active lines follow `menu_active_changed`; "back to the home
  page" follows `_go_home`. Tests use invented names only and build any
  `Users\<name>` path from parts, because `tools/check_public.py` bans
  such literals in any file.
- Phase 25 plan, decided up front: `UPDATE3.md` Part C items C1 to C3 only,
  each with a failing test first, then the fix, then the box in `UPDATE3.md`
  is ticked. C1: in `keymap.resolve` with a menu active, Esc in full screen
  gives `EXIT_FULLSCREEN`, otherwise it stays menu `prev`; Backspace does not
  change. The test table of this key, `PLAN.md` 8.6 and `README.md` are
  corrected (`docs/WINDOWS_TESTING.md`'s Esc scenarios are left to Phase 27,
  whose Finish section names them). C2: in `_on_disc_menu_during_play`, when
  the current playback started with `menu` (`_play_target == "menu"`) and its
  file has loaded (a new `_file_loaded` flag, set on `file_loaded`, cleared
  on every `_play` and on `_go_home`), save the position and send
  `menu_command("menu")` instead of reloading; a single-shot 5 s timer
  (`MENU_NAV_TIMEOUT_MS`) then reloads `menu` the old way only when no menu is
  active (`snapshot()["menu_active"]`) and `current_playlist()` is unchanged.
  Leaving the page (`_go_home`), starting something else (`_play`) and a
  disc removal (`_on_disc_removed`) cancel the check by stopping the timer.
  C3: `VideoPage` forwards at most one `mouse-move` per 30 ms
  (`MENU_MOVE_INTERVAL_MS`) while a menu is active: the first move of a quiet
  window goes at once and starts a cooldown; moves inside the cooldown only
  replace one pending position, and the cooldown timer sends it, so the last
  position always arrives; a click first sends a waiting move, then the
  click; a waiting move is dropped when the menu closes (`set_menu_active`
  off and `stop_playback`). The existing forwarding tests keep passing
  unchanged: a single move still goes at once and a click without a waiting
  move sends only the click.
- Phase 25 implementation notes, recorded as the work landed. C1: the new
  Escape branch sits inside the menu-active branch of `keymap.resolve`,
  before the `MENU_PREV` row, so Backspace and non-fullscreen Escape keep
  their meaning; the key table's Escape row still resolves with
  `fullscreen=False` and a new test covers both dimensions. C2: the fast
  path needs `_play_target == "menu"` and the new `_file_loaded` flag, set
  in `_on_file_loaded` and cleared in `_play` and `_go_home`; the five-second
  wait is a single-shot `QTimer` (`MENU_NAV_TIMEOUT_MS`, which the tests
  shrink to 60 ms before the window is built), and its handler reloads `menu`
  only when the video page still shows, `snapshot()["menu_active"]` is false
  and `current_playlist()` equals the playlist saved when the command went
  out. Besides the two cancellations the item names, a disc removal cancels
  the check too, because B7 already lets the player go there. The eight new
  tests cover the fast path (with the position saved and no second `load_disc`),
  the fallback reload, no fallback when the menu became active, no fallback
  when the playlist changed, the reload when the file had not loaded yet, and
  the three cancellations. C3: the throttle keeps one pending position and a
  single-shot 30 ms cooldown timer; the first move of a quiet window goes at
  once and starts the cooldown, later moves only replace the pending one, the
  timeout sends it and starts a new cooldown (so emissions stay at least one
  interval apart), a click flushes the waiting move before the click, and
  `_drop_pending_menu_move()` runs when the menu closes, when a session
  starts and when the screen is left. The five new tests shrink the interval
  to 200 ms so the windows are deterministic; the two existing forwarding
  tests pass unchanged. `tools/check.py` passes with 1031 tests; the commit
  belongs to the runner.

- Phase 24 plan, decided up front: `UPDATE3.md` Part B items B1 to B10 only,
  each with a failing test first, then the fix, then the box in `UPDATE3.md`
  is ticked. B1: `PlayerBase` gains `prepare_disc(device, target)`, `park()`
  and the signal `prepared_changed(str)`; `MpvPlayer.prepare_disc` opens the
  disc like `load_disc` but with `pause=yes` and `_quiet` set, remembers a
  session (device, target and the four settings B5 compares), does nothing
  when the same device and target are already open, and in any other non-idle
  state uses the A2 slot — never replacing a waiting `load_disc`. A new
  pending kind `("prepare", device, target)` joins `("stop",)` and
  `("load", ...)`. `FakePlayer` records both new calls. B2: `load_disc` takes
  over a prepared disc when the state is `open`, the device matches
  (case- and trailing-slash-insensitive), the four settings are unchanged and
  the target fits (equal to the session's, or the session is not `menu`, the
  request is `mpls/NNNNN` and that number is `current_playlist()`); a request
  that arrives during an opening is stored and decided when `FILE_LOADED`
  arrives, and a request that does not fit is logged and stops, then loads.
  B3: taking over clears `_quiet`, seeks with `absolute` to `start` when the
  position differs by more than 1 s (non-menu targets), sets `sid` as
  `load_disc` does — but keeps a specific subtitle track that is already
  chosen — sets `pause` to `no`, re-emits the cached editions, tracks,
  chapters (the last chapter list is now cached), duration, video info, menu
  active, paused (`False`) and position, and emits `file_loaded` last. B4:
  `MainWindow` prepares after a scan put a disc on the home page, only for
  `SourceKind.DRIVE`, only with `prepare_discs` on and only while the home
  page is shown; the expected target comes from the new `Settings.last_start`
  (`"movie"` from Play movie / Resume / Start over, `"menu"` from Disc menu,
  `"menu"` also with `start_with_menu`), `"movie"` means `longest` or
  `mpls/NNNNN` with a resume entry, `"menu"` only for `MenuKind.HDMV` (a
  Java menu is never prepared — it would run behind the user's back). The
  player attachment moves out of `_play` into one `_ensure_player()` helper;
  a failure is logged, prepares nothing, and Play tries again. Preparing
  never calls `keep_awake`, never pauses drive detection, never leaves the
  home page. B5: the session comparison uses `audio_language`,
  `subtitle_language`, `hardware_decoding` and `key_file`; because mpv is
  created earlier than the first Play now, `alang` and `slang` are set before
  every `loadfile` — through the `options/` property namespace, the mechanism
  python-mpv's own `m[name] = value` uses (a plain `alang` property does not
  exist in libmpv), so a language changed on the home page still counts. B6:
  `park()` pauses and sets `_quiet` in `open` (the session stays), empties the
  slot, sets `pause=yes` and `_quiet` in `opening` (the opening goes on as a
  prepared one) and falls back to `stop()` in every other state;
  `_go_home` calls it instead of `stop()` for a `DRIVE` disc with the setting
  on and a playback not started with `menu`; after the movie ended the state
  is already `idle`, so nothing is prepared again. B7: `stop()` on disc
  removal, on scanning another source and when the setting is turned off; a
  prepared file's failure after eject is the A3 quiet warning, never an error
  screen; a disc inserted while the old one still opens is prepared afterwards
  (the waiting prepare runs when the state becomes `idle`). B8: the new
  `prepared_changed(str)` signal — `"opening"`, `"ready"`, `""` — is the one
  signal sent while `_quiet` is set; the home page shows a secondary line
  below the buttons (`Getting the disc ready...`, `Ready to play`, or
  nothing) that keeps its height when empty; all buttons stay enabled. `"ready"`
  is only emitted when no other request waits in the slot, so a discarded
  preparation never flashes it. B9: `prepare_discs: bool = True` with the
  checkbox "Get discs ready in the background" on the Playback tab; off means
  exactly the phase-23 behaviour. B10: the four INFO lines —
  `preparing E: (longest)`, `disc prepared in 17.2 s`, `using the prepared
  disc`, `the prepared disc does not fit (menu requested), opening again` —
  the reasons in brackets are `another disc`, `changed settings`,
  `menu requested` or `a different target`. Tests cover each home button in
  each preparation state, a resume position, eject while opening and while
  ready, a disc swap, a folder and an ISO (never prepared), a failed
  preparation followed by Play, and the setting turned off.
- Phase 23 implementation notes, recorded as the work landed. A1: `MpvPlayer`
  has a private `_file_state` with the four values `idle`, `opening`, `open`,
  `closing` (module constants `_FILE_IDLE` and friends); `loadfile` runs only
  in `idle` via `_begin_load` and sets `opening`; `FILE_LOADED` sets `open`;
  `END_FILE` for any reason sets `idle`; `stop` is sent to mpv only in `open`
  and sets `closing`. A2: one `_pending` slot holds `("stop",)` or
  `("load", device, target, start)`; a newer request replaces it. `load_disc`
  runs at once in `idle`, is stored in `opening` or `closing`, and in `open`
  is stored while `stop` goes out. `stop()` in `opening` replaces the slot
  with "stop", in `closing` and `idle` empties it. `_run_pending`, connected
  to the private `_pending_ready` signal with `Qt.ConnectionType.QueuedConnection`,
  runs the waiting request on the UI thread: in `open` it sends `stop` (the
  waiting load stays for the `idle`), in `idle` it applies the deferred values
  and runs a waiting load. Two race pins beyond the letter of the spec: a
  load that runs at once in `idle`, and a `stop()` in `idle`, both clear the
  slot, so a request whose queued delivery has not happened yet cannot run
  afterwards ("a newer request replaces it"). A3: `_quiet` guards every public
  emit — `log_line`, `failed`, `ended`, `file_loaded`, and every property
  signal — while the cached state keeps updating; it is set when a request
  replaces an opening or open file or when `stop()` is called, and cleared in
  `_begin_load`; an `END_FILE` with reason ERROR in a quiet file logs one
  warning whose message has every path-like token replaced by `[path]`
  (`_redact_paths`). A4: in `closing` `_set_property` stores into `_deferred`
  (the last value per name wins), `_command` does nothing and `_get` returns
  `None`; `_apply_deferred` runs when the state becomes `idle` in
  `_run_pending`, and also at the start of `_begin_load` so a value cannot be
  lost when a load starts before the queued delivery (pinned by
  `test_deferred_values_survive_an_immediate_load`). A5: `MainWindow.shutdown`
  calls `self.hide()` after `_save_progress()`/`_save_geometry()` and before
  the watchdog and the player stop; the UPDATE2 D5 watchdog is untouched.
  Tests: 19 new tests in `tests/test_mpv_player.py` (including the four the
  spec names — Back while opening then Play, Disc menu while opening, two
  quick requests where only the last runs, an opening that fails after Back)
  and one in `tests/test_main_window.py`; the three existing tests that load a
  second disc without firing the first one's events now fire `FILE_LOADED`/
  `END_FILE` and pump with `qapp.processEvents()`, with every original
  assertion kept. The queued delivery needs an event loop, so the tests that
  need it take the pytest-qt `qapp` fixture; emitting a queued signal without
  a QApplication was verified safe (the event is dropped). The state machine
  leans on real mpv delivering `FILE_LOADED`/`END_FILE` — see "Needs Windows
  check". `tools/check.py` passes with 948 tests; the commit belongs to the
  runner.
- Phase 23 plan, decided up front: `UPDATE3.md` Part A items A1 to A5 only,
  each with a failing test first, then the fix, then the box in `UPDATE3.md`
  is ticked. A1: `MpvPlayer` gets a private file state with the four values
  `idle`, `opening`, `open`, `closing` — `loadfile` runs only in `idle` and
  sets `opening`; `FILE_LOADED` sets `open`; `END_FILE` for any reason sets
  `idle`; `stop` is sent to mpv only in `open` and sets `closing`, so a new
  disc or title is always stop, wait for `END_FILE`, then load, and an
  `END_FILE` can never belong to an older file. A2: one waiting-request
  slot — `load_disc` runs at once in `idle`, is stored in `opening` or
  `closing`, and in `open` is stored while `stop` is sent; `stop()` in
  `opening` empties the slot and stores "stop", in `closing` empties it, in
  `idle` does nothing; when a file finishes opening while a stop or a load
  waits, `stop` goes out, and when the state becomes `idle` a waiting load
  runs. mpv events arrive on another thread, so waiting requests run on the
  UI thread through a private signal connected with
  `Qt.ConnectionType.QueuedConnection`. A3: the private `_quiet` flag —
  while it is set the player keeps updating its cached state but emits no
  public signal at all, `log_line` and `failed` included; it is set when a
  request replaces an opening or open file or when `stop()` is called, and
  cleared when a load the user asked for starts; an `END_FILE` with an
  error in a quiet file is logged as a warning without paths and nothing
  else happens. A4: in `closing` `_set_property` stores the value (the last
  per name wins) and it is applied when the state becomes `idle`, `_command`
  does nothing and `_get` returns `None`. A5: `MainWindow.shutdown` hides
  the window after everything is saved and before the player is stopped;
  the UPDATE2 D5 watchdog stays as it is. Existing tests that load a second
  disc without firing the first one's events describe the old behavior and
  are corrected to fire `FILE_LOADED` or `END_FILE` (UPDATE3 says so); new
  tests cover Back while opening then Play, Disc menu while opening, two
  quick requests where only the last runs, and an opening that fails after
  Back. Because the queued signal needs an event loop, the player tests
  that need delivery take the pytest-qt `qapp` fixture and pump with
  `processEvents()`; emitting a queued signal without a QApplication was
  checked to be safe (the event is dropped, never a crash).
- Review after Phase 22: `tools/fetch_java.py` was run on Linux against the
  real servers with a real JDK 17. It produced 759 and 33 classes, as planned.
  Running it on Windows and in CI still needs a check. The review also fixed
  the short path of the disc data folders, clicks through the toast, a disc
  swapped during a scan, and runtime tests that could only pass on Linux.

- Phase 22 plan, decided up front: `UPDATE2.md` section Finish only, five
  items. (1) Confirm in the code that every ticked item of Parts A to E is
  done and has a test: three parallel read-only audits (A+B, C, D+E), each
  citing the implementation site and the covering test per item, followed by
  direct spot checks of the cited test names and code sites. (2) Run
  `tools/screenshots.py` and confirm the "more" popup fits at 800 x 500,
  scrolling if needed — verified programmatically, this session cannot view
  images: the visual test already builds every state at the 800 x 500
  minimum and pins that no overlay hangs outside the window; a new pinning
  test will assert the more popup's capped height and its scroll area at
  that size, and the regenerated PNGs get analysed for non-blankness. (3)
  Update the `PLAN.md` sections that `UPDATE2.md` lists as no longer true
  (2, 3, 6.5, 7.2, 8.4, 8.5, 8.6, 8.8, 9, 11) — `UPDATE2.md` wins over
  `PLAN.md`, and its Finish section explicitly asks for this, so the earlier
  "the spec must never be modified" note (which was about `ruff format`
  mangling fenced blocks) does not block careful, targeted edits; no edit
  reformats untouched text. Any other section found stale gets the same
  treatment and is recorded here. (4) Update `PROGRESS.md` including "Needs
  Windows check", stating plainly that nothing about Java on Windows is
  confirmed until the CI build and a real disc have shown it. (5)
  `tools/check.py` passes; the commit belongs to the runner (this session
  must not touch git), like Phases 9 and 16.
- Phase 22 implementation notes, recorded as the work landed. Item 1 (the
  audit): three parallel read-only subagent audits (A+B, C, D+E) each cited
  the implementation site and the covering test per item; all 21 ticked
  UPDATE2 items (A1 to A6, B1 to B3, C1 to C4, D1 to D5, E1 to E3) came
  back OK, and the cited test names and code sites were spot-checked
  directly. The C audit's one "minor observation" (the A3 language filter)
  was checked and is a false alarm: `audio_choice.py` does filter by
  language. The A+B audit's four minor observations were resolved as
  follows. (a) `tools/screenshots.py` has no dedicated A6 state diff: the
  existing `video-more-popup` state renders through the real
  `VideoPage._on_more_requested()` API, so the A6 brightness row appears in
  it — no change needed. (b) `TOAST_MS = 2000` was not asserted anywhere:
  added `test_toast_default_duration_is_two_seconds` to
  `tests/test_overlay.py`. (c) The `button_text` default `"Close"` was not
  asserted: `test_message_sets_title_and_detail` now pins it. (d)
  `scanner.py` interpolated the raw `OSError` text into its two WARNING
  lines, and an `OSError`'s text carries the full file name — which would
  leak a full path into the log and break B2's rule on a rare failure
  branch: both sites now log `exc.strerror` (or the exception class name)
  instead, and the new
  `test_an_unreadable_file_does_not_log_its_full_path` pins that no full
  path reaches the log even when `read_bytes` raises. Item 2 (the
  screenshots): `.venv/bin/python tools/screenshots.py` ran clean — 24
  states at 100 and 125 percent, 48 PNGs, every one verified non-blank by
  surface-pixel analysis (this session cannot view images). The more popup
  at 800 x 500 was measured offscreen: content height 492, popup capped to
  433, popup bottom 443 inside the window bottom 502, scroll range 0 to 59
  — it fits and scrolls, exactly as the Finish item requires. The new
  pinning test `test_more_popup_fits_and_scrolls_at_the_minimum_size` in
  `tests/test_visual.py` asserts the geometry (all 9 tests in that file
  pass). Item 3 (PLAN.md): the ten listed sections (2, 3, 6.5, 7.2, 8.4,
  8.5, 8.6, 8.8, 9, 11) were updated, plus ten more found stale and given
  the same targeted treatment, per the up-front decision: 4 (file layout:
  `tiny_disc.py`, `audio_choice.py`, `fetch_java.py`, `mpv_stub.py`,
  `surface.py`, `check_box.py`), 5.1 (`AudioStream.pid`), 5.2 (stream
  block 1 carries the stream type and the PID), 6.1 (`PlayerBase` signals
  and methods: `log_line`, `current_playlist`; no `edition_changed`), 6.2
  (`log-file` is mpv's own log, not the app log), 6.6 (the BD-J notice
  text), 7.3 (`winapi.short_path`), 7.4 (no `java_home`/`bdj_jar`
  settings), 8.3 (the toast is an `OverlayWindow`), 10 (`*.jar` in the
  banned suffixes). Every edit was targeted; no untouched text was
  reformatted, and `ruff` was never run on PLAN.md. Item 4 (this file):
  the Phase 22 notes, the "Needs Windows check" additions below and the
  phase box. Item 5: `tools/check.py` passes with 923 tests; the commit
  belongs to the runner.
- Phase 21 implementation notes, recorded as the work landed. E1:
  `disc/tiny_disc.py` holds the UPDATE2 bytes verbatim behind a public
  `write(root)` that creates `BDMV/index.bdmv` and
  `BDMV/PLAYLIST/00000.mpls`; the two new tests prove `open_source` reads
  the disc as `MenuKind.BDJ` with one title of 600 seconds, one chapter at
  0 and `is_uhd` false. E2: the self-test's new "start Java for disc
  menus" step runs between the WAV step and the shutdown. It first asks the
  new public `runtime.java_files_found()` whether the bundled pair is
  there — that check runs *before* `import mpv`, so a machine without
  libmpv still reports SKIP (a test pins that order; the first draft had
  the import first and failed on this machine) — a frozen build without
  the files fails, and a source run writes `SKIP  start Java for disc
  menus: ...` and keeps the exit code. With the files, a second
  `mpv.MPV` (the first player's options, `loglevel="trace"`, a log handler
  that only appends to a list) loads `bd://menu` from a tiny disc written
  to a `tempfile.mkdtemp` folder, and the step passes when a log line
  contains `getBdjoN(00000.bdjo)` within `SELF_TEST_JAVA_TIMEOUT_S` (30 s,
  which the tests shrink); on timeout it raises a new `StepFailure`
  carrying the last 15 lines that mention `bdj`/`bd-j`/`java`/`jvm`
  (case-insensitive), every token with a path separator replaced by
  `[path]` so no folder name reaches the report. The new `StepSkip`
  exception gives `record` its third outcome; a `StepFailure` prints its
  detail lines under the FAIL line. The second player is terminated and
  the folder deleted in a `finally`, so both happen before the first
  player's shutdown step and even after a failure. `tests/mpv_stub.py`
  gained an `auto_log` knob (like D4's `auto_end_file`) that fires trace
  lines on `loadfile`. The report grew from 13 to 14 lines, so the two
  line-count tests were updated to expect 13 OK plus one SKIP. E3: the
  README's "What works" gained the bundled Java bullet (nothing to
  install, the download is about 45 MB larger) and the disc-programs
  bullet (programs run on the PC and may try to use the internet; the app
  itself has no network access), the stale "this app does not include"
  BD-J limit is replaced by the fallback fact, and both the from-source
  and the release-build steps now run `tools/fetch_java.py`;
  `docs/WINDOWS_TESTING.md` gained a "Java (BD-J) menus" section with the
  eight E3 scenarios. Both documents are pinned by new tests in
  `tests/test_packaging.py`. One test datum had to avoid a Linux home
  directory path, which `check_public.py` bans. `__main__.py` is now about
  456 lines, past the 350 guideline for the reasons already recorded in
  Phases 3, 5, 6 and 17: the self-test is one cohesive unit and the Java
  probe is one of its steps.
- Phase 21 plan, decided up front: `UPDATE2.md` Part E items E1 to E3 only,
  each with a failing test first, then the fix, then the box in `UPDATE2.md`
  is ticked. E1: a new `src/windowsbluray/disc/tiny_disc.py` holds the
  UPDATE2 byte-for-byte disc (a BD-J `index.bdmv` and a `00000.mpls` of 600
  seconds) behind a public `write(root)` that creates `BDMV/index.bdmv` and
  `BDMV/PLAYLIST/00000.mpls`; a test proves `open_source` reads it as
  `MenuKind.BDJ` with one title of 600 seconds. E2: the self-test gains a
  "start Java for disc menus" step between the WAV step and the shutdown:
  a new public `runtime.java_files_found()` tells "the files are not here"
  from "Java could not start" — a frozen build without the files fails, a
  source run without them writes `SKIP  start Java for disc menus: ...` and
  does not fail; with the files, a second `mpv.MPV` (same options as the
  first, `loglevel="trace"`, a log handler that only appends) loads
  `bd://menu` from a tiny disc written to a temporary folder, and the step
  passes when a log line contains `getBdjoN(00000.bdjo)` within 30 seconds
  (a module constant the tests shrink); on timeout it fails with the last 15
  log lines that mention `bdj`/`BD-J`/`Java`/`jvm`, every path-like token
  replaced by `[path]` so the report never carries folder names. The second
  player is terminated in a `finally` — before the first player's shutdown
  step — and the folder is deleted even after a failure. `tests/mpv_stub.py`
  gains an `auto_log` knob (like D4's `auto_end_file`) so the stub can fire
  trace lines on `loadfile`; the report's `record` helper learns the two new
  outcomes (SKIP keeps the exit code, a StepFailure adds its detail lines
  under the FAIL line). E3: `README.md` says the Java menus work without
  installing anything, the download is about 45 MB larger, and programs on a
  disc run on the PC and may try to use the internet (the stale "this app
  does not include" BD-J limit is replaced); `docs/WINDOWS_TESTING.md` gains
  a "Java (BD-J) menus" section covering keyboard and mouse, starting the
  movie from the menu, audio and subtitles chosen in it, the P pop-up menu,
  back to the menu, a second Java disc without restarting, closing the app
  with a Java menu open, and a descriptive-track movie starting with the
  main track. Both documents get pinning tests in `tests/test_packaging.py`.
- Phase 20 plan, decided up front: `UPDATE2.md` Part D items D1 to D5 only,
  each with a failing test first, then the fix, then the box in `UPDATE2.md`
  is ticked. D1: `runtime.prepare()` step 1 looks for `java/` and `bdj/`
  beside the app, then in `app_dir()/vendor`; Java is usable when
  `java/bin/server/jvm.dll` and both `libbluray-j2se-1.5.2.jar` /
  `libbluray-awt-j2se-1.5.2.jar` exist, and then `JAVA_HOME`,
  `LIBBLURAY_CP` (the bdj folder plus a trailing backslash),
  `LIBBLURAY_PERSISTENT_ROOT` and `LIBBLURAY_CACHE_ROOT` (both folders
  created under `data_dir()/bdj`) replace any system values; a path that is
  not plain ASCII goes through the new `winapi.short_path()`
  (`GetShortPathNameW`), and a short form that is not ASCII either makes
  Java unusable with the reason "Move the app to a folder whose name has
  only English letters."; on Windows `os.add_dll_directory(java/bin)` and
  `ctypes.WinDLL(jvm.dll, winmode=0x1100)` run before libmpv loads and keep
  their references, an `OSError` is recorded and leaves playback working;
  `java_ready()` is added and the "Java" and "BD-J jar" status rows become
  one "Java menus" row. D2: `java_home`/`bdj_jar` leave `Settings` and the
  dialog; an old `settings.json` carrying them still loads. D3:
  `bdj_ready` comes from `runtime.java_ready()` after `prepare` ran; the
  disabled-menu text and the `errors.py` notice become "This disc's menu
  needs Java, which could not be started. Use All titles instead." D4: F1
  to F4 map to the `discnav` actions `red`, `green`, `yellow`, `blue` while
  a menu is active, in the key map, the video page's command table, the
  `menu_command` docstring and the README. D5: `shutdown` saves everything
  first, then a daemon thread waits eight seconds and, if the shutdown has
  not finished, logs a warning and calls `os._exit(0)` through a
  replaceable module attribute; a normal shutdown cancels it.
- Phase 20 implementation notes, recorded as the work landed. D1:
  `_find_java()` requires both folders complete in the same base (the app
  dir first, then `vendor/`); the trailing backslash on `LIBBLURAY_CP` is
  appended after the short-path conversion, never before; the persistent
  and cache folders are created only when the pair is usable and all four
  environment paths resolve to plain ASCII — otherwise nothing is written
  and the reason is recorded, because the variables are only meaningful
  with the JARs. The Windows load lives in `_load_jvm()`, its directory
  handle and DLL reference kept in module lists, and `java_ready()`
  reflects the last `prepare()` (false until it runs). The "Java menus"
  status row recomputes the file check and merges a recorded load error
  into the "Found, but could not be loaded" form of FIXES C6.
  `winapi.short_path()` returns its input on other systems and when the
  call fails. D2: the two fields and dialog rows are gone (the Disc support
  tab keeps the Key file row), the old-keys test pins that a `settings.json`
  with `java_home`/`bdj_jar` loads, and `docs/WINDOWS_TESTING.md`'s status
  row list and BD-J fallback section were corrected to match. D3: the order
  was verified — `_create_window` builds the `MpvPlayer` (whose `__init__`
  runs `runtime.prepare`) before the `MainWindow`, so `java_ready()` is the
  real result when `_build_ui` reads it; in `--demo` no player prepares, so
  `bdj_ready` stays false and a BD-J "Disc menu" stays disabled there,
  which is the honest state since Java is unverified in the demo. The home
  page text and the `errors.py` notice are now the same string. D4: the new
  `Action.MENU_RED/GREEN/YELLOW/BLUE` resolve only in the menu-active
  branch; `MpvPlayer.menu_command` already passes any action straight to
  `discnav`, so the four names needed no player change. D5: `shutdown`
  writes the resume entry and the settings (geometry included) before
  arming the daemon watchdog (`SHUTDOWN_WATCHDOG_S = 8.0`); a `finally`
  sets the event, so a finished shutdown always cancels it, and
  `closeEvent` now delegates entirely to it. Because `run_ui` calls
  `shutdown` again after `closeEvent` ran it, a `_shutdown_done` guard
  makes the second call a no-op — without it the stopped player's zero
  position would be re-saved over the real resume position. The tests
  shrink the wait to 0.1 s and replace `_exit_process`, so the test run
  never ends.
  `main_window.py` is now about 821 lines, past the 350 guideline for the
  reasons recorded in Phases 3, 5, 6, 12 and 17; `runtime.py` is about
  276.
- Phase 19 implementation notes, recorded as the work landed. C1:
  `tools/fetch_java.py` (about 400 lines, one cohesive fetch-and-build
  script like `fetch_libmpv.py`, past the 350 guideline for the reasons
  already recorded in Phases 3, 5 and 6) has two steps. Step 1 downloads
  the pinned Temurin 17 JRE, verifies the SHA-256 and unpacks it with
  `zipfile`, stripping the archive's single top folder (more than one top
  folder, an escaping path, or a missing `bin/server/jvm.dll`/`release`
  all stop the script) and keeping `legal` and `NOTICE`. Step 2 reads the
  `libbluray-j2se-<version>.jar` name out of `vendor/libmpv-2.dll` and stops
  unless it is 1.5.2, shallow-clones the libbluray 1.5.2 tag and stops
  unless the HEAD is the pinned commit, finds `javac` in
  `JAVA_HOME_17_X64`, then `JAVA_HOME`, then `PATH` (the step-1 JRE has no
  compiler), and stops unless `javac -version` says 17 — the pinned DLL
  does not support 18 or newer. The two `javac` runs use the plan's options
  and pass their files as double-quoted, forward-slashed `@list.txt` lines
  (a Windows command line would be too long and a backslash is an escape
  character there); `java-j2me` is never compiled; warnings are normal and
  only the exit code is checked. Packing splits the classes by path —
  `java/awt/` and `sun/` into the awt JAR, the `FocusEvent` and
  `CausedFocusEvent` paths out of both, everything else into the main JAR —
  each JAR starting with a CRLF `META-INF/MANIFEST.MF`; an empty JAR stops
  the script and a count that differs from the expected 759/33 prints a
  warning. The tests (42) use invented zips, a fake `git` and a fake
  `javac` and never the network; the real download, clone and build still
  need the CI run. C2: the CI `build` job runs `python tools/fetch_java.py`
  right after the libmpv fetch (the JAR build reads the version from the
  DLL) and copies `vendor\java` and `vendor\bdj` beside the exe with
  `-Recurse`; the spec's header comment lists both new folders. C3:
  `*.jar` joins `.gitignore` and the banned suffixes of
  `tools/check_public.py`, with tests for both. C4: `THIRD_PARTY.md` gains
  the Eclipse Temurin 17 entry (GPL-2.0 with the Classpath Exception, the
  exact download address, the jdk17u source) and the libbluray entry gains
  the JAR build provenance (unchanged tag-1.5.2 source, LGPL-2.1-or-later,
  plus ASM, BSD-3-Clause, `contrib/asm/LICENSE.txt`). Nothing here runs on
  a real Windows machine or against the real Adoptium/git.videolan.org
  servers; the script's network paths are covered by fakes only.
- Phase 19 plan, decided up front: `UPDATE2.md` Part C items C1 to C4 only,
  each with a failing test first, then the fix, then the box in `UPDATE2.md`
  is ticked. C1: a new `tools/fetch_java.py`, standard library only, same
  style as `tools/fetch_libmpv.py`. Step 1 downloads the pinned Temurin 17
  JRE zip, checks its SHA-256 and unpacks it with `zipfile` into
  `vendor/java` (stripping the archive's single top folder, keeping `legal`
  and `NOTICE`, and requiring `bin/server/jvm.dll` and `release` to exist
  afterwards). Step 2 reads the libbluray jar version named inside
  `vendor/libmpv-2.dll` and stops unless it is 1.5.2, shallow-clones the
  libbluray tag 1.5.2 and stops unless its HEAD is the pinned commit, finds
  `javac` in `JAVA_HOME_17_X64`, then `JAVA_HOME`, then `PATH`, and stops
  unless `javac -version` says 17, compiles `contrib/asm/src` and then
  `src/libbluray/bdj/{java,java-j2se,java-build-support}` (never
  `java-j2me`) in two `javac` runs with the plan's options, passing the
  files as quoted, forward-slashed `@list.txt` because a Windows command
  line would be too long and a backslash is an escape character there, and
  packs the two JARs into `vendor/bdj`: everything under `java/awt/` and
  `sun/` into `libbluray-awt-j2se-1.5.2.jar` except the `FocusEvent` and
  `CausedFocusEvent` paths, which stay out of both, everything else into
  `libbluray-j2se-1.5.2.jar`, each JAR starting with a CRLF
  `META-INF/MANIFEST.MF`; the script stops when a JAR would hold no classes
  and warns when the counts differ from the expected 759/33. Tests use
  small invented archives, a fake `git` and a fake `javac` and never the
  network. C2: the CI `build` job runs `python tools/fetch_java.py` right
  after the libmpv fetch and copies `vendor\java` and `vendor\bdj` beside
  the exe with `-Recurse`; the spec's header comment lists the two new
  folders. C3: `*.jar` joins `.gitignore` and the banned suffixes of
  `tools/check_public.py`. C4: `THIRD_PARTY.md` gains the Eclipse Temurin 17
  entry (GPL-2.0 with the Classpath Exception, the exact download address,
  the jdk17u source) and the libbluray entry gains the JAR build provenance
  (unchanged tag-1.5.2 source, LGPL-2.1-or-later, plus ASM, BSD-3-Clause).
- Phase 18 plan, decided up front: `UPDATE2.md` Part B items B1 to B3 only,
  each with a failing test first, then the fix, then the box in `UPDATE2.md`
  is ticked. B1: the video page arms an "opening" state when a playback
  starts (`start_playback`, which runs right before `load_disc`); a 0.5 s
  single-shot timer then shows the message overlay "Opening the disc" /
  "This can take up to a minute." only if the file has not loaded yet, so a
  fast load never flashes it. After 5 s the elapsed seconds are appended
  ("12 s") and kept current once per second; the overlay's button reads
  "Back" and goes to the home page (`go_home_requested`). An error or a
  notice replaces the message and stops the timers; `file_loaded`
  (`MainWindow._on_file_loaded` calls `video.opening_finished()`) and
  leaving the screen (`stop_playback`) end it; buffering does not replace
  it. `MessageOverlay.set_message` gains a `button_text` argument, default
  "Close". B2: `configure_logging` sets the root logger to INFO, because its
  default is WARNING and INFO messages never reached `app.log`; four INFO
  logs with seconds to one decimal — scan finished with the playlist count
  (in `DriveWorker.scan`), playlist-file read time (in the scanner),
  `load_disc` to `file_loaded` and `file_loaded` to the first position
  (both in `MpvPlayer`). A new pure `scanner.short_source()` keeps full
  paths out of the logs: the drive letter, or the last folder or file name.
  B3: the scanner reads `index.bdmv` exactly once per scan — it was read
  twice, once for the disc ID hash and once for parsing; the disc ID hash
  inputs stay identical (index bytes, then the sorted filename/content of
  the playlists), so saved positions survive. `MainWindow.scan()` skips a
  source that is already being scanned or whose disc is on screen, so an
  insert event next to the initial-path scan cannot start a second scan of
  the same disc; the pending path is cleared when the result arrives.
- Phase 18 B1/B2 implementation notes, recorded as the work landed. B1:
  `MessageOverlay.set_message` gained `button_text` (default "Close"); the
  opening message uses "Back" and emits `go_home_requested` through
  `_on_message_closed`. `VideoPage` arms the opening state in
  `start_playback` (`_start_opening`), shows the message only from a 0.5 s
  single-shot timer (`OPENING_DELAY_MS`), appends the elapsed seconds once
  `OPENING_ELAPSED_S` (5 s) and refreshes every `OPENING_TICK_MS` (1 s);
  `_message_kind` gains `"opening"`, and buffering no longer replaces it —
  only an error or a notice does, and both stop the two timers.
  `opening_finished()` (called from `MainWindow._on_file_loaded`) and
  `stop_playback()` end it for good. B2: `configure_logging()` sets the root
  logger to INFO so the timing lines reach `app.log` at all; the four INFO
  lines are "scanned <short> in X.X s: N playlists" (`DriveWorker.scan`),
  "read N playlist files in X.X s" (`scanner._read_playlists`), "file loaded
  in X.X s" and "first position after load in X.X s" (`MpvPlayer`, re-armed
  by every `load_disc`, the position line logged once per opening).
  `scanner.short_source()` splits on both separators, because the app runs
  on Windows but its tests feed it Linux paths; the scan-failure warning
  now logs the short name too, so no log line carries a full path.
  `video_page.py` is now about 728 lines and `main_window.py` about 772,
  past the 350 guideline for the reasons already recorded in Phases 3, 5,
  6 and 17; `mpv_player.py` about 593.
- Phase 18 B3 implementation notes, recorded as the work landed. B3:
  `scanner._read_index()` reads `BDMV/index.bdmv` exactly once per scan and
  hands the bytes to both `parse_index` and `_folder_disc_id`, whose hash
  inputs stay exactly as they were (the index bytes, then the sorted
  filename/content pairs of the playlists). `test_disc_id_keeps_its_hash_inputs`
  pins that recipe — it passes against the old code too, and its job is to
  fail if the refactor changes the ID, which would lose saved positions;
  `test_a_scan_reads_each_file_exactly_once` counts `Path.read_bytes` calls
  during a scan (the index used to be read twice). `MainWindow` tracks the
  in-flight scan in `_scanning_path` and skips a scan whose source is
  already being scanned or whose disc is already on screen, compared with
  `_same_root` so `E:\` and `E:` are the same drive; the pending path is
  cleared in `_on_disc_ready` and `_on_scan_failed`, so a failed scan stays
  retryable and a different source still scans.
- Phase 17 plan, decided up front: `UPDATE2.md` Part A items A1 to A6 only,
  each with a failing test first, then the fix, then the box in `UPDATE2.md`
  is ticked. A1: `MpvPlayer.load_disc` sets `aid=auto` and `sid=auto` for the
  target `menu` (other targets keep the B4 behaviour), and `MainWindow`
  remembers the playback target and never chooses a subtitle or audio track
  automatically while it is `menu`; user choices in the popups or with keys
  still apply. A2: `AudioStream` gains `pid: int = 0`; `_parse_stream_entry`
  reads stream-entry block 1 instead of skipping it — its first byte is the
  stream type, and the PID is the `u16` at offset 1 (type 1), offset 3
  (type 2) or offset 2 (types 3 and 4); any other type or a too-short block
  gives PID 0 and the title is kept. The offsets are read inside the block 1
  data, because its first byte is already the type. `tests/builders.py` gains
  `stream_type`/`pid` parameters on `audio_entry`. A3: a new pure module
  `player/audio_choice.py` holds `better_audio_track(tracks, streams)`;
  `MainWindow` calls it from `_on_tracks_changed` and `_on_editions_changed`
  (keeping `self._last_tracks`), never for the target `menu`, never for an
  ISO (no parsed titles), never after a user audio choice, at most once per
  playback, and logs the choice with language, codec and channels. A4: a
  `Toast` overlay in `overlay.py` (top centre, 2 s, no focus,
  `WA_TransparentForMouseEvents`), shown by `VideoPage` when a key or a popup
  changes an audio or subtitle track, with the same numbered label the popup
  shows (A5). A5: a pure `track_labels(tracks, kind)` numbers duplicate row
  texts from the second one on (`English`, `English (2)`) for both popups and
  the toast. A6: the brightness slider moves from `TrackPopup` to
  `MorePopup.refresh(..., brightness)`, between the Quality rows and
  "Playback info", under a "Subtitle brightness (HDR)" header;
  `TrackPopup` loses `brightness_changed` and the `brightness` argument; the
  slider row is built exactly like a `MenuRow` (same role, margins and minimum
  height) so it keeps the popup background — the darker box the owner saw came
  from the plain row not picking up the transparent-row rule. The 1 s debounced
  save is unchanged. `tools/screenshots.py`, `docs/WINDOWS_TESTING.md` and
  `README.md` are updated, and the tests that look for the slider in the
  subtitle popup are moved to the more popup.
- Phase 17 implementation notes, recorded as the work landed. A2: the PID
  offsets are read inside block 1's *data* (its first byte is the stream
  type), so type 1 reads the `u16` at data[1:3], type 2 at data[3:5] and
  types 3/4 at data[2:4]; `_stream_pid` returns 0 for any other type or a
  block too short for its type, and the title is always kept. A3: the
  integration in `MainWindow` keeps `self._last_tracks` on every track list,
  resets `_audio_choice_done`/`_user_chosen_audio` in `_play`, and calls
  `_maybe_choose_audio` from both `_on_tracks_changed` and
  `_on_editions_changed`; the automatic subtitle choice is skipped while the
  target is `menu`. The user's audio choice now goes through
  `_on_audio_selected`, which marks the choice and still applies it. A4: the
  toast is hidden again by `start_playback`, so a toast from an earlier
  playback never lingers into a new one; the placement test checks the exact
  top-centre geometry below the top bar. A6: `MorePopup.refresh` takes the
  brightness as a third argument and the slider row is built exactly like a
  `MenuRow` (role `row`, margins 12,6,12,6, minimum height 36) so it picks
  up the transparent-row rule; the value is set before `valueChanged` is
  connected, so rebuilding the popup on every open never emits a spurious
  brightness change (a test covers it). The taller more popup still passes
  the 800x500 geometry checks — placement caps the height and the scroll area
  takes over. `main_window.py` grew to about 750 lines and `video_page.py`
  to about 640, past the 350 guideline for the reasons already recorded in
  Phases 3, 5 and 6; `track_menu.py` stayed near 560 and `mpv_player.py`
  near 575. The new pure modules are small: `audio_choice.py` about 110
  lines.
- Phase 16 plan, decided up front: `FIXES.md` section Finish only — re-run
  `tools/screenshots.py`, update this file, and confirm `tools/check.py`
  passes — plus `PLAN.md`'s requirement to confirm that every ticked
  `FIXES.md` item is really fixed and has a test. The confirmation ran as
  three parallel read-only audits covering A1 to B6, B7 to C7 and D1 to E8,
  each citing the fix site and the covering test for every item, followed by
  direct spot checks: 53 cited test names confirmed to exist, the key code
  sites re-read (the `prev` disc-menu command, the playlist-0 resume rule,
  the chapter-step guards, the base64 geometry round trip, the 24 px icon
  sizes, the 36 px/12 px title-row metrics, the "Key file" labels), and the
  regenerated screenshots analysed programmatically (this session cannot
  view images): all 48 PNGs non-blank, and the empty home page's accent
  "Open folder" row centred (x 474..706 around the image centre 590),
  showing E1 in the re-rendered output. All 37 ticked items verified as
  fixed with tests; no old behaviour survives in `src/` or `tests/`.
- Phase 16 findings, recorded without code changes: the Phase 13 C7
  allow-list of deliberate test-surface accessors did not individually name
  a few of the same kind — `MessageOverlay.detail`/`has_copy_button`,
  `MenuRow.text`/`checked`, `SeekBar.position`/`duration`, the
  `VideoSurface.menu_mode` getter and `BitReader.eof`/`size`. All are used
  by the test suite and stay, per C7's decision; this note completes the
  list. The audits also flagged the unreachable `else 0` fallback in
  `ResumeStore.record` — `should_save` rejects a `None` playlist first —
  which stays as the type narrowing that lets `ResumeEntry.playlist: int`
  type-check. Current sizes: `controls.py` is 347 lines — Phase 13's C7
  dead-code removal took it back under the 350 guideline (Phase 15's E5
  edits added three lines), and `main_window.py` is now about 690.
- Phase 15 plan, decided up front: `FIXES.md` Part E items E1 to E8 only.
  Same workflow as Phases 10 to 14: a failing position test first, then the
  fix, then the box in `FIXES.md` is ticked. The rendered screenshots were
  analysed programmatically (this session cannot view images) to confirm each
  problem: the empty page's Open buttons sit at x≈33 under a centred icon
  (E1); the disc page's name, facts and buttons are stretched over the full
  height (E2) with "Disc menu" and "All titles" spanning x 33..1146 (E3);
  the control icons render about 5–12 px because the QToolButton rule gives
  a 36 px content box plus 16 px padding, so every icon button is 52 px and
  overflows the 40 px of the top bar, pushing the Back button off centre
  (E5); the subtitle popup is sized from `content_height()`, which uses the
  row `sizeHint()` and so underestimates the 36 px minimum row height, making
  the popup scroll although there is room (E7); the settings labels and
  fields start at different x positions (E8). The fixes: centre the Open
  buttons; group the disc-page content with 8–16 px spacing, vertically
  centred while the title list is closed and at the top when it is open, with
  "Disc menu" and "All titles" at natural width in one row below the main
  button row; title rows at least 36 px with 12 px side padding, "1 chapter"
  in the singular, and a bordered checkbox with a check mark; `setIconSize`
  24 px on every icon button plus a QToolButton minimum that fits the bar;
  the home page focuses "Open folder" or "Play movie" instead of leaving the
  ring on the settings button; popups sized to their content up to the
  available height with a thin arrow-less scrollbar; the settings pages
  aligned in label/field columns with "Key file" capitalised.
- Phase 15 implementation notes, recorded as the work landed. E4 adds one
  new module, `ui/check_box.py`, holding `VisibleCheckBox` — a `QCheckBox`
  that paints its own check mark over the stylesheet's bordered indicator.
  This follows the Phase 5 precedent of `surface.py`: a widget that is not
  part of the section 4 layout lives in its own module. The mark has to be
  drawn because QSS `image: url(data:...)` parses but never renders in this
  Qt build, and giving the indicator a border suppresses the native glyph.
  `home_page.py` is now about 387 lines and `settings_dialog.py` about 398,
  past the 350 guideline, each still one cohesive view for the reasons
  recorded in Phases 5 and 6; E7 leaves `track_menu.py` at about 488. E5
  lowers the QToolButton minimum to `CONTROL_MIN_HEIGHT - SPACING * 2`, a
  20 px content box plus 16 px of padding — the 36 px the QPushButton rule
  already gives — so a 24 px icon no longer overflows the 40 px of the top
  bar. E8 capitalises the runtime component name: the Disc support row read
  a lowercase "key file" while the dialog's own label was already "Key
  file", so `runtime.ComponentStatus` now reads "Key file" — sentence case,
  like "AACS library", "BD+ library" and "BD-J jar" — and the dialog label
  and file-dialog title, already "Key file", are unchanged.
- The Linux development machine runs Python 3.14.4. All pinned dependencies
  install and all tests pass on it; the code itself targets `>=3.12` per the plan.
- `tools/check_public.py` builds its banned patterns from joined pieces so the
  scanner and its tests never match their own source.
- `winapi.py` was pulled forward from Phase 2 into Phase 1 because
  `disc/scanner.py` needs `volume_label` for drive names. Phase 2 must not
  rewrite it.
- `PLAN.md` is excluded from ruff (`extend-exclude`): `ruff format` reformats
  fenced code blocks inside it. The spec must never be modified.
- MPLS interpretation fixes made while implementing section 5.2: PG/IG subtitle
  language sits at block bytes 1-3 while text subtitles (0x92) use bytes 2-4;
  `index.bdmv` version was read as a u32 there (later corrected in Phase 10,
  item A1: the version is ASCII text, read as four bytes); index playback
  objects are read at `index_start + 4` (First Playback) and `index_start + 16`
  (Top Menu). An unused `SUBTITLE_CODING` constant was dropped.
- `disc/index.py` treats playback objects whose type bits are neither 1 (HDMV)
  nor 2 (BD-J) as a bad file and returns UNKNOWN, per "a missing or bad file
  gives UNKNOWN".
- Every PlayItem body always ends with a stream table, even when all counts are
  zero (section 5.2); `tests/builders.py` emits an empty table by default.
- ISO disc names use the file stem, cleaned like folder names; the plan only
  specifies naming for drives and folders.
- The DRIVE branch of the scanner is tested on Linux with a folder literally
  named `E:`; a real optical drive needs a Windows check.
- Phase 2: `paths.data_dir()` honours `WINDOWSBLURAY_DATA_DIR` first, so every
  test points it at a temp folder and never touches the real `%LOCALAPPDATA%`.
  `app_dir()` follows `sys.executable` when frozen, else the repo root.
- Phase 2: `runtime.prepare()` sets `JAVA_HOME`/`LIBBLURAY_CP` before libmpv
  loads, returns the libmpv path it found, and raises `RuntimeMissing` when
  libmpv is absent. `import mpv` stays lazy (libmpv may be missing), so the
  module imports cleanly on the Linux dev machine.
- Phase 2: the user-library preload (`ctypes.WinDLL(..., winmode=0x1100)`) runs
  only on Windows and needs Python 3.13+; a `TypeError` fallback covers older
  interpreters. On non-Windows the step is skipped, so `runtime` imports anywhere.
- Phase 2: `runtime.status()` reports each component (libmpv, AACS/BD+ library,
  key file, Java, BD-J jar) without ever opening the key file's contents.
- Phase 2: corrupt settings/resume files are renamed to `*.broken` and replaced
  by defaults; both write atomically (temp file then `os.replace`). Unusable
  values are replaced field by field, unknown keys are ignored.
- Phase 2: `errors.explain()` matches case-insensitively over the joined log
  lines, first rule wins; the BD-J notice is checked after all error rules; the
  generic AACS rule shows the matching line as its detail; details are truncated.
- Phase 2: `format_duration` prints `2 h` for an exact hour, not `2 h 0 min`.
- Phase 3: `import mpv` stays lazy, inside `MpvPlayer.__init__` after
  `runtime.prepare(settings)`, because it fails when libmpv is missing.
  `player/mpv_player.py` runs to about 460 lines, past the 350 guideline; it
  holds the whole libmpv adapter (option build, 15 property observers, event
  fan-out, never-crash wrappers) and splitting one cohesive class would only
  scatter it.
- Phase 3: python-mpv never turns on `END_FILE`/`FILE_LOADED` delivery by
  itself, so `MpvPlayer._enable_file_events` calls the module's private
  `_mpv_request_event(handle, event_id, 1)` when it exists. Without it the
  player still runs; it just cannot see those events. Needs a Windows check.
- Phase 3: `tests/mpv_stub.py` is a test double, like `tests/builders.py`: a
  fake `mpv` module placed in `sys.modules` so `MpvPlayer` and `--self-test`
  run on the Linux dev machine without libmpv. It records options, property
  writes, commands, loaded files and events, and can be told to raise.
- Phase 3: every libmpv access in `MpvPlayer` goes through `_set_property`,
  `_get`, `_command` or `_apply_all`, each wrapped so a failing call is logged
  and never raised; a bad option or a dead drive cannot crash the UI. State is
  private (`_state`), exposed only through `snapshot()`; `position_changed` is
  throttled to five per second and the last 50 warn/error log lines back the
  `failed` message via `errors.explain()`.
- Phase 4: `ui/theme.py` is pure — hex colour tokens plus one QSS string — so
  the theme is tested without a running Qt application, and `BG_RGB` feeds
  `winapi.style_title_bar`. Controls are at least 36 px with an accent focus
  ring and accessible names.
- Phase 4: `ui/icons.py` holds only the two icons the home screen shows (disc,
  settings) as single-colour SVGs tinted through `currentColor`; QtSvg renders
  them at the device pixel ratio. Phase 5 adds the control icons as needed.
- Phase 4: `disc/drives.py` splits into `DriveWorker` (pure logic with injectable
  drive/disc functions, fully testable on Linux) and `DriveMonitor` (a QThread
  plus a two-second timer). Scanning runs off the UI thread and detection pauses
  while a disc is playing.
- Phase 4: the home page is a pure view — it renders state and emits intent
  signals — and `MainWindow` maps those to player calls. The resume position is
  read from `ResumeStore` for the label and the play target; saving progress
  during playback lands in Phase 5.
- Phase 4: `--demo` builds a `FakePlayer`-backed window with an invented disc so
  it runs on Linux with no libmpv; `--safe-video` maps to
  `MpvPlayer(settings, safe_video=True)`; `RuntimeMissing` shows a dialog and
  exits 1.
- Phase 4: the settings icon emits `settings_requested` but `MainWindow` leaves it
  unconnected until the Phase 6 settings dialog; the BD-J "needs Java" state is
  driven by `Settings.java_home`/`bdj_jar`. The main window hosts only the home
  page in its `QStackedWidget` for now, and `load_disc` before attach is a logged
  no-op, so Phase-4 playback is safe without a video surface.
- Phase 5: `keymap.py` (`Action`, `resolve`, `menu_point`) and
  `tests/test_keymap.py` (51 tests) were finished by an earlier session; the
  video page, overlays, controls, popups, disc menu input, resume and error
  screen landed in this phase.
- Phase 5: `menu_point` lives in `keymap.py`, because section 8.6 groups it with
  the keys. It is pure and returns `None` outside the picture.
- Phase 5 plan, decided up front: `overlay.py` holds `OverlayWindow` (top-level,
  `Tool | FramelessWindowHint | WindowDoesNotAcceptFocus`, translucent, never
  activated); `controls.py` holds the seek bar, top bar and bottom bar;
  `track_menu.py` holds the audio/subtitle/chapter/more popups plus their pure
  label helpers; `surface.py` holds `VideoSurface` and `video_page.py` the
  `VideoPage` view (auto-hide, overlay placement, error and notice screens).
  The video page stays a view: it renders player state and emits intents, and
  `MainWindow` maps them to player calls, exactly like the home page.
- Phase 5: `video_page.py` runs to about 580 lines and `track_menu.py` to about
  440, past the 350 guideline. `VideoPage` is one cohesive view — signals,
  state setters, the key map, popup handling, auto-hide and overlay placement
  are one interactive unit, and splitting it would scatter the wiring, like
  `player/mpv_player.py` in Phase 3. `VideoSurface` was split out into
  `surface.py` because it is a separate native-window widget. `track_menu.py`
  keeps its pure label helpers next to the popup widgets that render them,
  since both work on the same track-entry shape.
- Phase 5 decisions: going to the home page during playback saves the position
  and stops the player, so the home page then offers "Resume at ..."; `ended`
  goes home (a title past 95 percent deletes its resume entry). "All titles" in
  the More popup goes to the home page. "Playback info" and "Settings" emit
  signals that stay unconnected until Phase 6, like the Phase 4 settings icon.
  The disc-menu cursor is never auto-hidden while a menu is active, because the
  user needs it to click menu buttons. The subtitle popup slider spans 50 to
  1000 nits per section 8.5; a stored value outside that range is clamped for
  display. Track rows show channels only when the mpv track entry carries them;
  missing parts are left out, like the home page fact line.
- Phase 5: `VideoSurface` owns the double-click delay timer (the interval comes
  from `QApplication.doubleClickInterval()`); a single click emits `clicked`
  only after that delay, so a double-click can go fullscreen without also
  pausing. A `MouseButtonDblClick` press must not re-arm the timer — Qt on the
  offscreen platform delivers the double-click as one such event and routes it
  to both `mouseDoubleClickEvent` and `mousePressEvent`.
- Phase 5: `VideoSurface` uses `WA_NativeWindow` plus
  `WA_DontCreateNativeAncestors` so its `winId()` is a stable handle; the
  player is attached once on first playback and the surface is never
  reparented. While a disc menu is active the surface forwards moves and
  clicks to `MainWindow`, which normalises them with `keymap.menu_point` and
  `player.video_rect()` into 0..1 picture coordinates for
  `menu_command("mouse-move"/"mouse-click")`; clicks on letterbox bars are
  dropped.
- Phase 5: overlay placement compares against the surface's real global
  position, and overlays hide whenever the video page is not visible (window
  minimised, stacked away), because a top-level overlay under a hidden window
  would otherwise stay on screen. `MainWindow` re-syncs on move, resize,
  window-state change and primary-screen change; this Qt build exposes no
  per-window `screenChanged`, and moving between screens fires move events.
- Phase 5: the seek bar sends at most one drag seek per 150 ms and always the
  final one on release, but a release at the same position the press already
  sent sends nothing, so a plain click jumps exactly once.
- Phase 5: resume saving is gated by `Settings.resume_enabled` in three
  places — the home page's resume label, `_on_play`'s resume lookup and
  `_save_progress` — so disabling resume really starts from the beginning.
  Going home refreshes the home page's resume button from the store, which
  also clears it when a near-end save deleted the entry.
- Phase 5: the BD-J notice is driven by `VideoPage.feed_log`: warn/error lines
  accumulate in a 50-line deque and `errors.explain` is re-run on each; the
  notice shows once per playback session. Buffering reuses the message panel
  but never replaces an open error screen.
- Phase 5: `tests/test_icons.py` now checks the 17-icon set (the two home
  icons plus the 15 control icons); this is the accompanying feature update
  for the new icons, not a weakening.
- Phase 5: test hygiene — `tests/test_main_window.py` and
  `tests/test_mpv_player.py` now point `WINDOWSBLURAY_DATA_DIR` at the temp
  folder for every test (autouse fixtures). Before this, `closeEvent`'s
  settings save and `MpvPlayer`'s log-file option created the real
  `~/.local/share/WindowsBluRay` folder during test runs.
- Phase 6 plan, decided up front: `stats.py` holds the pure stat helpers
  (`source_format`, `output_is_hdr`, `needs_hdr_hint`, `format_stats`) plus
  the `StatsPanel` overlay that refreshes once per second while visible;
  `settings_dialog.py` holds a `SettingsDialog` with the four section 8.8
  tabs. The dialog edits the `Settings` object directly and emits signals
  (`quality_selected`, `deinterlace_selected`, `passthrough_changed`,
  `brightness_changed`) that `MainWindow` maps to player calls, like every
  other view. `stats.py` reuses the pure label helpers in `track_menu.py`
  so codec and channel names stay in one place.
- Phase 6 decisions: the stats panel reads `player.snapshot()` and shows
  "—" for anything unknown; section 8.7 needs dropped frames and frame rate,
  which section 6.5's observe list does not include, so `MpvPlayer` also
  observes `frame-drop-count` and `container-fps` (additive; the existing
  tests only assert a subset) and stores target width/height from
  `video-target-params`. The HDR hint is shown once ever, gated by
  `settings.hdr_hint_shown` and persisted, as a notice on the video page.
  `start_with_menu` makes the home "Play movie" load `bd://menu` when there
  is no resume entry; a resume entry still wins. "Subtitles on by default"
  turns on the first subtitle track once per playback session, on the first
  `tracks_changed`, so a later user choice is never overridden. The power
  timer runs from `start()` to `shutdown()`, checks `winapi.on_battery()`
  every 10 seconds, and applies a quality preset only when the resolved
  "auto" preset changes. The dialog's subtitle brightness slider spans the
  popup's 50..1000 nits; a stored value outside it is clamped for display,
  like Phase 5. The About tab lists the third-party components as text (the
  only button it has is "Open log folder"); `THIRD_PARTY.md` arrives with
  Phase 8.
- Phase 6: `settings_dialog.py` runs to about 390 lines and `main_window.py`
  to about 485, past the 350 guideline. The dialog is one cohesive widget
  class whose four tab builders share its signals and its `Settings` object,
  and the main window is the single place every intent from the home page,
  the video page, the settings dialog and the timers is mapped; splitting
  either would scatter the wiring, like `player/mpv_player.py` in Phase 3
  and `VideoPage` in Phase 5.
- Phase 6: the settings dialog edits the shared `Settings` object directly
  and saves the file on close (`finished`) plus on every live change, so no
  setting can be changed and lost. Languages, hardware decoding and the
  library paths only take effect after a restart, and the dialog says so;
  quality, deinterlacing, passthrough and brightness apply at once.
- Phase 7 plan, decided up front: `tools/screenshots.py` builds every
  interface state (nine home, eleven playback, four settings-dialog states)
  with `FakePlayer` and renders it to `screenshots/100` and
  `screenshots/125`. The controls, popups and message panels are separate
  top-level overlay windows (section 8.3), so one capture composites the
  main-window grab with every visible overlay placed by its global geometry.
  `QT_SCALE_FACTOR` must be set before the QApplication exists, so the tool
  renders one scale per fresh child process; `screenshots/` is gitignored,
  the PNGs are a developer artefact, never committed.
- Phase 7: this session cannot reliably view images (no image viewing
  capability), so the plan's fallback branch applies: `tests/test_visual.py`
  builds every state at the 800 x 500 minimum size with the real theme
  stylesheet and checks (1) no overlapping siblings in any layout and (2) no
  label text wider than its label. Layouts are in logical pixels, identical
  at 100 and 125 percent, so one geometry pass covers both scalings. A test
  also renders the full set in-process as a regression check on the tool.
- Phase 7: the geometry pass is not vacuous — across the 24 states it checks
  798 visible widgets, 2689 sibling pairs and 1549 label visits, all clean.
  The text-width check covers `QLabel` text; button and checkbox labels are
  laid out at their size hints and were never observed to clip.
- Phase 7 finding and fix: a translucent window's stylesheet background is
  not painted on every platform — the offscreen platform skips it entirely
  (`WA_StyledBackground` is set, yet the grab is fully transparent, and the
  skip sits in the shared raster path, not platform code). The section 8.3
  overlays would therefore float over the video with no panel. `OverlayWindow`
  now draws its `role="overlay"` / `role="panel"` background from the theme
  tokens in `paintEvent`; on platforms that do paint the stylesheet the same
  colour is simply drawn twice. Needs a Windows check that the panels show
  and the rounded corners stay transparent.
- Phase 7 finding and fix: popup row labels did not wrap, so a long chapter
  or track label (over ~25 characters) pushed its label outside the fixed
  320px popup and clipped the text; `MenuRow` labels now wrap, with a
  regression test that fails without the fix.
- Phase 7: `tools/screenshots.py` runs to about 486 lines, past the 350
  guideline. The 24 state builders, the overlay compositing and the CLI are
  one unit — the state list is the tool's payload — and splitting it would
  scatter the wiring, like `player/mpv_player.py` in Phase 3 and `VideoPage`
  in Phase 5.
- Phase 7: no fullscreen state is rendered: the offscreen screen is 800x800
  and fullscreen adds no distinct UI element (the frameless window is a
  Windows look). The HDR hint reuses the message overlay, so the BD-J notice
  state covers that rendering too.
- Phase 8 plan, decided up front: `tools/fetch_libmpv.py` is standard-library
  only with pure, injectable pieces — asset selection, digest validation,
  SHA-256 verification, the 7z command and the download — so its tests run
  with no network and no 7-Zip. `--latest` queries the GitHub releases API,
  picks the newest `mpv-dev-x86_64-<date>-...` asset (rejecting `v3`,
  `aarch64` and `i686` names), validates the API's `sha256:` digest and
  prints the new URL and hash for the pin. PyInstaller 6 places everything a
  COLLECT receives under `_internal` and offers no spec-level way to put files
  beside the exe, so the section 11 layout requirement (libmpv-2.dll,
  LICENSE, THIRD_PARTY.md and README.md beside `WindowsBluRay.exe`) is
  enforced by the CI build job copying those four files after COLLECT; the
  spec's header comment points there, and the built exe's `--self-test`
  fails the job if the libmpv copy is missing. `pyinstaller==6.22.3` is
  pinned in `requirements-dev.txt` so CI installs it with everything else.
  The README never names the repository owner (AGENTS.md bans usernames in
  files); the third-party release URL appears only where section 11 mandates
  it, in `THIRD_PARTY.md`.
- Phase 8: `--latest` validates the API's `sha256:` digest (prefix, length,
  hex) and prints the URL and hash — it does not re-download the archive,
  since its purpose is to hand the developer the new pin. `fetch_pinned`
  downloads to a temp file, verifies, extracts with `7z x -y -o<vendor>
  <archive> libmpv-2.dll`, and deletes the archive; a checksum mismatch
  returns 1 before anything is extracted.
- Phase 8: `tests/test_packaging.py` locks the section 11 invariants that
  cannot be executed here: the spec stays one-folder/windowed/UPX-free and
  its AST-parsed `QT_EXCLUDES` never touches the four Qt modules the app
  imports (QtCore, QtGui, QtWidgets, QtSvg); the CI file keeps the pinned
  action versions, `contents: read` by default with exactly one
  `contents: write` (the release job), the Ubuntu GL libraries, the
  `Start-Process -Wait -PassThru` self-test of the built exe and the
  beside-the-exe copy step; the README keeps the honest limits, the
  trademark notice and the required sections; `THIRD_PARTY.md` lists every
  component plus the pinned release URL; and the Windows checklist covers
  all twenty scenarios with at least twenty checkboxes.
- Phase 8: the fetch script is also verified standard-library-only by
  walking its imports against `sys.stdlib_module_names` (PLAN.md section 11).
- Phase 8: ruff does not lint or format `.spec` files on a directory walk
  (checked empirically), so `WindowsBluRay.spec` needs no lint exclusion,
  unlike `PLAN.md`.
- Phase 9: `keymap.py` moved from the package root into `ui/`. The section 4
  file layout lists it under `ui/`; the section 8.6 heading and the section 4
  Qt-free rule name it by basename only, which is how Phase 5 came to place
  it at the root. The layout block is the authoritative map, so the file
  moved and the four import sites (`main_window.py`, `video_page.py`,
  `test_keymap.py`, `test_video_page.py`) were updated.
- Phase 9: type hints added to every function in `src/`, `tools/` and
  `tests/` (section 4 rule), verified with an AST sweep: arguments, `*args`,
  `**kwargs` and returns. Tests annotate their fixtures (`tmp_path: Path`,
  `monkeypatch: pytest.MonkeyPatch`, `qtbot: QtBot`, `qapp: QApplication`);
  `tests/test_track_menu.py` uses a PEP 695 type parameter for its generic
  helper; Qt event overrides use the concrete event types this PySide6 build
  provides — `QEvent` for `leaveEvent`/`changeEvent`, because `QLeaveEvent`
  and `QChangeEvent` do not exist in Qt 6.
- Phase 9: the `DriveMonitor.scan_started` signal was removed. It was emitted
  once and connected nowhere, in code or in tests — dead code, and section 13
  requires that no placeholder code remains. The home page's "Reading disc..."
  state is set synchronously by `MainWindow.scan`, so nothing was lost.
- Phase 9: `controls.py` is 354 lines, just past the 350 guideline. It holds
  the three section 8.5 control widgets as one cohesive module, and splitting
  four lines' worth would scatter it, like the other over-limit files above.
- Phase 10 plan, decided up front: `FIXES.md` Part A is the spec; each item
  gets a failing test first, then the fix, then its box in `FIXES.md` is
  ticked. A1: the MPLS/index version is read as four ASCII bytes and compared
  with `b"0100"`, `b"0200"`, `b"0240"`, `b"0300"` — the plan's set also
  includes `0240`, which the old numeric set never had; `tests/builders.py`
  takes `version: bytes` and its callers are updated. A2: `play_item_ref` is
  used directly as the 0-based item index and a mark pointing nowhere or
  outside the playlist is skipped, never fatal. A3: `DriveWorker.poll`
  compares the set of drives that *contain a disc*, per its own docstring.
  A4: `VideoSurface` turns on mouse tracking and emits `pointer_moved` on
  every move whose position changed; `VideoPage` shows the controls on any
  move and still forwards to the disc menu only while one is active. A5: the
  disc-menu action is `prev`, not `back`, in `video_page.py`, the
  `player/base.py` docstring and `tests/test_video_page.py`.
- Phase 10: the A4 tests build synthetic moves with the non-deprecated
  eight-argument `QMouseEvent` form and `QPointingDevice.primaryPointingDevice()`
  (the shorter forms are deprecated in Qt 6.12 and warn). On the offscreen
  platform a cursor move also delivers enter events to the *hidden* overlay
  windows, so bar visibility alone cannot prove the fix; the test asserts
  the move reaches the surface (`pointer_moved` fires) instead.
  `subtitle_language` (2- and 3-letter codes, either direction) over the
  first track and to mark the job done only after choosing one. B6 guards
  `MpvPlayer.chapter_step`: no command at all when `chapter_count` is 0,
  and no forward command when already on the last chapter.
- Phase 11 plan, decided up front: `FIXES.md` Part B items B1 to B6 only.
  Same workflow as Phase 10: a failing test first, then the fix, then the
  box in `FIXES.md` is ticked. B1 and B2 change `MpvPlayer`'s playlist
  handling together: `load_disc` resets the playback state and clears a
  `loaded` flag, `FILE_LOADED` sets it again, and the playlist is computed
  from the current edition and the edition list whenever it is read
  (`snapshot()` and `current_playlist()`), never cached from an event.
  B3 makes `ResumeStore` accept playlist 0 and only reject `None` or a
  negative number; the existing test that encodes the old rule is one of
  the wrong tests `FIXES.md`'s introduction describes, and is corrected,
  not weakened. B4 adds
  the pre-`loadfile` resets (`pause=no`, `aid=auto`, `sid=auto`/`no`) in
  `MpvPlayer.load_disc` and drops the mute-icon reset in
  `VideoPage.start_playback`, because mpv stays muted between titles. B5
  rewrites `MainWindow._on_tracks_changed` to prefer the configured
  `subtitle_language` (2- and 3-letter codes, either direction) over the
  first track and to mark the job done only after choosing one. B6 guards
  `MpvPlayer.chapter_step`: no command at all when `chapter_count` is 0,
  and no forward command when already on the last chapter.
- Phase 11 decisions: B1's `load_disc` reset also clears `edition` and the
  parsed edition list, because under B2's read-time lookup a stale edition
  would hand the new disc the old disc's playlist right after
  `FILE_LOADED`; volume and mute are deliberately kept (B4). B2 removes the
  cached `playlist` write from the `current-edition` handler; the stored
  key stays only so the state dict keeps the shape of `initial_state()`,
  and both `current_playlist()` and `snapshot()` compute it. `FILE_LOADED`
  sets the position without emitting `position_changed`: the first real
  `time-pos` follows immediately and the fix text asks for the state only.
  Two existing tests encoded the pre-fix contract and were corrected, not
  weakened: `test_editions_and_current_playlist` now loads and fires
  `FILE_LOADED` before expecting a playlist (B1), and
  `test_unknown_playlist_is_not_saved` now rejects `-1` instead of `0`
  (B3). B4's ordering test needed the stub to record an operation log, so
  `tests/mpv_stub.py` gained an `operations` list; nothing it recorded
  before changed. B5's language match compares the first two letters of
  the trimmed, lower-cased codes, which covers `en`/`eng` in both
  directions and ignores an empty or one-letter setting; the helpers live
  in `main_window.py` because the rule is the window's session policy, not
  a popup label. B6 guards `MpvPlayer` only — `FakePlayer` stays a pure
  recording double. `mpv_player.py` is now about 556 lines and
  `main_window.py` about 533, past the 350 guideline for the reasons
  already recorded in Phases 3 and 6.

- Phase 12 plan, decided up front: `FIXES.md` Part B items B7 to B11 only.
  Same workflow as Phases 10 and 11: a failing test first, then the fix, then
  the box in `FIXES.md` is ticked. B7 resolves `"auto"` in
  `MainWindow._on_quality_selected` with `resolve_preset("auto",
  winapi.on_battery())`, keeps `_auto_preset` in sync, and makes
  `MpvPlayer.apply_quality` update the creation options as well, so a change
  made before the first `attach` survives; both `MpvPlayer.__init__` and
  `MainWindow.__init__` now consult the battery at startup. B8 connects
  `editions_changed` in `MainWindow`: when the current disc has no titles
  (an ISO), editions with a playlist and a duration become `Title` records
  (a pure helper in `main_window.py`), the disc is refreshed on the home page
  with them, and the home page shows "Titles appear after you start
  playback" in the title-list area while the list is still empty. B9 makes
  `scan()` leave playback properly first (via `_go_home`) and ignores
  `disc_inserted` while the video page is showing. B10 adds a one-second
  single-shot settings-save timer: volume (`volume_selected`) and brightness
  (`subtitle_brightness_selected`, from the popup or the dialog) update
  `Settings` at once and save 1 s after the last change, never on every step;
  closing the window flushes the whole settings object anyway. B11 teaches
  `track_menu.py` that mpv entries carry `demux-channel-count` and not
  `channels`, and that DTS-HD MA/HR arrive as codec `dts` with the variant in
  `codec-profile`; `pcm_bluray` shows as PCM. The playback info panel reuses
  the same helpers. The wrong test data that used the invented `channels` key
  (in `tests/test_track_menu.py`, `tests/test_stats.py` and
  `tools/screenshots.py`) is corrected, not weakened.
- Phase 12 decisions: B8 needed two small changes beyond the wiring.
  `visible_titles` in `disc/scanner.py` dropped two ISO-derived titles as
  "duplicates" because both carried the same *empty* clips tuple, so the
  duplicate rule now only applies to titles that really have clips — parsed
  titles always do, so folder and drive discs are unaffected (a scanner test
  covers the new rule). And `HomePage._title_line` now leaves the chapter
  count out when there is none, because the editions-built titles know no
  chapters and "0 chapters" would be a lie; a home page test covers it. B10
  routes the settings dialog's brightness slider through the same debounced
  handler as the popup's, so no slider step ever writes the file; the dialog's
  close still saves everything through its `finished` handler. B11 keeps the
  old `dts-hd-ma`/`dts-hd-hr` codec ids in the name table (harmless) and adds
  `pcm_bluray`; the playback info panel now imports the audio helpers from
  `track_menu.py` instead of reading `channels` itself. `main_window.py` is
  now about 621 lines and `mpv_player.py` about 567, past the 350 guideline
  for the reasons already recorded in Phases 3, 5 and 6.

- Phase 13 plan, decided up front: `FIXES.md` Part C items C1 to C7 only.
  Same workflow as Phases 10 to 12: a failing test first, then the fix, then
  the box in `FIXES.md` is ticked. C1 adds `configure_logging()` in
  `__main__.py` (trim, then a UTF-8 `FileHandler` on `paths.app_log()`,
  idempotent) called at the top of `run_ui`, and points mpv's `log-file` at
  `paths.mpv_log()` instead of `paths.app_log()` — the options test that
  asserted `app.log` encoded the old, conflicting setup and is corrected.
  C2 holds `winapi.keep_awake` from `_play` and on every `FILE_LOADED`, and
  releases it on pause, on going home (stop, end, backspace), on `failed`
  and on `shutdown`. C3 calls `winapi.suppress_disk_dialogs()` at the top
  of `run_ui`. C4 gives `MainWindow` a `_drive_discs` list fed by the
  insert/remove events, feeds `HomePage.set_drives(drives, selected=...)`,
  and re-selects the entry matching the disc on screen (drive roots compare
  case- and backslash-insensitively, because the scanner normalises `E:\` to
  `E:`); with no disc from a drive nothing is selected. C5 adds a
  `role="error"` label above the Open buttons on the home page's empty
  page, set by `_on_scan_failed` and cleared by the next scan or disc. C6
  shows "Found, but could not be loaded" plus both the path and the error
  for a component that was found but failed to load. C7 is the audit:
  `edition_changed` and `BottomBar.anchor_button` are deleted (no consumer
  can exist), `file_loaded`, `current_playlist()` and `is_disc_menu()` get
  real callers, and the test-surface accessors (`brightness_slider`,
  `MessageOverlay.title`, `StatsPanel.text`, the FakePlayer helpers, the
  BitReader contract) are kept deliberately as the test suite's API.
- Phase 13 decisions: C1 puts `configure_logging()` at the top of `run_ui`,
  before anything else can fail, and a second call replaces the previous
  handler instead of adding one; the options test that asserted `log-file`
  ended in `app.log` encoded the two-writer conflict and is corrected to
  `mpv.log`. C2 releases the awake request last in `shutdown()`, after the
  player stops, because the player's `stop` fires `paused_changed` and would
  otherwise re-hold the request after the release. C4 keeps the B9 early
  return in `_on_disc_inserted`, and in practice `DriveWorker` stops polling
  during playback anyway, so insert/remove events only arrive after it
  ends; the picker's selection compares drive roots case- and
  slash-insensitively (`_same_root`), because the scanner reports `E:` and
  the monitor `E:\`. C5's label is cleared by `set_scanning(True)` and by
  `set_disc`, and set last in `_on_scan_failed`, which also refreshes the
  picker. C7 confirmed `BottomBar.anchor_button` had no caller — `VideoPage`
  passes each popup's anchor button directly — so it and its dedicated test
  were removed; `edition_changed` was emitted once and connected nowhere,
  and was removed with the test lines that watched it. `file_loaded` now
  holds the awake request (C2), `_save_progress` reads `current_playlist()`
  (the same value `snapshot()["playlist"]` carries, by construction in both
  players), and `_titles_from_editions` skips `is_disc_menu` editions
  explicitly, so a Disc Menu with a playlist and a duration can never become
  a title row. `BitReader.remaining` and `u64` have no parser caller yet
  but stay: the reader's documented job is to be the complete,
  bounds-tested guard API the parsers rely on, and `tests/test_bits.py`
  tests that contract directly. `tools/screenshots.py` still calls
  `set_drives` without a selection, which now selects nothing — consistent
  with its demo disc not coming from a drive. `main_window.py` is now about
  674 lines, past the 350 guideline for the reasons already recorded in
  Phases 3, 5 and 6.

- Phase 14 plan, decided up front: `FIXES.md` Part D items D1 to D6 only.
  Same workflow as Phases 10 to 13: a failing test first, then the fix, then
  the box in `FIXES.md` is ticked. D1 replaces the "x,y,w,h" geometry string
  with Qt's own `saveGeometry()`/`restoreGeometry()` serialised as base64
  text (the frame position made the window creep upward on every start), and
  leaving fullscreen returns to maximized when the window was maximized
  before; the geometry tests are updated to the new format. D2 wraps each
  `DwmSetWindowAttribute` call in `style_title_bar` in `try/except OSError`
  with a log line, so a Windows version without caption colors cannot crash
  startup. D3 points the release job's `download-artifact` at
  `dist/WindowsBluRay`, because `upload-artifact` stores the *contents* of
  the folder. D4 makes the self-test's playback step wait up to 10 seconds
  for the END_FILE event (requested through python-mpv's private
  `_mpv_request_event`, like `MpvPlayer` does), require the reason to be
  end of file, and delete the WAV afterwards; `tests/mpv_stub.py` gains an
  opt-in `auto_end_file` knob so `loadfile` can fire an END_FILE event, and
  the two self-test tests that assumed playback never completes are updated
  to use it. D5 removes the `TypeError` fallback in `runtime.py`'s DLL
  preload: `winmode` exists since Python 3.8 and the app needs `>=3.12`, and
  loading without the flag would hide missing dependencies. D6 corrects the
  `THIRD_PARTY.md` labels (python-mpv is `GPL-2.0-or-later OR
  LGPL-2.1-or-later`, checked against the installed package's metadata;
  PyInstaller is GPL-2.0-or-later with the built-apps exception; FFmpeg is
  GPL as built into the bundled libmpv) and retires the "from memory"
  warning in PROGRESS.md's known issues.

- 0.2.1: Back keeps a disc menu open, as it already did for a movie (this
  replaces the UPDATE3 B6 rule that a menu playback is stopped). A tester
  could not get back to a Java menu after Back. The UPDATE3 rule that a Java
  menu is never *prepared* stays: a kept menu was started by the user.
- 0.2.1: a `bd://menu` file is loaded with `keep-open=yes` and
  `keep-open-pause=no`. The tester's log showed the real cause: the disc's
  menu program waits about 1.01 s between two intro clips, and mpv reports
  the end of the file after about 0.95 s ("Navigation stopped, EOF"). The
  first opening survived that by luck, the next two were closed. An earlier
  theory (libbluray's Java shutdown failing) is ruled out for this case:
  Java started every time. With keep-open mpv goes on reading at the end, so
  the disc can continue (read in mpv's source, `disc_nav_update`). The cost:
  a menu whose program really stops stays on its last picture until Back.

- 0.2.2: the tester's 0.2.1 log confirms on Windows that keep-open works: mpv
  reported "Navigation stopped, EOF" on the third opening and the menu went
  on. It also showed that a movie paused by Back can carry the disc's own
  popup, for which mpv reports an active menu and the "Disc Menu" edition.
  Disc menu then showed the movie, and Resume opened the disc again. The
  length now tells a movie from a menu (10 minutes, as for resume).

## Done

All ten phases are complete and `.venv/bin/python tools/check.py` passes:
`ruff check`, `ruff format --check`, `pytest` (635 tests) and
`tools/check_public.py` all pass on the Linux development machine.

What the Phase 9 review verified beyond the per-phase tests:

- The section 4 file layout matches the repository (after moving `keymap.py`
  into `ui/`), every function carries type hints, and the Qt-free modules
  (`disc/`, `settings.py`, `resume.py`, `errors.py`, `keymap.py`,
  `player/options.py`) import no widgets.
- No `TODO`, `FIXME` or `NotImplementedError` remains anywhere; every bare
  `pass` is deliberate error handling or a no-op stub.
- Every declared signal is connected or emitted somewhere; the one dead
  signal (`DriveMonitor.scan_started`) was removed.
- `python -m windowsbluray --demo` starts on the offscreen platform and
  exits 0 when the window is closed (section 13, item 2), with the data
  directory redirected to a temporary folder.
- `--self-test` writes an OK/FAIL report per step and exits 1 on this
  machine, because libmpv is absent; that is the honest result until a
  Windows run proves the option names against real libmpv.
- The pinned requirements match section 2 exactly; the `LICENSE` is the
  official GPL-3 text; `docs/WINDOWS_TESTING.md` carries 22 scenario
  checkboxes; the CI workflow and spec match section 11.

What could not be verified on Linux is stated plainly: everything listed
under "Needs Windows check" above — real discs, drives, libmpv, the Windows
title bar, overlays over the mpv surface, HDR output and the built exe. The
app has never run against real hardware or a real disc.

Section 13's "all work is committed locally" cannot be done from this
session: its rules make the git repository read-only and hand the commit to
the runner. The working tree is clean of anything but the Phase 9 changes,
and nothing has been pushed.

Phase 10, fixes A, is complete: `.venv/bin/python tools/check.py` passes
with 648 tests. All five Part A items are fixed with a failing test written
first: A1 the MPLS and index version is ASCII text (a real disc's playlists
were all rejected before this), A2 chapter marks count from 0 and a bad mark
is skipped instead of fatal, A3 the drive poll compares the drives that
contain a disc so inserts and ejects are noticed, A4 the video surface
tracks the mouse so the hidden controls come back, A5 the disc-menu action
is `prev`. Real-disc playback still needs a Windows check — this machine
has no disc, drive or libmpv.

Phase 11, fixes B1 to B6, is complete: `.venv/bin/python tools/check.py`
passes with 663 tests. Every item got a failing test first (each was also
verified to fail against the pre-fix code): B1 `MpvPlayer.load_disc` now
resets the playback state and clears a `loaded` flag, `FILE_LOADED` sets it
again and moves the position to the requested start, and `snapshot()`
reports no playlist while a disc is loading, so the 5-second resume save
cannot write the old disc's values under the new one; B2 the playlist is
computed from the current edition and the edition list whenever it is read,
so the event order no longer matters; B3 `ResumeStore` accepts playlist 0
(`00000.mpls`) and only rejects `None` or a negative number; B4 every
`loadfile` is preceded by `pause=no`, `aid=auto` and `sid=auto`/`no`, and
the mute icon is no longer reset by `start_playback`, because mpv stays
muted; B5 the default subtitle prefers the configured language (2- and
3-letter codes match in either direction) and the job is only marked done
once a track is chosen; B6 `chapter_step` sends nothing when there are no
chapters and no forward step from the last chapter, which used to end the
movie. The real libmpv behaviour behind B1, B2 and B4 (event order,
`FILE_LOADED` delivery, track and pause persistence) still needs a Windows
check; everything here runs against a stub.

Phase 12, fixes B7 to B11, is complete: `.venv/bin/python tools/check.py`
passes with 690 tests. Every item got a failing test first: B7 choosing
"auto" now resolves against the battery state before it reaches the player,
`MpvPlayer.apply_quality` also updates the creation options so a change made
before the first playback survives the `attach`, and both `MpvPlayer` and
`MainWindow` consult the battery at startup; B8 connects `editions_changed`,
so an ISO disc builds its title list from the editions that arrive with the
first playback and keeps it on the home page, while the home page shows
"Titles appear after you start playback" until then (which needed
`visible_titles` to stop treating two clip-less titles as duplicates, and the
title row to omit an unknown chapter count instead of printing 0); B9
`scan()` leaves playback properly first, so dropping another source mid-movie
saves the right position, and an automatic insert event during playback is
ignored; B10 volume and subtitle brightness are stored in `Settings` and
written to the file 1 s after the last change, never on every slider step,
and closing the window flushes them; B11 the audio rows read
`demux-channel-count` instead of the invented `channels` key, name DTS-HD
MA/HR from `codec-profile`, show `pcm_bluray` as PCM, and the playback info
panel reuses the same helpers. The real mpv behaviour behind B7, B8 and B11
(the battery state at startup, that `edition-list` arrives for a `bd://`
title, the exact `codec-profile` strings) still needs a Windows check;
everything here runs against stubs.

Phase 13, fixes C, is complete: `.venv/bin/python tools/check.py` passes
with 707 tests. Every item got a failing test first: C1 Python logging now
writes UTF-8 to `paths.app_log()` after `paths.trim_logs()`, configured at
the top of `run_ui` and idempotent, and mpv writes to its own
`paths.mpv_log()`, so the two writers no longer share one file, which
conflicts on Windows; C2 `winapi.keep_awake` is held from play and from
every `FILE_LOADED`, and released on pause, stop, end, error and close, so
the PC sleeps again when no movie is playing; C3
`winapi.suppress_disk_dialogs()` runs at startup, silencing the Windows
disk-error dialogs; C4 the home page's drive picker finally appears —
`MainWindow` tracks the drives that hold a disc from the insert/remove
events, shows the picker when more than one does, and its selection matches
the disc on screen even though the scanner and the monitor spell the drive
differently (`E:` versus `E:\`); C5 a failed scan shows its message on the
home page above the Open buttons instead of vanishing into the log; C6 the
Disc support rows say "Found, but could not be loaded" and show both the
path and the error for a library that was found but failed to load; C7
audited every function and signal used only by tests or never:
`edition_changed` and `BottomBar.anchor_button` were deleted, `file_loaded`,
`current_playlist()` and `is_disc_menu()` got real callers, and the
deliberate test-surface accessors (the popup's `brightness_slider`,
`MessageOverlay.title`, `StatsPanel.text`, the FakePlayer helpers, the
BitReader contract) were kept and are recorded as such. The Windows side of
C1 to C3 (the two log files side by side, the awake request, the silenced
dialogs) still needs a Windows check; everything here runs against stubs
and the no-op winapi.

Phase 14, fixes D, is complete: `.venv/bin/python tools/check.py` passes
with 717 tests. Every item got a failing test first: D1 the window geometry
is now Qt's own `saveGeometry()`/`restoreGeometry()` serialised as base64
text, so the frame position can no longer make the window creep upward on
every start, and leaving fullscreen returns to maximized when the window was
maximized before (the geometry tests were updated to the new format); D2
each `DwmSetWindowAttribute` call in `style_title_bar` is wrapped in
`try/except OSError` with a log line, so a Windows version without caption
colors cannot crash the startup, and one failure does not stop the other
attribute; D3 the release job downloads the artifact into
`dist/WindowsBluRay`, because `upload-artifact` stores the folder's
*contents*, so there is a `WindowsBluRay` folder left to zip; D4 the
self-test's playback step now requests the END_FILE event (through
python-mpv's private `_mpv_request_event`, like `MpvPlayer` does), waits up
to ten seconds for it, requires the reason to be end of file, and deletes
the WAV only afterwards — `tests/mpv_stub.py` gained an opt-in
`auto_end_file` knob and the two self-test tests that assumed playback never
completes were updated to use it; D5 the `TypeError` fallback in the DLL
preload is gone (`winmode` exists since Python 3.8 and the app needs
`>=3.12`, and loading without the flag would hide missing dependencies);
D6 `THIRD_PARTY.md` carries the corrected labels — python-mpv is
`GPL-2.0-or-later OR LGPL-2.1-or-later` (checked against the installed
package's metadata), PyInstaller is GPL-2.0-or-later with the built-apps
exception, FFmpeg is GPL as built into the bundled libmpv — and the stale
"from memory" known issue is retired. The Windows side of D1, D2 and D4
(the real frame offset, the real `OSError`, the real END_FILE arrival) still
needs a Windows check; everything here runs against stubs and the offscreen
platform.

Phase 15, fixes E, is complete: `.venv/bin/python tools/check.py` passes
with 742 tests. Every item got a failing position test first, written against
the rendered screenshots that were analysed programmatically (this session
cannot view images): E1 the empty home page's "Open folder" and "Open ISO"
row is centred with stretches on both sides; E2 the disc page's name, facts
and buttons are grouped into one compact block, vertically centred with 16 px
of spacing while the title list is closed and at the top when it is open; E3
"Disc menu" and "All titles" sit at their natural width in one row below the
main button; E4 the title rows are at least 36 px high with 12 px of side
padding, the chapter count reads "1 chapter" in the singular, and the "Show
short titles" box is a `VisibleCheckBox` with a bordered indicator and a
drawn check mark; E5 every icon button draws a 24 px icon and the QToolButton
minimum no longer overflows the bars, so the Back button is centred in the
top bar and the volume slider lines up with the transport buttons; E6 the
home page focuses "Open folder" or "Play movie" instead of leaving the ring
on the settings button; E7 the popups size to their content, up to the
available height, from the rows' effective heights, so a popup with room no
longer scrolls, and the scrollbar is a thin bar without arrows; E8 the
settings pages align their labels and fields in columns and the Disc support
row reads "Key file". These are appearance fixes verified with geometry and
pixel tests on the offscreen platform; the rendered look on real Windows
(font metrics, DPI scaling and the native widget sizes behind the stylesheet)
still needs a Windows check.

Phase 16, fixes final check, is complete: `.venv/bin/python tools/check.py`
passes with 742 tests. The phase confirmed every one of the 37 ticked
`FIXES.md` items is really fixed and has at least one test asserting the
fixed behaviour — three parallel read-only audits plus direct spot checks
(53 cited test names re-confirmed to exist, key code sites re-read, and the
regenerated screenshots analysed programmatically: all 48 PNGs non-blank and
the Phase 15 E1 centring visible in the rendered output). Two findings are
recorded under Decisions rather than fixed: the Phase 13 C7 list of deliberate
test-surface accessors is completed with the few more of the same kind found
by the audit, and the unreachable `else 0` fallback in `ResumeStore.record`
stays as the type narrowing that lets `ResumeEntry.playlist` type-check.
`tools/screenshots.py` was re-run and all 48 screenshots regenerated, and the
duplicate Phase 13 C4 entry in Known issues was removed. Like Phase 9, the
"everything is committed locally" part of the Finish section cannot be done
from this session — its rules make the repository read-only and hand the
commit to the runner; the working tree holds only the Phase 16 documentation
changes and nothing has been pushed.

Phase 17, update A, is complete: `.venv/bin/python tools/check.py` passes
with 812 tests. Every item got a failing test first: A1 the `menu` target
always loads with `aid=auto` and `sid=auto`, so the disc's own menu subtitle
choices are followed, and `MainWindow` never picks an audio or subtitle track
by itself while the menu drives the playback — a choice the user makes in
the popups or with a key still applies; A2 `AudioStream` carries the stream
PID parsed from block 1 by stream type (1 at offset 1, 2 at offset 3, 3 and
4 at offset 2; anything else or a short block gives PID 0 and keeps the
title); A3 the pure `better_audio_track` moves playback off a mono or stereo
main track onto the first multichannel track of the same language in disc
order — an old mono film with a stereo commentary stays on mono — and
`MainWindow` runs it once per playback, never for the menu target, never
for an ISO, never after a user audio choice, and logs the choice with
language, codec and channels; A4 a `Toast` overlay shows what a key or a
popup just changed ("Audio: English · Dolby TrueHD · 7.1", "Subtitles: Off")
for two seconds at the top centre, without focus and with clicks passing
through; A5 equal rows are numbered from the second one on ("English",
"English (2)") in both popups and the toast; A6 the brightness slider moved
from the subtitle popup to the More popup under a "Subtitle brightness
(HDR)" header, built exactly like a `MenuRow` so it keeps the popup's
background, with the 1 s debounced save unchanged. The real behaviour behind
A1 to A4 (the menu's track choices, the block 1 PID layout on real discs,
the `src-id`/`pid` match, the toast rendering) still needs a Windows check;
everything here runs against stubs and the offscreen platform.

Phase 18, update B, is complete: `.venv/bin/python tools/check.py` passes
with 837 tests. Every item got a failing test first: B1 the video page shows
"Opening the disc" / "This can take up to a minute." from `load_disc` until
`file_loaded`, `failed` or leaving the screen — only after half a second, so
a fast load never flashes it — with the elapsed seconds appended after five
("12 s"), a Back button that returns to the home page, and an error or a
notice replacing it; B2 four INFO timing lines with seconds to one decimal
reach `app.log` (the root logger now sits at INFO, not its WARNING default)
— disc found to scan finished with the playlist count, playlist-file read
time, `load_disc` to `file_loaded`, and `file_loaded` to the first position
change — and no log line carries a full path any more; B3 a scan reads each
playlist file and `index.bdmv` exactly once (the index used to be read
twice), `MainWindow` never starts a second scan for a disc that is being
scanned or already on screen, and the disc ID's hash inputs are pinned by a
test so saved positions survive. The real opening times behind B1 and B2
(how long a real disc actually takes, and the INFO lines in the real
`app.log`) still need a Windows check; everything here runs against stubs
and the offscreen platform.

Phase 19, update C, is complete: `.venv/bin/python tools/check.py` passes
with 885 tests. Every item got a failing test first: C1 the new
`tools/fetch_java.py` (standard library only, same style as
`fetch_libmpv.py`) fetches the pinned Temurin 17 JRE into `vendor/java`
(SHA-256 checked, single top folder stripped, `legal` and `NOTICE` kept,
`bin/server/jvm.dll` and `release` required) and builds the two BD-J JARs
into `vendor/bdj` — the libbluray version read from `libmpv-2.dll` must be
1.5.2, the 1.5.2 clone must sit on the pinned commit, `javac` must be Java
17 (found via `JAVA_HOME_17_X64`, `JAVA_HOME`, then `PATH`), the two
compile runs use the plan's options and quoted forward-slashed `@list.txt`
files without ever touching `java-j2me`, and the classes split by path into
the two JARs (the `FocusEvent`/`CausedFocusEvent` paths stay out of both),
each starting with a CRLF manifest, stopping on an empty JAR and warning
when the counts differ from the expected 759/33; C2 the CI `build` job runs
`fetch_java.py` right after the libmpv fetch and copies `vendor\java` and
`vendor\bdj` beside the exe with `-Recurse`, with the spec's header comment
updated to list both; C3 `*.jar` joins `.gitignore` and the banned suffixes
of `tools/check_public.py`; C4 `THIRD_PARTY.md` gains the Eclipse Temurin 17
entry (GPL-2.0 with the Classpath Exception, the exact download address, the
jdk17u source) and the libbluray entry gains the JAR build provenance
(unchanged tag-1.5.2 source, LGPL-2.1-or-later, plus ASM, BSD-3-Clause).
Nothing in this phase has run against the real Adoptium or videolan servers,
a real JDK or a real Windows machine — the download, the clone and every
`javac` run are covered by fakes only; see "Needs Windows check".

Phase 20, update D, is complete: `.venv/bin/python tools/check.py` passes
with 907 tests. Every item got a failing test first: D1 the runtime now
finds the bundled `java/` and `bdj/` beside the app (then in `vendor/`) and
points libbluray at them before libmpv loads — `JAVA_HOME`, `LIBBLURAY_CP`
with its trailing backslash, and the persistent and cache folders created
under the data dir — replacing any system values, with non-ASCII paths sent
through the new `GetShortPathNameW` helper and a fixed reason when that
still is not ASCII; on Windows `jvm.dll` is loaded first with the DLL
directory added and both references kept, and a failed load is recorded
while playback without Java menus keeps working; `java_ready()` and the
single "Java menus" status row replace the two old rows and the two old
settings; D2 `java_home`/`bdj_jar` are gone from `Settings` and the dialog,
and an old `settings.json` carrying them loads without a problem; D3 the
home page's `bdj_ready` comes from `runtime.java_ready()` after `prepare`
ran, and the disabled-menu text and the BD-J notice both read "This disc's
menu needs Java, which could not be started. Use All titles instead."; D4
F1 to F4 press the remote's red, green, yellow and blue buttons while a
disc menu is active, in the key map, the command table, the `menu_command`
docstring and the README; D5 the shutdown saves the position and the
settings first, then ends the process after eight seconds if a hung Java
stop holds it, through an exit function the tests replace, and a normal
shutdown cancels the watchdog. Nothing here has run against a real Windows
machine, a real JDK or a real BD-J disc — the Java tree, the platform and
the hang are all faked; see "Needs Windows check".

Phase 21, update E, is complete: `.venv/bin/python tools/check.py` passes
with 920 tests. Every item got a failing test first: E1 the tiny BD-J disc
(`disc/tiny_disc.py`, the UPDATE2 bytes verbatim behind a `write()` that
creates `BDMV/index.bdmv` and `BDMV/PLAYLIST/00000.mpls`) is read by
`open_source` as `MenuKind.BDJ` with one title of 600 seconds; E2 the
self-test's "start Java for disc menus" step loads `bd://menu` from the
tiny disc through a second trace-level player and passes when the Java log
line `getBdjoN(00000.bdjo)` arrives within 30 seconds — a frozen build
without the bundled files fails, a source run skips with the exit code
kept, and a timeout reports the last 15 Java log lines with every folder
name redacted; E3 the README and the Windows testing checklist document
the bundled Java menus, the about-45-MB-larger download and the
disc-programs fact, and the checklist gained the eight Java menu
scenarios. Nothing here has run against a real Windows machine, a real JDK
or a real BD-J disc — the Java tree, the tiny disc's effect on libbluray
and the trace marker are all faked or unverified; see "Needs Windows
check".

Phase 22, update final check, is complete: `.venv/bin/python tools/check.py`
passes with 923 tests. All 21 ticked UPDATE2 items were audited against the
code and their tests (three parallel read-only audits plus direct spot
checks) and every one is confirmed; the audit's four minor observations were
resolved — two new pinning tests (`test_toast_default_duration_is_two_seconds`,
the `"Close"` default assertion), one verified non-issue (the screenshots
tool renders the A6 row through the real page API), and one real fix: the
scanner's two WARNING lines no longer interpolate the raw `OSError` text
that carries the full file name, pinned by
`test_an_unreadable_file_does_not_log_its_full_path`. The screenshots ran
clean (24 states, 48 non-blank PNGs), and the more popup at 800 x 500 was
measured to fit and scroll — content height 492 capped to 433, scroll range
59 — with the new `test_more_popup_fits_and_scrolls_at_the_minimum_size`
pinning it. PLAN.md's ten listed stale sections were updated, plus ten more
found stale (4, 5.1, 5.2, 6.1, 6.2, 6.6, 7.3, 7.4, 8.3, 10), all targeted
edits. PROGRESS.md now states plainly that nothing about Java on Windows is
confirmed until the CI build and a real disc have shown it. The commit
belongs to the runner.

Phase 23, ready discs A, is complete: `.venv/bin/python tools/check.py`
passes with 948 tests. Every UPDATE3 Part A item got a failing test first:
A1 `MpvPlayer` keeps a private four-value file state — `loadfile` runs only
in `idle` and sets `opening`, `FILE_LOADED` sets `open`, `END_FILE` for any
reason sets `idle`, and `stop` is sent to mpv only in `open` and sets
`closing`, so a new disc or title is always stop, wait for `END_FILE`, then
load, and an `END_FILE` can never belong to an older file; A2 one
waiting-request slot, replaced by a newer request, with the waiting request
run on the UI thread through a private signal connected with
`Qt.ConnectionType.QueuedConnection`, plus two race pins (a load that runs
at once in `idle` and a `stop()` in `idle` both clear the slot); A3 the
`_quiet` flag silences every public signal for a replaced file while the
cached state keeps updating, and a replaced file's `END_FILE` error becomes
one path-redacted warning; A4 in `closing` property sets are deferred (last
per name wins) until the state is `idle`, commands do nothing and gets
return `None`; A5 `MainWindow.shutdown` hides the window after the saves and
before the player is stopped, with the UPDATE2 D5 watchdog untouched. The
four named scenarios are tested — Back while opening then Play, Disc menu
while opening, two quick requests where only the last runs, an opening that
fails after Back — and the three existing tests that described the old
"load a second disc at once" behavior now fire the first file's events, with
every original assertion kept. The state machine leans on real mpv delivering
`FILE_LOADED`/`END_FILE`; see "Needs Windows check". The commit belongs to
the runner.

Phase 24, ready discs B, is complete: `.venv/bin/python tools/check.py`
passes with 1017 tests. Every UPDATE3 Part B item got a failing test first,
then the fix, then its box in `UPDATE3.md` was ticked. B1
`PlayerBase.prepare_disc(device, target)` opens the disc like `load_disc` but
paused and quiet, remembers a session (device, target and the four B5
settings), does nothing for the same open device and target, and in any other
non-idle state uses the A2 slot without ever replacing a waiting `load_disc`;
`FakePlayer` records the call. B2 `load_disc` takes over a prepared disc when
the device matches (case- and trailing-slash-insensitive), the four settings
are unchanged and the target fits — equal to the session's, or the session is
not `menu`, the request is `mpls/NNNNN` and that number is
`current_playlist()` — and a request that arrives during an opening is stored
and decided when `FILE_LOADED` lands. B3 taking over clears `_quiet`, seeks
with `absolute` past a one-second difference (non-menu targets), keeps a
specific subtitle track, sets `pause=no`, re-emits the cached editions,
tracks, chapters, duration, video info, menu active, paused (`False`) and
position, and emits `file_loaded` last. B4 `MainWindow` prepares a `DRIVE`
disc after a scan, only with `prepare_discs` on and only while the home page
is shown, with the target from the new `Settings.last_start` (a Java menu is
never prepared), creating the player through one `_ensure_player()` helper
whose failure is logged and that Play retries; preparing never calls
`keep_awake`, never pauses drive detection, never leaves the home page. B5
the session compares `audio_language`, `subtitle_language`,
`hardware_decoding` and `key_file`, and `alang`/`slang` are set before every
`loadfile` through the `options/` namespace. B6 `park()` keeps a `DRIVE` disc
open when going home — paused and quiet in `open`, the opening goes on as
prepared in `opening`, `stop()` in every other state — and after the movie
ended nothing is prepared again. B7 `stop()` on disc removal, on scanning
another source and when the setting is turned off; an ejected prepared file's
failure is the quiet A3 warning, never an error screen; a disc inserted while
the old one opens is prepared afterwards. B8 the `prepared_changed(str)`
signal — the one signal sent while `_quiet` — drives the home page's secondary
line, which keeps its height when empty, with all buttons staying enabled. B9
`prepare_discs: bool = True` with its Playback-tab checkbox; off means exactly
the phase-23 behaviour. B10 the four INFO lines, seconds to one decimal. The
spec's test matrix is covered: each home button in each preparation state
(nothing prepared, opening, ready, and the parked flow end to end), a resume
position, eject while opening and while ready, a disc swap, a folder and an
ISO (never prepared), a failed preparation followed by Play, and the setting
turned off. One reading is recorded: "parked" is a player state whose only
home-page signal is `prepared_changed("ready")`, so at the UI level it is the
ready state; the parked flow is additionally tested through `_go_home` →
`park()`. The prepared-disc takeover and park timing, the `alang`/`slang`
property names and the hidden prepared video page lean on real libmpv and a
real disc; see "Needs Windows check". The commit belongs to the runner.

Phase 25, ready discs C, is complete: `.venv/bin/python tools/check.py`
passes with 1031 tests. Every UPDATE3 Part C item got a failing test first,
then the fix, then its box in `UPDATE3.md` was ticked. C1 Esc in a menu
leaves full screen first — `keymap.resolve` gives `EXIT_FULLSCREEN` for
Escape only when a menu is active and the window is full screen, Backspace
stays the menu `prev`, and the key tests, `PLAN.md` 8.6 and `README.md` are
corrected (`docs/WINDOWS_TESTING.md`'s Esc scenarios belong to Phase 27's
Finish list). C2 the disc-menu fast path: when the playback started with
`menu` and its file has loaded, "Disc menu" saves the position and sends
`discnav menu` instead of opening the disc again, and a five-second wait
reloads the menu the old way only when no menu became active and the
playlist did not change; leaving the page, starting something else and a
disc removal cancel the check. C3 the menu mouse throttle: at most one
`mouse-move` per 30 ms reaches the player while a menu is active, the last
position always arrives through the cooldown timer, a click first sends a
waiting move, and a waiting move is dropped when the menu closes, a session
starts or the screen is left. The real behaviour behind C2 and C3 — that
`discnav menu` really returns to the menu of a `bd://menu` opening, and how
the 30 ms throttle feels on a real menu — leans on the UPDATE3 facts and
real hardware; see "Needs Windows check". The commit belongs to the runner.

Phase 26, ready discs D, is complete: `.venv/bin/python tools/check.py`
passes with 1092 tests. Every UPDATE3 Part D item got a failing test first,
then the fix, then its box in `UPDATE3.md` was ticked, in the dependency
order D3 → D2 → D1 → D4 → D5. D3 the pure redaction: the new Qt-free
`src/windowsbluray/log_export.py` holds `redact(text, user, computer,
home)` — the home folder becomes `[home]` whatever the separator spelling
(`\`, `\\`, `/`, with a boundary so a longer folder name is not matched
partly), the user and computer names become `[user]` and `[computer]` as
whole words of at least three characters, the folder after `Users` in any
drive-letter or UNC path becomes `[user]` (spaces included), and `id=`
plus 8 or more hex digits becomes `id=[drive]`; the tests use invented
names and build every `Users` path from parts, because
`tools/check_public.py` rejects such literals in any file. D2 the report
contents: `info.txt` carries the app version, the platform/Windows
version, one row per `runtime.status()` component reading found, not
found or "could not be loaded" without any path, whether
`libmmbd64.dll` is beside the exe or in the `libs` folder (presence only,
via `mmbd_location()`), the settings except `key_file` and
`window_geometry`, and a status line per log — `app.log` and `mpv.log`
always get one ("saved", "missing" or "locked", the lock faked in the
tests so the Windows CI runner is not asked for file modes),
`mpv.previous.log` only when present. D1 the export: the About tab gained
a "Save logs..." button next to "Open log folder"; it suggests
`WindowsBluRay-logs-YYYYMMDD-HHMM.zip` on the desktop
(`QStandardPaths` DesktopLocation), and `export_logs(target, settings)`
writes the ZIP — `info.txt` plus every readable log, all redacted, fixed
entry names that carry no user name — and never raises: an unwritable
target comes back as the plain message "The logs could not be saved.",
shown with `QMessageBox.warning`, and the message carries no path. D4 the
log of the last run: `configure_logging` first renames `mpv.log` to
`mpv.previous.log` (`paths.mpv_previous_log()`), replacing an older one,
so a crash log survives the next start; the rename error is logged and
ignored, the size limit then applies to `app.log` only because `mpv.log`
is gone, and `--self-test` never calls `configure_logging`, so it renames
nothing. D5 the session lines at INFO in `app.log`, none of them carrying
a path: the start line (app version and `platform.platform()`) and the
Java line in `run_ui` — "Java menus ready", or "Java menus not ready:
<reason>" from the new `runtime.java_not_ready_reason()`, which reports
the files missing, `jvm.dll could not be loaded` (a new
`_java_load_failed` flag, because the recorded load error can carry a
path), the recorded path-free error, or a fallback; "disc found"/"disc
removed" by `scanner.short_source()` — a drive letter for a drive, the
last name otherwise; the five start kinds ("started: movie", "started:
resume", "started: start over", "started: menu", "started: title NNNNN",
the Disc-menu-during-play counting as a menu start); "disc menu active"/
"disc menu not active" through the new `_on_menu_active_changed` handler
that replaced the direct `video.set_menu_active` connection; "back to
the home page" after `_go_home`'s guard; and "error shown: <title>" with
the same `". "` split the error screen uses. The redaction was checked
geometrically against the two real logs' shapes only through the invented
names in the tests; whether a real tester's logs carry personal details
the four rules miss, and whether reading a log mpv still holds open works
on Windows, need the real machine; see "Needs Windows check". The
settings-about screenshot goes stale with the new button and is
regenerated in Phase 27's Finish list, which owns `tools/screenshots.py`.
The commit belongs to the runner.

Phase 27, ready discs final check, is complete: `.venv/bin/python
tools/check.py` passes with 1097 tests. Two read-only audits confirmed all
23 ticked `UPDATE3.md` items are implemented and tested — every item came
back OK — and the one real deviation they surfaced was fixed:
`_begin_prepare` now applies the menu target's `sid auto` rule like
`_begin_load`, so a prepared disc opens exactly as `load_disc` does (B1),
pinned by a new test. The opening invariant — no path calls `loadfile`,
`stop` or `terminate` in `opening`, except `shutdown` — was re-read against
`mpv_player.py` and is now pinned by
`test_nothing_calls_loadfile_stop_or_terminate_while_opening`, which calls
every public method while the state is `opening`. The version is `0.2.0`
in `pyproject.toml`, `src/windowsbluray/__init__.py` and `PLAN.md` section
4. The screenshots were regenerated with the new `home-preparing` and
`home-ready` states — 26 states at both scales, every PNG verified
non-blank by pixel analysis — and the settings-about PNG now carries the
"Save logs..." button; the pixel analysis found and led to the fix of a
real `capture()` bug: at 125 percent the painter's own dpr scaling plus
the tool's extra multiplication pushed every overlay but the top bar
outside the image, so the video screenshots had lost their bottom bar. A
child-process test now pins the composited bottom bar at 125 percent.
`PLAN.md` sections 3, 4, 6.1, 6.5, 7.1, 7.4, 8.4, 8.5, 8.6 and 8.8,
`README.md` and `docs/WINDOWS_TESTING.md` carry the UPDATE3 behaviour and
the named test scenarios, with two new pinning tests for the docs. The
three "Needs Windows check" items the Finish names — the picture when the
prepared, hidden video page is shown, the drive's eject button while a
disc is ready, and the second opening's time — already sit in the Phase 24
entry. The commit belongs to the runner.

## Known issues

- The exact shape of mpv's track-list entries is partly unconfirmed: whether
  they carry a `selected` flag. `track_menu.py` and `VideoPage` read them
  defensively — unknown parts are left out of a row, and the current track
  falls back to the last user choice when no entry is marked selected. Phase
  12 B11 settled the channel question: entries carry `demux-channel-count`,
  not `channels`, and the labels now read that. Needs a check against real
  playback; see "Needs Windows check".
- The full test suite prints `QObject::killTimer: Timers cannot be stopped
  from another thread` warnings. They come from the real `DriveMonitor`
  thread torn down in `tests/test_startup.py`, predate Phase 5, and are
  harmless noise; the tests all pass.
- Whether mpv's track-list entries carry `dolby-vision-profile` at all is
  unconfirmed on real hardware (section 8.7 assumes it). `stats.py` reads it
  defensively; without it, Dolby Vision content is classified by gamma like
  any other HDR. Needs a check against a real DV disc; see "Needs Windows
  check".
- Phase 13 C4: the drive picker only updates while the drive monitor polls,
  and the monitor pauses polling during playback (section 5.5), so a disc
  inserted during playback joins the picker only after playback ends. That
  is the monitor's existing behaviour, not something Phase 13 changed.
- Phase 14 D6 settled the license labels: python-mpv is `GPL-2.0-or-later OR
  LGPL-2.1-or-later` (verified against the installed package's metadata),
  PyInstaller is GPL-2.0-or-later with the built-apps exception, and FFmpeg
  is GPL as built into the bundled libmpv. The "from memory" warning is
  retired; `THIRD_PARTY.md` now says which labels were checked and which
  come from the review.
- On the offscreen test platform, moving the cursor delivers enter events to
  the *hidden* overlay windows, so `pointer_inside` turns true even when a
  bar is not shown. The Phase 10 A4 tests therefore assert that a move
  reaches the surface (`pointer_moved` fires), not only that the bars become
  visible; on real Windows a hidden window receives no enter events. The
  auto-hide behaviour itself still needs the Windows check below.
- Phase 11 interaction: with B1 the playlist is `None` until `FILE_LOADED`
  arrives, and a `None` playlist is never saved. If python-mpv really cannot
  deliver `FILE_LOADED` on Windows (see "Needs Windows check"), resume
  saving would silently stop working; confirm the event arrives before
  shipping.
- After Phase 16: subtitle languages are now compared by the language they
  name, so `ja`/`jpn` and `de`/`ger` match. Progress is saved only while the
  playback screen is open. Time labels and the info panel widen for wide
  fonts, which fixed the first Windows CI failure.

- After Phase 16: the first self-test on Windows failed at `mpv-version`,
  because python-mpv's `m[name]` reads options, not properties. The same
  mistake made `video_rect()` always empty, so the mouse did not work in disc
  menus. Both now use real properties, and the test stub refuses `m[name]`.

- After Phase 17: the automatic audio choice (A3) assumes mpv's track-list
  entries carry a `src-id` equal to the Blu-ray stream PID parsed from the
  MPLS. That is unconfirmed against real playback: if the real entries do not
  carry it, the match never fires and playback simply stays on its current
  track — fail-safe, but the commentary-track problem would remain. Needs a
  check against a real disc with a descriptive or commentary track.

- After Phase 17: the A6 "darker box" fix is structural — the brightness row
  is now built exactly like a `MenuRow`, so it picks up the transparent-row
  stylesheet rule. The offscreen platform cannot prove the Windows rendering;
  the owner should confirm the row shows the popup background on the real
  machine.

- After Phase 20: in `--demo` mode `runtime.prepare()` never runs, so
  `java_ready()` stays false and the home page always disables a BD-J
  "Disc menu". That is deliberate — Java is unverified in the demo — but the
  demo cannot show an enabled BD-J menu. Also, the `runtime.status()`
  "Java menus" row is computed from the files' presence: if the dialog were
  ever opened before `prepare()` ran it could say "Found" although loading
  `jvm.dll` was never verified; in the real app the player (and therefore
  `prepare`) is always built before the window.

## Needs Windows check

- Real optical drive open, insert/eject and volume labels (`winapi.optical_drives`,
  `winapi.volume_label`).
- Real-disc MPLS and index.bdmv files against the section 5 layout tables.
- `runtime.prepare()` on a real Windows machine: libmpv discovery, the
  `libaacs.dll`/`libbdplus.dll` preload, and `JAVA_HOME`/`LIBBLURAY_CP` being
  picked up by libbluray. On the Linux dev machine only the fallback path runs.
- ~~The `winmode=0x1100` `ctypes.WinDLL` load flag on the target Python
  version.~~ Phase 14 D5 removed the `TypeError` fallback: `winmode` has
  existed since Python 3.8 and the app needs `>=3.12`, so the flag is always
  passed. Nothing to check any more.
- Real `bd://` playback through libmpv: `bluray-device`, `loadfile`, the `start`
  option and the edition/playlist mapping (`MpvPlayer.load_disc`,
  `current_playlist`).
- Real `END_FILE`/`FILE_LOADED` delivery: `_enable_file_events` calls
  python-mpv's private `_mpv_request_event`; confirm libmpv sends the events,
  that EOF raises `ended` and ERROR raises `failed`.
- The Phase 11 assumptions behind real libmpv: that `FILE_LOADED` really
  arrives (B1 resets the state until it does, and sets the position to the
  requested start), that `edition-list` and `current-edition` both arrive
  for a `bd://` title (B2's read-time lookup), and that mpv carries mute,
  volume, pause and the track choice across `loadfile` calls (B4 resets
  pause and the tracks before every load and leaves the mute icon alone).
- The Phase 12 assumptions behind real libmpv and Windows: that `edition-list`
  arrives for an ISO loaded through `bd://` and its labels really look like
  `title: 3 (01:52:10) (00800.mpls)` (B8's title list), that audio entries
  carry `demux-channel-count` and a `codec-profile` whose DTS-HD MA/HR
  strings contain `DTS-HD MA`/`DTS-HD HRA` (B11's labels), and that the
  battery state read at startup matches the preset the ten-second power check
  would pick (B7).
- The Phase 13 items on real Windows: that `paths.trim_logs()` and the two
  log files (`app.log` for Python logging, `mpv.log` for mpv) coexist
  without a sharing violation, that `winapi.keep_awake`
  (`SetThreadExecutionState`) really keeps the PC awake during playback and
  releases it on pause, stop, end, error and close, and that
  `winapi.suppress_disk_dialogs()` (`SetErrorMode`) silences the
  disk-error dialogs. On the Linux dev machine winapi is a no-op.
- The Phase 14 items on real Windows: that the restored geometry no longer
  creeps upward on every start (D1 — the offscreen platform has no window
  frame, so the frame-offset bug cannot be reproduced here), that a window
  maximized before fullscreen is maximized again when leaving fullscreen
  (D1), that `DwmSetWindowAttribute` really raises `OSError` on a Windows
  version without caption colors and the logged failure does not crash the
  startup (D2), and that the self-test's playback step sees the END_FILE
  event with reason EOF within the ten-second timeout (D4 — this machine
  has no libmpv at all).
- The section 6.2/6.3 video options on real hardware: `gpu-next`/`d3d11`/
  `d3d11va`, the `gpu`/`no` `safe_video` fallback, `ewa_lanczossharp` versus
  `bilinear`, and the HDR subtitle peaks (`image-subs-hdr-peak`, `sub-hdr-peak`).
- `--self-test` against real libmpv: every option name and the one-second WAV
  playback must report OK on Windows.
- The dark title bar (`winapi.style_title_bar` through DwmSetWindowAttribute) on
  a real Windows 11 window, and the remembered window geometry.
- Real drive polling: `DriveMonitor` on its QThread detecting insert/eject via
  `winapi.optical_drives` and the `X:\BDMV\index.bdmv` presence check.
- `--demo` and the full UI on real Windows hardware; the Linux dev machine only
  exercises the offscreen platform and the FakePlayer path.
- Overlay behaviour on real Windows: `Tool | FramelessWindowHint |
  WindowDoesNotAcceptFocus` windows that float over the mpv surface without
  stealing focus or appearing in the taskbar, translucent backgrounds, and
  correct placement when the window is moved, resized or minimised.
- The mpv surface as a native Qt child window: that it paints black before
  the first frame, that Qt still delivers mouse events to it (mpv disables
  input on its embedded window), and that `discnav mouse-move`/`mouse-click`
  coordinates land on the right menu buttons.
- The double-click interval on Windows: single-click pause must not fire on
  the first click of a double-click that goes fullscreen.
- The real mpv track-list entries (`tracks` property): channel counts and
  which entry is selected, which the row labels and "next track" keys rely on.
- HDR subtitle brightness: the 50..1000 nits slider driving
  `sub-hdr-peak`/`image-subs-hdr-peak` on a real HDR display.
- `winapi.on_battery()` through `GetSystemPowerStatus` and the ten-second
  "auto" quality switch on a real laptop, battery unplugged and plugged back
  in. On the Linux dev machine it always returns `False`.
- `container-fps`, `frame-drop-count` and `dolby-vision-profile` values in
  real playback, which the stats panel and the HDR hint rely on.
- `QDesktopServices.openUrl` opening the library folder, the log folder and
  (from Phase 8) `THIRD_PARTY.md` on Windows, and the settings dialog and
  stats panel under real Windows 11 styling and 125/150 percent scaling.
- The overlay panels on a real Windows window: that the SURFACE panels drawn
  by `OverlayWindow.paintEvent` show over the video, that the rounded corners
  stay transparent (`WA_TranslucentBackground`), and that where Windows does
  paint the stylesheet background the double draw is invisible. The offscreen
  platform skips the stylesheet background of translucent widgets entirely,
  which is why the panels are drawn in code.
- The rendered screenshots (`tools/screenshots.py`) viewed on a real machine
  at 100, 125 and 150 percent scaling: this session had no image viewing
  capability, so clipping, overlap, alignment and contrast were checked
  geometrically, not visually. The set was regenerated at the end of
  Phase 16 after the Phase 15 appearance fixes, and again at the end of
  Phase 22 (48 PNGs, every one verified non-blank by pixel analysis only);
  the visual check on a real machine is still pending.
- The PyInstaller build itself (`WindowsBluRay.spec` on pyinstaller==6.22.3,
  Windows): that the Analysis collects the app and the lazy `mpv` import,
  that the Qt excludes break nothing in the frozen app, that the frozen UI
  renders (icons via QtSvg, overlays, dark title bar), and that the built
  exe finds `libmpv-2.dll` beside it. Needs the CI `build` job or a manual
  Windows build; see `docs/WINDOWS_TESTING.md`.
- The built exe's `--self-test` against the real libmpv on the CI runner
  (the Linux dev machine has no libmpv at all), including that the windowed
  exe exits cleanly with the report file written.
- `tools/fetch_libmpv.py` against the real GitHub: the download, the SHA-256
  check and the `7z` extraction are tested with fakes only; the real run
  needs network access and 7-Zip.
- The whole CI pipeline on a real push and on a `v*` tag: the v7 action
  versions, the test matrix on both runners, the artifact upload/download
  and the release attachment with its SHA-256. Nothing in this repository
  has run on GitHub Actions yet.
- The Phase 17 items on a real machine: that the `menu` target really keeps
  the disc menu's audio and subtitle choices while `aid`/`sid` are both
  `auto` (A1); that stream-entry block 1 on real MPLS files puts the PID at
  the offsets A2 reads, and that mpv's audio track `src-id` equals that PID
  (A2/A3); that the toast renders over the mpv surface without stealing
  focus and lets clicks through (A4); and that the More popup's brightness
  row shows the popup's background on Windows (A6).
- The Phase 18 items on a real machine: that the "Opening the disc" message
  shows over the mpv surface while a real disc opens, without stealing
  focus, and that its Back button leaves playback cleanly (B1); that the
  four INFO timing lines really land in `app.log` on Windows and what a
  real disc's opening times turn out to be — the dev machine has no disc, so
  every number here comes from stubs (B2); and that the insert-event versus
  initial-path race B3 guards against behaves the same with the real
  `DriveMonitor` thread (B3 — the tests use a stub monitor).
- The Phase 19 items on a real machine and with network access: that the
  pinned Temurin 17 JRE really downloads and unpacks into `vendor/java`
  (C1 step 1 — the tests use invented zips); that the libbluray 1.5.2 clone
  from code.videolan.org really sits on the pinned commit, that a real
  `javac` 17 compiles `contrib/asm/src` and the three `src/libbluray/bdj`
  folders with the plan's options on Windows (the long `@list.txt` paths,
  forward slashes and all), and that the real build produces the expected
  759 and 33 classes in the two JARs (C1 step 2 — the tests use a fake
  `git`, a fake `javac` and an invented source tree); and that the CI
  `build` job's `fetch_java.py` step finds Java 17 via `JAVA_HOME_17_X64`
  and the `java`/`bdj` folders really land beside the exe in the bundle
  (C2). Nothing in UPDATE2.md Part C has run against the real servers or a
  real JDK.
- The Phase 20 items on a real machine: that the bundled `java/` and `bdj/`
  folders beside the exe are found and libbluray really uses `JAVA_HOME`,
  `LIBBLURAY_CP` (with its trailing backslash), `LIBBLURAY_PERSISTENT_ROOT`
  and `LIBBLURAY_CACHE_ROOT` (D1 — the tests use invented trees and a
  faked platform); that `os.add_dll_directory(java/bin)` followed by
  `ctypes.WinDLL(jvm.dll, winmode=0x1100)` before libmpv makes Windows
  reuse the loaded `jvm.dll` and a real BD-J menu starts, and that a second
  Java disc reuses the one Java machine; that `GetShortPathNameW` really
  returns an ASCII short form for accented folder names, and that the app
  reports "Move the app to a folder whose name has only English letters."
  and keeps playing when it does not (D1); that the F1 to F4 `discnav`
  actions `red`, `green`, `yellow` and `blue` press the colour buttons of a
  real Java menu (D4); and that the shutdown watchdog really ends a hung
  Java stop after eight seconds while a normal close cancels it (D5 — the
  tests fake a 0.1 s hang and a replaced exit).
- The Phase 21 items on a real machine: that the tiny disc really makes
  libbluray start Java — the `getBdjoN(00000.bdjo)` line must arrive in the
  trace log within 30 seconds, which this machine cannot verify (no libmpv,
  no Java, no network); that the marker really sits in the log *text* and
  not only in the log prefix (the probe only reads the text); that the
  frozen build's probe passes on the CI runner with the bundled `java/` and
  `bdj/` folders beside the exe, and that a source run without them reports
  SKIP; and that the redacted failure tail reads usefully on a real timeout
  (the tests only feed it stub log lines).

- Phase 22, the final check, states plainly what the whole Java chain still
  needs: **nothing about Java on Windows is confirmed until the CI build
  and a real disc have shown it.** The pinned Temurin download, the libbluray
  1.5.2 clone and compile, the bundled `java/` and `bdj/` folders beside the
  exe, the `jvm.dll`-before-libmpv load order and a real BD-J menu starting
  are covered by fakes and invented trees only (Phases 19 to 21, above);
  the first real proof is the CI `build` job on a Windows runner, and the
  second is a real BD-J disc on a real machine.
- The Phase 22 items on a real machine: that the more popup's capped height
  and scrollbar render correctly on real Windows at 100, 125 and 150 percent
  scaling — the new pinning test measures offscreen geometry only, and the
  scrolled popup's row backgrounds and scrollbar styling are a Windows
  rendering question; and that the scanner's hardened OSError warnings
  (`exc.strerror` instead of the raw exception text) read usefully in
  `app.log` on a real unreadable file. The hardened logging itself is pure
  Python and fully tested on Linux.
- The Phase 23 items on a real machine: that the file state machine really
  sees `FILE_LOADED` when a disc finishes opening and `END_FILE` after every
  `stop` and every replaced `loadfile`, in the order the state machine needs
  (the UPDATE3 facts were checked in the pinned mpv source, but never against
  this machine's libmpv — there is none here); that pressing Back while a
  4K disc opens no longer freezes the window, and that a Disc menu press
  during an opening really loads the menu afterwards; and that hiding the
  window in `shutdown` makes the close look immediate while a disc opens,
  with the watchdog still ending a hung stop. All of it is stubbed on the
  Linux dev machine.
- The Phase 24 items on a real machine: that `alang` and `slang`, set through
  the `options/` property namespace before every `loadfile`, really steer a
  `bd://` opening's audio and subtitle choice — this is the mechanism
  python-mpv's own `m[name] = value` uses, a plain `alang` property does not
  exist in libmpv, and this machine has no libmpv to confirm it (B5); that the
  prepared-disc takeover is instant and `park()` really leaves the disc open
  and paused, so pressing the expected button starts from the prepared file
  with no second opening and no frozen frame, and going home really keeps it
  open (B2/B6 — the timing here is stubs only); that the hidden prepared video
  page shows a correct picture the first time a takeover reveals it, not a
  black or stale frame; that the drive's eject button and a disc removal while
  a disc is ready let the prepared file go quietly and clear the home page's
  line (B7); and how long a second opening of the same disc really takes, the
  number the `disc prepared in N.N s` line reports (B10). All of it is stubbed
  on the Linux dev machine, which has no libmpv, no drive and no disc.
- The Phase 25 items on a real machine: that `discnav menu` really goes back
  to the disc menu of a playback that started with `bd://menu`, without
  opening the disc again, and that the five-second wait is the right length
  — the UPDATE3 fact came from real logs, but this machine has no libmpv, so
  the fast path and its fallback run against a FakePlayer only (C2); and how
  the 30 ms mouse-move throttle feels on a real disc menu — no perceptible
  lag of the menu cursor, and mpv accepting the coalesced positions without
  the menu stumbling over them (C3). The Escape change (C1) is pure Python
  and fully tested offscreen; the full-screen toggle it drives still needs
  the Windows check above.
- The Phase 26 items on a real machine: that the four redaction rules really
  cover a tester's logs — the rules were derived from the two real logs
  UPDATE3 quotes, but only invented names were tested here, so a real log
  may still carry a personal detail the rules miss (a name inside a token
  that is not a whole word, a path spelled in a way the home rule does not
  match); that reading a log mpv still holds open really works on Windows —
  the "locked" status is faked with a `PermissionError` in the tests,
  because file locking behaves differently there (D2); that the ZIP opens
  in Windows' own unzip and the redacted text reads usefully to the person
  receiving the report (D1); that the `mpv.log` to `mpv.previous.log`
  rename really happens before mpv opens its log on Windows, and an older
  `mpv.previous.log` is replaced without a sharing violation (D4); and that
  the session lines (D5) really land in `app.log` at INFO on a real start —
  the tests run them against stubs, and `platform.platform()` reports the
  real Windows version only on Windows.
- 0.2.2 on a real machine: a movie started from the disc menu, Back, then
  Disc menu (must show the menu) and Resume (must not open the disc again).
- 0.2.1 on a real machine: Back from a Java menu, and from a movie started
  in it, then Disc menu and Resume; and whether Disc menu still works after
  Start over, which opens the menu again and so depends on keep-open.
