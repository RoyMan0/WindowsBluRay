# Second update: Java menus, and fixes from the first real discs

The app has now played real discs on Windows. This update adds Java (BD-J) disc menus and fixes what that test showed.

**How to work**

- Do the phases in order: 17 to 22 in `PLAN.md` section 12. For each item: write a failing test first, change the code, then tick the box here.
- An existing test may be changed only where an item says the behavior changes. Never weaken any other test.
- After each phase, `.venv/bin/python tools/check.py` must pass.
- All rules in `AGENTS.md` still apply. Where this file and `PLAN.md` differ, this file wins.
- Items marked **Fact** were checked by reading the source of the pinned mpv and libbluray, or by running it. Do not "correct" them from memory.

---

## Part A: audio, subtitles and the menus of the player (phase 17)

**Fact.** Blu-ray discs do not label descriptive or commentary tracks. Nothing on the disc says which track is which. The app can only compare languages and channels.

**Fact.** When playback started with `bd://menu`, mpv follows the audio and subtitle choices made in the disc's own menu, but only while `aid` and `sid` are both `auto`. Setting either to a number or to `no` turns that off.

- [x] **A1. Subtitles chosen in a disc menu are ignored.** `MpvPlayer.load_disc` sets `sid=no` unless subtitles are on by default. For the target `menu`, always set `aid=auto` and `sid=auto`. Other targets keep the present behavior. In `MainWindow`, remember the target of the current playback. When it is `menu`, never choose a subtitle or audio track automatically. A choice the user makes in our popups or with a key still applies.
- [x] **A2. Keep the PID of each audio stream.** Add `pid: int = 0` as the last field of `AudioStream` in `disc/models.py`. `_parse_stream_entry` in `disc/mpls.py` skips block 1; read it instead. Its first byte is the stream type. Type 1: the PID is the `u16` at offset 1. Type 2: the `u16` at offset 3. Types 3 and 4: the `u16` at offset 2. Any other type, or a block that is too short: PID 0, and the title is still kept. Extend `tests/builders.py` so that a test can set the type and the PID.
- [x] **A3. Do not start with a descriptive or commentary track.** Add a pure function `better_audio_track(tracks, streams) -> int | None` in a new file `player/audio_choice.py`. `tracks` is mpv's `track-list`; `streams` is the `audio` tuple of the playing `Title`.
  - Match an audio track to a stream when the track's `src-id` equals the stream's `pid` (not 0). If two tracks share a `src-id`, use the one with the lower `id`.
  - The current track is the one with `selected` true. If there is none, or it has no match, return `None`.
  - Multichannel means `channels` is `Surround` or `Stereo + Surround`. If the current track is multichannel, return `None`.
  - Otherwise return the `id` of the first multichannel track, in disc order, with the same language as the current track. If there is none, return `None`. An old mono film with a stereo commentary must stay on its mono track.
  - `MainWindow` calls it when tracks or editions change, using `current_playlist()` to find the `Title`. It runs until the playing title is known and a track is selected, then once only per playback. It never runs for the target `menu`, for a disc without parsed titles (an ISO), or after the user has chosen an audio track. Log the choice with the language, codec and channels.
- [x] **A4. Show what changed.** Pressing A or S switches the track without any message, so a track can change by accident. Add a small `Toast` overlay, built like the other overlays, at the top center of the video. It shows for 2 seconds, takes no focus, and lets mouse clicks pass through. Show `Audio: English · Dolby TrueHD · 7.1` or `Subtitles: Off` when the track changes by a key or a popup.
- [x] **A5. Tell equal tracks apart.** A real disc listed "English" twice in the subtitle popup. When several rows would have the same text, add a number from the second one on: `English`, `English (2)`. Do this for audio and subtitles, in the popups and in the toast.
- [x] **A6. Move the brightness slider.** It sits at the end of the subtitle popup, where the owner did not expect it. Move it to the "more" popup, between Quality and Playback info, below a header "Subtitle brightness (HDR)". The header replaces the label "HDR brightness", which looked like picture brightness; the slider only changes subtitles. Remove `brightness_changed` and the `brightness` argument from `TrackPopup`. `MorePopup` gets both. Saving after 1 second must still work. The row must have the same background as the popup; now it shows a darker box around the slider. Update the tests that look for the slider in the subtitle popup, `docs/WINDOWS_TESTING.md`, `README.md` and `tools/screenshots.py`.

