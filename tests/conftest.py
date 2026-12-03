import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from desktop_pilot import keys  # noqa: E402
from desktop_pilot.config import Settings  # noqa: E402
from desktop_pilot.desktop import Desktop  # noqa: E402
from desktop_pilot.geometry import Rect  # noqa: E402

from fakes import make_platform  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def settings():
    s = Settings()
    s.settle_timeout_ms = 200
    s.settle_quiet_ms = 40
    s.type_char_delay_ms = 0
    s.clipboard_restore_delay_ms = 0
    s.max_hold_seconds = 60
    return s


@pytest.fixture
def platform():
    return make_platform()


@pytest.fixture
def desk(platform, settings, monkeypatch):
    monkeypatch.setattr(keys, "RESERVED_COMBOS", [])
    d = Desktop(platform, settings)
    d.start()
    w = platform.windows.add("win:0x10", "Editor", Rect(100, 100, 800, 600), process="editor.exe")
    platform.windows.fg = w.id
    yield d
    d.shutdown()
