# WindowsBluRay: build plan

A clean, free Blu-ray player for Windows 11. Insert a disc, press Play.

This file is the complete specification. Build it phase by phase (section 12). `AGENTS.md` has the working rules.

---

## 1. Scope

**Version 1 does this**

- Plays Blu-ray and 4K UHD Blu-ray from an optical drive, a folder containing `BDMV`, or an `.iso` file.
- Detects discs automatically and shows a home screen: Play movie, Disc menu, All titles.
- Supports on-disc menus with keyboard and mouse, with a title list for discs whose menus cannot run.
- HDR10 output on HDR displays; tone mapping for HDR and Dolby Vision on SDR displays.
- Audio, subtitle and chapter switching, deinterlacing, audio passthrough, subtitle brightness.
- Remembers the playback position per disc.
- Explains failures in plain language.

**Version 1 does not do this.** Do not add: ripping, streaming, media libraries, online metadata, telemetry, auto-update, playlists, DVD support, themes, translations, an installer, or any network access by the app.

**Encrypted discs.** Commercial discs are encrypted. The app contains no decryption code or keys. The Blu-ray library inside libmpv can use decryption libraries that the *user* installed. The app detects whether they are present and explains errors. Nothing more.

---

## 2. Technology (decided, do not change)

| Part | Choice |
|---|---|
| Language | Python, `>=3.12`. CI and packaging use 3.13. |
| UI | `PySide6-Essentials==6.12.1`, Qt Widgets. No QML. |
| Playback | `libmpv-2.dll` through `mpv==1.0.8` (python-mpv) |
| Tests | `pytest==9.2.0`, `pytest-qt==4.5.0`, `ruff==0.17.8` |
| Packaging | `pyinstaller==6.22.3`, one-folder build, zipped |
| License | GPL-3.0-or-later, because the bundled libmpv build is GPL |

There are no other Python runtime dependencies. Use the standard library and `ctypes` for Windows calls. The release also bundles a Java runtime and the two BD-J JAR files as plain files beside the exe (`UPDATE2.md` Parts C and D); they are not pip packages.

**Pinned libmpv build**

- URL: `https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261210/mpv-dev-x86_64-20261210-git-afd386480c.7z`
- SHA-256: `9f7cb0c52e4e1297aa5ab2e33fe59273b81646a8d93b9361042d8d4c875d3af5`
- Contains `libmpv-2.dll` at the archive root. Its libbluray is version 1.5.2, which the Java files must match (`UPDATE2.md` Part C).
- The archive uses BCJ2 compression. `py7zr` **cannot** extract it. Use the `7z` program.
- That project keeps only its 30 newest releases, so this URL will eventually stop working. The fetch script needs a `--latest` option (section 11).

**Bundled Java files** (`UPDATE2.md` Parts C and D)

- `tools/fetch_java.py` downloads the pinned Eclipse Temurin 17 JRE into `vendor/java` and builds `libbluray-j2se-1.5.2.jar` and `libbluray-awt-j2se-1.5.2.jar` into `vendor/bdj` from the libbluray 1.5.2 source. The JAR version must match the libbluray inside the pinned `libmpv-2.dll`. Java 17 is required: the pinned DLL does not support 18 or newer.

---

## 3. Facts that are easy to get wrong

These were checked in the source code of mpv 0.42 and libbluray. Follow them even if they contradict what you remember.

1. **mpv has disc menus now.** Version 0.42 added the `bd://menu` URL, the `discnav` command and the `disc-menu-active` property.
2. **Two kinds of menu.** HDMV menus work with libmpv alone. BD-J (Java) menus also need a Java runtime *and* two files, `libbluray-j2se-1.5.2.jar` and `libbluray-awt-j2se-1.5.2.jar`, in the same folder, which the pinned build does not include. Without them, mpv logs a warning and plays the main title instead. The release bundles the runtime and both JARs (`UPDATE2.md` Parts C and D): the app points libbluray at them with `JAVA_HOME` and `LIBBLURAY_CP` (section 7.2) before libmpv loads, and on Windows loads `jvm.dll` first, because libbluray would otherwise look for the DLLs it needs only beside the exe and in System32.
3. **Menus work only when playback started with `bd://menu`.** `discnav menu` does nothing after `bd://longest` or `bd://mpls/...`. When the open file already is the menu, the app sends `discnav menu` to go back to it and waits up to five seconds before loading `bd://menu` again (`UPDATE3.md` C2).
4. **Blu-ray subtitles are images.** Their brightness is `image-subs-hdr-peak`. The option `sub-hdr-peak` affects only text subtitles. Set both from one slider. Both accept 10 to 10000 and affect HDR output only.
5. **Embed with `wid`, not the render API.** `vo=gpu-next` and its HDR output need mpv to own its window. Do not use `MpvRenderContext`, `QOpenGLWidget` or `vo=libmpv`.
6. **mpv disables its embedded window for input.** Mouse events go to the Qt parent widget, so Qt must forward them to disc menus using `discnav mouse-move x y` and `discnav mouse-click x y`. Coordinates run from 0 to 1 across the *video picture*, excluding black bars.
7. **Qt widgets cannot be drawn transparently over the mpv window.** Overlays must be separate top-level windows (section 8.3).
8. **Finding decryption libraries.** libbluray loads `libaacs.dll` and `libbdplus.dll` only from the folder of the running `.exe` or System32. When running from source, that `.exe` is `python.exe`. Windows does reuse a DLL that is already loaded under the same name, so the app preloads them by full path (section 7.2).
9. **libbluray already tries `libmmbd64` by itself.** Do not copy or rename DLLs.
10. **mpv does not turn on the Windows HDR setting.** The user turns it on (Win+Alt+B). If HDR content plays while the display is in SDR mode, mpv tone-maps. Show a one-time hint.
11. **Never insert `bwdif` or `yadif` by hand.** Use the `deinterlace` property. mpv picks a filter that works with hardware decoding.
12. **Qt 6 is already per-monitor DPI aware.** Do not call `SetProcessDpiAwarenessContext`. Do multiply Qt coordinates by `devicePixelRatioF()` before comparing them with mpv pixel sizes.
13. **`import mpv` fails when libmpv is missing**, as it is on the Linux development machine. Import it only inside `MpvPlayer.__init__`, never at module level.
14. **python-mpv callbacks run on another thread.** They may only emit Qt signals. They must never touch widgets or call back into mpv.
15. **Environment variables for libbluray must be set before libmpv loads.**

---

## 4. File layout

