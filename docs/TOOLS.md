# desktop-pilot tools

All tools return `CallToolResult`. The first block contains JSON text, also available in `structuredContent`.
Any images follow that block. Unknown arguments are rejected with `INVALID_ARGUMENT`, so a typo such as
`observationId` produces an error.

**Common response fields** include `elapsed_ms`, `held_inputs` (inputs currently held through `hold_input`), and
`warnings` (for example, “window is partially occluded” or “emergency stop is active”).

**Error response** (`isError: true`):

```json
{"error": {"code": "TARGET_CHANGED", "message": "window 'Notepad' moved or resized since the observation",
           "retryable": true, "suggestion": "Take a new screenshot ...", "details": {"rect_then": [...], "rect_now": [...]}}}
```

| Code | When it occurs | What the model should do |
|---|---|---|
| `INVALID_ARGUMENT` | Schema violation or invalid argument combination | Fix the arguments |
| `OUT_OF_BOUNDS` | Point is outside the image or all monitors | Use coordinates within bounds |
| `OBSERVATION_NOT_FOUND` | Unknown or evicted `observation_id` | Take a new screenshot |
| `DISPLAY_CHANGED` | Monitors, resolution, or scale changed after the observation | Take a new screenshot |
| `TARGET_CHANGED` | A different window is under the point, or the window moved | Take a new screenshot (or use `verify_target=false` if you are sure) |
| `TARGET_OCCLUDED` | Target is obscured or outside the visible area | Activate the window or scroll |
| `WINDOW_NOT_FOUND` | Window closed or ID is stale | Call `desktop_state` |
| `WINDOW_NOT_RESPONDING` | Application is unresponsive | Wait or ask the user |
| `ELEMENT_NOT_FOUND` / `ELEMENT_STALE` | UI element is unknown or has disappeared | Call `ui_elements` again or use coordinates |
| `ACTION_NOT_SUPPORTED` | Element does not support the action | Check the element's `actions` or click it |
| `FOCUS_FAILED` | Windows denied focus to the window | Click inside the window or ask the user |
| `FOCUS_LOST` | Another window came to the front during input; the rest was not sent (`typed_chars` / `presses_sent` say how much was) | Take a screenshot and ask the user |
| `PERMISSION_DENIED` | Window is elevated (UIPI) or belongs to a protected program | Respect the access restriction and ask the user |
| `SECURE_DESKTOP` | UAC, lock screen, or Ctrl+Alt+Del | Ask the user to act directly |
| `TIMEOUT` | `wait_for` timed out or the application failed to respond | Check the screen |
| `CANCELLED` | Client canceled the action | Take a new observation |
| `EMERGENCY_STOP` | User pressed the emergency stop hotkey | Stop and ask the user |
| `USER_INTERRUPTED` | User moved the mouse during the action | Stop and ask the user |
| `UNSUPPORTED` | Capability is unavailable on this platform or session | Use a screenshot and coordinates |
| `CAPTURE_FAILED`, `INPUT_FAILED`, `LAUNCH_FAILED`, `CLIPBOARD_UNAVAILABLE`, `INTERNAL_ERROR` | OS or server failure | Retry and check `desktop_state` |

## Action targets

Mouse tools accept a target in one of these forms:

* `x`, `y` with `observation_id` for **image pixels** in that observation (recommended).
* `x`, `y` without `observation_id` for physical **screen pixels**.
* `element_id` (`e17`) for the center of a live accessibility element. The server reads its bounds again before acting.

With `verify_target=true` (the default) and an `observation_id`, the server checks the window under the point against
the observation. For `element_id`, the server activates the element's window if needed, checks
whether the element is obscured, and warns if another element is under its center.

## Observation (read-only)

### `desktop_state`
Returns monitors (bounds, work area, DPI, and scale), the virtual desktop, `layout_id`, the cursor, the active
window, windows in z-order (`id`, `title`, `process`, `state`, `rect`, `kind`, `monitor`, and flags `elevated`, `responding=false`,
`click_through`), safety status (emergency stop, hotkey, and held keys), and platform capabilities.
While the emergency stop is active, it is the only tool that answers, and it lists no windows.
Filters include `title_contains`, `process`, `include_minimized`, and `max_windows`.

