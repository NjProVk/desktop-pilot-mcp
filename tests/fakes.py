"""A fully in-memory platform used by the unit tests (no real input is ever injected)."""

from __future__ import annotations

import dataclasses
import threading
import time
from typing import Any

from PIL import Image, ImageDraw

from desktop_pilot.errors import DesktopError, ErrorCode
from desktop_pilot.geometry import Rect
from desktop_pilot.platform.base import (
    AccessibilityBackend,
    ClipboardBackend,
    ElementData,
    InputBackend,
    MonitorInfo,
    OcrBackend,
    Platform,
    ScreenBackend,
    SystemBackend,
    WindowBackend,
    WindowInfo,
)


class FakeScreen(ScreenBackend):
    def __init__(self, monitors: list[MonitorInfo]) -> None:
        self._monitors = monitors
        self.cursor = (100, 100)
        self.frame = 0  # bump to simulate a visual change
        self.boxes: list[tuple[Rect, tuple[int, int, int]]] = []

    def monitors(self) -> list[MonitorInfo]:
        return list(self._monitors)

    def capture(self, rect: Rect) -> Image.Image:
        img = Image.new("RGB", (rect.width, rect.height), (30, 30, 30))
        d = ImageDraw.Draw(img)
        for r, color in self.boxes:
            d.rectangle([r.x - rect.x, r.y - rect.y, r.right - rect.x - 1, r.bottom - rect.y - 1], fill=color)
        return img

    def cursor_position(self) -> tuple[int, int]:
        return self.cursor


class FakeInput(InputBackend):
    def __init__(self, screen: FakeScreen) -> None:
        self.screen = screen
        self.events: list[tuple] = []
        self.down_keys: set[str] = set()
        self.down_buttons: set[str] = set()
        self.lock = threading.Lock()
        self.delay = 0.0
        self.on_event = None  # callable(event) for tests

    def _ev(self, *e: Any) -> None:
        with self.lock:
            self.events.append(e)
        if self.on_event:
            self.on_event(e)
        if self.delay:
            time.sleep(self.delay)

    def move(self, x: int, y: int) -> None:
        self.screen.cursor = (x, y)
        self._ev("move", x, y)

    def button(self, button: str, down: bool) -> None:
        (self.down_buttons.add if down else self.down_buttons.discard)(button)
        self._ev("button", button, down)

    def wheel(self, dx: float, dy: float) -> None:
        self._ev("wheel", dx, dy)

    def key(self, key: str, down: bool) -> None:
        (self.down_keys.add if down else self.down_keys.discard)(key)
        self._ev("key", key, down)

    def type_chars(self, text: str) -> None:
        self._ev("type", text)


class FakeWindows(WindowBackend):
    def __init__(self) -> None:
        self.windows: list[WindowInfo] = []
        self.fg: str | None = None
        self.activate_ok = True
        self.owners: dict[int, int] = {}  # dialog handle -> handle of the window that opened it

    def same_task(self, handle: Any, original: Any) -> bool:
        return self.owners.get(handle, handle) == self.owners.get(original, original)

    def add(self, wid: str, title: str, rect: Rect, **kw: Any) -> WindowInfo:
        w = WindowInfo(id=wid, handle=int(wid.split(":")[1], 0), title=title, rect=rect, pid=kw.pop("pid", 42),
                       process=kw.pop("process", "app.exe"), **kw)
        self.windows.insert(0, w)
        self._renumber()
        return w

    def _renumber(self) -> None:
        for i, w in enumerate(self.windows):
            w.z = i
            w.foreground = w.id == self.fg

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        self._renumber()
        return [w for w in self.windows]

    def foreground(self) -> WindowInfo | None:
        self._renumber()
        return next((w for w in self.windows if w.id == self.fg), None)

    def get(self, window_id: str) -> WindowInfo | None:
        self._renumber()
        return next((w for w in self.windows if w.id == window_id), None)

    def activate(self, window: WindowInfo) -> bool:
        if self.activate_ok:
            self.fg = window.id
            self.windows.remove(window)
            self.windows.insert(0, window)
        return self.activate_ok

    def set_state(self, window: WindowInfo, state: str) -> None:
        window.state = {"minimize": "minimized", "maximize": "maximized", "restore": "normal"}[state]

    def set_bounds(self, window: WindowInfo, rect: Rect) -> None:
        window.rect = rect

    def close(self, window: WindowInfo) -> None:
        self.windows.remove(window)


class FakeAccessibility(AccessibilityBackend):
    name = "fake"

    def __init__(self) -> None:
        self.elements_by_window: dict[str, list[ElementData]] = {}
        self.focused: ElementData | None = None
        self.text: dict[int, str] = {}
        self.performed: list[tuple] = []
        self.stale: set[int] = set()

    def available(self) -> bool:
        return True

    def elements(self, window, root, *, max_depth, max_elements, deadline):
        return list(self.elements_by_window.get(window.id if window else "", []))[:max_elements]

    def element_at(self, x, y):
        for els in self.elements_by_window.values():
            for e in reversed(els):
                if e.rect and e.rect.contains(x, y):
                    return [e]
        return []

    def focused_element(self):
        return self.focused

    def refresh(self, ref):
        if id(ref) in self.stale:
            raise DesktopError(ErrorCode.ELEMENT_STALE, "gone")
        for els in self.elements_by_window.values():
            for e in els:
                if e.ref is ref:
                    # like a real backend: a fresh snapshot of the live properties
                    return dataclasses.replace(e, states=dict(e.states), actions=list(e.actions))
        raise DesktopError(ErrorCode.ELEMENT_STALE, "gone")

    def perform(self, ref, action, value=None):
        self.performed.append((ref, action, value))
        for els in self.elements_by_window.values():
            for e in els:
                if e.ref is ref and action == "toggle":
                    e.states["toggle_state"] = "on" if e.states.get("toggle_state") != "on" else "off"
        return {"returned": True}

    def read_text(self, ref, max_chars):
        return self.text.get(id(ref))


class FakeClipboard(ClipboardBackend):
    def __init__(self) -> None:
        self.text: str | None = "user clipboard"

    def get_text(self):
        return self.text

    def set_text(self, text, *, private=True):
        self.text = text

    def snapshot(self):
        return self.text

    def restore(self, snap):
        self.text = snap
        return {"restored": True, "complete": True}


class FakeSystem(SystemBackend):
    def __init__(self) -> None:
        self.secure = False
        self.hotkey_cb = None

    def check_input_allowed(self, target):
        if self.secure:
            raise DesktopError(ErrorCode.SECURE_DESKTOP, "secure desktop")
        if target is not None and target.elevated:
            raise DesktopError(ErrorCode.PERMISSION_DENIED, "elevated")

    def start_hotkey(self, combo, callback):
        self.hotkey_cb = callback
        return True, "fake hotkey"


def make_platform(monitors: list[MonitorInfo] | None = None) -> Platform:
    mons = monitors or [
        MonitorInfo(0, "PRIMARY", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), True, 96, 1.0),
        MonitorInfo(1, "LEFT", Rect(-2560, -200, 2560, 1440), Rect(-2560, -200, 2560, 1400), False, 144, 1.5),
    ]
    screen = FakeScreen(mons)
    return Platform(
        name="fake",
        screen=screen,
        input=FakeInput(screen),
        windows=FakeWindows(),
        accessibility=FakeAccessibility(),
        clipboard=FakeClipboard(),
        system=FakeSystem(),
        ocr=OcrBackend(),
    )
