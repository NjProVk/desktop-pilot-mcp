"""Desktop service logic on the fake platform: targeting, staleness, focus guard, verification."""

import pytest

from desktop_pilot.errors import DesktopError, ErrorCode
from desktop_pilot.geometry import Rect
from desktop_pilot.platform.base import ElementData

pytestmark = pytest.mark.anyio


async def run(desk, fn):
    return await desk.ctl.run(fn, exclusive=True)


def shot(desk, **kw):
    return desk.screenshot(**kw)


async def test_screenshot_metadata_and_mapping(desk, platform):
    out = shot(desk, monitor=1)  # the left monitor at negative coordinates, 150 %
    d = out.data
    assert d["region"] == {"x": -2560, "y": -200, "width": 2560, "height": 1440}
    assert d["monitor"]["scale_factor"] == 1.5
    w, h = d["image"]["width"], d["image"]["height"]
    assert w * h <= desk.s.max_image_pixels and abs(w / h - 2560 / 1440) < 0.01
    assert out.images and out.images[0][1] in ("image/png", "image/jpeg")
    obs = desk.store.get(d["observation_id"])
    assert obs.mapping.image_to_screen(0, 0) == (-2560, -200)


async def test_click_by_image_coordinates_maps_exactly(desk, platform):
    d = shot(desk, monitor=0).data
    obs = desk.store.get(d["observation_id"])
    ix, iy = 200, 150
    want = obs.mapping.image_to_screen(ix, iy)
    out = await run(desk, lambda tok: desk.click(tok, x=ix, y=iy, observation_id=d["observation_id"], element_id=None,
                                                  button="left", count=1, modifiers=[], hold_ms=0, verify=False,
                                                  screenshot_after=False, verify_target=True))
    assert out.data["target"]["screen"] == list(want)
    ev = platform.input.events
    assert ("move", *want) in ev
    assert ev.index(("button", "left", True)) < ev.index(("button", "left", False))


async def test_stale_target_refused_when_window_moved(desk, platform):
    d = shot(desk, monitor=0).data
    win = platform.windows.get("win:0x10")
    win.rect = Rect(400, 300, 800, 600)  # user moved the window after the screenshot
    obs = desk.store.get(d["observation_id"])
    ix, iy = obs.mapping.screen_to_image(500, 400)
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.click(tok, x=ix, y=iy, observation_id=obs.id, element_id=None, button="left",
                                               count=1, modifiers=[], hold_ms=0, verify=False,
                                               screenshot_after=False, verify_target=True))
    assert e.value.code == ErrorCode.TARGET_CHANGED
    assert not [x for x in platform.input.events if x[0] == "button"]  # nothing was clicked
    # explicit override is possible and reported
    out = await run(desk, lambda tok: desk.click(tok, x=ix, y=iy, observation_id=obs.id, element_id=None, button="left",
                                                  count=1, modifiers=[], hold_ms=0, verify=False,
                                                  screenshot_after=False, verify_target=False))
    assert any("target check skipped" in w for w in out.data["warnings"])


async def test_closed_window_and_covered_point(desk, platform):
    d = shot(desk, monitor=0).data
    obs = desk.store.get(d["observation_id"])
    ix, iy = obs.mapping.screen_to_image(300, 300)
    platform.windows.add("win:0x20", "Popup", Rect(250, 250, 200, 200))  # now covers the point
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(ix, iy, obs.id, None)
    assert e.value.code == ErrorCode.TARGET_CHANGED
    platform.windows.windows = [w for w in platform.windows.windows if w.id != "win:0x10"]
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(ix, iy, obs.id, None)
    assert e.value.code == ErrorCode.WINDOW_NOT_FOUND


async def test_display_change_invalidates_observation(desk, platform):
    d = shot(desk, monitor=0).data
    platform.screen._monitors[0].dpi = 120  # scaling changed
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(10, 10, d["observation_id"], None)
    assert e.value.code == ErrorCode.DISPLAY_CHANGED


async def test_out_of_bounds(desk):
    d = shot(desk, monitor=0).data
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(d["image"]["width"], 0, d["observation_id"], None)
    assert e.value.code == ErrorCode.OUT_OF_BOUNDS
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(5000, 5000, None, None)  # gap outside every monitor
    assert e.value.code == ErrorCode.OUT_OF_BOUNDS
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(None, 5, None, None)
    assert e.value.code == ErrorCode.INVALID_ARGUMENT