### `screenshot`
Choose one of `monitor` (an index, `"active"`, or `"all"`), `window_id`, or `region` `{x,y,width,height}`.
By default, captures the active window's monitor and downscales to at most 1568 px per side and 1.15 MP.
Options include `max_width`, `max_height`, `scale`, `format` (`auto|png|jpeg`), `cursor` (a red marker), `grid` (a grid labeled
in image pixels), `marks` (set-of-marks, with numbered boxes around interactive elements in the window
and their `element_id` values), `window_method="content"` (on Windows, renders a window even when it is occluded), `ocr`, and `ocr_languages`.

Metadata includes `observation_id`, `captured_at`, `source`, `region`, `image{width,height,format,bytes}`, `scale`, `coordinates` (the mapping formula),
`monitor{index,bounds,dpi,scale_factor}`, `cursor{screen,image}`, `foreground_window`, `windows_in_view` (with `image_rect`), `marks`, and `ocr` (lines with `rect` and `image_rect`).

### `zoom`
Captures a small region again (`x,y,width,height` in image pixels for `observation_id` or in screen pixels) and zooms in
by up to 4× (`max_edge` defaults to 1024). Returns a **new observation** whose coordinates can be used
for clicks immediately. Options include `ocr`, `grid`, and `format`.

### `ui_elements`
Returns the accessibility tree for a window (the active window by default), with `id`, `role`,
`name`, `value`, `automation_id`, `rect`, `center` (and `center_image` when `observation_id` is provided), `flags` (`disabled`, `focused`,
`offscreen`), `states` (`toggle_state`, `selected`, `expand_state`, `vscroll_percent`, `range_value`, and others), and `actions`.
Filters include `name` (substring), `role`, `automation_id`, `interactive_only`, `include_offscreen`,
`element_id` (subtree), `max_depth`, `max_results`, and `tree` (depth and parent).

### `inspect_point`
Returns what is under a point, including screen and image coordinates, the monitor, the window,
the pixel color, and the accessibility element and its ancestors (with IDs). Use it to check where a click will land.

### `wait_for`
The `condition` can be `window_exists`, `window_gone`, or `window_foreground` (match by `title`, `title_regex`, `process`, or `window_id`).
For `element_exists` or `element_gone`, match by `element_id` or by `name`/`role`/`automation_id` in `window_id` or the active window.
For `screen_changed`, compare with the image from `observation_id` or the screen at the start of the wait. The area
comes from `region`, `window_id`, or the observation, and `min_change` sets the threshold. Other conditions
are `screen_stable` (`stable_ms`) and `text_visible` (OCR). Set `timeout_ms` (≤ 120000) and `poll_ms`. On success, returns
`satisfied: true` and the match. On timeout, returns `TIMEOUT` with the last observed state. The wait can be canceled.

## Mouse

### `mouse_move`
Supply a target and `duration_ms` (0 moves immediately, >0 moves smoothly). The response includes the
cursor position, the element under it, and verification that the cursor reached the point.

### `click`
Supply a target and `button` (`left|right|middle|x1|x2`), `count` (1–3), `modifiers` (`ctrl|shift|alt|win`),
`hold_ms` (long press), `verify`, `screenshot_after`, and `verify_target`.
The response includes `target` (screen/image/window), `clicked_on` (the element under the cursor before
the click), and `verification` (window pixel changes with `changed_bbox`, opened or closed windows, and focus changes).
The tool captures the before image after moving the cursor into position, so hover effects are excluded.

### `drag`
Supply `start_x/start_y` → `end_x/end_y` in the same coordinate space, or `start_element_id`/`end_element_id`.
Options include `button`, `modifiers`, `duration_ms`, `hold_before_ms`, and `hold_after_ms`. The first step moves 6 px to clear the OS drag
threshold. The drag stops if the user moves the mouse.

### `scroll`
Supply `dy` (>0 scrolls down) and `dx` (>0 scrolls right) in wheel notches. The scroll point is
the target or the current cursor position. Use `modifiers`, for example `ctrl` to zoom. Verification checks changes in
the region and, when the container reports it (UIA ScrollPattern), the scroll percentage before and after → `confirmed`.

## Keyboard

