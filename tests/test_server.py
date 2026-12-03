"""The MCP layer end-to-end (in-process client) on the fake platform."""

import json

import anyio
import pytest
from mcp import Client

from desktop_pilot.server import build_server

pytestmark = pytest.mark.anyio


@pytest.fixture
def mcp_server(desk, settings):
    server, _ = build_server(desk, settings)
    return server


def body(result):
    return json.loads(result.content[0].text)


async def test_tools_listed_with_strict_schemas(mcp_server):
    async with Client(mcp_server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert len(tools) == 19
    for name in ("screenshot", "click", "type_text", "run_sequence"):
        assert tools[name].input_schema.get("additionalProperties") is False
        assert "ctx" not in tools[name].input_schema.get("properties", {})
    assert tools["screenshot"].annotations.read_only_hint is True
    assert tools["click"].annotations.destructive_hint is True
    assert "observation_id" in tools["click"].input_schema["properties"]


async def test_screenshot_returns_image_and_metadata(mcp_server):
    async with Client(mcp_server) as c:
        r = await c.call_tool("screenshot", {"monitor": 0})
    assert not r.is_error
    kinds = [b.type for b in r.content]
    assert kinds == ["text", "image"]
    meta = body(r)
    assert meta["observation_id"].startswith("obs_")
    assert r.structured_content["image"]["width"] == meta["image"]["width"]


async def test_invalid_arguments_are_machine_readable(mcp_server, platform):
    async with Client(mcp_server) as c:
        r1 = await c.call_tool("click", {"x": 1, "y": 2, "observationId": "obs_1"})
        r2 = await c.call_tool("click", {"x": 1, "y": 2, "button": "huge"})
        r3 = await c.call_tool("press_keys", {"keys": "ctrl+alt+delete"})
        r4 = await c.call_tool("click", {"element_id": "e404"})
    for r in (r1, r2):
        assert r.is_error and body(r)["error"]["code"] == "INVALID_ARGUMENT"
    assert body(r3)["error"]["code"] == "UNSUPPORTED"
    assert body(r4)["error"]["code"] == "ELEMENT_NOT_FOUND"
    assert not [e for e in platform.input.events if e[0] in ("button", "key")]


async def test_sequence_validates_everything_before_running(mcp_server, platform):
    steps = [
        {"tool": "click", "args": {"x": 150, "y": 150, "verify": False}},
        {"tool": "type_text", "args": {"txt": "oops"}},  # bad argument name
    ]
    async with Client(mcp_server) as c:
        r = await c.call_tool("run_sequence", {"steps": steps})
    assert r.is_error and "step 1" in body(r)["error"]["message"]
    assert platform.input.events == []  # nothing executed


async def test_sequence_runs_and_stops_on_error(mcp_server, platform):
    steps = [
        {"tool": "click", "args": {"x": 150, "y": 150, "verify": False}},
        {"tool": "hold_input", "args": {"action": "down", "keys": ["shift"]}},
        {"tool": "pause", "args": {"ms": 10}},
        {"tool": "window_control", "args": {"window_id": "win:0xdead", "action": "activate"}},
        {"tool": "press_keys", "args": {"keys": "a", "verify": False}},
    ]
    async with Client(mcp_server) as c:
        r = await c.call_tool("run_sequence", {"steps": steps})
    b = body(r)
    assert r.is_error
    assert b["completed_steps"] == 3 and b["stopped_early"] is True
    assert b["results"][3]["error"]["code"] == "WINDOW_NOT_FOUND"
    assert platform.input.down_keys == set()  # shift held by the sequence was released
    assert ("key", "a", True) not in platform.input.events


async def test_client_cancellation_of_wait(mcp_server):
    async with Client(mcp_server) as c:
        with anyio.move_on_after(0.4) as scope:
            await c.call_tool("wait_for", {"condition": "window_exists", "title": "never", "timeout_ms": 20000})
        assert scope.cancelled_caught
        # the server is still healthy and not blocked
        r = await c.call_tool("desktop_state", {"include_windows": False})
        assert not r.is_error


async def test_emergency_stop_visible_to_model(mcp_server, platform):
    platform.system.hotkey_cb()
    async with Client(mcp_server) as c:
        r = await c.call_tool("click", {"x": 150, "y": 150})
        s = await c.call_tool("desktop_state", {"include_windows": False})
    assert body(r)["error"]["code"] == "EMERGENCY_STOP"
    assert body(s)["safety"]["emergency_stop_active"] is True
    platform.system.hotkey_cb()