```
pyproject.toml            requirements.txt         requirements-dev.txt
README.md  LICENSE  THIRD_PARTY.md  PROGRESS.md    WindowsBluRay.spec
.github/workflows/ci.yml
src/windowsbluray/
  __init__.py             APP_NAME = "WindowsBluRay", __version__ = "0.2.0"
  __main__.py             arguments, startup, --self-test
  paths.py                every filesystem location
  settings.py             Settings dataclass, JSON load and save
  resume.py               ResumeStore
  winapi.py               all ctypes calls; safe fallbacks on other systems
  runtime.py              finds libmpv and the bundled Java, preloads user
                          libraries, sets the environment
  errors.py               mpv log lines -> friendly messages
  timefmt.py              time formatting
  log_export.py           the redacted log ZIP for tester reports (UPDATE3 D1)
  disc/
    models.py             dataclasses
    bits.py               bounds-checked big-endian reader
    mpls.py               playlist parser
    index.py              index.bdmv parser
    scanner.py            open a source, list and rank titles, compute the disc ID
    drives.py             drive polling worker
    tiny_disc.py          the tiny BD-J disc for the self-test (UPDATE2 E1)
  player/
    base.py               PlayerBase(QObject): signals and methods
    options.py            pure functions returning mpv options
    mpv_player.py         MpvPlayer
    fake_player.py        FakePlayer for tests and --demo
    audio_choice.py       pure choice that avoids descriptive tracks (UPDATE2 A3)
  ui/
    theme.py  icons.py  main_window.py  home_page.py  video_page.py
    controls.py  overlay.py  track_menu.py  stats.py  settings_dialog.py
    keymap.py  surface.py  check_box.py
tests/                    one test file per module, plus tests/builders.py,
                          tests/mpv_stub.py and tests/conftest.py
tools/
  check.py                runs every check
  check_public.py         blocks private data and banned files
  fetch_libmpv.py         downloads and verifies libmpv into vendor/
  fetch_java.py           fetches the Java runtime and builds the BD-J JARs
  screenshots.py          renders each screen to PNG using FakePlayer
docs/WINDOWS_TESTING.md   manual test list for a real Windows PC
```

Rules: type hints on every function; `disc/`, `settings.py`, `resume.py`, `errors.py`, `keymap.py` and `player/options.py` contain no Qt widgets; aim for under 350 lines per file.

---

## 5. Disc model and parsers

### 5.1 Dataclasses (`disc/models.py`, frozen)

```python
class SourceKind(Enum): DRIVE; FOLDER; ISO

VideoStream(codec: str, resolution: str, fps: str, dynamic_range: str)   # "SDR", "HDR10", "Dolby Vision"
AudioStream(codec: str, channels: str, language: str, pid: int = 0)   # pid: the stream PID from block 1 (UPDATE2 A2); 0 when unknown
SubtitleStream(language: str)
Title(playlist: int, duration: float, clips: tuple[tuple[str, int, int], ...],
      chapters: tuple[float, ...], angles: int,
      video: tuple[VideoStream, ...], audio: tuple[AudioStream, ...],
      subtitles: tuple[SubtitleStream, ...])
DiscInfo(kind: SourceKind, device: str, root: Path | None, name: str, disc_id: str,
         is_uhd: bool, menu: MenuKind, titles: tuple[Title, ...], encrypted: bool)
class MenuKind(Enum): NONE; HDMV; BDJ; UNKNOWN
```

`device` is the exact string given to mpv's `bluray-device`: `E:` for a drive (no trailing slash), or the full path of the folder containing `BDMV`, or the full path of the ISO.

### 5.2 MPLS format (`disc/mpls.py`)

All integers are big-endian. Times are in 45 kHz ticks.

**Header**, from byte 0:

| Offset | Type | Meaning |
|---|---|---|
| 0 | 4 bytes | `MPLS` |
| 4 | 4 bytes | version as **ASCII text**: `b"0100"`, `b"0200"`, `b"0240"` or `b"0300"` (UHD). So `b"0200"` is the bytes `30 32 30 30`, not the number `0x0200` |
| 8 | u32 | PlayList start |
| 12 | u32 | PlayListMark start |
| 16 | u32 | extension data start (ignore) |

**PlayList**, at PlayList start: `u32 length`, `u16 reserved`, `u16 item_count`, `u16 subpath_count`, then the PlayItems. Ignore subpaths.

**PlayItem**: `u16 length`, then a body of exactly `length` bytes. After each item, always jump to `body_start + length`. Body offsets:

| Offset | Type | Meaning |
|---|---|---|
| 0 | 5 bytes | clip ID, for example `00001` |
| 5 | 4 bytes | `M2TS` or `FMTS` |
| 9 | u16 | 11 reserved bits, 1 bit `is_multi_angle`, 4 bits connection condition. So `is_multi_angle = (value >> 4) & 1` |
| 11 | u8 | STC ID |
| 12 | u32 | in_time |
| 16 | u32 | out_time |
| 20 | 8 bytes | user operation mask |
| 28 | u8 | flags |
| 29 | u8 | still mode |
| 30 | u16 | still time |
| 32 | | if multi-angle: `u8 angle_count`, `u8 flags`, then `(angle_count - 1) * 10` bytes; then the stream table |

**Stream table**: `u16 length`, `u16 reserved`, eight `u8` counts (video, audio, PG subtitles, IG, secondary audio, secondary video, PiP PG, Dolby Vision), 4 reserved bytes. Stream entries follow in that order. Read only video, audio and PG, then stop. If the Dolby Vision count is above 0, set `dynamic_range` of the first video stream to `Dolby Vision`.

**Stream entry**: two length-prefixed blocks. Block 1: `u8 length` + data. Its first byte is the stream type, and the PID is the `u16` at data offset 1 (type 1), offset 3 (type 2) or offset 2 (types 3 and 4); any other type or a too-short block gives PID 0, and the title is still kept (`UPDATE2.md` A2). Block 2: `u8 length` + data, where data byte 0 is the coding type:

| Coding type | Codec | Rest of the block |
|---|---|---|
| `0x01`, `0x02`, `0x1b`, `0xea`, `0x24` | MPEG-1, MPEG-2, H.264, VC-1, HEVC | byte 1: high 4 bits format, low 4 bits rate. HEVC only, byte 2: high 4 bits dynamic range |
| `0x03`, `0x04`, `0x80`, `0x81`, `0x82`, `0x83`, `0x84`, `0x85`, `0x86`, `0xa1`, `0xa2` | MPEG audio (both), LPCM, Dolby Digital, DTS, Dolby TrueHD, Dolby Digital Plus, DTS-HD HR, DTS-HD MA, Dolby Digital Plus, DTS-HD | byte 1: high 4 bits channel format; bytes 2-4: language |
| `0x90`, `0x91` | PG, IG | bytes 1-3: language |
| `0x92` | text subtitles | byte 1: character code; bytes 2-4: language |

- Video format: 1 `480i`, 2 `576i`, 3 `480p`, 4 `1080i`, 5 `720p`, 6 `1080p`, 7 `576p`, 8 `2160p`.
- Frame rate: 1 `23.976`, 2 `24`, 3 `25`, 4 `29.97`, 6 `50`, 7 `59.94`.
- Channels: 1 `Mono`, 3 `Stereo`, 6 `Surround`, 12 `Stereo + Surround`.
- Dynamic range: 0 `SDR`, 1 `HDR10`, 2 `Dolby Vision`. Unknown values become an empty string.

