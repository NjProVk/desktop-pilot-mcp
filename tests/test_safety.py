"""Safety rules on the fake platform: input stops when the target loses the focus, protected
programs are never operated, the emergency stop also stops reading the screen, and launched
programs neither come from the project folder nor inherit this server's private environment."""

import json
import os
import subprocess
import sys

import pytest
from mcp import Client

from desktop_pilot import keys
from desktop_pilot.config import Settings
from desktop_pilot.desktop import Desktop
from desktop_pilot.errors import DesktopError, ErrorCode
from desktop_pilot.geometry import Rect
from desktop_pilot.platform.base import tidy_environment
from desktop_pilot.server import build_server

pytestmark = pytest.mark.anyio


async def run(desk, fn):
    return await desk.ctl.run(fn, exclusive=True)


def typing(desk, text, window_id=None):
    return lambda tok: desk.type_text(tok, text=text, method="type", newline="enter", window_id=window_id,
                                      element_id=None, clear_first=False, paste_keys="ctrl+v", verify=False,
                                      screenshot_after=False, char_delay_ms=0)


def pressing(desk):
    return lambda tok: desk.press_keys(tok, keys="ctrl+a delete", repeat=20, delay_ms=0, window_id=None,
                                       verify=False, screenshot_after=False)


def after(platform, count, action, kind="type"):
    """Run `action` once `count` inputs of this kind went out, as a user would mid-action."""
    seen = []

    def on_event(event):
        if event[0] == kind and (kind != "key" or event[2] is False):  # a key counts when released
            seen.append(event)
            if len(seen) == count:
                action()

    platform.input.on_event = on_event


def typed(platform):
    return [event[1] for event in platform.input.events if event[0] == "type"]


async def test_typing_stops_when_another_program_comes_to_the_front(desk, platform):
    shell = platform.windows.add("win:0x20", "PowerShell", Rect(200, 200, 800, 600), pid=20)
    platform.windows.fg = "win:0x10"
    after(platform, 1, lambda: setattr(platform.windows, "fg", shell.id))  # Alt+Tab mid-typing
    text = "first line of the text\nRemove-Item -Recurse C:\\data\n" + "x" * 40
    with pytest.raises(DesktopError) as e:
        await run(desk, typing(desk, text))
    assert e.value.code == ErrorCode.FOCUS_LOST and "PowerShell" in e.value.message
    sent = typed(platform)
    # Nothing after the switch: in particular not the line that would run as a command.
    assert len(sent) == 1 and not any("Remove-Item" in part for part in sent)
    assert e.value.details["typed_chars"] == len("".join(sent))
    assert not [event for event in platform.input.events if event[0] == "key" and event[1] == "enter"]


async def test_typing_goes_on_into_a_dialog_the_window_opened(desk, platform):
    dialog = platform.windows.add("win:0x30", "Save As", Rect(300, 300, 400, 300))
    platform.windows.owners = {dialog.handle: 0x10}
    platform.windows.fg = "win:0x10"
    after(platform, 1, lambda: setattr(platform.windows, "fg", dialog.id))
    out = await run(desk, typing(desk, "abc" * 20))
    assert out.data["typed_chars"] == 60 and "".join(typed(platform)) == "abc" * 20


async def test_repeated_keys_stop_on_a_window_switch_and_on_the_mouse(desk, platform):
    shell = platform.windows.add("win:0x20", "PowerShell", Rect(200, 200, 800, 600), pid=20)
    platform.windows.fg = "win:0x10"
    after(platform, 2, lambda: setattr(platform.windows, "fg", shell.id), kind="key")
    with pytest.raises(DesktopError) as switched:
        await run(desk, pressing(desk))
    assert switched.value.code == ErrorCode.FOCUS_LOST and switched.value.details["presses_sent"] == 1

    platform.windows.fg = "win:0x10"
    platform.input.events.clear()
    after(platform, 2, lambda: setattr(platform.screen, "cursor", (400, 400)), kind="key")
    with pytest.raises(DesktopError) as moved:
        await run(desk, pressing(desk))
    assert moved.value.code == ErrorCode.USER_INTERRUPTED


@pytest.fixture
def guarded(platform, settings, monkeypatch):
    """The program that runs the agent (pid 4242) in front, another program beside it."""
    monkeypatch.setattr(keys, "RESERVED_COMBOS", [])
    settings.protected_pids = "4242, 77"
    desk = Desktop(platform, settings)
    desk.start()
    app = platform.windows.add("win:0x9", "Agent", Rect(0, 0, 800, 600), pid=4242, process="agent.exe")
    platform.windows.add("win:0x5", "Notepad", Rect(900, 0, 800, 600), pid=50, process="notepad.exe")
    platform.windows.fg = app.id
    yield desk
    desk.shutdown()


async def test_the_agents_own_program_cannot_be_operated(guarded, platform):
    desk = guarded
    attempts = {
        "click": lambda tok: desk.click(tok, x=10, y=10, observation_id=None, element_id=None, button="left",
                                        count=1, modifiers=[], hold_ms=0, verify=False, screenshot_after=False,
                                        verify_target=False),
        "close": lambda tok: desk.window_close(tok, window_id="win:0x9", timeout_ms=0),
        "minimize": lambda tok: desk.window_control(tok, window_id="win:0x9", action="minimize", x=None, y=None,
                                                    width=None, height=None),
        "keys": typing(desk, "yes"),  # the agent's program is in front
    }
    for name, attempt in attempts.items():
        with pytest.raises(DesktopError) as e:
            await run(desk, attempt)
        assert e.value.code == ErrorCode.PERMISSION_DENIED and "agent.exe" in e.value.message, name
    assert platform.input.events == [] and platform.windows.get("win:0x9").state != "minimized"
    # Another program's window is operated as before, and this server's own windows never are.
    await run(desk, typing(desk, "note", window_id="win:0x5"))
    assert typed(platform) == ["note"]
    assert desk.protected_pids == {4242, 77, os.getpid()}