## Part B: opening a disc (phase 18)

A disc took about a minute to start, with nothing on screen to explain it. Where the time goes is not known yet. Measure first. Do not guess at optimizations.

- [ ] **B1. Say what is happening.** From `load_disc` until `file_loaded`, `failed`, or leaving the screen, show the message overlay with the title "Opening the disc" and the detail "This can take up to a minute.". After 5 seconds add the elapsed time, for example "12 s". A Back button returns to the home page. An error or a notice replaces this message. The message must not flash: show it only after 0.5 seconds.
- [ ] **B2. Log the timing.** Write these to the app log at INFO level, with seconds to one decimal: disc found to scan finished, with the number of playlists; time spent reading playlist files; `load_disc` to `file_loaded`; `file_loaded` to the first position change. Check that INFO messages really reach `app.log`: the root logger's default level is WARNING, so set it. Never log a full path, only the drive letter or the last folder name.
- [ ] **B3. Read each file once.** Check that a scan reads each playlist file and `index.bdmv` only once, and that a new scan is not started for a disc that has just been scanned. The disc ID must not change, or saved positions are lost. Prove it with a test that counts reads.

## Part C: Java files for the build (phase 19)

**Facts**

- libbluray needs two files, and their names must stay exactly like this: `libbluray-j2se-1.5.2.jar` and `libbluray-awt-j2se-1.5.2.jar`. They must be in the same folder. The version must equal the libbluray version inside the pinned `libmpv-2.dll`, which is 1.5.2.
- Nobody publishes these files for 1.5.2. They are built from source. Ant and meson are not needed; `javac` is enough. This was tried and gives the same classes as the official build.
- Use Java 17. The pinned DLL does not support Java 18 or newer: menus would fail there. Do not "upgrade" it.

- [ ] **C1. `tools/fetch_java.py`**, standard library only, same style as `tools/fetch_libmpv.py`. Two steps.

  **Step 1, the Java runtime.** Download this file, check the SHA-256, and unpack it with `zipfile`. The archive has one top folder, `jdk-17.0.21.1+2-jre`; its contents go to `vendor/java/`, so that `vendor/java/bin/server/jvm.dll` and `vendor/java/release` exist. Keep the `legal` folder and `NOTICE`.

  ```
  https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip
  739d8f2fd286dc2736d55cc8c9260980baefd275ad48cda242335bb0f08e0795
  ```

  **Step 2, the two JAR files.** Written to `vendor/bdj/`.

  1. Read `vendor/libmpv-2.dll` as bytes and find `libbluray-j2se-([0-9.]+)\.jar`. If the version is not `1.5.2`, stop with a message that says which version is needed.
  2. `git clone --depth 1 --branch 1.5.2 https://code.videolan.org/videolan/libbluray.git` into a temporary folder. `git rev-parse HEAD` must print `9a9f9c7c10c911dcf5bb95548947b5047c72159d`; otherwise stop.
  3. Find `javac` in `JAVA_HOME_17_X64`, then `JAVA_HOME`, then `PATH`. `javac -version` must say 17; otherwise stop. The runtime from step 1 has no compiler.
  4. Compile in two runs, with the options `-nowarn -encoding UTF-8 -g -XDignore.symbol.file -source 7 -target 7`. First run: every `.java` file under `contrib/asm/src`, with `-d CLASSES`. Second run: every `.java` file under `java`, `java-j2se` and `java-build-support`, all three inside `src/libbluray/bdj`, with `-cp CLASSES -d CLASSES`. Do not use `java-j2me`. Pass the files as `@list.txt`, one path per line in double quotes with forward slashes, because the command line would be too long for Windows and a backslash is an escape character there. Warnings are normal. Check the exit code.
  5. Pack with `zipfile`. Files under `java/awt/` and `sun/` go into the `awt` JAR, except those whose path starts with `java/awt/event/FocusEvent` or `sun/awt/CausedFocusEvent`: leave these out of both. Everything else goes into the main JAR. Each JAR starts with `META-INF/MANIFEST.MF` containing `Manifest-Version: 1.0` and an empty line, with CRLF line ends. Expect 759 classes in the main JAR and 33 in the other. Stop if a JAR has no classes.

  Tests use small invented archives and a fake `javac`; they never use the network.
