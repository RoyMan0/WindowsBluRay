# WindowsBluRay

A clean, free Blu-ray player for Windows 11. Insert a disc, press Play.

WindowsBluRay plays Blu-ray and 4K UHD discs from an optical drive, from a
folder that contains `BDMV`, or from an `.iso` file. It detects discs
automatically, remembers where you stopped, and explains playback failures in
plain language. It has no ads, no telemetry and no network access of any
kind.

## Screenshot

Screenshot placeholder: the home screen has not been captured into the
repository yet. Every interface state can be rendered with
`tools/screenshots.py` (see "Running from source").

## Download and run

1. Download the latest `WindowsBluRay-…-win64.zip` from the **Releases** page
   of this repository (the tab next to **Code**).
2. Unzip the folder somewhere, for example `C:\Tools\WindowsBluRay`.
3. Double-click `WindowsBluRay.exe`.

There is no installer: the app is one folder, and it writes its settings and
logs to `%LOCALAPPDATA%\WindowsBluRay`.

Windows SmartScreen may warn that the app is unsigned, because the release is
not code-signed. If you got the file from this repository's Releases page,
choose **More info** → **Run anyway**.

## What works

- Blu-ray and 4K UHD discs from an optical drive, a folder containing `BDMV`,
  or an `.iso` file.
- Automatic disc detection and a home screen with Play movie, Disc menu and
  All titles.
- On-disc menus with keyboard and mouse, plus a title list for discs whose
  menus cannot run.
- Java (BD-J) disc menus: the Java runtime is bundled with the app, so they
  work without installing anything. The download is about 45 MB larger for
  it.
- Programs on a disc run on your PC, as in any Blu-ray player. Some discs
  may try to use the internet; the app itself contains no network access.
- HDR10 output on HDR displays; tone mapping for HDR and Dolby Vision on SDR
  displays.
- Audio, subtitle and chapter switching, deinterlacing, audio passthrough and
  a subtitle brightness slider (HDR) in the More popup.
- The playback position, remembered per disc.
- Discs from an optical drive open in the background while the home screen
  is shown — "Getting the disc ready...", then "Ready to play" — so Play
  and Disc menu start at once. This can be turned off in Settings →
  Playback ("Get discs ready in the background").
- The window never freezes while a disc opens: Back and Play keep working.
- A "Save logs..." button (Settings → About) writes a ZIP of the logs with
  personal details removed, ready to send as a report.
- Failures explained in plain language, with a "Copy details" button.

## What it does not do

No ripping, streaming, media libraries, online metadata, telemetry,
auto-update, playlists, DVD support, themes, translations, an installer, or
any network access by the app.

## Keyboard

While a movie plays:

| Key | Action |
| --- | --- |
| Space | play/pause |
| Left / Right | back / forward 10 seconds |
| Up / Down | volume up / down |
| PageUp / PageDown | previous / next chapter |
| F, F11 or double-click | fullscreen |
| Esc | leave fullscreen |
| Backspace | go to the home page |
| M | mute |
| A / S | next audio / subtitle track |
| D | cycle deinterlacing |
| I | playback info |
| Ctrl+M | open the disc menu |
| P | disc menu popup |

A single click on the video toggles pause; a double-click goes fullscreen
without also pausing.

While a disc menu is active, the arrow keys move the menu cursor, Enter
selects, and Esc or Backspace goes back — in full screen, Esc leaves full
screen first. F1 to F4 press the red, green, yellow and blue buttons of a
remote, which Java disc menus often use.
Play/pause, volume, chapters, fullscreen and the track keys keep working.

## Encrypted discs

Commercial discs are encrypted. This app contains no decryption code and no
keys.

The Blu-ray library inside the player (libbluray, within libmpv) can use
decryption libraries that *you* install yourself — for example an AACS
library with its key file, or a BD+ library. WindowsBluRay detects whether
they are present (Settings → Disc support) and explains the resulting errors
in plain language. It never ships, downloads, opens or looks inside key
files.

You are responsible for following the laws where you live.

## Limits

- 4K UHD discs also depend on your optical drive; some drives read UHD
  slowly or not at all.
- If the bundled Java for BD-J disc menus cannot start, the main title plays
  instead, and the app says so.
- The app is not code-signed, so Windows may warn on first run.
- WindowsBluRay has not yet been tested with a wide range of discs; expect
  rough edges — please report what you find in this repository's issue
  tracker.

## Running from source

Requires Python 3.12 or newer (3.13 is what CI and packaging use). On Linux
or macOS, activate the venv with `source .venv/bin/activate` instead.

```
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pip install -e .
python tools\fetch_libmpv.py
python tools\fetch_java.py
python -m windowsbluray
```

The `fetch_libmpv.py` step downloads the pinned libmpv build into `vendor\`
and needs 7-Zip on PATH; without libmpv the app explains that it is missing.
The `fetch_java.py` step downloads the Java runtime for the disc menus and
builds the two BD-J jar files into `vendor\`; it needs a Java 17 compiler
(`javac`) and git, and without it the BD-J disc menus stay disabled.
Two switches help on any machine:

- `python -m windowsbluray --demo` starts with an invented disc and no
  libmpv at all.
- `python -m windowsbluray --self-test report.txt` checks every mpv option
  against the real libmpv and writes an OK/FAIL report.

The tool that renders every interface state to PNG is `tools/screenshots.py`,
and `docs/WINDOWS_TESTING.md` is a manual test checklist for a real Windows
PC.

### Building a release

```
python -m pip install -r requirements-dev.txt
python tools\fetch_libmpv.py
python tools\fetch_java.py
python -m PyInstaller WindowsBluRay.spec
```

PyInstaller puts everything under `dist\WindowsBluRay\_internal`, but the app
needs `libmpv-2.dll` beside the executable. Copy these four files beside
`dist\WindowsBluRay\WindowsBluRay.exe`: `vendor\libmpv-2.dll`, `LICENSE`,
`THIRD_PARTY.md` and `README.md`, and copy the `vendor\java` and `vendor\bdj`
folders with them. The CI build job (`.github/workflows/ci.yml`) does exactly
this, then runs the built exe's `--self-test`.

## License

GPL-3.0-or-later. See `LICENSE`, and `THIRD_PARTY.md` for the bundled
components.

"Blu-ray" is a trademark of the Blu-ray Disc Association. This project is
not affiliated with it.