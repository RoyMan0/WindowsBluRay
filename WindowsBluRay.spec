# WindowsBluRay.spec — the PyInstaller build recipe (PLAN.md section 11).
#
# One-folder build, windowed (no console), no UPX. The app imports only
# PySide6.QtCore, QtGui, QtWidgets and QtSvg, so the other Qt modules are
# excluded.
#
# IMPORTANT — the layout this spec alone does not produce. PyInstaller places
# everything a COLLECT receives under dist/WindowsBluRay/_internal, but the
# app must find libmpv and the Java files beside the executable:
# runtime.prepare() looks in the exe's own folder (and its vendor/
# subfolder), never in _internal. After the build, copy these files beside
# dist/WindowsBluRay/WindowsBluRay.exe:
#
#   vendor\libmpv-2.dll    (produced by tools\fetch_libmpv.py)
#   vendor\java            (Java runtime, produced by tools\fetch_java.py)
#   vendor\bdj             (the two BD-J JAR files, produced by
#                            tools\fetch_java.py)
#   LICENSE
#   THIRD_PARTY.md
#   README.md
#
# The CI build job (.github/workflows/ci.yml) performs exactly this copy and
# then runs the built exe's --self-test, so a missing copy fails the build.
# A manual build must do the same; see README.md, "Building a release".

from pathlib import Path

ROOT = Path(SPECPATH)

# The app uses QtCore, QtGui, QtWidgets and QtSvg only (PLAN.md section 8:
# no QML, no render-API embedding, so no OpenGL widgets either).
QT_EXCLUDES = [
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtConcurrent",
    "PySide6.QtDataVisualization",
    "PySide6.QtDBus",
    "PySide6.QtGraphs",
    "PySide6.QtHelp",
    "PySide6.QtHttpServer",
    "PySide6.QtLocation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtNfc",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSensors",
    "PySide6.QtSerialBus",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtTextToSpeech",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
]

a = Analysis(
    [str(ROOT / "src" / "windowsbluray" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=QT_EXCLUDES,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,  # one-folder build: COLLECT gathers the binaries
    name="WindowsBluRay",
    debug=False,
    strip=False,
    upx=False,  # the plan forbids UPX
    console=False,  # windowed: no console window
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="WindowsBluRay",
)