**PlayListMark**, at its start: `u32 length`, `u16 count`, then 14-byte marks: `u8 reserved`, `u8 type`, `u16 play_item_ref`, `u32 time`, `u16 pid`, `u32 duration`. Type 1 marks are chapters. `play_item_ref` counts **from 0**: 0 is the first PlayItem. Skip a mark that points outside the playlist; never reject the whole file for it. Chapter time in seconds is `(sum of durations of earlier items + time - in_time of the referenced item) / 45000`.

**Title values**: duration is the sum of `(out_time - in_time) / 45000`. Take streams from the longest PlayItem. `angles` is the largest angle count.

**Robustness**: any truncated or invalid file raises `MplsError`, never `IndexError` or `struct.error`. Reject files over 4 MiB. Reject items where `out_time < in_time`.

### 5.3 index.bdmv (`disc/index.py`)

`INDX` at 0, version at 4 (**ASCII text**, as in MPLS), `u32 index_start` at 8. At `index_start`: `u32 length`, a 12-byte First Playback object at +4, a 12-byte Top Menu object at +16. The top 2 bits of an object's first byte give its type: 1 is HDMV, 2 is BD-J. For HDMV, the `u16` at object offset +6 is the ID, and `0xFFFF` means "none".

`MenuKind`: BDJ if either object is BD-J; otherwise HDMV if the Top Menu is HDMV with an ID other than `0xFFFF`; otherwise NONE. A missing or bad file gives UNKNOWN. Version `b"0300"` means UHD.

### 5.4 Scanner (`disc/scanner.py`)

`open_source(path) -> DiscInfo`, raising `DiscError` with a friendly message.

- Accept a drive root, a folder containing `BDMV`, the `BDMV` folder itself, any file directly inside `BDMV`, or an `.iso`. Match names without case sensitivity.
- **ISO**: do not parse the contents. Return `titles=()` and `MenuKind.UNKNOWN`. Titles arrive from the player after loading (section 6.5).
- Read `BDMV/PLAYLIST/*.mpls`. If the folder is missing or empty, try `BDMV/BACKUP/PLAYLIST`. Skip a bad playlist and log it; fail only if none can be read.
- `encrypted` is true if the root contains an `AACS` folder.
- `name`: the drive's volume label or the folder name; replace `_` with spaces and use title case if it is all capitals. Fallback: `Blu-ray Disc`.
- `disc_id`: SHA-256 of `index.bdmv` bytes plus the sorted (filename, content) of all playlists, first 32 hex characters. For ISO: SHA-256 of the file size plus the first 4 MiB. Do not use the volume label; many discs share one.

`visible_titles(titles, show_all=False)`: sort by duration, longest first, then by playlist number. Unless `show_all`, hide titles under 120 seconds and drop duplicates with identical `clips` (keep the lowest playlist number). If nothing is left, return everything.

Some discs contain dozens of fake full-length playlists. The app must not claim that the first row is the movie. "Play movie" uses `bd://longest`, which lets libbluray choose.

### 5.5 Drives (`disc/drives.py`)

A worker in a `QThread` checks every 2 seconds, using `winapi.optical_drives()` and whether `X:\BDMV\index.bdmv` exists. It emits `disc_inserted(str)` and `disc_removed(str)` on change only. It pauses while a disc is playing, so it does not disturb reading. Scanning a disc also runs off the UI thread.

---

## 6. Player

### 6.1 Interface (`player/base.py`)

Signals: `position_changed(float)`, `duration_changed(float)`, `paused_changed(bool)`, `tracks_changed(list)`, `chapters_changed(list)`, `editions_changed(list)`, `menu_active_changed(bool)`, `video_info_changed(dict)`, `buffering_changed(bool)`, `volume_changed(int)`, `muted_changed(bool)`, `file_loaded()`, `ended()`, `failed(str)`, `log_line(str, str, str)`, `prepared_changed(str)` — `"opening"`, `"ready"` or `""` while a disc is prepared in the background (`UPDATE3.md` B8); it is the one signal sent while a replaced or prepared file is quiet.

Methods: `attach(window_id)`, `load_disc(device, target, start)`, `prepare_disc(device, target)` (opens the disc paused and quietly, in the background — `UPDATE3.md` B1), `stop()`, `park()` (leaves the playback screen with the disc open — `UPDATE3.md` B6), `set_paused(bool)`, `toggle_pause()`, `seek_to(seconds)`, `seek_by(seconds)`, `chapter_step(n)`, `set_audio(id)`, `set_subtitle(id | None)`, `set_volume(0..100)`, `set_muted(bool)`, `set_deinterlace("auto" | "yes" | "no")`, `set_subtitle_brightness(nits)`, `apply_quality(preset)`, `set_passthrough(bool)`, `menu_command(action, x=None, y=None)`, `video_rect() -> (x, y, w, h)`, `current_playlist() -> int | None`, `snapshot() -> dict`, `shutdown()`.

`target` is `"menu"`, `"longest"` or `"mpls/00800"` (five digits).

`FakePlayer` implements all of it in memory, records calls in `self.calls`, and lets tests emit signals. All UI tests use it.

### 6.2 Options at creation (`player/options.py`)

`base_options(settings)`:

| Option | Value | Why |
|---|---|---|
| `vo` | `gpu-next` | HDR and Dolby Vision |
| `gpu-api` | `d3d11` | HDR output on Windows |
| `hwdec` | `d3d11va`, or `no` if turned off | falls back to software by itself |
| `target-colorspace-hint` | `auto` | HDR when the display is in HDR mode |
| `tone-mapping` | `auto` | already means `spline` on gpu-next |
| `config` | `no` | ignore the user's own mpv settings |
| `osc` | `no` | our own controls |
| `osd-level` | `0` | our own overlay |
| `input-default-bindings` | `no` | our own keys |
| `input-vo-keyboard` | `no` | our own keys |
| `idle` | `yes` | |
| `keep-open` | `no` | |
| `force-window` | `yes` | |
| `save-position-on-quit` | `no` | our own resume |
| `sub-auto` | `no` | |
| `alang`, `slang` | from settings, only if set | |
| `bluray-key-file` | from settings, only if set and the file exists | |
| `log-file` | the mpv log path, `paths.mpv_log()` | its own file; the app log belongs to Python logging and two writers in one file conflict on Windows |

If `d3d11` fails on some PC, it must be possible to start with `--safe-video`: `vo=gpu`, `hwdec=no`, performance preset.

### 6.3 Quality presets

`quality_options(preset)`. Both presets set the same keys, so switching during playback leaves nothing behind.

| Option | `quality` | `performance` |
|---|---|---|
| `scale` | `ewa_lanczossharp` | `bilinear` |
| `cscale` | `ewa_lanczossharp` | `bilinear` |
| `dscale` | `mitchell` | `bilinear` |
| `scale-antiring` | `0.6` | `0` |
| `correct-downscaling` | `yes` | `no` |
| `linear-downscaling` | `yes` | `no` |
| `sigmoid-upscaling` | `yes` | `no` |
| `hdr-compute-peak` | `auto` | `no` |

