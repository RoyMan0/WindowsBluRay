"""Pytest configuration for the whole test suite.

The Qt platform must be fixed before any Qt import happens, and pytest
imports conftest.py before it imports test modules. Tests never touch a
real display, a disc, libmpv or Windows.
"""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
