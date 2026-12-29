# Fixes from code review

A review of the finished build found these problems. The existing tests pass because the test data repeats the same wrong assumptions, or because a test expects the wrong result.

**How to work**

- Do the parts in order. For each item: write a failing test first, fix the code, then tick the box.
- Some existing tests are wrong. This file says which. Correcting those is allowed; weakening any other test is not.
- After each part, `.venv/bin/python tools/check.py` must pass. Then make one local commit. Never push.
- All rules in `AGENTS.md` still apply. Section numbers refer to `PLAN.md`.

---

## Part A: no real disc can play

- [x] **A1. File versions are ASCII text.** `disc/mpls.py` and `disc/index.py` compare the version with numbers such as `0x0200`. Real files contain the text `0200`, so every real playlist is rejected and UHD is never detected. Read 4 bytes and compare with `b"0100"`, `b"0200"`, `b"0240"`, `b"0300"`. Change `tests/builders.py` to take `version: bytes = b"0200"` and write those bytes, and update its callers. Add a test whose MPLS header is typed as literal bytes: `4D 50 4C 53 30 32 30 30`.
- [x] **A2. Chapter marks count from 0.** `_parse_marks` treats `play_item_ref` as starting at 1 and rejects 0. Real discs use 0 for the first item, so every playlist with chapters is rejected. Use it directly as the index. If a mark points to a missing item or falls outside the playlist, skip that mark and keep the title. Update the tests that expect counting from 1 or expect an error.
- [x] **A3. Inserted discs are never noticed.** `DriveWorker.poll` remembers *drives*, not drives that *contain a disc*. A disc inserted after startup, or ejected, produces no event. Compute `current = {d for d in drives if has_disc(d)}` and compare that. Test one drive that stays present: empty, insert, eject, insert again gives inserted, removed, inserted.
- [x] **A4. Hidden controls never come back.** `VideoSurface` lacks `setMouseTracking(True)`, and `mouseMoveEvent` reports movement only while a disc menu is active. Turn on tracking, emit `pointer_moved` on every move, and let `VideoPage` show the controls. It must still forward moves to the disc menu only while a menu is active. Ignore a move whose position has not changed, because showing a window can create false moves.
- [x] **A5. Wrong disc menu command.** `_MENU_COMMANDS` sends `back`. mpv has no such action; the name is `prev`. Fix `video_page.py`, the docstring in `player/base.py`, and the wrong expectation in `tests/test_video_page.py`.

## Part B: wrong behavior during playback

- [ ] **B1. The resume position can be saved to the wrong disc.** `MpvPlayer` keeps the old position, duration and playlist after `load_disc`. While the next disc is loading, the 5-second save writes the old values under the new disc's ID. In `load_disc`, reset position, duration, playlist, chapter, menu state, tracks and video info, and set a `loaded` flag to false. On `FILE_LOADED`, set it to true and set the position to the requested start. While it is false, `snapshot()` reports `playlist` as `None`.
- [ ] **B2. Playlist lookup depends on event order.** The playlist is computed only when `current-edition` changes. Compute it from the current edition and edition list whenever it is read.
- [ ] **B3. `00000.mpls` cannot be resumed.** `ResumeStore` treats playlist 0 as unknown in `should_save` and `_entry_from_dict`. Only `None` or a negative number is invalid.
- [ ] **B4. Player state leaks into the next title.** Track choice and pause persist inside mpv between files. Before each `loadfile`, set `pause=no`, `aid=auto`, and `sid=auto` if subtitles are on by default, otherwise `sid=no`. Do not reset the mute icon in `start_playback`, because mpv stays muted.
- [ ] **B5. Default subtitles ignore the preferred language.** `_on_tracks_changed` always picks the first subtitle track, and marks the job done even when the track list is still empty. Prefer a track matching `subtitle_language` (accept 2- and 3-letter codes), otherwise the first. Mark it done only after choosing one.
- [ ] **B6. Next chapter on the last chapter ends the movie.** Do nothing when already on the last chapter. When `chapter_count` is 0, do nothing in either direction.
- [ ] **B7. Choosing Auto quality does nothing.** `_on_quality_selected("auto")` passes `"auto"` to the player, which rejects it. Resolve it first with `resolve_preset("auto", winapi.on_battery())`, and keep `_auto_preset` up to date. `apply_quality` must also update the options used by a later `attach`, or a change made before the first playback is lost. Consider battery state at startup too.
- [ ] **B8. ISO files have no title list.** Nothing uses `editions_changed`. For a disc without titles, build the list from editions that have a playlist and a duration, keep it for the home page, and show "Titles appear after you start playback" until then.
- [ ] **B9. Opening another source during playback.** Dropping a file while a movie plays replaces the current disc without stopping, so the wrong position is saved. `scan()` must first leave playback properly. Ignore an automatic insert event while playing.
- [ ] **B10. Slider values are forgotten.** Volume, and brightness changed in the subtitle popup, are never stored in `Settings`. Store them, and save when closing or 1 second after the last change, not on every step.
- [ ] **B11. Audio labels lack channels and correct names.** mpv track entries have no `channels` key. Use `demux-channel-count`. Read `codec-profile`: `dts` with a profile containing `DTS-HD MA` is DTS-HD MA, and one containing `DTS-HD HRA` is DTS-HD HR. Show `pcm_bluray` as PCM. Use the same helper in the playback info panel.

