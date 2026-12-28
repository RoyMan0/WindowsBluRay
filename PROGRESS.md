# Progress

The build follows `PLAN.md` section 12. A phase is ticked only when
`.venv/bin/python tools/check.py` exits 0 and the phase is committed.

## Phases

- [x] Phase 0, setup
- [x] Phase 1, disc parsing
- [x] Phase 2, support code
- [x] Phase 3, player
- [x] Phase 4, home screen
- [ ] Phase 5, playback screen
- [ ] Phase 6, info and settings
- [ ] Phase 7, visual check
- [ ] Phase 8, packaging
- [ ] Phase 9, final review

## Decisions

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
  `index.bdmv` version is read as a u32 (`0x0300` = UHD); index playback objects
  are read at `index_start + 4` (First Playback) and `index_start + 16` (Top
  Menu). An unused `SUBTITLE_CODING` constant was dropped.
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

## Known issues

(none yet)

## Needs Windows check

- Real optical drive open, insert/eject and volume labels (`winapi.optical_drives`,
  `winapi.volume_label`).
- Real-disc MPLS and index.bdmv files against the section 5 layout tables.
- `runtime.prepare()` on a real Windows machine: libmpv discovery, the
  `libaacs.dll`/`libbdplus.dll` preload, and `JAVA_HOME`/`LIBBLURAY_CP` being
  picked up by libbluray. On the Linux dev machine only the fallback path runs.
- The `winmode=0x1100` `ctypes.WinDLL` load flag on the target Python version.
- Real `bd://` playback through libmpv: `bluray-device`, `loadfile`, the `start`
  option and the edition/playlist mapping (`MpvPlayer.load_disc`,
  `current_playlist`).
- Real `END_FILE`/`FILE_LOADED` delivery: `_enable_file_events` calls
  python-mpv's private `_mpv_request_event`; confirm libmpv sends the events,
  that EOF raises `ended` and ERROR raises `failed`.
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