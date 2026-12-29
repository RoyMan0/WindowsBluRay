"""Tests for the Phase 8 packaging artefacts (PLAN.md section 11).

The spec, the CI workflow and the docs cannot be executed here, but their
plan-mandated invariants can: the spec must stay one-folder, windowed and
UPX-free and must never exclude a Qt module the app imports; the CI workflow
must keep the pinned action versions, the read-only default permission and
the release job's write access; the README must carry the honest limits and
the trademark notice; and the Windows testing checklist must cover every
scenario section 12 lists.
"""

from __future__ import annotations

import ast
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]

# The four Qt modules the app imports (grep src for "from PySide6").
USED_QT_MODULES = frozenset(
    {"PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtSvg"}
)


def _spec_text() -> str:
    return (_REPO / "WindowsBluRay.spec").read_text(encoding="utf-8")


def _ci_text() -> str:
    return (_REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


# ------------------------------------------------------------------------- spec


def _qt_excludes() -> list[str]:
    """The QT_EXCLUDES list literal from the spec, parsed without executing it."""
    tree = ast.parse(_spec_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "QT_EXCLUDES" for target in node.targets
        ):
            values = node.value
            assert isinstance(values, ast.List)
            return [element.value for element in values.elts]
    raise AssertionError("QT_EXCLUDES not found in the spec")


def test_the_spec_is_one_folder_windowed_and_upx_free() -> None:
    text = _spec_text()
    assert "exclude_binaries=True" in text  # one-folder: COLLECT gathers binaries
    assert "console=False" in text  # windowed: no console window
    assert "upx=False" in text  # the plan forbids UPX
    assert "COLLECT(" in text


def test_the_spec_never_excludes_a_used_qt_module() -> None:
    excludes = _qt_excludes()
    assert excludes, "the plan asks for the unused Qt modules to be excluded"
    assert USED_QT_MODULES.isdisjoint(excludes)
    assert all(name.startswith("PySide6.") for name in excludes)


def test_the_spec_builds_the_package_entry_point() -> None:
    text = _spec_text()
    assert "windowsbluray" in text and "__main__.py" in text
    assert (_REPO / "src" / "windowsbluray" / "__main__.py").is_file()


def test_the_spec_documents_the_beside_the_exe_layout() -> None:
    # PyInstaller cannot put files beside the exe from the spec; the header
    # must say so and point at the copy step in the CI build job.
    text = _spec_text()
    assert "libmpv-2.dll" in text and "_internal" in text
    assert "ci.yml" in text


# --------------------------------------------------------------------------- CI


def test_ci_uses_the_pinned_action_versions() -> None:
    text = _ci_text()
    for action in (
        "actions/checkout@v7",
        "actions/setup-python@v7",
        "actions/upload-artifact@v7",
        "softprops/action-gh-release@v3",
    ):
        assert action in text, action


def test_ci_permissions_default_to_read_and_release_writes() -> None:
    text = _ci_text()
    assert "contents: read" in text
    assert "contents: write" in text
    # The write permission belongs to the release job alone.
    assert text.count("contents: write") == 1


def test_ci_test_job_matches_the_plan() -> None:
    text = _ci_text()
    assert "ubuntu-latest" in text and "windows-latest" in text
    assert 'python-version: "3.13"' in text
    assert "libgl1 libegl1" in text  # the Ubuntu GL libraries
    assert "python tools/check.py" in text


def test_ci_build_job_runs_the_built_exe_self_test() -> None:
    text = _ci_text()
    assert "needs: test" in text  # the build runs after the tests
    assert "python tools/fetch_libmpv.py" in text
    assert "WindowsBluRay.spec" in text
    assert "Start-Process" in text and "-Wait -PassThru" in text
    assert "--self-test" in text
    # The files that must sit beside the exe are copied after COLLECT.
    assert "Copy-Item vendor\\libmpv-2.dll" in text
    assert "LICENSE, THIRD_PARTY.md, README.md" in text


def test_ci_build_job_fetches_java_after_libmpv() -> None:
    """UPDATE2.md Part C: the build job runs fetch_java.py right after the
    libmpv fetch, because the JAR build reads the version from the DLL."""
    text = _ci_text()
    assert "python tools/fetch_java.py" in text
    assert text.index("python tools/fetch_libmpv.py") < text.index("python tools/fetch_java.py")


def test_ci_build_job_copies_java_and_bdj_beside_the_exe() -> None:
    """UPDATE2.md Part C: the runtime folder and the JAR folder are copied
    next to the exe with -Recurse, like libmpv."""
    text = _ci_text()
    assert "Copy-Item vendor\\java dist\\WindowsBluRay\\java -Recurse" in text
    assert "Copy-Item vendor\\bdj dist\\WindowsBluRay\\bdj -Recurse" in text


def test_the_spec_documents_the_java_layout() -> None:
    """UPDATE2.md Part C: the spec's header comment lists the two new
    folders beside the exe."""
    text = _spec_text()
    assert "fetch_java" in text
    assert "vendor\\java" in text
    assert "vendor\\bdj" in text


def test_ci_release_job_is_tag_gated() -> None:
    text = _ci_text()
    assert "startsWith(github.ref, 'refs/tags/v')" in text
    assert "sha256sum" in text  # the release carries the zip and its hash


def test_ci_release_job_downloads_into_the_bundle_folder() -> None:
    """D3: upload-artifact stores the *contents* of dist/WindowsBluRay, so
    the release job must download into dist/WindowsBluRay; downloading
    into dist would leave no WindowsBluRay folder to zip."""
    text = _ci_text()
    release = text.split("  release:", 1)[1]
    download = release.split("Download the built bundle", 1)[1].split("Zip the bundle", 1)[0]
    assert "path: dist/WindowsBluRay" in download
    # The zip step still zips the WindowsBluRay folder from dist.
    zip_step = release.split("Zip the bundle", 1)[1]
    assert "working-directory: dist" in zip_step
    assert "WindowsBluRay" in zip_step


# ------------------------------------------------------------------------ docs


def test_readme_carries_the_honest_limits_and_the_trademark() -> None:
    text = (_REPO / "README.md").read_text(encoding="utf-8")
    for heading in (
        "## Screenshot",
        "## Download and run",
        "## What works",
        "## Keyboard",
        "## Encrypted discs",
        "## Limits",
        "## Running from source",
        "## License",
    ):
        assert heading in text, heading
    assert "not yet been tested with a wide range of discs" in text
    assert '"Blu-ray" is a trademark of the Blu-ray Disc Association' in text
    assert "not affiliated with it" in text
    assert "GPL-3.0-or-later" in text


def test_third_party_lists_every_component_and_the_pinned_build() -> None:
    text = (_REPO / "THIRD_PARTY.md").read_text(encoding="utf-8")
    for component in (
        "mpv",
        "FFmpeg",
        "libbluray",
        "libplacebo",
        "PySide6",
        "python-mpv",
        "Python",
        "PyInstaller",
    ):
        assert component in text, component
    # The exact release URL of the pinned GPL build, per section 11.
    assert "mpv-dev-x86_64-20261210-git-afd386480c.7z" in text
    assert "LGPL-3.0" in text  # Qt and PySide6


def test_third_party_license_labels_are_the_corrected_ones() -> None:
    """D6: the labels corrected in FIXES Part D, checked where possible
    against the installed packages' metadata."""
    text = (_REPO / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert "License: MIT" not in text  # python-mpv is not MIT
    assert "GPL-2.0-or-later OR LGPL-2.1-or-later" in text  # python-mpv
    assert "exception that allows distributing" in text  # PyInstaller
    assert "as built into the bundled libmpv" in text  # FFmpeg


def test_third_party_lists_the_java_runtime() -> None:
    """C4: Eclipse Temurin 17 with its license, source and the exact
    download address."""
    text = (_REPO / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert "Eclipse Temurin 17" in text
    assert "GPL-2.0" in text and "Classpath Exception" in text
    assert "https://github.com/adoptium/jdk17u" in text
    assert (
        "https://github.com/adoptium/temurin17-binaries/releases/download/"
        "jdk-17.0.21.1%2B2/OpenJDK17U-jre_x64_windows_hotspot_17.0.21.1_2.zip" in text
    )


def test_third_party_describes_the_bdj_jar_build() -> None:
    """C4: the libbluray entry says where the two JAR files come from."""
    text = (_REPO / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert "libbluray-j2se-1.5.2.jar" in text
    assert "libbluray-awt-j2se-1.5.2.jar" in text
    assert "tag 1.5.2" in text
    assert "LGPL-2.1-or-later" in text  # the libbluray source
    assert "ASM" in text and "BSD-3-Clause" in text
    assert "contrib/asm/LICENSE.txt" in text


def test_windows_testing_covers_every_plan_scenario() -> None:
    text = (_REPO / "docs" / "WINDOWS_TESTING.md").read_text(encoding="utf-8")
    scenarios = (
        "First start",
        "Unencrypted folder",
        "## ISO",
        "Drive insert and eject",
        "Encrypted disc without libraries",
        "User-installed libraries found",
        "HDMV menu",
        "BD-J disc fallback",
        "Resume after restart",
        "1080i content",
        "Windows HDR on and off",
        "Dolby Vision on SDR",
        "Subtitle brightness",
        "Passthrough to a receiver",
        "each of two monitors",
        "Snapping",
        "Overlays follow the window",
        "Battery and power switching",
        "Sleep and wake",
        "Ejecting during playback",
    )
    for scenario in scenarios:
        assert scenario in text, scenario
    assert "125" in text and "150" in text  # the three scalings
    assert "Win+Alt+B" in text and "Subtitle brightness (HDR)" in text
    assert text.count("- [ ]") >= 20  # checkboxes with expected results


def test_readme_documents_the_bundled_java_menus() -> None:
    """UPDATE2 E3: the README says the Java menus work without installing
    anything, the download is about 45 MB larger, and programs on a disc run
    on the PC and may try to use the internet. The stale claim that the app
    does not include the Java files is gone."""
    text = (_REPO / "README.md").read_text(encoding="utf-8")
    assert "without installing anything" in text
    assert "45 MB" in text
    assert "run on your PC" in text
    assert "internet" in text
    assert "BD-J jar file that this" not in text


def test_windows_testing_covers_the_java_menus() -> None:
    """UPDATE2 E3: the checklist covers the Java menu scenarios — keyboard
    and mouse, starting the movie from the menu, its audio and subtitle
    choices, the P pop-up menu, back to the menu, a second Java disc,
    closing with a menu open, and the descriptive track."""
    text = (_REPO / "docs" / "WINDOWS_TESTING.md").read_text(encoding="utf-8")
    assert "## Java (BD-J) menus" in text
    for phrase in (
        "arrow keys and Enter",
        "pop-up menu",
        "second Java disc",
        "without restarting",
        "descriptive",
    ):
        assert phrase in text, phrase


def test_windows_testing_covers_the_ready_disc_scenarios() -> None:
    """UPDATE3 Finish: the checklist covers the ready-disc scenarios —
    background opening with Play and with Disc menu, Back and Play again,
    eject by the button on the drive and in Windows while a disc is being
    prepared and when it is ready, a disc swap, closing the app while a
    disc opens, Esc in a menu in full screen, and saving the logs."""
    text = (_REPO / "docs" / "WINDOWS_TESTING.md").read_text(encoding="utf-8")
    assert "## Background preparation" in text
    assert "## Saving logs" in text
    for phrase in (
        "Getting the disc ready...",
        "Ready to play",
        "using the prepared disc",
        "the button on the drive",
        "right-click the drive",
        "the first Esc leaves full screen",
        "Save logs...",
        "WindowsBluRay-logs-",
    ):
        assert phrase in text, phrase


def test_readme_documents_background_opening_and_saving_logs() -> None:
    """UPDATE3 Finish: the README says discs open in the background so Play
    and Disc menu start at once, the setting can be turned off, the window
    never freezes while a disc opens, and the "Save logs..." button writes
    a ZIP with personal details removed."""
    text = (_REPO / "README.md").read_text(encoding="utf-8")
    for phrase in (
        "Getting the disc ready...",
        "Ready to play",
        "Get discs ready in the background",
        "never freezes",
        "Save logs...",
    ):
        assert phrase in text, phrase
