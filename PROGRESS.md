# Progress

The build follows `PLAN.md` section 12. A phase is ticked only when
`.venv/bin/python tools/check.py` exits 0 and the phase is committed.

## Phases

- [x] Phase 0, setup
- [ ] Phase 1, disc parsing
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

## Known issues

(none yet)

## Needs Windows check

(nothing verified yet)