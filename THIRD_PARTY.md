# Third-party components

WindowsBluRay bundles or links against the third-party software listed
below. The project itself is GPL-3.0-or-later, because the bundled libmpv
build is a GPL build. This file is a good-faith attribution list, not legal
advice; each project's own license governs its own code, so check the
respective `LICENSE` files before redistributing anything. The license
labels were corrected in FIXES D6 and checked against the installed
packages' metadata where possible (python-mpv); PyInstaller is a build
dependency that is not installed here, and FFmpeg and libmpv live inside
the bundled DLL.

## mpv / libmpv

The playback engine, bundled as `libmpv-2.dll`.

- Pinned build — exact release URL (PLAN.md section 2):
  <https://github.com/shinchiro/mpv-winbuild-cmake/releases/download/20261210/mpv-dev-x86_64-20261210-git-afd386480c.7z>
- Build project: <https://github.com/shinchiro/mpv-winbuild-cmake>
- mpv source: <https://github.com/mpv-player/mpv>
- License: GPL-2.0-or-later. The bundled build links GPL components, which
  is why WindowsBluRay is GPL-3.0-or-later.

## FFmpeg

Decoding and demuxing inside the bundled mpv build.

- <https://ffmpeg.org/>
- License: GPL-2.0-or-later as built into the bundled libmpv, which is a
  GPL build (FIXES D6). Upstream FFmpeg's own default is LGPL-2.1-or-later;
  a build that enables GPL components (some encoders and decoders) is GPL
  as a whole, and that is what is bundled here.

## libbluray

Blu-ray disc navigation and playback, part of the bundled mpv build.

- <https://code.videolan.org/videolan/libbluray>
- License: LGPL-2.1-or-later.

## libplacebo

GPU rendering library used by mpv's `gpu-next` video output.

- <https://github.com/haasn/libplacebo>
- License: LGPL-2.1-or-later.

## Qt and PySide6

The widget toolkit and its Python binding. The app uses PySide6-Essentials.

- Qt: <https://www.qt.io/> — License: LGPL-3.0.
- PySide6: <https://www.qt.io/qt-for-python> — License: LGPL-3.0.
  Source: <https://code.qt.io/cgit/pyside/pyside-setup.git/>

## python-mpv

The Python wrapper around libmpv used by the player.

- <https://github.com/mpv-python/python-mpv>
- License: GPL-2.0-or-later OR LGPL-2.1-or-later — python-mpv inherits the
  underlying libmpv's license (FIXES D6; checked against the `License`
  field of the installed package's metadata, which reads `GPLv2+ or
  LGPLv2.1+`).

## Python

The interpreter the app runs on.

- <https://www.python.org/>
- License: PSF License (Python Software Foundation License).

## PyInstaller

Builds the Windows release bundle from source; it is a build tool, not part
of the app's runtime.

- <https://github.com/pyinstaller/pyinstaller>
- License: GPL-2.0-or-later, with an exception that allows distributing
  applications built with PyInstaller (FIXES D6). PyInstaller is a build
  dependency and is not installed on the development machine, so this label
  comes from the review, not from package metadata.