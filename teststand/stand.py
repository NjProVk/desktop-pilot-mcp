"""Safe GUI test stand for desktop-pilot end-to-end tests (tkinter, Windows + Linux/X11).

Run:  python stand.py [state.json]

It shows a button, an entry, a multi-line text box, a long list, a drag source/target and a
precision target, and writes everything that happens (ground truth) to state.json, so a test can
check that an action really had the intended effect. It touches no user data.
"""

from __future__ import annotations

import json
import os
import sys
import time
import tkinter as tk

STATE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "stand_state.json")
TITLE = "DesktopPilot Test Stand"

if sys.platform == "win32":  # crisp rendering and physical-pixel geometry
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

root = tk.Tk()
root.title(TITLE)
try:
    dpi = root.winfo_fpixels("1i")
    root.tk.call("tk", "scaling", dpi / 72.0)
except tk.TclError:
    dpi = 96
k = dpi / 96.0
W, H = int(980 * k), int(720 * k)
root.geometry(f"{W}x{H}+{int(120 * k)}+{int(80 * k)}")
root.minsize(int(600 * k), int(400 * k))

state: dict = {
    "pid": os.getpid(),
    "clicks": 0,
    "last_click_root": None,
    "precision_clicks": [],
    "entry": "",
    "text": "",
    "combo": None,
    "keys": [],
    "list_top": 0,
    "list_selected": None,
    "square": None,
    "dropped_in_zone": False,
    "checkbox": False,
    "widgets": {},
    "updated": 0.0,
}


def widget_box(w: tk.Misc) -> list[int]:
    return [w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()]


def save(*_a) -> None:
    state["entry"] = entry.get()
    state["text"] = text.get("1.0", "end-1c")
    state["list_top"] = int(round(listbox.yview()[0] * listbox.size()))
    sel = listbox.curselection()
    state["list_selected"] = listbox.get(sel[0]) if sel else None
    state["checkbox"] = bool(check_var.get())
    x0, y0, x1, y1 = canvas.coords(square)
    zx0, zy0, zx1, zy1 = canvas.coords(zone)
    state["square"] = [x0, y0]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    state["dropped_in_zone"] = zx0 <= cx <= zx1 and zy0 <= cy <= zy1
    state["widgets"] = {
        "window": [root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()],
        "button": widget_box(button),
        "entry": widget_box(entry),
        "text": widget_box(text),
        "listbox": widget_box(listbox),
        "canvas": widget_box(canvas),
        "precision": widget_box(precision),
        "checkbox": widget_box(check),
        "square_screen": [canvas.winfo_rootx() + int(x0), canvas.winfo_rooty() + int(y0), int(x1 - x0), int(y1 - y0)],
        "zone_screen": [canvas.winfo_rootx() + int(zx0), canvas.winfo_rooty() + int(zy0), int(zx1 - zx0), int(zy1 - zy0)],
    }
    focus = root.focus_get()
    state["focus"] = focus.winfo_name() if focus else None
    state["updated"] = time.time()
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def schedule_save(*_a) -> None:
    root.after(1, save)


font = ("Segoe UI", 11) if sys.platform == "win32" else ("DejaVu Sans", 11)
top = tk.Frame(root)
top.pack(fill="x", padx=10, pady=8)
counter = tk.StringVar(value="clicks: 0")


def on_button() -> None:
    state["clicks"] += 1
    counter.set(f"clicks: {state['clicks']}")
    save()


button = tk.Button(top, text="Нажми меня", font=font, command=on_button, name="button")
button.pack(side="left")
tk.Label(top, textvariable=counter, font=font, name="counter").pack(side="left", padx=10)
check_var = tk.IntVar(value=0)
check = tk.Checkbutton(top, text="Флажок", variable=check_var, font=font, command=save, name="checkbox")
check.pack(side="left", padx=10)
combo_var = tk.StringVar(value="combo: -")
tk.Label(top, textvariable=combo_var, font=font, name="combo").pack(side="left", padx=10)

entry = tk.Entry(root, font=font, name="entry")
entry.pack(fill="x", padx=10, pady=4)
entry.bind("<KeyRelease>", schedule_save)