The setting has three values: Auto, Quality, Performance. Auto uses Performance on battery and Quality otherwise. Check the power state every 10 seconds and apply only on change.

### 6.4 Audio

Default: mpv decodes everything, including TrueHD and DTS-HD MA, to lossless multichannel PCM. Passthrough is off by default and is only for receivers that need the original bitstream.

- On: `audio-spdif=ac3,eac3,dts-hd,truehd` and `audio-exclusive=yes`. Atmos and DTS:X need this.
- Off: `audio-spdif=` (empty) and `audio-exclusive=no`.
- While passthrough is on, volume control has no effect. Disable the slider and explain why in its tooltip.

### 6.5 MpvPlayer

Follow this structure. Check each python-mpv call against its installed source.

```python
class MpvPlayer(PlayerBase):
    def __init__(self, settings, safe_video=False):
        super().__init__()
        runtime.prepare(settings)      # must run before the import
        import mpv
        self._mpv_module = mpv
        self._options = ...            # base_options + quality_options
        self._m = None

    def attach(self, window_id: int) -> None:
        self._m = self._mpv_module.MPV(
            wid=str(int(window_id)), log_handler=self._on_log, loglevel="warn", **self._options)
        # observe properties and end-file / file-loaded events here

    def load_disc(self, device, target, start=0.0):
        # UPDATE3 A1/A2: the file state machine decides when the loadfile
        # runs (only in idle), what waits in the one slot, and when stop
        # is sent (only in open). See the bullets below.
        ...
```

- **The file has a state machine** (`UPDATE3.md` A1, A2, A4): a private state with four values — `idle`, `opening`, `open`, `closing`. `loadfile` is called only in `idle`, and it sets `opening`; `FILE_LOADED` sets `open`; `END_FILE`, for any reason, sets `idle`; `stop` is sent to mpv only in `open`, and it sets `closing`. A request that cannot run now waits in a single slot — a newer one replaces it — and runs on the UI thread through a queued signal, because mpv events arrive on another thread. In `closing` no mpv call happens: `_set_property` stores the value and the last per name wins, `_command` does nothing and `_get` returns `None`; the stored values apply when the state becomes `idle`.
- Observe: `time-pos`, `duration`, `pause`, `track-list`, `chapter-list`, `chapter`, `edition-list`, `current-edition`, `disc-menu-active`, `video-params`, `video-target-params`, `hwdec-current`, `frame-drop-count`, `container-fps`, `paused-for-cache`, `volume`, `mute`. Every one can be `None`; handle that. The last two feed the playback info panel of section 8.7.
- Before every `loadfile`, set `pause` to `no` and `aid` to `auto`. For the target `menu`, also set `sid` to `auto`, or mpv stops following the audio and subtitle choices made in the disc's own menu (`UPDATE2.md` A1). Other targets keep `sid` on the subtitle setting. Mute is deliberately not reset: mpv stays muted between titles. Before every `loadfile`, also set `alang` and `slang` from the settings, because the player is created before the first Play now and a language changed on the home page must still count (`UPDATE3.md` B5).
- **Preparing and taking over** (`UPDATE3.md` B1 to B3, B6): `prepare_disc(device, target)` opens the disc the way `load_disc` does, but paused and quietly, and remembers the session — device, target and the settings B5 compares. `load_disc` takes over a prepared disc — no second opening — when the device matches (case and trailing slash ignored), those settings have not changed, and the target fits; otherwise it stops and opens again. `park()` leaves the playback screen with the disc open and paused, so the next press takes it over; after the movie has ended, nothing is prepared again.
- Limit `position_changed` to 5 per second.
- **Editions are Blu-ray titles.** Each label looks like `title: 3 (01:52:10) (00800.mpls)`, sometimes with a name after it. Extract the playlist with `\((\d{5})\.mpls\)` and the duration from the first parentheses. A final edition named `Disc Menu` may exist. `current_playlist()` uses this mapping. For an ISO, this is also where the title list comes from.
- End of file: reason `eof` emits `ended`; `error` emits `failed` with a message from `errors.py`; `stop` and `redirect` emit nothing. Read the constants from python-mpv. A file that was replaced — `_quiet` (`UPDATE3.md` A3) — emits no public signal at all, `log_line` and `failed` included, and its error is logged as a warning without a path.
- `failed` messages use the last 50 warning and error log lines, collected since the last `load_disc`.
- `video_rect()`: from `osd-dimensions`, `(ml, mt, w - ml - mr, h - mt - mb)` in physical pixels.
- `shutdown()` runs on the UI thread, at most once, and never inside a callback.
- Changing a property while nothing is loaded must not crash. Catch python-mpv errors, log them and continue.

### 6.6 Error messages (`errors.py`)

`explain(log_lines) -> FriendlyError(title, detail, kind)`. Match without case sensitivity; the first match wins.

| Log contains | Title | Detail |
|---|---|---|
| `cannot find libaacs` | This disc is encrypted | Playing it needs an AACS library, which is not included. See Settings > Disc support. |
| `missing config file` | No disc keys found | The AACS library is installed but has no key file. See Settings > Disc support. |
| `no matching processing key`, `no matching device key` | No key for this disc | The installed key file does not cover this disc. |
| `certificate has been revoked`, `no valid certificate` | The drive refused access | The drive did not accept the AACS library's certificate. |
| `MMC open failed`, `MMC failed` | Could not talk to the drive | Check the drive, or try reconnecting it. |
| `cannot find libbdplus`, `Cannot decrypt BD+` | This disc uses BD+ protection | Playing it needs a BD+ library, which is not included. |
| `clip is encrypted and cannot be decrypted` | This disc could not be decrypted | The disc opened, but its video is still encrypted. |
| `not a Blu-ray`, `any Blu-ray-compatible title` | Not a playable Blu-ray | No Blu-ray titles were found here. |
| `Couldn't open Blu-ray device` | Could not open the disc | Check that the disc is inserted and readable. |
| `AACS error` | Could not unlock this disc | Show the matching log line. |

Fallback: "Playback failed", with the last error line. Every error screen has a "Copy details" button.

Notices that are not errors: `uses BD-J menus` shows the notice "Menu needs Java" with the detail "This disc's menu needs Java, which could not be started. Use All titles instead." — the same text the home page shows for a disabled BD-J "Disc menu" (`UPDATE2.md` D3).

---

## 7. System integration

### 7.1 `paths.py`