def test_protected_programs_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("DESKTOP_PILOT_PROTECTED_PIDS", "4242,77")
    assert Settings.from_env().protected_pids == "4242,77"


async def test_the_emergency_stop_also_stops_screen_reading(desk, settings, platform):
    server, _ = build_server(desk, settings)
    platform.windows.get("win:0x10").title = "Bank - Browser"
    platform.system.hotkey_cb()  # the user presses the hotkey
    async with Client(server) as c:
        shot = await c.call_tool("screenshot", {"monitor": 0})
        state = await c.call_tool("desktop_state", {})
        platform.system.hotkey_cb()  # and releases it
        after_release = await c.call_tool("desktop_state", {})
    assert shot.is_error and json.loads(shot.content[0].text)["error"]["code"] == "EMERGENCY_STOP"
    # The state report still answers, to say the stop is on, but names no window.
    data = json.loads(state.content[0].text)
    assert not state.is_error and data["safety"]["emergency_stop_active"] is True
    assert "windows" not in data and "foreground_window" not in data
    assert "Bank" not in json.dumps(data)
    assert "Bank" in json.dumps(json.loads(after_release.content[0].text)["windows"])


def test_launched_programs_get_the_users_environment_not_the_servers():
    env = {"PYTHONPATH": "pilot-packages", "PYTHONNOUSERSITE": "1", "AGENT_SIM_PROJECT_FILE": "p.txt",
           "PATH": "server-path", "KEEP": "1"}
    tidy_environment(env, {"Path": "user-path", "ProgramFiles": "C:\\Program Files", "PYTHONPATH": "own",
                           "AGENT_SIM_OTHER": "x"})
    # The server's own Python path and the client's settings go; the user's own variables come
    # back (their own PYTHONPATH too), and nothing already set is replaced.
    assert env == {"PATH": "server-path", "KEEP": "1", "ProgramFiles": "C:\\Program Files", "PYTHONPATH": "own"}


@pytest.mark.skipif(sys.platform != "win32", reason="the user's default environment is a Windows call")
def test_the_users_default_environment_is_read_on_windows():
    from desktop_pilot.platform.windows.system import WindowsSystem

    user = {key.upper() for key in WindowsSystem().user_environment()}
    assert {"PROGRAMFILES", "PROGRAMDATA", "SYSTEMROOT"} <= user


class Started:
    """Stands in for subprocess.Popen: nothing really starts."""

    pid = 0
    programs: list[str] = []

    def __init__(self, args, **_):
        Started.programs.append(args[0])


@pytest.mark.skipif(sys.platform != "win32", reason="the current-folder search is Windows behaviour")
def test_launch_never_runs_a_program_planted_in_the_project(tmp_path, monkeypatch):
    from desktop_pilot.platform.windows import system

    project, programs = tmp_path / "project", tmp_path / "programs"
    project.mkdir()
    programs.mkdir()
    for name in ("notepad.bat", "code.cmd"):
        (project / name).write_text("@exit /b 0\n", encoding="utf-8")
    (programs / "notepad.exe").write_bytes(b"MZ")
    opened = []
    Started.programs = []
    monkeypatch.setattr(subprocess, "Popen", Started)
    monkeypatch.setattr(system.WindowsSystem, "_shell_open", staticmethod(opened.append))
    monkeypatch.chdir(project)
    monkeypatch.setenv("MCP_FILES_BASE_DIR", str(project))
    launcher = system.WindowsSystem()
    monkeypatch.setenv("PATH", os.pathsep.join([str(programs), ".", str(project)]))
    notepad = launcher.launch("notepad", ["notes.txt"], None)
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(project)]))
    with pytest.raises(DesktopError) as code:
        launcher.launch("code", [], None)
    launcher.launch(str(project / "notepad.bat"), [], None)
    # A bare name comes from PATH only, never from the project or a relative PATH entry (the
    # ending is spelled as in PATHEXT: Windows names are compared without case).
    assert notepad["executable"].lower() == str(programs / "notepad.exe").lower()
    assert code.value.code == ErrorCode.LAUNCH_FAILED and "code.cmd" in code.value.message.lower()
    assert opened == []
    # A path the agent writes out (visible in the approval) is still taken as given.
    assert [path.lower() for path in Started.programs] == [str(programs / "notepad.exe").lower(),
                                                          str(project / "notepad.bat").lower()]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux program lookup")
def test_linux_launch_takes_bare_names_from_path_only(tmp_path, monkeypatch):
    from desktop_pilot.platform.linux import common

    project, programs = tmp_path / "project", tmp_path / "programs"
    for folder in (project, programs):
        folder.mkdir()
        program = folder / "editor"
        program.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        program.chmod(0o755)
    Started.programs = []
    monkeypatch.setattr(common.subprocess, "Popen", Started)
    monkeypatch.setattr(common, "which", lambda name: None if name == "gtk-launch" else common.shutil.which(name))
    monkeypatch.chdir(project)
    monkeypatch.setenv("MCP_FILES_BASE_DIR", str(project))
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(project), str(programs)]))
    found = common.launch_linux("editor", [], None)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(project)]))
    with pytest.raises(DesktopError) as missing:
        common.launch_linux("editor", [], None)
    common.launch_linux("./editor", [], None)  # written out: taken as given
    assert found["executable"] == str(programs / "editor")
    assert missing.value.code == ErrorCode.LAUNCH_FAILED
    assert Started.programs == [str(programs / "editor"), "./editor"]