mid = tk.Frame(root)
mid.pack(fill="both", expand=True, padx=10, pady=4)
text = tk.Text(mid, font=font, height=8, width=40, name="text", undo=True)
text.pack(side="left", fill="both", expand=True)
text.bind("<KeyRelease>", schedule_save)
text.bind("<<Modified>>", lambda e: (text.edit_modified(False), schedule_save()))

list_frame = tk.Frame(mid)
list_frame.pack(side="left", fill="y", padx=(10, 0))
listbox = tk.Listbox(list_frame, font=font, height=10, name="listbox", exportselection=False)
for i in range(1, 201):
    listbox.insert("end", f"Элемент {i:03d}")
sb = tk.Scrollbar(list_frame, command=listbox.yview)
listbox.configure(yscrollcommand=lambda a, b: (sb.set(a, b), schedule_save()))
listbox.pack(side="left", fill="y")
sb.pack(side="left", fill="y")
listbox.bind("<<ListboxSelect>>", schedule_save)

bottom = tk.Frame(root)
bottom.pack(fill="x", padx=10, pady=8)
canvas = tk.Canvas(bottom, width=int(420 * k), height=int(150 * k), bg="#f4f4f4", name="canvas", highlightthickness=0)
canvas.pack(side="left")
zone = canvas.create_rectangle(int(280 * k), int(20 * k), int(400 * k), int(130 * k), outline="#2a2", width=3, fill="#dfd")
canvas.create_text(int(340 * k), int(75 * k), text="сюда", font=font)
square = canvas.create_rectangle(int(20 * k), int(45 * k), int(80 * k), int(105 * k), fill="#d33", outline="")
drag = {"x": None, "y": None}


def on_press(e):
    if canvas.find_withtag("current") and canvas.find_withtag("current")[0] == square:
        drag["x"], drag["y"] = e.x, e.y


def on_motion(e):
    if drag["x"] is not None:
        canvas.move(square, e.x - drag["x"], e.y - drag["y"])
        drag["x"], drag["y"] = e.x, e.y


def on_release(e):
    drag["x"] = drag["y"] = None
    save()


canvas.bind("<ButtonPress-1>", on_press)
canvas.bind("<B1-Motion>", on_motion)
canvas.bind("<ButtonRelease-1>", on_release)

precision = tk.Canvas(bottom, width=int(300 * k), height=int(150 * k), bg="white", name="precision", highlightthickness=0)
precision.pack(side="left", padx=10)
pw, ph = int(300 * k), int(150 * k)
for gx in range(0, pw, max(10, int(25 * k))):
    precision.create_line(gx, 0, gx, ph, fill="#ddd")
for gy in range(0, ph, max(10, int(25 * k))):
    precision.create_line(0, gy, pw, gy, fill="#ddd")
precision.create_oval(pw // 2 - 4, ph // 2 - 4, pw // 2 + 4, ph // 2 + 4, fill="black")


def on_precision(e):
    state["precision_clicks"].append([e.x_root, e.y_root])
    precision.create_oval(e.x - 2, e.y - 2, e.x + 2, e.y + 2, fill="red", outline="")
    save()


precision.bind("<Button-1>", on_precision)


def on_any_click(e):
    state["last_click_root"] = [e.x_root, e.y_root, str(e.widget)]
    schedule_save()


root.bind_all("<Button-1>", on_any_click, add="+")


def on_combo(e=None):
    state["combo"] = "ctrl+shift+k"
    combo_var.set("combo: ctrl+shift+k")
    save()
    return "break"


root.bind_all("<Control-Shift-K>", on_combo)
root.bind_all("<Control-Shift-k>", on_combo)


def on_key(e):
    state["keys"] = (state["keys"] + [e.keysym])[-50:]
    # Detect the shortcut by key CODE like native apps do, so it works with any keyboard layout
    # (Tk's <Control-Shift-K> binding uses the layout's character and fails e.g. with Russian).
    ctrl, shift = bool(e.state & 0x4), bool(e.state & 0x1)
    is_k = e.keysym.lower() == "k" or (sys.platform == "win32" and e.keycode == 0x4B)
    if ctrl and shift and is_k and state["combo"] != "ctrl+shift+k":
        on_combo()


root.bind_all("<KeyPress>", on_key, add="+")
root.bind("<Configure>", schedule_save)
root.protocol("WM_DELETE_WINDOW", lambda: (save(), root.destroy()))
root.after(300, save)
root.mainloop()
