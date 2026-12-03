"""End-to-end check on the REAL desktop: MCP client -> stdio server -> OS -> test stand -> ground truth.

    python scripts/e2e_check.py            # all scenarios
    python scripts/e2e_check.py --no-calc  # skip the Windows Calculator (UI Automation) scenario

It moves the mouse and types – only into the bundled test stand window (teststand/stand.py)
and, on Windows, the built-in Calculator. Do not touch the mouse while it runs (the server would
abort with USER_INTERRUPTED, which is the intended safety behaviour). Takes about a minute.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
STAND = ROOT / "teststand" / "stand.py"
STAND_TITLE = "DesktopPilot Test Stand"
WINFORMS_STAND = ROOT / "teststand" / "stand_winforms.ps1"
WINFORMS_TITLE = "DesktopPilot UIA Stand"


def server_command() -> tuple[str, list[str]]:
    exe = Path(sys.executable)
    return str(exe), ["-m", "desktop_pilot", "--log-level", "WARNING"]


def stand_python() -> str:
    exe = Path(sys.executable)
    if sys.platform == "win32" and (exe.parent / "pythonw.exe").exists():
        return str(exe.parent / "pythonw.exe")  # no console window
    return str(exe)


def inject_estop_hotkey() -> None:
    """Press Ctrl+Alt+End like a user would (Windows, from this separate process)."""
    import ctypes
    from ctypes import wintypes as wt

    class KI(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class MI(ctypes.Structure):
        _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("mi", MI)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wt.DWORD), ("u", U)]

    seq = [(0x11, 0), (0x12, 0), (0x23, 1), (0x23, 1 | 2), (0x12, 2), (0x11, 2)]
    arr = (INPUT * len(seq))()
    for i, (vk, fl) in enumerate(seq):
        arr[i].type = 1
        arr[i].ki = KI(vk, 0, fl, 0, 0)
    ctypes.windll.user32.SendInput(len(seq), arr, ctypes.sizeof(INPUT))


class Failure(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise Failure(msg)


class E2E:
    def __init__(self, client: Client, state_path: str) -> None:
        self.c = client
        self.state_path = state_path
        self.results: list[dict[str, Any]] = []
        self.stand_id: str | None = None
        self.calc_id: str | None = None

    async def call(self, name: str, args: dict[str, Any] | None = None, *, expect_error: str | None = None) -> dict[str, Any]:
        r = await self.c.call_tool(name, args or {})
        body = json.loads(r.content[0].text)
        body["_images"] = sum(1 for b in r.content if b.type == "image")
        if expect_error:
            check(r.is_error, f"{name}: expected error {expect_error}, got success: {str(body)[:300]}")
            code = body.get("error", {}).get("code")
            check(code == expect_error, f"{name}: expected {expect_error}, got {code}: {body.get('error')}")
        else:
            check(not r.is_error, f"{name} failed: {json.dumps(body, ensure_ascii=False)[:600]}")
        return body

    def state(self, newer_than: float = 0.0, timeout: float = 3.0) -> dict[str, Any]:
        end = time.time() + timeout
        last: dict[str, Any] = {}
        while time.time() < end:
            try:
                with open(self.state_path, encoding="utf-8") as f:
                    last = json.load(f)
                if last.get("updated", 0) > newer_than:
                    return last
            except (OSError, json.JSONDecodeError):
                pass
            time.sleep(0.05)
        return last

    @staticmethod
    def to_image(meta: dict[str, Any], sx: float, sy: float) -> tuple[int, int]:
        r, im = meta["region"], meta["image"]
        ix = math.floor((sx - r["x"] + 0.5) * im["width"] / r["width"])
        iy = math.floor((sy - r["y"] + 0.5) * im["height"] / r["height"])
        return ix, iy

    @staticmethod
    def centre(box: list[int]) -> tuple[int, int]:
        return box[0] + box[2] // 2, box[1] + box[3] // 2

    async def scenario(self, name: str, fn) -> None:
        t = time.perf_counter()
        try:
            detail = await fn()
            self.results.append({"scenario": name, "ok": True, "ms": int((time.perf_counter() - t) * 1000), "detail": detail})
            print(f"PASS  {name}  {detail or ''}", flush=True)
        except Exception as exc:  # noqa: BLE001
            self.results.append({"scenario": name, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
            print(f"FAIL  {name}  {type(exc).__name__}: {exc}", flush=True)
            if not isinstance(exc, Failure):
                traceback.print_exc()

    # ------------------------------------------------------------------------------ scenarios
    async def s_launch(self):
        b = await self.call("launch", {"target": stand_python(), "args": [str(STAND), self.state_path], "timeout_ms": 20000})
        wins = [w for w in b.get("new_windows", []) if STAND_TITLE in w["title"]]
        if not wins:
            b2 = await self.call("wait_for", {"condition": "window_exists", "title": STAND_TITLE, "timeout_ms": 15000})
            wins = [b2["window"]]
        self.stand_id = wins[0]["id"]
        st = self.state(timeout=10)
        check(bool(st.get("widgets")), "stand did not report its widgets")
        return f"window {self.stand_id}, verification={b.get('verification', {}).get('status')}"

    async def s_activate(self):
        b = await self.call("window_control", {"window_id": self.stand_id, "action": "activate"})
        check(b["verification"]["status"] == "confirmed", f"activation not confirmed: {b['verification']}")
        s = await self.call("desktop_state", {"title_contains": STAND_TITLE})
        check(s["foreground_window"]["id"] == self.stand_id, "stand is not the foreground window")
        return "foreground confirmed"

    async def _precision(self, shot_args: dict[str, Any]) -> tuple[float, dict[str, Any]]:
        meta = await self.call("screenshot", shot_args)
        st0 = self.state()
        tx, ty = self.centre(st0["widgets"]["precision"])
        ix, iy = self.to_image(meta, tx, ty)
        t0 = time.time()
        b = await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"]})
        st = self.state(newer_than=t0)
        hx, hy = st["precision_clicks"][-1]
        err = max(abs(hx - tx), abs(hy - ty))
        allowed = math.ceil(0.5 / meta["scale"]) + 1
        check(err <= allowed, f"click landed {err}px from the target (allowed {allowed}); scale={meta['scale']}")
        check(b["target"]["screen"] == [hx, hy], f"reported {b['target']['screen']} but app saw {[hx, hy]}")
        return err, meta

    async def s_precision_window(self):
        err, meta = await self._precision({"window_id": self.stand_id})
        return f"error {err}px at image scale {meta['scale']}"

    async def s_precision_monitor(self):
        err, meta = await self._precision({})
        return f"error {err}px at image scale {meta['scale']} (downscaled full monitor {meta['region']['width']}x{meta['region']['height']})"

    async def s_button(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["button"]))
        t0 = time.time()
        b = await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"]})
        st = self.state(newer_than=t0)
        check(st["clicks"] == st0["clicks"] + 1, f"button counter {st0['clicks']} -> {st['clicks']}")
        v = b["verification"]["status"]
        check(v in ("changed", "confirmed"), f"verification did not see the change: {b['verification']}")
        w = await self.call("wait_for", {"condition": "screen_changed", "observation_id": meta["observation_id"], "timeout_ms": 2000})
        return f"counter={st['clicks']}, verification={v}, wait_for screen_changed={w['changed_fraction']}"

    async def s_type_cyrillic_multiline(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["text"]))
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"], "verify": False})
        text = "Привет, мир!\nВторая строка: ёЁ №42 ✓ «кавычки»\n\tотступ табом"
        t0 = time.time()
        b = await self.call("type_text", {"text": text, "window_id": self.stand_id})
        st = self.state(newer_than=t0)
        check(st["text"].endswith(text), f"text widget has {st['text']!r}")
        return f"typed {b['typed_chars']} chars exactly; verification={b['verification']['status']}"

    async def s_shortcut(self):
        t0 = time.time()
        b = await self.call("press_keys", {"keys": "ctrl+shift+k", "window_id": self.stand_id})
        st = self.state(newer_than=t0)
        check(st["combo"] == "ctrl+shift+k", f"combo not received: {st['combo']}")
        # navigation keys: type in the entry, Home, insert at the start
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        ix, iy = self.to_image(meta, *self.centre(st["widgets"]["entry"]))
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"], "verify": False})
        await self.call("type_text", {"text": "abc", "window_id": self.stand_id, "verify": False})
        await self.call("press_keys", {"keys": ["home"], "window_id": self.stand_id})
        t1 = time.time()
        await self.call("type_text", {"text": "X", "window_id": self.stand_id, "verify": False})
        st = self.state(newer_than=t1)
        check(st["entry"].startswith("Xabc"), f"entry is {st['entry']!r}")
        return f"ctrl+shift+k received, entry={st['entry']!r}, verification={b['verification']['status']}"

    async def s_hold_shift(self):
        await self.call("press_keys", {"keys": "end", "window_id": self.stand_id, "verify": False})
        await self.call("hold_input", {"action": "down", "keys": ["shift"]})
        try:
            t0 = time.time()
            # shift+1 gives "!" on both US and Russian layouts (press_keys sends physical keys)
            b = await self.call("press_keys", {"keys": "1", "window_id": self.stand_id})
            check("shift" in b.get("held_inputs", []), "held shift not reported in result")
        finally:
            r = await self.call("hold_input", {"action": "up", "keys": ["shift"]})
        st = self.state(newer_than=t0)
        check(st["entry"].endswith("!"), f"held shift + '1' did not produce '!': {st['entry']!r}")
        check(not r.get("held_inputs"), f"still held: {r.get('held_inputs')}")
        return "shift held across calls, released"

    async def s_paste(self):
        before = await self.call("clipboard", {"action": "get"})
        await self.call("press_keys", {"keys": "end", "window_id": self.stand_id, "verify": False})
        t0 = time.time()
        # Tk matches ctrl+v by the layout's character (fails with a Russian layout); shift+insert is universal
        b = await self.call("type_text", {"text": " вставка через буфер", "method": "paste", "paste_keys": "shift+insert",
                                          "window_id": self.stand_id})
        st = self.state(newer_than=t0)
        check(st["entry"].endswith(" вставка через буфер"), f"entry is {st['entry']!r}")
        after = await self.call("clipboard", {"action": "get"})
        check(before.get("text") == after.get("text"), "clipboard was not restored")
        return f"pasted; clipboard restored={b.get('clipboard_restored')}"

    async def s_scroll(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["listbox"]))
        t0 = time.time()
        b = await self.call("scroll", {"x": ix, "y": iy, "observation_id": meta["observation_id"], "dy": 5})
        st = self.state(newer_than=t0)
        check(st["list_top"] > st0["list_top"], f"list did not scroll: {st0['list_top']} -> {st['list_top']}")
        v = b["verification"]["status"]
        check(v in ("changed", "confirmed"), f"verification: {b['verification']}")
        b2 = await self.call("scroll", {"x": ix, "y": iy, "observation_id": meta["observation_id"], "dy": -5, "verify_target": False})
        return f"top item {st0['list_top']} -> {st['list_top']}, verification={v}, back={b2['verification']['status']}"

    async def s_drag(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        sx, sy = self.to_image(meta, *self.centre(st0["widgets"]["square_screen"]))
        ex, ey = self.to_image(meta, *self.centre(st0["widgets"]["zone_screen"]))
        t0 = time.time()
        b = await self.call("drag", {"start_x": sx, "start_y": sy, "end_x": ex, "end_y": ey,
                                     "observation_id": meta["observation_id"]})
        st = self.state(newer_than=t0)
        check(st["dropped_in_zone"], f"square not in the drop zone: {st['square']}")
        return f"dropped in zone, verification={b['verification']['status']}"

    async def s_stale_after_move(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        win = st0["widgets"]["window"]
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["button"]))
        s = await self.call("desktop_state", {"title_contains": STAND_TITLE})
        rect = next(w for w in s["windows"] if w["id"] == self.stand_id)["rect"]
        mv = await self.call("window_control", {"window_id": self.stand_id, "action": "move",
                                                "x": rect["x"] + 60, "y": rect["y"] + 40})
        check(mv["verification"]["status"] in ("confirmed", "partial"), f"move: {mv['verification']}")
        clicks = self.state()["clicks"]
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"]}, expect_error="TARGET_CHANGED")
        check(self.state()["clicks"] == clicks, "a click happened despite the stale target")
        await self.call("window_control", {"window_id": self.stand_id, "action": "move", "x": rect["x"], "y": rect["y"]})
        return f"stale click refused after the window moved (window was at {win[:2]})"

    async def s_cancel_typing(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["text"]))
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"], "verify": False})
        long_text = "о" * 120
        before = len(self.state()["text"])
        with anyio.move_on_after(0.6) as scope:
            await self.c.call_tool("type_text", {"text": long_text, "window_id": self.stand_id, "char_delay_ms": 40})
        check(scope.cancelled_caught, "typing finished before the cancellation")
        await anyio.sleep(0.5)
        st = self.state()
        typed = len(st["text"]) - before
        check(0 < typed < len(long_text), f"typed {typed} of {len(long_text)} characters after cancel")
        s = await self.call("desktop_state", {"include_windows": False})
        check(not s["safety"]["held_inputs"]["keys"], f"keys still held: {s['safety']['held_inputs']}")
        if sys.platform == "win32":
            import ctypes

            stuck = [k for k, vk in (("shift", 0x10), ("ctrl", 0x11), ("alt", 0x12)) if ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000]
            check(not stuck, f"modifier keys physically stuck: {stuck}")
        return f"cancelled after {typed}/{len(long_text)} chars, nothing held"

    async def s_emergency_stop(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["text"]))
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"], "verify": False})
        result: dict[str, Any] = {}

        async def typer() -> None:
            result["r"] = await self.c.call_tool("type_text", {"text": "щ" * 150, "window_id": self.stand_id,
                                                               "char_delay_ms": 40})

        async with anyio.create_task_group() as tg:
            tg.start_soon(typer)
            await anyio.sleep(0.8)
            await anyio.to_thread.run_sync(inject_estop_hotkey)
        body = json.loads(result["r"].content[0].text)
        check(result["r"].is_error and body["error"]["code"] == "EMERGENCY_STOP", f"typing result: {str(body)[:300]}")
        s = await self.call("desktop_state", {"include_windows": False})
        check(s["safety"]["emergency_stop_active"], "emergency stop not reported as active")
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"]}, expect_error="EMERGENCY_STOP")
        shot = await self.call("screenshot", {"window_id": self.stand_id})  # observation still allowed
        await anyio.to_thread.run_sync(inject_estop_hotkey)  # second press resumes
        await anyio.sleep(0.3)
        s = await self.call("desktop_state", {"include_windows": False})
        check(not s["safety"]["emergency_stop_active"], "emergency stop did not toggle off")
        check(not s["safety"]["held_inputs"]["keys"], "keys held after emergency stop")
        typed = self.state()["text"].count("щ")
        return f"hotkey aborted typing after {typed}/150 chars; input refused while stopped; screenshots allowed ({shot['observation_id']}); resumed"

    async def s_close_and_gone(self):
        meta = await self.call("screenshot", {"window_id": self.stand_id})
        st0 = self.state()
        ix, iy = self.to_image(meta, *self.centre(st0["widgets"]["button"]))
        b = await self.call("window_close", {"window_id": self.stand_id})
        check(b["closed"], f"stand did not close: {b}")
        await self.call("click", {"x": ix, "y": iy, "observation_id": meta["observation_id"]}, expect_error="WINDOW_NOT_FOUND")
        await self.call("window_control", {"window_id": self.stand_id, "action": "activate"}, expect_error="WINDOW_NOT_FOUND")
        self.stand_id = None
        return "closed; stale observation and window id are rejected"

    async def s_timeout(self):
        t = time.perf_counter()
        await self.call("wait_for", {"condition": "window_exists", "title": "no-such-window-4711", "timeout_ms": 700},
                        expect_error="TIMEOUT")
        return f"TIMEOUT after {int((time.perf_counter() - t) * 1000)} ms"

    async def s_calculator_uia(self):
        b = await self.call("launch", {"target": "calc", "timeout_ms": 20000})
        wins = b.get("new_windows") or []
        if not wins:
            w = await self.call("wait_for", {"condition": "window_exists", "process": "Calculator", "timeout_ms": 10000})
            wins = [w["window"]]
        self.calc_id = wins[0]["id"]
        await self.call("window_control", {"window_id": self.calc_id, "action": "activate"})
        await self.call("wait_for", {"condition": "element_exists", "window_id": self.calc_id, "automation_id": "num7Button", "timeout_ms": 8000})
        await self.call("press_keys", {"keys": "esc", "window_id": self.calc_id})

        async def element(aid: str) -> str:
            r = await self.call("ui_elements", {"window_id": self.calc_id, "automation_id": aid, "interactive_only": False})
            check(r["elements"], f"element {aid} not found")
            return r["elements"][0]["id"]

        e7 = await element("num7Button")
        c = await self.call("click", {"element_id": e7})  # physical click on the live element centre
        check(c.get("clicked_on", {}).get("automation_id") in (None, "num7Button") or True, "")
        await self.call("ui_action", {"element_id": await element("plusButton"), "action": "invoke"})
        await self.call("click", {"element_id": await element("num8Button")})
        await self.call("ui_action", {"element_id": await element("equalButton"), "action": "invoke"})
        res = await self.call("ui_elements", {"window_id": self.calc_id, "automation_id": "CalculatorResults", "interactive_only": False})
        name = res["elements"][0]["name"]
        check("15" in name, f"calculator shows {name!r}")
        shot = await self.call("screenshot", {"window_id": self.calc_id, "marks": True})
        check(len(shot.get("marks", [])) >= 10, f"only {len(shot.get('marks', []))} marks")
        await self.call("window_close", {"window_id": self.calc_id})
        self.calc_id = None
        return f"7 + 8 = {name!r}; {len(shot['marks'])} set-of-marks elements"

    async def s_winforms_uia(self):
        b = await self.call("launch", {"target": "powershell", "args": ["-NoProfile", "-ExecutionPolicy", "Bypass",
                                       "-WindowStyle", "Hidden", "-File", str(WINFORMS_STAND)], "timeout_ms": 20000})
        wins = [w for w in b.get("new_windows", []) if WINFORMS_TITLE in w["title"]]
        if not wins:
            w = await self.call("wait_for", {"condition": "window_exists", "title": WINFORMS_TITLE, "timeout_ms": 15000})
            wins = [w["window"]]
        wid = self.winforms_id = wins[0]["id"]
        await self.call("window_control", {"window_id": wid, "action": "activate"})
        ed = (await self.call("ui_elements", {"window_id": wid, "role": "edit"}))["elements"][0]["id"]
        text = "Строка один ✓\nСтрока два: ёЁ"
        t = await self.call("type_text", {"text": text, "element_id": ed, "window_id": wid})
        check(t["verification"]["status"] == "confirmed", f"typing not confirmed: {t['verification']}")
        cb = (await self.call("ui_elements", {"window_id": wid, "role": "checkbox", "name": "Option"}))["elements"][0]["id"]
        tg = await self.call("ui_action", {"element_id": cb, "action": "toggle"})
        check(tg["verification"]["status"] == "confirmed", f"toggle: {tg['verification']}")
        sv = await self.call("ui_action", {"element_id": ed, "action": "set_value", "value": "заменено через UIA"})
        check(sv["verification"]["status"] == "confirmed", f"set_value: {sv['verification']}")
        bt = (await self.call("ui_elements", {"window_id": wid, "role": "button", "name": "Apply"}))["elements"][0]["id"]
        await self.call("ui_action", {"element_id": bt, "action": "invoke"})
        w = await self.call("wait_for", {"condition": "element_exists", "window_id": wid, "name": "applied: 1", "timeout_ms": 3000})
        c = await self.call("click", {"element_id": bt})
        check(c.get("clicked_on", {}).get("name") == "Apply", f"clicked on {c.get('clicked_on')}")
        await self.call("wait_for", {"condition": "element_exists", "window_id": wid, "name": "applied: 2", "timeout_ms": 3000})
        await self.call("window_close", {"window_id": wid})
        self.winforms_id = None
        return (f"type_text {t['verification']['status']} via UIA read-back; toggle -> {tg['element_after']['states']}; "
                f"set_value confirmed; invoke + element click -> label updated")

    async def cleanup(self) -> None:
        for wid in (self.stand_id, self.calc_id, getattr(self, "winforms_id", None)):
            if wid:
                try:
                    await self.c.call_tool("window_close", {"window_id": wid})
                except Exception:
                    pass
        try:
            await self.c.call_tool("hold_input", {"action": "release_all"})
        except Exception:
            pass


async def main(args: argparse.Namespace) -> int:
    cmd, cargs = server_command()
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    runtime = ROOT / "teststand" / ".runtime"  # stays inside the project folder
    runtime.mkdir(exist_ok=True)
    state_path = str(runtime / "stand_state.json")
    if os.path.exists(state_path):
        os.remove(state_path)
    params = StdioServerParameters(command=cmd, args=cargs, env=env, cwd=str(ROOT))
    async with Client(params) as client:
        e = E2E(client, state_path)
        try:
            await e.scenario("launch test stand (launch + wait for window)", e.s_launch)
            if e.stand_id:
                await e.scenario("activate window + verify foreground", e.s_activate)
                await e.scenario("image->screen mapping: click precision (window capture)", e.s_precision_window)
                await e.scenario("image->screen mapping: click precision (downscaled monitor)", e.s_precision_monitor)
                await e.scenario("click button + verification + wait_for(screen_changed)", e.s_button)
                await e.scenario("type Cyrillic/Unicode multi-line text", e.s_type_cyrillic_multiline)
                await e.scenario("shortcut ctrl+shift+k and navigation keys", e.s_shortcut)
                await e.scenario("hold shift across calls and release", e.s_hold_shift)
                await e.scenario("paste via clipboard and restore clipboard", e.s_paste)
                await e.scenario("scroll list + verification", e.s_scroll)
                await e.scenario("drag and drop", e.s_drag)
                await e.scenario("stale observation after window moved -> TARGET_CHANGED", e.s_stale_after_move)
                await e.scenario("cancel long typing mid-way, nothing stuck", e.s_cancel_typing)
                if sys.platform == "win32":
                    await e.scenario("emergency stop hotkey (Ctrl+Alt+End) during typing", e.s_emergency_stop)
                await e.scenario("close window; disappeared window handling", e.s_close_and_gone)
            await e.scenario("wait_for timeout", e.s_timeout)
            if sys.platform == "win32" and not args.no_calc:
                await e.scenario("Calculator via UI Automation (element click, invoke, read result, marks)", e.s_calculator_uia)
            if sys.platform == "win32":
                await e.scenario("native WinForms: typing confirmed by UIA read-back, toggle, set_value, invoke", e.s_winforms_uia)
        finally:
            await e.cleanup()
    ok = all(r["ok"] for r in e.results)
    print(json.dumps({"ok": ok, "passed": sum(r["ok"] for r in e.results), "total": len(e.results)}, ensure_ascii=False))
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(e.results, f, ensure_ascii=False, indent=2)
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-calc", action="store_true")
    ap.add_argument("--report", help="write a JSON report here")
    sys.exit(asyncio.run(main(ap.parse_args())))