- [ ] **C2. Continuous integration.** In the `build` job, after "Fetch libmpv", run `python tools/fetch_java.py`. GitHub's Windows runners normally include Java 17 and set `JAVA_HOME_17_X64`, so no extra action is needed. If it is ever missing, the script stops with a clear error. In "Place the runtime files beside the exe", copy `vendor\java` to `dist\WindowsBluRay\java` and `vendor\bdj` to `dist\WindowsBluRay\bdj`, with `-Recurse`. Update the comment in `WindowsBluRay.spec`.
- [ ] **C3. Never commit them.** Add `*.jar` to `.gitignore`, and `.jar` to the banned endings in `tools/check_public.py`, with a test.
- [ ] **C4. Licenses.** In `THIRD_PARTY.md`, add Eclipse Temurin 17 (GPL-2.0 with the Classpath Exception, source at `https://github.com/adoptium/jdk17u`), with the exact download address. Extend the libbluray entry: the JAR files are built from the unchanged source of tag 1.5.2 (LGPL-2.1-or-later) and include ASM (BSD-3-Clause, `contrib/asm/LICENSE.txt`).

## Part D: using Java in the app (phase 20)

**Facts**

- libbluray reads `JAVA_HOME` and `LIBBLURAY_CP` from the environment. Both must be set before `libmpv-2.dll` is loaded. `os.environ` works for this DLL.
- If `LIBBLURAY_CP` is a folder, it must end with a backslash. Without it, libbluray treats the folder as a file and fails.
- libbluray looks for DLLs that `jvm.dll` needs only beside the exe and in System32, but they are in `java\bin`. So the app must load `jvm.dll` first. Windows then reuses the loaded one.
- libbluray expects both paths in UTF-8, but Windows gives them in the system code page. A folder name such as `Müller` breaks this.
- One Java machine is created per process and never ends before the process does. That is normal. Playing a second disc reuses it.

- [ ] **D1. `runtime.py`.** Replace step 1 of `prepare`:
  - Look for `java/` and `bdj/` in `app_dir()`, then in `app_dir()/vendor`. Java is usable when `java/bin/server/jvm.dll` and both JAR files exist.
  - If usable, set `JAVA_HOME` to the `java` folder, and `LIBBLURAY_CP` to the `bdj` folder plus a backslash. These replace any value the user's system has.
  - Set `LIBBLURAY_PERSISTENT_ROOT` to `data_dir()/bdj/persistent` and `LIBBLURAY_CACHE_ROOT` to `data_dir()/bdj/cache`, and create both folders. Discs keep their own bookmarks there.
  - If one of these paths is not plain ASCII, use its short form from a new `winapi.short_path(path)` (`GetShortPathNameW`). If the short form is not ASCII either, Java is not usable, with the reason "Move the app to a folder whose name has only English letters."
  - On Windows, after the environment is set and before libmpv loads: `os.add_dll_directory(java/bin)`, keep the returned object, then load `java/bin/server/jvm.dll` with `ctypes.WinDLL(path, winmode=0x1100)` and keep the reference. If this raises `OSError`, record the reason. Java is then not usable, and playback without Java menus must still work.
  - Add `java_ready() -> bool`. In `status()`, replace the "Java" and "BD-J jar" rows with one row "Java menus".
- [ ] **D2. Remove the two settings.** Java is now included, so remove `java_home` and `bdj_jar` from `Settings`, their rows from the settings dialog, and their tests. An old `settings.json` that still contains them must load without a problem.
- [ ] **D3. Home page.** `bdj_ready` comes from `runtime.java_ready()`. It is read after `prepare` has run, not before; check the order in `__main__.py` and `MainWindow`. If Java is not usable, "Disc menu" stays disabled with the text "This disc's menu needs Java, which could not be started. Use All titles instead." Update the notice in `errors.py` to match.
- [ ] **D4. Menu keys.** Java menus often use the four color buttons of a remote. While a disc menu is active, map F1 to F4 to the `discnav` actions `red`, `green`, `yellow` and `blue`. These names were checked in the manual of the pinned mpv. Add them to the docstring of `menu_command`. Add the keys to `README.md`.
- [ ] **D5. Closing must always work.** A disc's Java program can hang while it is being stopped. In `MainWindow.shutdown`, save everything first, then start a daemon thread that waits 8 seconds and, if the shutdown has not finished, logs a warning and calls `os._exit(0)`. Keep the function that exits replaceable, so that tests never end the test run. A normal shutdown must cancel it.