## Part C: plan features that were never connected

- [ ] **C1. No log file.** Python logging is never configured, so errors disappear in the packaged app. At startup, call `paths.trim_logs()`, then log to `paths.app_log()` in UTF-8. mpv must write to `paths.mpv_log()`; two writers in one file conflict on Windows.
- [ ] **C2. `winapi.keep_awake` is never called.** Hold it while playing and not paused. Release it on pause, stop, error, end and close.
- [ ] **C3. `winapi.suppress_disk_dialogs` is never called.** Call it at startup.
- [ ] **C4. The drive picker never appears.** Nothing calls `HomePage.set_drives`. Track the drives that contain a disc and show the picker when there is more than one. Its selection must match the disc on screen.
- [ ] **C5. Failed scans are silent.** `_on_scan_failed` only logs. Show the message on the home page above the Open buttons.
- [ ] **C6. Load errors are hidden in Disc support.** The dialog shows `path or error`, so a library that was found but failed to load looks fine. Show both, and say "Found, but could not be loaded".
- [ ] **C7. Check for more of these.** List every function and signal in `src/` that is used only by tests or never. Connect it or delete it.

## Part D: Windows and packaging

- [ ] **D1. The window moves on every start.** `_save_geometry` stores the frame position, but `setGeometry` expects the position without the frame, so the window creeps upward. Use Qt's `saveGeometry()` and `restoreGeometry()` with base64 text. That also handles maximized windows and missing monitors. Leaving fullscreen must return to maximized if it was maximized before. Update the geometry tests.
- [ ] **D2. A title bar failure can crash startup.** `DwmSetWindowAttribute` uses `restype = HRESULT`, which raises `OSError` on Windows versions without caption colors. Catch and log it for each call.
- [ ] **D3. The release job will fail.** `upload-artifact` stores the *contents* of `dist/WindowsBluRay`, so downloading into `dist` leaves no `WindowsBluRay` folder to zip. Download into `dist/WindowsBluRay`.
- [ ] **D4. The self-test does not test playback.** It deletes the WAV right after the non-blocking `loadfile` call and never checks the result. Wait up to 10 seconds for the end-file event, require the reason to be end of file, and delete the file afterward.
- [ ] **D5. Wrong comment.** `winmode` has existed since Python 3.8. Remove the `TypeError` fallback in `runtime.py`; loading without the flag would hide missing dependencies.
- [ ] **D6. License labels.** In `THIRD_PARTY.md`: python-mpv is `GPL-2.0-or-later OR LGPL-2.1-or-later`. PyInstaller is GPL-2.0-or-later with an exception that allows distributing built apps. FFmpeg is GPL as built into this libmpv. Read the installed packages' metadata where possible, then remove the "from memory" warning.

## Part E: appearance

The images in `screenshots/` show layout problems that the geometry tests cannot see. For each item, add a test that checks the positions.

- [ ] **E1. Empty home page.** "Open folder" and "Open ISO" sit at the far left, under a centered icon. Center them.
- [ ] **E2. Disc page.** The name, facts and buttons are spread over the full height with large gaps. Group them, 8 to 16 px apart, vertically centered while the title list is closed and at the top when it is open.
- [ ] **E3. Disc page buttons.** "Disc menu" and "All titles" stretch across the window. Give them their natural width and place them in one row, below the main button's row.
- [ ] **E4. Title list.** Rows are cramped. Make them at least 36 px high with 12 px side padding. Write "1 chapter", not "1 chapters". The "Show short titles" box is almost invisible; give it a clear border and check mark.
- [ ] **E5. Icons are too small.** They are drawn at about 12 px inside 36 px buttons. Set `setIconSize(QSize(24, 24))`. Center the Back button in the top bar, and center the volume slider with its neighbors.
- [ ] **E6. First focus.** The settings button has the focus ring at startup. Focus the main button instead: "Play movie" or "Open folder".
- [ ] **E7. Popups.** The subtitle popup scrolls although there is room, and uses an old-style scrollbar. Size popups to their content, up to the available height, and style the scrollbar as a thin bar without arrows.
- [ ] **E8. Settings, Disc support.** Align the labels and fields in columns, and capitalize "Key file".

## Finish

- [ ] Run `tools/screenshots.py` again.
- [ ] Update `PROGRESS.md`: correct any statement that is no longer true, and add anything new under "Needs Windows check".
- [ ] `tools/check.py` passes, everything is committed locally, nothing is pushed.