async def test_unknown_observation(desk):
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(1, 1, "obs_999", None)
    assert e.value.code == ErrorCode.OBSERVATION_NOT_FOUND


async def test_click_verification_detects_change(desk, platform):
    def change(ev):
        if ev[:3] == ("button", "left", False):
            platform.screen.boxes.append((Rect(300, 300, 200, 100), (255, 0, 0)))

    platform.input.on_event = change
    out = await run(desk, lambda tok: desk.click(tok, x=150, y=150, observation_id=None, element_id=None, button="left",
                                                  count=1, modifiers=["ctrl"], hold_ms=0, verify=True,
                                                  screenshot_after=False, verify_target=True))
    v = out.data["verification"]
    assert v["status"] == "changed"
    assert v["screen"]["changed_bbox"]["x"] <= 300
    assert platform.input.down_keys == set()  # ctrl released


async def test_click_without_effect_reports_no_change(desk):
    out = await run(desk, lambda tok: desk.click(tok, x=150, y=150, observation_id=None, element_id=None, button="left",
                                                  count=2, modifiers=[], hold_ms=0, verify=True,
                                                  screenshot_after=False, verify_target=True))
    assert out.data["verification"]["status"] == "no_visible_change"


async def test_type_text_focus_guard_and_confirmation(desk, platform):
    other = platform.windows.add("win:0x30", "Other", Rect(0, 0, 50, 50))
    platform.windows.fg = other.id
    field = ElementData(ref=object(), role="edit", name="Body", rect=Rect(150, 150, 300, 40), focused=True)
    platform.accessibility.focused = field
    typed = []

    def record(ev):
        if ev[0] == "type":
            typed.append(ev[1])
            platform.accessibility.text[id(field.ref)] = "Заголовок\n" + "".join(typed)
        if ev[:3] == ("key", "enter", True):
            typed.append("\n")

    platform.input.on_event = record
    out = await run(desk, lambda tok: desk.type_text(tok, text="Привет,\nмир 👋", method="type", newline="enter",
                                                      window_id="win:0x10", element_id=None, clear_first=False,
                                                      paste_keys="ctrl+v", verify=True, screenshot_after=False,
                                                      char_delay_ms=0))
    assert platform.windows.fg == "win:0x10"  # activated before typing
    assert out.data["verification"]["status"] == "confirmed"


async def test_type_text_detects_wrong_field(desk, platform):
    field = ElementData(ref=object(), role="edit", name="Search", rect=Rect(150, 150, 300, 40), focused=True)
    platform.accessibility.focused = field
    platform.accessibility.text[id(field.ref)] = "something else"
    out = await run(desk, lambda tok: desk.type_text(tok, text="hello", method="type", newline="enter", window_id=None,
                                                      element_id=None, clear_first=False, paste_keys="ctrl+v",
                                                      verify=True, screenshot_after=False, char_delay_ms=0))
    assert out.data["executed"] is True
    assert out.data["verification"]["status"] == "failed"


async def test_focus_failure_is_reported(desk, platform):
    platform.windows.add("win:0x30", "Other", Rect(0, 0, 50, 50))
    platform.windows.fg = "win:0x30"
    platform.windows.activate_ok = False
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.press_keys(tok, keys="ctrl+s", repeat=1, delay_ms=0, window_id="win:0x10",
                                                     verify=False, screenshot_after=False))
    assert e.value.code == ErrorCode.FOCUS_FAILED
    assert not [x for x in platform.input.events if x[0] == "key"]


async def test_secure_desktop_and_elevated_targets(desk, platform):
    platform.system.secure = True
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.press_keys(tok, keys="a", repeat=1, delay_ms=0, window_id=None, verify=False,
                                                     screenshot_after=False))
    assert e.value.code == ErrorCode.SECURE_DESKTOP
    platform.system.secure = False
    platform.windows.get("win:0x10").elevated = True
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.click(tok, x=150, y=150, observation_id=None, element_id=None, button="left",
                                               count=1, modifiers=[], hold_ms=0, verify=False, screenshot_after=False,
                                               verify_target=True))
    assert e.value.code == ErrorCode.PERMISSION_DENIED


async def test_paste_restores_clipboard(desk, platform):
    out = await run(desk, lambda tok: desk.type_text(tok, text="секрет", method="paste", newline="enter", window_id=None,
                                                      element_id=None, clear_first=False, paste_keys="ctrl+v",
                                                      verify=False, screenshot_after=False, char_delay_ms=0))
    assert out.data["clipboard_restored"] is True
    assert platform.clipboard.text == "user clipboard"
    assert ("key", "v", True) in platform.input.events