## Part E: proving that Java starts (phase 21)

A build must fail when Java menus cannot start. `--self-test` can prove this without a real disc: a tiny folder is enough to make libbluray start Java. The bytes below were tried with libbluray 1.5.2 and Java 17.

- [ ] **E1. The tiny disc.** Add this to a new file `src/windowsbluray/disc/tiny_disc.py`, formatted to project style. A test checks that `open_source` reads it as `MenuKind.BDJ` with one title of 600 seconds.

  ```python
  def _bdj_object(name: bytes) -> bytes:
      return bytes([0x80, 0, 0, 0, 0xC0, 0]) + name + b"\0"


  def _index() -> bytes:
      app = struct.pack(">I", 34) + bytes(34)
      body = _bdj_object(b"00000") + _bdj_object(b"00000") + struct.pack(">H", 0)
      start = 40 + len(app)
      header = b"INDX0200" + struct.pack(">II", start, 0) + bytes(24)
      return header + app + struct.pack(">I", len(body)) + body


  def _playlist() -> bytes:
      app = struct.pack(">I", 14) + bytes([0, 1]) + bytes(12)
      stream = bytes([9, 1]) + struct.pack(">H", 0x1011) + bytes(6) + bytes([5, 0x1B, 0x61, 0, 0, 0])
      table = (
          struct.pack(">HH", 12 + len(stream), 0)
          + bytes([1, 0, 0, 0, 0, 0, 0, 0])
          + bytes(4)
          + stream
      )
      item = b"00000M2TS" + struct.pack(">HB", 1, 0) + struct.pack(">II", 45000, 45000 * 601)
      item += bytes(12) + table
      items = struct.pack(">HHH", 0, 1, 0) + struct.pack(">H", len(item)) + item
      items = struct.pack(">I", len(items)) + items
      mark = struct.pack(">H", 1) + bytes([0, 1]) + struct.pack(">HIHI", 0, 45000, 0xFFFF, 0)
      mark = struct.pack(">I", len(mark)) + mark
      start = 40 + len(app)
      header = b"MPLS0200" + struct.pack(">III", start, start + len(items), 0) + bytes(20)
      return header + app + items + mark


  # Write _index() to BDMV/index.bdmv and _playlist() to BDMV/PLAYLIST/00000.mpls.
  ```
- [ ] **E2. The self-test step "start Java for disc menus".** It runs after the WAV step and before shutdown.
  - If the app is frozen, missing Java files are a failure. When running from source without them, write `SKIP  start Java for disc menus: ...` and do not fail.
  - Use a second `mpv.MPV` with the same options as the first, `loglevel="trace"`, and a log handler that only appends to a list. libbluray's Java messages appear at `trace` and at no lower level.
  - Create the tiny disc in a temporary folder, set `bluray-device` to it, and load `bd://menu`.
  - Success: within 30 seconds, one log line contains `getBdjoN(00000.bdjo)`. Java code sends this line, so it proves that Java runs and can talk to the player. The errors after it are expected, because the tiny disc contains no program.
  - Failure: the time runs out. The report must show the last 15 log lines that contain `bdj`, `BD-J`, `Java` or `jvm`, without folder names.
  - Shut down the second player before the first, and delete the folder at the end even after a failure.
- [ ] **E3. Documents.** Update `README.md`: Java menus work without installing anything; the download is about 45 MB larger; programs on a disc run on the PC, as in any Blu-ray player, and some discs may try to use the internet. Update `docs/WINDOWS_TESTING.md`: a Java menu by keyboard and mouse; starting the movie from it; audio and subtitles chosen in it; the pop-up menu during the movie (P); back to the menu; a second Java disc without restarting; closing the app while a Java menu is open; a movie with a descriptive track starts with the main track.

## Finish (phase 22)

- [ ] Confirm in the code that every ticked item above is done and has a test.
- [ ] Run `tools/screenshots.py`. The "more" popup must fit at 800 x 500, scrolling if needed.
- [ ] Update the parts of `PLAN.md` that are no longer true (sections 2, 3, 6.5, 7.2, 8.4, 8.5, 8.6, 8.8, 9, 11).
- [ ] Update `PROGRESS.md`, including "Needs Windows check". Nothing about Java on Windows is confirmed until the CI build and a real disc have shown it.
- [ ] `tools/check.py` passes, everything is committed locally, nothing is pushed.
