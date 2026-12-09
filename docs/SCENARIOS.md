# Example workflows

Calls use the `tool {arguments}` format. Responses are abbreviated.

## 1. Click a button found in a screenshot

```
screenshot {}
→ observation_id "obs_4", image 1430×804, scale 0.3724, foreground "Settings"
   (the model sees the "Apply" button near pixel (1210, 742))
click {"x": 1210, "y": 742, "observation_id": "obs_4"}
→ executed, target.screen [3250, 1993], clicked_on {role: "button", name: "Apply"},
  verification {status: "changed", screen.changed_bbox {...}}
```

If `clicked_on` shows an unexpected result or reports `no_visible_change`, take another look:
`zoom {"observation_id": "obs_4", "x": 1150, "y": 710, "width": 120, "height": 60}`.

## 2. Use the accessibility tree for more reliable targeting

```
ui_elements {"window_id": "win:0x2a0c4", "role": "button", "name": "sav"}
→ elements [{id: "e31", role: "button", name: "Save", center: [1880, 1290], actions: ["invoke", ...]}]
click {"element_id": "e31"}                 # a physical click at the center of the live element
# or without the mouse, even when the window is in the background:
ui_action {"element_id": "e31", "action": "invoke"}
```

`screenshot {"window_id": "...", "marks": true}` overlays numbers on all interactive elements and returns `marks: [{mark: 7, element_id: "e44", role, name}]`, so you can match each label in the image to its element ID.

## 3. Enter multiline text in the intended field

```
desktop_state {"title_contains": "Notepad"}            → window id "win:0x5b0a2"
ui_elements {"window_id": "win:0x5b0a2", "role": "document"} → e12
type_text {"element_id": "e12", "window_id": "win:0x5b0a2",
           "text": "Hello, world!\nSecond line — ёЁ ✓"}
→ typed_chars 32, target.focused_element {role: "document"},
  verification {status: "confirmed", confirmed_checks: ["the focused field now contains the typed text"]}
```

For chats where Enter sends the message, use `"newline": "shift_enter"`. For faster entry of long text, use `"method": "paste"`. The user's clipboard is restored afterward.

## 4. Send keyboard shortcuts and verify the result

```
press_keys {"keys": "ctrl+s", "window_id": "win:0x5b0a2"}
wait_for {"condition": "window_exists", "title": "Save As", "timeout_ms": 5000}
→ satisfied, window {...}
```

## 5. Scroll to an element

```
scroll {"x": 700, "y": 400, "observation_id": "obs_9", "dy": 5}
→ verification {status: "confirmed", scroll_percent: {before: [-1, 0], after: [-1, 18.4]}}
# or
ui_action {"element_id": "e88", "action": "scroll_into_view"}
```

## 6. Drag and drop

```
screenshot {"window_id": "win:0x3c1"}                  → obs_12
drag {"start_x": 140, "start_y": 520, "end_x": 610, "end_y": 300, "observation_id": "obs_12"}
→ verification {status: "changed", screen.changed_bbox {...}}
```

To select several files, use `hold_input {"action":"down","keys":["ctrl"]}` → several `click` calls → `hold_input {"action":"up","keys":["ctrl"]}`.

## 7. Launch an application and wait for its window

```
launch {"target": "calc"}
→ new_windows [{id: "win:0x1e0f2", title: "Calculator"}], verification confirmed
ui_elements {"window_id": "win:0x1e0f2", "automation_id": "num7Button"}
```

## 8. Run a short atomic sequence

```json
run_sequence {"steps": [
  {"tool": "window_control", "args": {"window_id": "win:0x5b0a2", "action": "activate"}},
  {"tool": "press_keys",     "args": {"keys": "ctrl+home"}},
  {"tool": "type_text",      "args": {"text": "# Heading\n", "window_id": "win:0x5b0a2"}},
  {"tool": "screenshot",     "args": {"window_id": "win:0x5b0a2"}}
]}
→ completed_steps 4, results [...], 1 image
```

The server validates all steps before starting. If a step fails, execution stops and all pressed inputs are released.

## 9. Handle a changed screen

```
click {"x": 300, "y": 200, "observation_id": "obs_3"}
→ error TARGET_CHANGED: "window 'File Explorer' moved or resized since the observation"
screenshot {}   → obs_5 ... retry with the new coordinates
```

## 10. Handle user intervention

```
type_text {...}
→ error USER_INTERRUPTED (the user moved the mouse)  or  EMERGENCY_STOP (Ctrl+Alt+End was pressed)
```

The model should stop and ask the user. After `EMERGENCY_STOP`, input and screenshots stay blocked until the user presses the hotkey again; `desktop_state` reports the stop.

```
type_text {...}
→ error FOCUS_LOST (another program's window came to the front; details.typed_chars says how much was typed)
```

The rest of the text was not sent. Take a screenshot and ask the user before typing again.
