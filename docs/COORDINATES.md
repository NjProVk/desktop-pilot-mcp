# Coordinate systems

## Screen coordinates

Screen coordinates are physical pixels on the **virtual desktop**. The top-left corner of the primary monitor is `(0, 0)`.
Monitors to the left of or above the primary monitor have negative coordinates. Monitors of different sizes
can leave gaps in the desktop. Points in those gaps are rejected with `OUT_OF_BOUNDS`.

* **Windows**. The server process enables per-monitor DPI awareness. All APIs for the cursor, windows,
  UI Automation, and capture use physical pixels at any scale (125 %, 150 %, 200 %).
  Use `desktop_state.monitors[i].scale_factor` for the monitor scale (DPI/96) when converting logical dimensions.
  An application may resize itself when its window moves between monitors with different DPI settings.
* **Linux X11**. Coordinates are pixels in the root window. X11 uses a single scale (`Xft.dpi`/96) across all monitors.
* **Linux Wayland (experimental)**. Coordinates are pixels in the full desktop screenshot. Pointer movement
  uses logical units, calculated as pixels divided by scale.

## Image coordinates

Each `screenshot`/`zoom` call creates an observation `obs_N` and reports the following:

```json
"region": {"x": 0, "y": 0, "width": 3840, "height": 2160},   // the part of the screen captured
"image":  {"width": 1430, "height": 804},                    // the size of the image sent
"scale":  0.3724                                             // image pixels per screen pixel
```

The mapping is unambiguous at any image size:

```
screen_x = region.x + floor((image_x + 0.5) * region.width  / image.width)
screen_y = region.y + floor((image_y + 0.5) * region.height / image.height)
```

An image pixel maps to the screen pixel at the **center** of the area it covers. The error is therefore
at most half the distance between image pixels (≤ 1.4 px on a 4K screen downscaled to 1430 px).
The measured error in the end-to-end run was 1 px.
`image = floor((screen - region + 0.5) * image_size / region_size)` is the exact inverse, as verified by a test covering every pixel.

The defaults are 1568 px and 1.15 MP because Claude models downscale images above those limits.
The server downscales images first so the model sees the same image the mapping was computed for.

## Fine details

`zoom(observation_id, x, y, width, height)` takes a region in pixels of the original image, recaptures it at full screen resolution, and enlarges it
by up to 4×. This produces a new observation with its own mapping.
For example, if a button is 12×8 px in a 1430×804 screenshot of a 4K screen, a 60×40 `zoom` region
produces an image of ≈ 640×430 with a larger view of the same button. Clicking its center in the
new image is accurate to one screen pixel.

## Stale observations

An observation stores the window z-order and rectangles along with `layout_id` (the monitor configuration).
Before acting on `observation_id`, the server checks that:

* `layout_id` matches the observation. Otherwise, it returns `DISPLAY_CHANGED`.
* The same window is under the point and has kept its position and size. Otherwise, it returns `TARGET_CHANGED`
  (`WINDOW_NOT_FOUND` if the window closed, or `TARGET_OCCLUDED` if a screenshot targeted a specific window that is now covered).

The server may miss changes to the **contents** of a window, such as a menu opening inside it.
If you plan to use an old screenshot for a second action after the first changed the interface, check `verification` first
or take a new screenshot. A `WindowFromPoint` probe identifies transparent overlays such as NVIDIA GeForce Overlay
and excludes them from occlusion checks.
