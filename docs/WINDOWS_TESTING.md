# Windows testing checklist

Manual tests for a real Windows 11 PC. The Linux development machine cannot
run the real player, so every item here needs a human with a disc, an optical
drive and — for some items — an HDR display, a receiver or two monitors.

Work through the list in order. Tick a box when the expected result happens;
if it does not, note what happened instead (window, disc, drive, Windows
build, display scaling) and report it. Items that need hardware you do not
have should be marked "not testable" rather than left blank.

Environment worth recording at the top: Windows 11 build, display scaling
percent, optical drive model, and which discs you used.

## First start

- [ ] On a machine that never ran the app (no `%LOCALAPPDATA%\WindowsBluRay`),
      start `WindowsBluRay.exe`.
      **Expected:** the home screen appears with the disc icon, "Insert a
      Blu-ray disc", and the "Open folder" and "Open ISO" buttons; a settings
      icon sits at the top right; the title bar is dark and matches the
      window; the window opens at 1180 x 720. A `WindowsBluRay` folder with
      `settings.json` and `logs\` is created under `%LOCALAPPDATA%`. No crash,
      no dialog.

## Unencrypted folder

- [ ] Open (or drop) a folder that contains a `BDMV` directory and no `AACS`
      directory.
      **Expected:** "Reading disc..." shows briefly, then the home screen shows
      the disc name, one fact line (for example `4K UHD · HDR10 · 2 h 14
      min`, leaving out anything unknown), "Play movie", "Disc menu" (hidden
      when the disc has no menu) and "All titles". Playback starts without an
      error.

## ISO

- [ ] Open an `.iso` file.
      **Expected:** the home screen shows the disc from the ISO file. The
      title list arrives only after loading — "All titles" fills in once
      playback starts. Playback works; no error screen.

## Drive insert and eject

- [ ] With the app running and idle, insert a disc, wait, then eject it.
      **Expected:** within about two seconds the home screen shows the disc,
      named after the disc's volume label; ejecting returns to "Insert a
      Blu-ray disc". No crash, no Windows disk-error dialogs.

## Background preparation

- [ ] Insert a disc from the optical drive and watch the home screen.
      **Expected:** the line below the buttons shows "Getting the disc
      ready...", then "Ready to play"; all buttons stay enabled; `app.log`
      carries "preparing E: (longest)" and "disc prepared in N.N s". Press
      "Play movie": playback starts at once, with no second opening, and
      `app.log` shows "using the prepared disc". The app prepares
      what was started last: after "Disc menu" was used once on an HDMV disc,
      insert the disc again, wait for "Ready to play" and press "Disc menu";
      it starts just as fast. The other button has to open the disc again.
- [ ] Press "Play movie", then "Back" while the disc is still opening, and
      press Play again.
      **Expected:** the window never freezes; Back returns to the home page
      at once; the second Play starts the movie normally.
- [ ] While the disc is still preparing ("Getting the disc ready..."),
      eject it with the button on the drive. Repeat with a ready disc
      ("Ready to play"), and repeat both states with Windows' own eject
      (right-click the drive → Eject).
      **Expected:** in every case the home page's line clears, no error
      screen appears and the app stays alive; re-inserting a disc prepares
      it again.
- [ ] Remove a disc while it is preparing or ready, and insert a different
      one.
      **Expected:** the old disc is let go without an error, the new disc is
      prepared — "Getting the disc ready...", then "Ready to play" — and
      Play starts the new disc.
- [ ] Close the app while a disc is still opening.
      **Expected:** the window disappears at once and the app exits within
      about eight seconds even if the disc's opening hangs (the shutdown
      watchdog); no crash dialog.

## Encrypted disc without libraries

- [ ] Insert a commercial (encrypted) disc while no AACS or BD+ library is
      installed, and press "Play movie".
      **Expected:** playback fails with a friendly error screen — for example
      "This disc is encrypted" with "Playing it needs an AACS library, which
      is not included. See Settings > Disc support." A "Copy details" button
      is present. The app stays alive and you can return to the home page.

## User-installed libraries found

- [ ] Put your AACS library (and its key file) into the app folder or into
      `%LOCALAPPDATA%\WindowsBluRay\libs`, then open Settings → Disc support.
      **Expected:** one status row per component (libmpv, AACS library, BD+
      library, key file, Java menus) shows the installed ones as found,
      with their paths. Playing the encrypted disc now gets past the "library
      not included" error — either it plays, or the next honest error appears
      (for example "No key for this disc"). The app never opens the key
      file's contents.

## HDMV menu, three scalings

- [ ] Play a disc with an HDMV menu. Navigate with the arrow keys and Enter,
      then with the mouse (hover and click), at 100 percent, then repeat at
      125 and 150 percent display scaling (Settings → System → Display →
      Scale).
      **Expected:** menu buttons highlight and respond to both keyboard and
      mouse at every scaling; clicks land on the button you aimed at (menu
      coordinates are normalised across the picture, excluding black bars);
      Esc or Backspace leaves the menu; the disc-menu cursor stays visible
      while the menu is active; the bottom bar does not cover menu buttons
      when the mouse moves.
- [ ] With an HDMV menu active, go full screen (F or F11) and press Esc.
      **Expected:** the first Esc leaves full screen and the menu stays
      active; a second Esc goes back within the menu. With the menu active
      and full screen off, Esc goes back within the menu directly.

## BD-J disc fallback

- [ ] Play a BD-J disc with the bundled `java` and `bdj` folders removed
      from the app folder, so Java cannot start.
      **Expected:** the main title plays instead, and the notice "This disc's
      menu needs Java, which could not be started. Use All titles instead."
      appears once. On the home page, "Disc menu" is disabled with the same
      text.
- [ ] With the bundled `java` and `bdj` folders beside the app, play the
      same disc.
      **Expected:** the BD-J menu runs instead of the fallback. Java is
      bundled with the app; nothing needs to be configured.

## Java (BD-J) menus

- [ ] Play a disc with a Java (BD-J) menu, using the home page's "Disc menu"
      button. Navigate with the arrow keys and Enter, then with the mouse
      (hover and click); press F1 to F4 to reach the menu's colour buttons.
      **Expected:** the Java menu runs — no "needs Java" notice appears
      anywhere, and "Disc menu" was enabled on the home page; the menu
      responds to keyboard and mouse at your display scaling.
- [ ] Start the movie from the Java menu.
      **Expected:** the movie plays and the app stays on the video page.
- [ ] Choose an audio language or a subtitle language inside the Java menu,
      then start the movie.
      **Expected:** the movie follows the choices made in the menu.
- [ ] During the movie, press P to open the disc's pop-up menu, and select
      from it.
      **Expected:** the pop-up menu appears over the movie and the movie
      continues after the selection.
- [ ] During the movie, open the disc menu again (Ctrl+M, or "Disc menu" in
      the More popup).
      **Expected:** the app saves the playback position first, then loads the
      menu again; the movie can be started from it as usual.
- [ ] Play a second Java disc without restarting the app.
      **Expected:** its Java menu runs too — one Java runtime serves every
      disc of the session, and no restart is needed.
- [ ] Close the app while a Java menu is open.
      **Expected:** the app saves the position and the settings, then closes
      within about eight seconds even if the disc's Java program hangs (the
      shutdown watchdog); no crash dialog.
- [ ] Play a movie that offers a descriptive (audio description) track.
      **Expected:** playback starts with the main track, not the descriptive
      one; the app logs the track choice it made.

## Resume after restart

- [ ] Play a title past the 10-minute mark and past the first 60 seconds,
      note the position, close the app, start it again.
      **Expected:** the home page shows "Resume at H:MM:SS" with a secondary
      "Start over" button; resuming starts about 5 seconds before the saved
      position.
- [ ] Turn off "remember position" in Settings → Playback and repeat.
      **Expected:** no resume button; playback starts from the beginning.

## 1080i content

- [ ] Play a disc (or title) with 1080i content.
      **Expected:** deinterlacing is applied automatically — mpv picks a
      filter that works with the active decoder; no combing on motion. The
      More popup's "Deinterlace" entry cycles Auto, On and Off, and the
      picture changes accordingly.

## HDR movie, Windows HDR on and off

- [ ] Play an HDR10 disc with Windows HDR off (check with Win+Alt+B), then
      with Windows HDR on.
      **Expected:** with HDR off, the picture is tone-mapped and watchable,
      and — the first time ever — the notice "This is an HDR movie. To see it
      in HDR, turn on HDR in Windows (Win+Alt+B)." appears; it never appears
      again. With HDR on, the output is HDR: the playback info panel (I key)
      shows an HDR output. The app never turns the Windows HDR setting on by
      itself.

## Dolby Vision on SDR

- [ ] Play a Dolby Vision disc with Windows HDR off.
      **Expected:** the picture is tone-mapped and watchable; the playback
      info panel classifies the output as SDR. If the disc exposes no Dolby
      Vision profile, the source is classified like any other HDR — known
      limitation, not a failure.

## Subtitle brightness

- [ ] On an HDR disc, open the more popup and move the
      "Subtitle brightness (HDR)" slider (50 to 1000 nits).
      **Expected:** image subtitles get brighter and dimmer live; the value is
      stored and survives a restart. The slider row keeps the popup's
      background — no darker box around it.

## Passthrough to a receiver

- [ ] Connect an AV receiver, enable passthrough in Settings → Audio and
      subtitles, and play a disc with TrueHD or DTS-HD MA.
      **Expected:** the receiver lights up for the original bitstream. While
      passthrough is on the volume slider is disabled and its tooltip explains
      why; turning passthrough off returns volume control and decoded PCM.

## Fullscreen on each of two monitors

- [ ] With two monitors attached, go fullscreen (F or F11, or double-click)
      with the window on each monitor in turn; leave with Esc.
      **Expected:** fullscreen covers the monitor the window is on, with no
      frame; the video keeps painting (it is black only before the first
      frame); nothing is stuck on the other monitor.

## Snapping

- [ ] Snap the window with Win+Left / Win+Right, drag it between screen
      edges, and resize it down to its minimum (800 x 500).
      **Expected:** snapping works like any normal window (the title bar is
      the Windows one); at the minimum size no control is clipped or
      overlapping; the window's size and position are remembered across a
      restart.

## Overlays follow the window

- [ ] During playback, move, resize, minimise and restore the window, and
      drag it to the other monitor.
      **Expected:** the top bar, bottom bar, popups and message panels stay
      glued to the video; they hide while the window is minimised or the home
      page is showing; they never appear in the taskbar and never steal focus
      from the game or app you were using.

## Battery and power switching

- [ ] On a laptop, play with the "Auto" quality preset, unplug the power,
      then plug it back in.
      **Expected:** within about ten seconds of each change the quality
      preset switches — Performance on battery, Quality on power — without
      interrupting playback or a visible stutter beyond a normal preset
      change.

## Sleep and wake

- [ ] Put the PC to sleep while the app is idle, wake it; then repeat with a
      movie playing.
      **Expected:** after waking, the window is intact and usable; playback
      either continues or stops with a plain-language explanation — never a
      crash dialog; the resume position survives.

## Ejecting during playback

- [ ] Eject the disc while a movie is playing.
      **Expected:** the player reports the failure and a plain-language error
      screen appears (or playback ends and the app returns to the home
      page); no crash; re-inserting the disc and starting again works.

## Saving logs

- [ ] Open Settings → About and press "Save logs...".
      **Expected:** the save dialog suggests
      `WindowsBluRay-logs-YYYYMMDD-HHMM.zip` on the desktop; the written ZIP
      opens in Windows' own unzip and holds `info.txt` plus the log files;
      `info.txt` names the app version, the Windows version, the components
      and the settings without paths; none of the files carries the Windows
      user name, the computer name or a home-folder path. A failed save
      shows a plain message and never crashes.