- `app_dir()`: the folder of `sys.executable` when frozen, otherwise the repository root.
- `data_dir()`: `%LOCALAPPDATA%\WindowsBluRay`. On other systems, `$XDG_DATA_HOME/WindowsBluRay`, falling back to `~/.local/share`. Create it when first used.
- Inside it: `settings.json`, `resume.json`, `logs/app.log`, `logs/mpv.log`, `logs/mpv.previous.log` (the last run's mpv log, `UPDATE3.md` D4), `libs/`.
- `WINDOWSBLURAY_DATA_DIR` overrides it. Tests always set it to a temporary folder.
- When starting, rename `mpv.log` to `mpv.previous.log`, replacing an older one, then delete a log larger than 5 MB. After the rename the limit applies to `app.log` only, so the previous mpv log survives whole; a failed rename is logged and ignored (`UPDATE3.md` D4). `--self-test` renames nothing.

### 7.2 `runtime.py`

`prepare(settings)`, in this order:

1. Set up the bundled Java for disc menus (`UPDATE2.md` Part D), before libmpv loads. Look for `java/` and `bdj/` in `app_dir()`, then in `app_dir()/vendor`. Java is usable when `java/bin/server/jvm.dll` and both `libbluray-j2se-1.5.2.jar` and `libbluray-awt-j2se-1.5.2.jar` exist in the same folder. Then set `JAVA_HOME` to the `java` folder and `LIBBLURAY_CP` to the `bdj` folder **plus a trailing backslash** — libbluray treats a folder without it as a file — replacing any system values; set `LIBBLURAY_PERSISTENT_ROOT` to `data_dir()/bdj/persistent` and `LIBBLURAY_CACHE_ROOT` to `data_dir()/bdj/cache`, and create both folders, because discs keep their own bookmarks there. A path that is not plain ASCII goes through `winapi.short_path()` (`GetShortPathNameW`); a short form that is not ASCII either makes Java unusable, with the reason "Move the app to a folder whose name has only English letters." On Windows, then: `os.add_dll_directory(java/bin)` and keep the handle, load `java/bin/server/jvm.dll` with `ctypes.WinDLL(path, winmode=0x1100)` and keep the reference, because libbluray looks for `jvm.dll`'s own dependencies only beside the exe and in System32. A failed load is recorded and leaves playback without Java menus working. `java_ready()` says whether the last `prepare()` made Java usable; `java_files_found()` says whether the files are there at all.
2. Find `libmpv-2.dll` in `app_dir()`, then `app_dir()/vendor`. If missing, raise `RuntimeMissing` with a clear message.
3. Put that folder first in `PATH`; python-mpv searches there.
4. On Windows, for `libaacs.dll` and `libbdplus.dll`: use the first existing file from `app_dir()`, then `data_dir()/libs`. Load it with `ctypes.WinDLL(str(full_path), winmode=0x1100)` and keep the reference for the life of the process. If loading fails, record the reason; do not crash.

`status(settings)` returns, for each component (libmpv, AACS library, BD+ library, key file, Java menus), whether it was found, where, and any load error. "Java menus" is one row (`UPDATE2.md` D1); it replaces the old "Java" and "BD-J jar" rows, whose settings no longer exist. The key file is found if the chosen file exists or `%APPDATA%\aacs\KEYDB.cfg` exists. Never open, parse, log or display its contents.

### 7.3 `winapi.py`

On systems other than Windows, each function returns the fallback.

| Function | Windows call | Fallback |
|---|---|---|
| `optical_drives()` | `GetLogicalDrives`, `GetDriveTypeW == 5` | `[]` |
| `volume_label(root)` | `GetVolumeInformationW` | `""` |
| `on_battery()` | `GetSystemPowerStatus`, `ACLineStatus == 0` | `False` |
| `suppress_disk_dialogs()` | `SetErrorMode(1)`, once at startup | nothing |
| `keep_awake(bool)` | `SetThreadExecutionState(0x80000003)`, or `0x80000000` to release | nothing |
| `short_path(path)` | `GetShortPathNameW` (`UPDATE2.md` D1) | `path` |
| `style_title_bar(hwnd, color)` | `DwmSetWindowAttribute`: attribute 20 = 1 (dark), attribute 35 = caption color as `0x00BBGGRR` | nothing |

Set `argtypes` and `restype` on every function; without them, handles are cut short on 64-bit Windows. Keep the PC awake only while playing and not paused.

### 7.4 `settings.py` and `resume.py`

Settings and defaults: `quality="auto"`, `hardware_decoding=True`, `passthrough=False`, `deinterlace="auto"`, `subtitle_brightness=150`, `volume=100`, `audio_language=""`, `subtitle_language=""`, `subtitles_on=False`, `start_with_menu=False`, `prepare_discs=True`, `last_start="movie"`, `resume_enabled=True`, `key_file=""`, `hdr_hint_shown=False`, `window_geometry=""`. Java is bundled with the release, so there are no `java_home` or `bdj_jar` settings any more (`UPDATE2.md` D2); an old `settings.json` that carries them still loads, and the keys are ignored. `prepare_discs` is the "Get discs ready in the background" checkbox (`UPDATE3.md` B9); `last_start` is what the user is expected to press next — `"movie"` for Play, Resume and Start over, `"menu"` for Disc menu on the home page (B4).

- Write to a temporary file, then `os.replace`.
- Ignore unknown keys. Replace invalid values with defaults, field by field.
- Rename unreadable JSON to `*.broken` and start fresh. Never crash.

Resume entry, keyed by `disc_id`: `{playlist, position, duration, name, updated}`.

- Save every 5 seconds, and on pause, stop and close.
- Do not save while a menu is active, while the playlist is unknown, for titles under 10 minutes, or in the first 60 seconds.
- Past 95 percent, delete the entry.
- Playlist 0 (`00000.mpls`) is valid and common. Only `None` means unknown.
- Keep the 200 most recent.
- Resuming loads `mpls/<playlist>` with `start` set 5 seconds before the saved position.

---

## 8. User interface

The product's reason to exist is being clean and calm. Prefer empty space. No gradients, glow, emoji or decorative text.

### 8.1 Theme (`theme.py`)

| Token | Value | Used for |
|---|---|---|
| `bg` | `#101114` | window, title bar |
| `surface` | `#1A1C20` | cards, dialogs |
| `surface_hover` | `#24272C` | hover |
| `line` | `#2E3238` | thin borders |
| `text` | `#F2F3F5` | main text |
| `text_dim` | `#A0A6AF` | secondary text |
| `accent` | `#5B9DFF` | primary button, progress, focus |
| `danger` | `#FF6B6B` | errors |

Font `Segoe UI Variable`, then `Segoe UI`, then the system font. Sizes: 28 disc name, 16 section, 14 body, 12 secondary. Spacing in multiples of 8. Radius 8. One application stylesheet in `theme.py`; no scattered inline styles. Controls are at least 36 px high, have a visible focus ring on the home page and dialogs, and have accessible names. Icons are small single-color SVGs stored as strings in `icons.py`, rendered by `QtSvg` at the right pixel ratio.

### 8.2 Window (`main_window.py`)

- Use the **normal Windows title bar**, colored to match through `style_title_bar`. This keeps snapping, resizing, shadows and accessibility working. Do not build a custom frameless title bar. Fullscreen has no frame.
- Default 1180 x 720, minimum 800 x 500. Remember geometry.
- A `QStackedWidget` with the home page and video page.
- Accept dropped folders and ISO files, and a path on the command line.

### 8.3 Video page and overlays

- `VideoSurface(QWidget)` is black, with `WA_NativeWindow` and `WA_DontCreateNativeAncestors`. Create the player once, on first playback, using its `winId()`. Never reparent it afterward, because that changes the window handle.
- The controls bar, top bar, stats panel, messages and the track-change toast are each an `OverlayWindow`: a top-level widget owned by the main window, with flags `Tool | FramelessWindowHint | WindowDoesNotAcceptFocus`, plus `WA_TranslucentBackground` and `WA_ShowWithoutActivating`. Do not use `WindowStaysOnTopHint`; it would cover other apps.
- Reposition overlays when the main window moves, resizes, or changes state or screen. Hide them when it is minimized or the home page is showing.
- Hide the controls and the cursor after 2.5 seconds without mouse movement. Keep them visible while paused, while a popup is open, or while the pointer is over them. Any mouse movement shows them. When hidden, call `hide()` so Windows can present video directly.
- While a disc menu is active, do not show the bottom bar on mouse movement; it would cover menu buttons. The top bar, with Back, may appear.

### 8.4 Home page

- **No disc**: centered icon, "Insert a Blu-ray disc", and the buttons "Open folder" and "Open ISO". Scanning shows "Reading disc..." in the same place.
- **Disc present**: disc name; one line of facts such as `4K UHD · HDR10 · 2 h 14 min` (leave out anything unknown); primary button "Play movie", or "Resume at 1:02:15" with a secondary "Start over"; "Disc menu"; "All titles".
- "Disc menu" is hidden for `MenuKind.NONE`. For BD-J it is enabled only when `runtime.java_ready()` says Java could start — read after `prepare` ran (`UPDATE2.md` D3); otherwise it is disabled, with the text "This disc's menu needs Java, which could not be started. Use All titles instead."
- "All titles" expands a list: duration, resolution, audio summary, chapter count and playlist number. Double-click or Enter plays. A "Show short titles" checkbox turns on `show_all`.
- With several discs, show a small drive picker at the top.
- A settings icon at the top right.
- **Background preparation** (`UPDATE3.md` B8): when a drive disc opens in the background, a secondary line below the buttons shows `Getting the disc ready...` while it opens and `Ready to play` when it is ready. The line keeps its height when empty, so nothing jumps, and all buttons stay enabled. The setting is "Get discs ready in the background" on the Playback tab (B9); off means the disc opens only when a button is pressed.

### 8.5 Controls

- **Top bar**: Back, and the disc name.
- **Bottom bar, row 1**: seek bar with chapter ticks, a hover tooltip with time and chapter, elapsed and total time. Clicking jumps straight there. While dragging, send at most one seek per 150 ms and always send the final one.
- **Bottom bar, row 2**: previous chapter, back 10 s, play/pause, forward 10 s, next chapter, volume; on the right: audio, subtitles, chapters, more, fullscreen.
- **Audio and subtitle popups**: one row per track, such as `English · Dolby TrueHD · 7.1`, with a check mark on the current one. Rows that would show the same text are numbered from the second one on (`English`, `English (2)`) (`UPDATE2.md` A5). Subtitles start with "Off". The brightness slider is not here any more.
- **More**: Disc menu, All titles, Deinterlace (Auto, On, Off), Quality (Auto, Quality, Performance), the subtitle brightness slider (50 to 1000 nits) under a "Subtitle brightness (HDR)" header, Playback info, Settings. `UPDATE2.md` A6 moved the slider here from the subtitle popup, because the owner did not expect it there; the row is built exactly like a track row so it keeps the popup's background.
- **Toast**: when a key or a popup changes an audio or subtitle track, a small toast at the top centre shows what changed — `Audio: English · Dolby TrueHD · 7.1` or `Subtitles: Off` — for two seconds, taking no focus and letting mouse clicks through (`UPDATE2.md` A4).
- **Opening a disc**: from `load_disc` until the file loads, playback fails or the screen is left, the message overlay shows "Opening the disc" / "This can take up to a minute." — but only after 0.5 s, so a fast load never flashes it. After 5 s the elapsed seconds are appended ("12 s") and kept current. A "Back" button returns to the home page; an error or a notice replaces the message (`UPDATE2.md` B1).
- "Disc menu" during playback saves the position first. When the current playback started with `menu` and its file has loaded, the app sends `discnav menu` to go back to the menu without opening the disc again; when no menu is active after five seconds and the playlist did not change, it loads `bd://menu` as before (`UPDATE3.md` C2).

### 8.6 Keys (`keymap.py`)

`resolve(key, modifiers, menu_active, fullscreen) -> Action | None` is a pure function. `MainWindow.keyPressEvent` calls it on the video page. All overlay controls use `NoFocus`, so keys always reach the main window.

| Key | Playing | Disc menu active |
|---|---|---|
| Space | play/pause | play/pause |
| Left / Right | back / forward 10 s | menu left / right |
| Up / Down | volume +5 / -5 | menu up / down |
| Enter | nothing | menu select |
| Esc | leave fullscreen, otherwise nothing | leave fullscreen, otherwise menu `prev` (`UPDATE3.md` C1) |
| Backspace | go to home page | menu `prev` |
| PageUp / PageDown | previous / next chapter | same |
| F, F11, double-click | fullscreen | F and F11 only |
| M | mute | mute |
| A / S | next audio / subtitle track | same |
| D | cycle deinterlace | same |
| I | playback info | same |
| Ctrl+M | open disc menu | menu `menu` |
| P | menu `popup` | menu `popup` |
| F1 to F4 | nothing | remote `red`, `green`, `yellow`, `blue` (`UPDATE2.md` D4; Java menus often use them) |

A single click on the video toggles pause, delayed by `doubleClickInterval()` so a double-click does not also pause. In a menu, moves and clicks are forwarded instead, using a pure function `menu_point(pos, dpr, video_rect)` that returns `None` outside the picture. While a menu is active, at most one `mouse-move` per 30 ms is forwarded (`UPDATE3.md` C3): the first move of a quiet window goes at once, further moves replace one pending position that a timer sends, so the last position always arrives; a click first sends a waiting move, then the click; a waiting move is dropped when the menu closes.

### 8.7 Playback info (`stats.py`)

Refresh once per second while visible: source resolution and codec, output size, frame rate, HDR format, output (HDR or SDR), hardware decoder or `Software`, dropped frames, audio codec and channels, passthrough state, playlist number.

- Source format: a selected video track with `dolby-vision-profile` is `Dolby Vision`; otherwise `video-params/gamma` of `pq` is `HDR10`, `hlg` is `HLG`, anything else is `SDR`.
- Output is HDR when `video-target-params/gamma` is `pq`.
- If the source is HDR and the output is SDR, show once ever: "This is an HDR movie. To see it in HDR, turn on HDR in Windows (Win+Alt+B)."

### 8.8 Settings dialog

- **Playback**: quality, hardware decoding (applies after restart), deinterlacing, remember position, start with disc menu, get discs ready in the background (`UPDATE3.md` B9).
- **Audio and subtitles**: preferred languages, passthrough with a one-sentence explanation, subtitles on by default, subtitle brightness.
- **Disc support**: one status row per component from `runtime.status()`, including the single "Java menus" row; a file picker for the key file only — the Java folder and BD-J jar are bundled with the release now (`UPDATE2.md` D2); an "Open library folder" button for `data_dir()/libs`. Text: "Some discs need extra libraries that this app does not include. You are responsible for following the laws where you live." State that changes apply after a restart.
- **About**: version, GPL notice, third-party licenses, "Open log folder", and "Save logs..." which writes a ZIP of the logs with personal details removed, ready to send as a report (`UPDATE3.md` D1).

---

## 9. Startup (`__main__.py`)

`WindowsBluRay [path] [--demo] [--safe-video] [--self-test REPORT_FILE]`

- `--demo` uses `FakePlayer` and an invented disc. It works on Linux.
- An unhandled exception is logged and shown in a simple dialog. The app must never disappear silently.
- If `RuntimeMissing` is raised, show its message in a dialog and exit with code 1.
- **`--self-test`** does not open a window. It calls `runtime.prepare`, creates MPV with every option from sections 6.2 and 6.3, but with `vo=null` and `ao=null`. It then applies both quality presets, both passthrough states, all three deinterlace values, `image-subs-hdr-peak=150` and `sub-hdr-peak=150`, reads `mpv-version`, plays a one-second WAV written with the standard `wave` module and waits for its end, then runs the step "start Java for disc menus" (`UPDATE2.md` E2): a second MPV with the same options and `loglevel="trace"` loads `bd://menu` from a tiny BD-J disc written to a temporary folder, and the step passes when a Java log line contains `getBdjoN(00000.bdjo)` within 30 seconds. A frozen build without the bundled Java files fails the step; a source run without them writes `SKIP` and keeps the exit code; a timeout reports the last 15 Java log lines with every folder name redacted. It then shuts down. It writes each step as `OK`, `SKIP` or `FAIL` to the report file and exits 0 only if nothing failed. This proves that every option name is valid in the real libmpv and that Java for the disc menus really starts.

---

## 10. Tests

UI tests use `QT_QPA_PLATFORM=offscreen`, set in `tests/conftest.py` before Qt is imported. Tests need no network, disc, libmpv or Windows.

`tests/builders.py` creates valid MPLS and index files in memory from simple arguments. Write it from the tables in section 5, separately from the parser code, so that one mistake does not hide another.

Required coverage:

- **mpls**: one item; many items; multi-angle; UHD HEVC with HDR10; Dolby Vision; chapters across items; every coding type. Truncate a valid file at *every* byte offset: each result must be a valid title or `MplsError`.
- **index**: HDMV, BD-J, none, UHD, corrupt.
- **scanner**: each accepted path form, mixed-case names, BACKUP fallback, one bad playlist among good ones, duplicates, short titles, disc ID stable and different between discs, ISO.
- **options**: exact values for each settings combination; both presets have identical keys; empty optional settings are left out.
- **errors**: every row of the table, and the fallback.
- **settings and resume**: round trip, corrupt file, bad values, every resume rule.
- **keymap**: every table row in both modes. **menu_point**: letterbox, pillarbox, 125 percent scaling, outside the picture.
- **mpv_player**: put a stub `mpv` module in `sys.modules`; check option passing, URL and `start`, edition parsing, `None` properties, end-file reasons, and that shutdown happens once.
- **UI**: every home page state; play, resume and start over call the player correctly; controls hide and stay visible under the right conditions; track popups; error screen; BD-J disabled state; closing while playing saves the position.
- **check_public**: detects each banned pattern in a temporary folder.

`tools/check.py` runs, and prints a clear summary of: `ruff check .`, `ruff format --check .`, `pytest`, `tools/check_public.py`.

`tools/check_public.py` checks all files from `git ls-files --cached --others --exclude-standard`. It fails on: banned names (`KEYDB*`, `*.dll`, `*.exe`, `*.iso`, `*.m2ts`, `*.pdf`, `*.jar`, `.env*`), home-directory paths for Linux, macOS or Windows with a real user name, private IPv4 addresses, email addresses (allow `example.com` and `users.noreply.github.com`), private key headers, and common token prefixes. Build its patterns and test data from joined pieces so that it does not flag itself.

---

## 11. Packaging and CI

**`tools/fetch_libmpv.py`**: standard library only. Downloads the pinned URL, checks the SHA-256, extracts `libmpv-2.dll` into `vendor/` with `7z`. Stops on a checksum mismatch. `--latest` asks the GitHub releases API for the newest `mpv-dev-x86_64-<date>-...` file (not `v3`, `aarch64` or `i686`), checks the `digest` from the API, and prints the new URL and hash so that the pin can be updated.

**`tools/fetch_java.py`** (`UPDATE2.md` Part C): standard library only, same style. Step 1 downloads the pinned Eclipse Temurin 17 JRE, checks its SHA-256 and unpacks it with `zipfile` into `vendor/java`, stripping the archive's single top folder and keeping `legal` and `NOTICE`; `bin/server/jvm.dll` and `release` must exist afterwards. Step 2 reads the libbluray JAR version named inside `vendor/libmpv-2.dll` and stops unless it is 1.5.2, shallow-clones the pinned libbluray 1.5.2 tag and stops unless its HEAD is the pinned commit, finds `javac` 17 (`JAVA_HOME_17_X64`, then `JAVA_HOME`, then `PATH`), compiles `contrib/asm/src` and then the three `src/libbluray/bdj` folders (never `java-j2me`) in two `javac` runs whose files arrive as quoted, forward-slashed `@list.txt` lines, and packs `vendor/bdj/libbluray-j2se-1.5.2.jar` and `vendor/bdj/libbluray-awt-j2se-1.5.2.jar`, each starting with a CRLF `META-INF/MANIFEST.MF`. The tests use small invented archives, a fake `git` and a fake `javac`; they never use the network.

**`WindowsBluRay.spec`**: one-folder, windowed, no UPX. Exclude Qt modules that are not used. After the build, `libmpv-2.dll`, the `java/` and `bdj/` folders, `LICENSE`, `THIRD_PARTY.md` and `README.md` must sit **beside** `WindowsBluRay.exe`, not inside `_internal`.

**`.github/workflows/ci.yml`**, on push and pull request, with `permissions: contents: read`:

1. `test`: `ubuntu-latest` and `windows-latest`, Python 3.13. On Ubuntu, first install `libgl1 libegl1`. Run `tools/check.py`.
2. `build` (Windows, after `test`): fetch libmpv, then run `python tools/fetch_java.py` (the JAR build reads the libbluray version from the fetched DLL; the Windows runners provide Java 17 via `JAVA_HOME_17_X64`); build; copy `vendor\java` and `vendor\bdj` beside the exe with `-Recurse`; run the **built** exe with `--self-test report.txt` through `Start-Process -Wait -PassThru`; print the report; fail on a nonzero exit code; upload the folder as an artifact.
3. `release`, only for tags `v*`, with `contents: write` on this job alone: attach the zip and its SHA-256.

Use `actions/checkout@v7`, `actions/setup-python@v7`, `actions/upload-artifact@v7` and `softprops/action-gh-release@v3`.

**`LICENSE`**: the official text from `https://www.gnu.org/licenses/gpl-3.0.txt`. Do not type it from memory.

**`THIRD_PARTY.md`**: mpv/libmpv (GPL build, with the exact release URL and source links), FFmpeg, libbluray (including the provenance of the two BD-J JAR files, built from its unchanged 1.5.2 source), Eclipse Temurin 17 (the bundled Java runtime, GPL-2.0 with the Classpath Exception), libplacebo, Qt and PySide6 (LGPL-3.0), python-mpv, Python, PyInstaller.

**`README.md`**, for ordinary users: what it is; a screenshot placeholder; download and run; what works (including that the Java disc menus work without installing anything, and that programs on a disc run on the PC); keyboard keys; an honest "Encrypted discs" section matching section 1 of this plan; limits (4K discs also depend on the drive; if the bundled Java for BD-J menus cannot start, the main title plays instead; Windows may warn because the app is unsigned); running from source (which runs `tools/fetch_libmpv.py` and `tools/fetch_java.py`); license. State clearly that it has not yet been tested with a wide range of discs. "Blu-ray" is a trademark of the Blu-ray Disc Association; say the project is not affiliated with it.

---

## 12. Phases

Copy this list into `PROGRESS.md` as checkboxes. After each phase: `tools/check.py` passes, tick it, commit.

- **Phase 0, setup.** Create `.venv`, `pyproject.toml`, pinned requirements, package skeleton, `PROGRESS.md`, `LICENSE`, `tools/check.py`, `tools/check_public.py` and its tests. First prove that Qt works: create a `QPushButton` in an offscreen test. If this fails with a missing `libGL.so.1` or `libEGL.so.1`, stop and tell the owner to install `libgl1 libegl1`; this is the only reason to stop.
- **Phase 1, disc parsing.** Models, bit reader, MPLS, index, scanner, builders, tests.
- **Phase 2, support code.** Paths, settings, resume, errors, time formatting, winapi, runtime, tests.
- **Phase 3, player.** Base, options, fake player, mpv player, `--self-test`, tests.
- **Phase 4, home screen.** Theme, icons, main window, home page, drive worker, `--demo`, tests.
- **Phase 5, playback screen.** Video page, overlays, controls, popups, keys, disc menu input, resume, errors, tests.
- **Phase 6, info and settings.** Playback info, HDR hint, settings dialog, power-based quality, tests.
- **Phase 7, visual check.** `tools/screenshots.py` renders every state at 100 and 125 percent scaling into `screenshots/`. If you can view images, inspect and fix clipping, overlap, alignment and contrast. If you cannot, write tests that check geometry: no overlapping siblings, and no text wider than its label at 800 x 500.
- **Phase 8, packaging.** Fetch script, spec file, CI, README, THIRD_PARTY, `docs/WINDOWS_TESTING.md`.
- **Phase 9, final review.** Reread this plan from the top and compare each requirement with the code. Fix gaps. Search for `TODO`, `pass` and `NotImplementedError`. Finish `PROGRESS.md` with "Done", "Decisions", "Known issues" and "Needs Windows check".

**Phases 10 to 16 fix the problems found in review.** `FIXES.md` is their specification, including how to work and which existing tests are wrong and must be corrected. Read its introduction first. Tick each item there when it is fixed.

- **Phase 10, fixes A.** `FIXES.md` Part A, items A1 to A5: real discs can play.
- **Phase 11, fixes B1 to B6.** `FIXES.md` Part B, items B1 to B6 only: resume, player state, subtitles, chapters.
- **Phase 12, fixes B7 to B11.** `FIXES.md` Part B, items B7 to B11 only: quality, ISO titles, switching discs, saved values, audio labels.
- **Phase 13, fixes C.** `FIXES.md` Part C, items C1 to C7: features that were never connected.
- **Phase 14, fixes D.** `FIXES.md` Part D, items D1 to D6: Windows and packaging.
- **Phase 15, fixes E.** `FIXES.md` Part E, items E1 to E8: appearance.
- **Phase 16, fixes final check.** `FIXES.md`, section Finish. Also confirm in the code that every ticked item is really fixed and has a test.

**Phases 17 to 22 are the second update.** `UPDATE2.md` is their specification, including how to work. Read its introduction first. Where it differs from this plan, it wins. Tick each item there when it is done.

- **Phase 17, update A.** `UPDATE2.md` Part A, items A1 to A6: disc menu subtitles, descriptive audio, track names, brightness slider.
- **Phase 18, update B.** `UPDATE2.md` Part B, items B1 to B3: message and timing while a disc opens.
- **Phase 19, update C.** `UPDATE2.md` Part C, items C1 to C4: fetch and build the Java files.
- **Phase 20, update D.** `UPDATE2.md` Part D, items D1 to D5: Java disc menus in the app.
- **Phase 21, update E.** `UPDATE2.md` Part E, items E1 to E3: self-test for Java, documents.
- **Phase 22, update final check.** `UPDATE2.md`, section Finish.

**Phases 23 to 27 are the third update.** `UPDATE3.md` is their specification, including how to work. Read its introduction first. Where it differs from this plan or `UPDATE2.md`, it wins. Tick each item there when it is done.

- **Phase 23, ready discs A.** `UPDATE3.md` Part A, items A1 to A5: the player never blocks while a disc opens.
- **Phase 24, ready discs B.** `UPDATE3.md` Part B, items B1 to B10: open the disc in the background.
- **Phase 25, ready discs C.** `UPDATE3.md` Part C, items C1 to C3: disc menu keys, returning to the menu, mouse.
- **Phase 26, ready discs D.** `UPDATE3.md` Part D, items D1 to D5: saving logs for a report.
- **Phase 27, ready discs final check.** `UPDATE3.md`, section Finish.

`docs/WINDOWS_TESTING.md` covers, as checkboxes with expected results: first start; unencrypted folder; ISO; drive insert and eject; encrypted disc without libraries (friendly error); user-installed libraries found; HDMV menu by keyboard and mouse at 100, 125 and 150 percent scaling; BD-J disc fallback; resume after restart; 1080i content; HDR movie with Windows HDR on and off; Dolby Vision on SDR; subtitle brightness; passthrough to a receiver; fullscreen on each of two monitors; snapping; overlays following the window; battery and power switching; sleep and wake; ejecting during playback.

## 13. Done means

1. All phases are ticked and `tools/check.py` passes.
2. `python -m windowsbluray --demo` starts with the offscreen platform and exits cleanly when closed.
3. No placeholder code remains, and no feature in the interface does nothing.
4. All work is committed locally, not pushed, with a clean working tree.
5. `PROGRESS.md` states plainly what could not be verified on Linux.
