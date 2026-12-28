# Progress

The build follows `PLAN.md` section 12. A phase is ticked only when
`.venv/bin/python tools/check.py` exits 0 and the phase is committed.

## Phases

- [x] Phase 0, setup
- [x] Phase 1, disc parsing
- [ ] Phase 2, support code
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

## Known issues

(none yet)

## Needs Windows check

- Real optical drive open, insert/eject and volume labels (`winapi.optical_drives`,
  `winapi.volume_label`).
- Real-disc MPLS and index.bdmv files against the section 5 layout tables.