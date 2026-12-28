# Progress

The build follows `PLAN.md` section 12. A phase is ticked only when
`.venv/bin/python tools/check.py` exits 0 and the phase is committed.

## Phases

- [x] Phase 0, setup
- [x] Phase 1, disc parsing
- [x] Phase 2, support code
- [ ] Phase 3, player
- [ ] Phase 4, home screen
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