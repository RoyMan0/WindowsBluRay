"""A stub of the python-mpv module for tests; no libmpv needed.

PLAN.md section 10 says the mpv_player tests put a stub ``mpv`` module into
``sys.modules``. This helper builds that stub. It follows the same idea as
``tests/builders.py``: a test double written separately from the code under
test. Nothing here imports the real python-mpv or touches libmpv, so the
suite runs on the Linux development machine.
"""

from __future__ import annotations

import sys
import types
from typing import Any


class MpvEventID:
    """Mirrors the parts of python-mpv's ``MpvEventID`` the player uses."""

    NONE = 0
    SHUTDOWN = 1
    LOG_MESSAGE = 2
    END_FILE = 7
    FILE_LOADED = 8
    PROPERTY_CHANGE = 22


class MpvEventEndFile:
    """Mirrors python-mpv's ``MpvEventEndFile`` reasons."""

    EOF = 0
    RESTARTED = 1
    ABORTED = 2
    QUIT = 3
    ERROR = 4
    REDIRECT = 5


class StubEvent:
    """A stand-in for python-mpv's ``MpvEvent``, good enough for the player.

    ``event_id`` is a plain int; the player reads ``event_id.value`` with a
    fallback to the int itself, which this satisfies.
    """

    def __init__(self, event_id: int, reason: int | None = None) -> None:
        self.event_id = event_id
        self.data = types.SimpleNamespace(reason=reason) if reason is not None else None


class StubMpv:
    """Records everything a test may inspect and offers small drive helpers."""

    # FIXES D4: tests set this class attribute to an ``MpvEventEndFile``
    # reason; every ``loadfile`` then fires an END_FILE event with that
    # reason, as if the file had played. The self-test's playback step
    # needs it; the player tests fire events by hand and leave it None.
    auto_end_file: Any = None

    # UPDATE2 E2: tests set this class attribute to a list of
    # (level, prefix, text) triples; every ``loadfile`` then emits them
    # through the constructor's log handler, as if libmpv had logged them.
    # The self-test's Java probe step needs it; the other tests leave it
    # unset.
    auto_log: Any = None

    def __init__(
        self,
        *flags: str,
        log_handler: Any = None,
        loglevel: Any = None,
        **opts: Any,
    ) -> None:
        self.flags = flags
        self.log_handler = log_handler
        self.loglevel = loglevel
        self.creation_options: dict[str, Any] = dict(opts)
        self.properties: dict[str, Any] = {"mpv-version": "0.42.0"}
        self.commands: list[tuple[Any, ...]] = []
        self.loaded: list[tuple[Any, ...]] = []
        # One entry per property set, command and loadfile call, in order, so
        # a test can check that something happened *before* a loadfile (B4).
        self.operations: list[str] = []
        self.observers: dict[str, list[Any]] = {}
        self.event_callbacks: list[Any] = []
        self.terminate_calls = 0
        # Tests add names here to make the stub raise on access.
        self.set_errors: set[str] = set()
        self.get_errors: set[str] = set()

    # -- property access, like mpv.MPV ----------------------------------
    #
    # In python-mpv, ``m[name]`` reads and writes ``options/<name>``, not the
    # live property. Reading ``m["osd-dimensions"]`` or ``m["mpv-version"]``
    # fails, because those are not options. The stub refuses this form, so the
    # code under test must use the real properties.

    def __setitem__(self, name: str, value: Any) -> None:
        raise AssertionError(f"m[{name!r}] sets an option, not the live property")

    def __getitem__(self, name: str) -> Any:
        raise AssertionError(f"m[{name!r}] reads an option, not the live property")

    def _set_property(self, name: str, value: Any) -> None:
        self.operations.append(f"set:{name}")
        if name in self.set_errors:
            raise OSError(f"stub refuses to set {name}")
        self.properties[name] = value

    def __getattr__(self, name: str) -> Any:
        """Only called for names that are not real attributes of the stub."""
        if name.startswith("__") or name == "properties":
            raise AttributeError(name)
        name = name.replace("_", "-")
        if name in self.get_errors or name not in self.properties:
            raise AttributeError(f"mpv property does not exist: {name}")
        return self.properties[name]

    # -- commands and files ---------------------------------------------

    def command(self, name: str, *args: Any) -> None:
        self.operations.append(f"command:{name}")
        self.commands.append((name, *args))

    def loadfile(
        self, filename: str, mode: str = "replace", index: Any = None, **options: Any
    ) -> None:
        self.operations.append(f"loadfile:{filename}")
        self.loaded.append((filename, mode, index, options))
        if self.auto_log:
            for entry in self.auto_log:
                self.emit_log(*entry)
        if self.auto_end_file is not None:
            self.fire_event(StubEvent(MpvEventID.END_FILE, self.auto_end_file))

    # -- observers and events ------------------------------------------

    def observe_property(self, name: str, handler: Any) -> None:
        self.observers.setdefault(name, []).append(handler)

    def register_event_callback(self, callback: Any) -> None:
        self.event_callbacks.append(callback)

    def terminate(self) -> None:
        self.terminate_calls += 1

    # -- test helpers ---------------------------------------------------

    def change(self, name: str, value: Any) -> None:
        """Pretend libmpv changed a property: store it, then notify observers."""
        self.properties[name] = value
        for handler in self.observers.get(name, []):
            handler(name, value)

    def fire_event(self, event: StubEvent) -> None:
        for callback in self.event_callbacks:
            callback(event)

    def emit_log(self, level: str, prefix: str, text: str) -> None:
        """Pretend libmpv logged a line, via the constructor's log handler."""
        if self.log_handler is not None:
            self.log_handler(level, prefix, text)


def install(monkeypatch: Any) -> types.ModuleType:
    """Put a stub ``mpv`` module into ``sys.modules`` and return it.

    The returned module carries a ``created`` list holding every ``StubMpv``
    instance built while the test runs, so a test can reach the player's
    ``mpv.MPV(...)`` object even when the production code keeps it private.
    """
    created: list[StubMpv] = []

    class TrackingMpv(StubMpv):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            created.append(self)

    module = types.ModuleType("mpv")
    module.MPV = TrackingMpv  # type: ignore[attr-defined]
    module.MpvEventID = MpvEventID  # type: ignore[attr-defined]
    module.MpvEventEndFile = MpvEventEndFile  # type: ignore[attr-defined]
    module.created = created  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "mpv", module)
    return module
