"""Serialization, cancellation, emergency stop and release of held inputs."""

import threading
import time

import anyio
import pytest

from desktop_pilot.errors import DesktopError, ErrorCode
from desktop_pilot.keys import parse_combo

pytestmark = pytest.mark.anyio


async def test_exclusive_actions_never_interleave(desk, platform):
    inp = platform.input
    inp.delay = 0.002

    def action(tag):
        def fn(tok):
            for i in range(15):
                desk.ctl.key_down(tok, "a")
                inp._ev("mark", tag, i)
                desk.ctl.key_up("a")
            return tag

        return fn

    async def go(tag):
        await desk.ctl.run(action(tag), exclusive=True)

    async with anyio.create_task_group() as tg:
        for tag in ("A", "B", "C"):
            tg.start_soon(go, tag)
    marks = [e[1] for e in inp.events if e[0] == "mark"]
    # each action's 15 marks are contiguous
    blocks = [marks[i : i + 15] for i in range(0, len(marks), 15)]
    assert all(len(set(b)) == 1 for b in blocks) and len(blocks) == 3


async def test_error_inside_action_releases_transient_inputs(desk, platform):
    def fn(tok):
        desk.ctl.key_down(tok, "shift")
        desk.ctl.button_down(tok, "left")
        raise DesktopError(ErrorCode.INPUT_FAILED, "boom")

    with pytest.raises(DesktopError):
        await desk.ctl.run(fn, exclusive=True)
    assert platform.input.down_keys == set()
    assert platform.input.down_buttons == set()


async def test_client_cancellation_stops_action_and_releases(desk, platform):
    started = threading.Event()

    def fn(tok):
        desk.ctl.key_down(tok, "ctrl")
        started.set()
        for _ in range(200):
            tok.sleep(0.01)  # cancellation point
        return "finished"

    with anyio.move_on_after(0.15):
        await desk.ctl.run(fn, exclusive=True)
    assert started.is_set()
    assert platform.input.down_keys == set()
    # the lock was released: the next action runs immediately
    assert await desk.ctl.run(lambda tok: "next", exclusive=True) == "next"


async def test_emergency_stop_cancels_releases_and_latches(desk, platform):
    def hold(tok):
        desk.ctl.key_down(tok, "shift", persistent=True)
        return True

    await desk.ctl.run(hold, exclusive=True)
    assert "shift" in platform.input.down_keys

    def long_action(tok):
        desk.ctl.key_down(tok, "alt")
        while True:
            desk.ctl.check(tok, user=False)
            time.sleep(0.005)

    # what the hotkey thread does when the user presses the emergency-stop shortcut
    timer = threading.Timer(0.05, platform.system.hotkey_cb)
    timer.start()
    with pytest.raises(DesktopError) as e:
        await desk.ctl.run(long_action, exclusive=True)
    assert e.value.code == ErrorCode.EMERGENCY_STOP
    assert platform.input.down_keys == set()
    # latched: new input actions are refused ...
    with pytest.raises(DesktopError) as e2:
        await desk.ctl.run(lambda tok: None, exclusive=True)
    assert e2.value.code == ErrorCode.EMERGENCY_STOP
    # ... and so is reading the screen: the user has taken over (only the state report runs)
    with pytest.raises(DesktopError) as e3:
        await desk.ctl.run(lambda tok: "look", exclusive=False)
    assert e3.value.code == ErrorCode.EMERGENCY_STOP
    assert await desk.ctl.run(lambda tok: "state", exclusive=False, during_stop=True) == "state"
    # the agent cannot resume by itself
    assert desk.ctl.emergency_stop("agent") is True
    # the user's second press resumes
    platform.system.hotkey_cb()
    assert not desk.ctl.estop_active
    assert await desk.ctl.run(lambda tok: "ok", exclusive=True) == "ok"


async def test_user_mouse_movement_interrupts(desk, platform):
    def fn(tok):
        desk.ctl.move(tok, 500, 500)
        platform.screen.cursor = (700, 650)  # the human grabbed the mouse
        desk.ctl.move(tok, 510, 510)

    with pytest.raises(DesktopError) as e:
        await desk.ctl.run(fn, exclusive=True)
    assert e.value.code == ErrorCode.USER_INTERRUPTED


async def test_held_inputs_auto_release(desk, platform, settings):
    settings.max_hold_seconds = 0.5
    await desk.ctl.run(lambda tok: desk.ctl.key_down(tok, "shift", persistent=True), exclusive=True)
    assert desk.ctl.held_brief() == ["shift"]
    deadline = time.monotonic() + 3
    while "shift" in platform.input.down_keys and time.monotonic() < deadline:
        await anyio.sleep(0.1)
    assert "shift" not in platform.input.down_keys
    assert any("auto-released" in w for w in desk.ctl.pop_warnings())


async def test_shutdown_releases_everything(desk, platform):
    await desk.ctl.run(lambda tok: desk.ctl.key_down(tok, "ctrl", persistent=True), exclusive=True)
    await desk.ctl.run(lambda tok: desk.ctl.button_down(tok, "left", persistent=True), exclusive=True)
    desk.shutdown()
    assert platform.input.down_keys == set() and platform.input.down_buttons == set()


async def test_tap_releases_in_reverse_order(desk, platform):
    await desk.ctl.run(lambda tok: desk.ctl.tap(tok, parse_combo("ctrl+shift+t")), exclusive=True)
    keys = [e for e in platform.input.events if e[0] == "key"]
    assert keys == [("key", "ctrl", True), ("key", "shift", True), ("key", "t", True),
                    ("key", "t", False), ("key", "shift", False), ("key", "ctrl", False)]


async def test_type_text_newlines_and_controls(desk, platform):
    def fn(tok):
        return desk.ctl.type_text(tok, "Привет\r\nмир\t!\x07", newline="shift_enter")

    info = await desk.ctl.run(fn, exclusive=True)
    typed = "".join(e[1] for e in platform.input.events if e[0] == "type")
    assert typed == "Приветмир!"
    keys = [(e[1], e[2]) for e in platform.input.events if e[0] == "key"]
    assert ("shift", True) in keys and ("enter", True) in keys and ("tab", True) in keys
    assert info["dropped_control_chars"] == 1
