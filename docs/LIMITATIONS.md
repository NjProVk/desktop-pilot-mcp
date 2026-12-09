# Test coverage and known limitations

## Tested configurations and behavior

Development environment: Windows 11 Pro 26200, one 3840×2160 monitor at 150 % scale (144 DPI),
Python 3.13, MCP SDK 2.3.0, and an active **Russian** keyboard layout.

**Automated tests (`uv run pytest`)** cover 81 cases using a mock platform or testing logic in isolation.
They cover coordinate mapping (including negative origins, downscaling, zoom, and invertibility for every pixel),
parsing keys and shortcuts, blocked and reserved shortcuts, serializing concurrent actions, releasing keys
on errors, cancellation, emergency stop, and shutdown, automatic release of held inputs, detection of user
mouse movement, stale observations (window movement, closure, or occlusion, or changes to monitors),
focus before input, `SECURE_DESKTOP`/`PERMISSION_DENIED`, verification by reading a field, clipboard restoration, `wait_for` and timeouts,
UI actions, and the MCP layer (schemas, strict arguments, machine-readable errors, validating a sequence
before execution, and client cancellation). Linux logic tests cover keysyms, XKB groups, typing plans,
key tables, tesseract TSV parsing, and session selection. On Windows, 1 test that imports the X11 module
is skipped if python-xlib is missing.

**Real Windows desktop (`scripts/e2e_check.py`)** passed 18/18 scenarios through a real stdio MCP client.
The scenarios covered launching the test application through `launch`, activating a window, and clicking
from image coordinates with a 1 px error both on a window screenshot (scale 0.83) and on a
downscaled 4K monitor image (0.37). They also covered clicking a button, verifying the result, and `wait_for(screen_changed)`,
Cyrillic/Unicode with line breaks and tabs, `ctrl+shift+k` and Home, holding Shift across calls, clipboard paste
and restore, scrolling a list, dragging into a drop zone, rejecting a click with `TARGET_CHANGED` after a window
moved (no click was sent), and canceling input midway (all keys released, as checked with `GetAsyncKeyState`).
Pressing the **Ctrl+Alt+End emergency stop hotkey** during input interrupted the action and blocked
input (since 0.2.0 it blocks screenshots as well). Pressing it again unblocked input. Other tests covered
closing a window and rejecting a stale observation or ID, a timeout, Calculator through UI Automation
(clicking an element, invoke, reading the result “15”, and 34 set-of-marks labels), and WinForms
(input **verified by reading the field** through UIA, toggle, set_value, invoke, and clicking an element).

Timings on 4K at 150 % scale: `desktop_state` ≈ 1 ms, `screenshot` at 4K→1430×804 ≈ 150 ms for PNG (≈ 100 ms for JPEG),
`zoom` ≈ 50 ms, `ui_elements` for a window ≈ 40 ms, ≈ 200 ms for a screenshot with `marks`, and ≈ 420 ms with OCR.
A verified click waits for the interface to settle (usually 0.2–0.6 s, up to `settle_timeout_ms`).

## Untested on a real system

* **Linux was never run on a real Manjaro system**. The development environment only had Windows.
  The X11 backend uses python-xlib (names and signatures were checked automatically), and keyboard layout
  logic has test coverage. Input, capture, EWMH, and AT-SPI still need real-system testing. Run `uv run desktop-pilot diagnose`,
  then `uv run python scripts/e2e_check.py` in an X11 session. You need `tk`.
* **Wayland** support is experimental and untested.
* Multiple monitors with different DPI values and negative coordinates were tested only on a mock
  platform. The physical setup had one monitor.

## Windows limitations

* **UIPI**. Windows running with administrator privileges reject input from a non-elevated server
  with `PERMISSION_DENIED`. You can run the server as an administrator, which increases risk. OS access controls still apply.
* The **secure desktop** (UAC, lock screen, Ctrl+Alt+Del) blocks screenshots and input with `SECURE_DESKTOP`.
  Windows prevents simulation of Ctrl+Alt+Del.
* DRM-protected content, such as video in a browser, may appear black in captures.
* `press_keys` sends keys as virtual-key (VK) codes. Native applications recognize shortcuts by key code
  in any layout. **Tk** and some other applications match `Ctrl+V`/`Ctrl+K` by the character in the current layout,
  so those shortcuts fail with the Russian layout. Use `paste_keys: "shift+insert"` to paste in those applications.
* Unicode input (`KEYEVENTF_UNICODE`) fails in the few applications that read only scan codes, such as some games
  and remote desktops. Use `method: "paste"` in those applications.
* If the server is forcibly killed (TerminateProcess) while `hold_input` is holding a key, the OS leaves
  that key pressed. Press the physical key to release it. Ordinary shortcuts are sent in one atomic
  batch, which prevents stuck keys.
* Some applications, such as games, custom UIs, and Tk, expose an empty UI Automation tree. Use
  screenshots for these applications. Chromium and Electron expose a full tree when accessibility
  is enabled, often automatically when UIA queries it.
* A `invoke` call that opens a modal dialog may fail to return from UIA. The server returns
  `returned: false` after `uia_timeout_ms` and keeps running.
* Ctrl+Alt+End is unavailable if another process already registered it (`desktop_state.safety.hotkey_status`).
  Change the hotkey with `DESKTOP_PILOT_ESTOP_HOTKEY`.

## Linux limitations

* **X11** (Xfce, Plasma X11, i3, and others) is the primary Linux backend. It captures through `mss`,
  sends input through XTest, manages windows through EWMH, and registers the hotkey through XGrabKey.
  X11 uses a shared scale. It types characters in any script by temporarily remapping an unused key
  (as in `xdotool`). Changing layouts mid-entry can cause failures. Pasting uses `xclip` or `xsel`
  and preserves only the text contents of the clipboard.
* **AT-SPI** requires `at-spi2-core` and `python-gobject` and a venv with `--system-site-packages`. Some Qt applications need `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`.
  Chromium and Electron may need `--force-renderer-accessibility`.
* **Wayland** restricts other applications' screen capture, input, and window enumeration by design.
  The experimental backend uses external utilities. Capture uses `grim`/`spectacle`/`gnome-screenshot` (each capture runs
  in a separate process and takes 0.3–1 s, and GNOME may ask for permission). Input uses `ydotool`
  (requires `ydotoold` and access to `/dev/uinput`). Pointer acceleration affects absolute coordinates, so enable
  the flat profile. Unicode text uses `wtype` on wlroots and falls back to clipboard paste (`wl-copy`).
  Window enumeration is available only on KDE with `kdotool` (without z-order) and is unavailable on GNOME.
  Cursor position is available only on Hyprland, and detection of user mouse movement is unavailable on
  Wayland. To set up a hotkey, assign a desktop environment shortcut to `pkill -USR1 -f desktop_pilot`.
  AT-SPI often returns window-relative coordinates on Wayland. **For full functionality, log in to
  an X11 session** (“Plasma (X11)” on Manjaro KDE).

## General limitations

* A verification status of `changed` indicates an observable change. The model still needs to inspect what
  changed using the bounding box, window information, or a new screenshot. `confirmed` requires a specific
  semantic check.
* A blinking cursor or window animation can produce `changed` with a tiny change fraction (`changed_fraction`).
  Check the fraction and `changed_bbox`.
* The server guards against stale coordinates when windows move, become obscured, or close. It can miss
  changes *inside* a window. Take a fresh screenshot after an action that changes the interface.
* Observations and element IDs live only in process memory and disappear when the server restarts.