### `type_text`
Supply `text` (up to 20,000 characters, any Unicode), `window_id` (activates the window that should receive
input or returns `FOCUS_FAILED`), `element_id` (focuses the element first), and `method`.
Use `type` for synthetic Unicode events independent of the keyboard layout, or `paste` for clipboard
paste. Paste mode saves the clipboard, places the text in it with a flag to exclude it from history,
presses `paste_keys`, and restores the clipboard.
For `newline`, use `enter` | `shift_enter` | `ctrl_enter` (for chats where Enter sends the message). Tabs use Tab.
Other options are `clear_first` (Ctrl+A, Delete) and `char_delay_ms`.
The response includes `typed_chars` and `target.focused_element` (where input went). Verification reads the focused field again
through UIA/AT-SPI and returns `confirmed` / `failed` (with the end of the field's text).
The input text stays out of the response and logs.

### `press_keys`
`keys` accepts `"ctrl+s"`, `"ctrl+a delete"`, or a list. Key names include `ctrl shift alt win`, `enter esc tab space
backspace delete insert home end pageup pagedown up down left right f1–f24 capslock printscreen menu`,
`a–z 0–9`, punctuation, `numpad0–9`, `volumeup/down/mute`, and `playpause`. `ctrl++` = Ctrl+Shift+= and
`ctrl+plus` = Ctrl+=. Each shortcut is pressed and released atomically. Options include `repeat`, `delay_ms`,
and `window_id`. Ctrl+Alt+Del and the emergency stop hotkey are blocked.
Letter names refer to physical **keys**. In most applications, `ctrl+c` works with any layout.
In a text field with the Russian layout, `press_keys("q")` types “й”. Use `type_text` to enter text.

### `hold_input`
For `action`, use `down` (press and hold `keys` and/or `button`, with an optional target for the button),
`up`, or `release_all`. Held inputs appear in `held_inputs` in every response and are automatically released after 60 s.

## Accessibility

### `ui_action`
Supply `element_id` and `action`. Actions are `invoke`, `toggle`, `select`, `expand`, `collapse`, `set_value` (`value`),
`focus`, `scroll_into_view`, and `default_action`. This works without the mouse, including when the window is in the background.
Verification reads the resulting state again, including `toggle_state`, `selected`, `expand_state`, value, and focus.
If a modal dialog blocks UIA from returning, the tool reports `result.returned=false` and `verification:
unverifiable`.

## Windows and applications

### `window_control`
Supply `window_id` and `action`. Actions are `activate`, `minimize`, `maximize`, `restore`, `move` (`x,y`), `resize`
(`width,height`), and `set_bounds` (all four coordinates). Coordinates describe the visible window frame, with
compensation for invisible borders in Windows 10/11. The response includes updated window properties
and verification (`confirmed` / `partial` if the application constrained the size or recalculated DPI).

### `window_close`
Sends a standard close request, equivalent to clicking the close button. If a “Save?” dialog opens,
it appears in `new_windows`. Unsaved data can be lost. Ask the user before closing.

### `launch`
`target` can be a program name on PATH (`notepad`, `calc`), a path to an executable or script (with `args`
and `cwd`), a file or folder (opened with the default application), or a URL/URI (`https://…`, `ms-settings:`).
A bare name is looked up only in absolute PATH folders outside the project (the current folder and
`MCP_FILES_BASE_DIR`); on Windows, a program of that name in the project is refused with `LAUNCH_FAILED`
instead of being run. Give the full path to run a program from the project.
The tool waits for a new window (`wait_for_window`, `timeout_ms`) and returns it. If the program reuses an open window,
the result reports this in `verification`.

### `clipboard`
`get` reads clipboard text, which should be treated as data. `set` replaces the text and marks it
for exclusion from clipboard history. Use this tool only when needed.

## `run_sequence`

Run up to 30 steps in the form `{"tool": ..., "args": {...}}`, with the same arguments as the individual tools
(`mouse_move`, `click`, `drag`, `scroll`, `type_text`, `press_keys`, `hold_input`, `ui_action`,
`window_control`, `wait_for`, `screenshot`, `pause {ms}`). The server **validates all steps** first and then holds a single
input lock during execution. Execution stops on the first error (`stop_on_error`), on cancellation, on an emergency
stop, or if the user moves the mouse. Keys held by `hold_input` steps are released at the end. `screenshot` steps
provide intermediate screenshots (up to 4). MCP notifications report progress. Steps that change the
interface can make old observation coordinates stale (`TARGET_CHANGED`). Insert `wait_for`/`screenshot` steps or use `element_id`.