async def test_wait_for_window_and_timeout(desk, platform):
    out = await run(desk, lambda tok: desk.wait_for(tok, condition="window_exists", title="edit", title_regex=None,
                                                     process=None, window_id=None, element_id=None, name=None, role=None,
                                                     automation_id=None, text=None, observation_id=None, region=None,
                                                     timeout_ms=500, poll_ms=50, stable_ms=100, min_change=0))
    assert out.data["satisfied"] and out.data["window"]["title"] == "Editor"
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.wait_for(tok, condition="window_exists", title="nope", title_regex=None,
                                                   process=None, window_id=None, element_id=None, name=None, role=None,
                                                   automation_id=None, text=None, observation_id=None, region=None,
                                                   timeout_ms=200, poll_ms=50, stable_ms=100, min_change=0))
    assert e.value.code == ErrorCode.TIMEOUT


async def test_element_click_and_stale_element(desk, platform):
    btn = ElementData(ref=object(), role="button", name="OK", rect=Rect(200, 200, 80, 30), actions=["invoke"],
                      runtime_id=(1, 2))
    platform.accessibility.elements_by_window["win:0x10"] = [btn]
    els = desk.ui_elements(window_id="win:0x10", element_id=None, name="ok", role="button", automation_id=None,
                           interactive_only=True, include_offscreen=False, max_depth=5, max_results=10,
                           observation_id=None, tree=False).data["elements"]
    eid = els[0]["id"]
    out = await run(desk, lambda tok: desk.click(tok, x=None, y=None, observation_id=None, element_id=eid,
                                                  button="left", count=1, modifiers=[], hold_ms=0, verify=False,
                                                  screenshot_after=False, verify_target=True))
    assert out.data["target"]["screen"] == [240, 215]
    platform.accessibility.stale.add(id(btn.ref))
    platform.accessibility.elements_by_window["win:0x10"] = []
    with pytest.raises(DesktopError) as e:
        desk.resolve_point(None, None, None, eid)
    assert e.value.code == ErrorCode.ELEMENT_STALE


async def test_ui_action_toggle_confirmed(desk, platform):
    cb = ElementData(ref=object(), role="checkbox", name="Agree", rect=Rect(200, 260, 20, 20), actions=["toggle"],
                     states={"toggle_state": "off"}, runtime_id=(3,))
    platform.accessibility.elements_by_window["win:0x10"] = [cb]
    eid = desk.ui_elements(window_id="win:0x10", element_id=None, name=None, role=None, automation_id=None,
                           interactive_only=True, include_offscreen=False, max_depth=5, max_results=10,
                           observation_id=None, tree=False).data["elements"][0]["id"]
    out = await run(desk, lambda tok: desk.ui_action(tok, element_id=eid, action="toggle", value=None, verify=True))
    assert out.data["verification"]["status"] == "confirmed"
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.ui_action(tok, element_id=eid, action="expand", value=None, verify=True))
    assert e.value.code == ErrorCode.ACTION_NOT_SUPPORTED


async def test_window_control_and_close(desk, platform):
    out = await run(desk, lambda tok: desk.window_control(tok, window_id="win:0x10", action="set_bounds", x=10, y=20,
                                                           width=640, height=480))
    assert out.data["verification"]["status"] == "confirmed"
    out = await run(desk, lambda tok: desk.window_close(tok, window_id="win:0x10", timeout_ms=300))
    assert out.data["closed"] is True
    with pytest.raises(DesktopError) as e:
        await run(desk, lambda tok: desk.window_control(tok, window_id="win:0x10", action="activate", x=None, y=None,
                                                         width=None, height=None))
    assert e.value.code == ErrorCode.WINDOW_NOT_FOUND


async def test_hold_input_tracking(desk, platform):
    out = await run(desk, lambda tok: desk.hold_input(tok, action="down", keys=["shift"], button=None, x=None, y=None,
                                                       observation_id=None, element_id=None))
    assert out.data["held_inputs"] == ["shift"]
    out = await run(desk, lambda tok: desk.hold_input(tok, action="release_all", keys=None, button=None, x=None, y=None,
                                                       observation_id=None, element_id=None))
    assert out.data["released"] == ["shift"] and platform.input.down_keys == set()
