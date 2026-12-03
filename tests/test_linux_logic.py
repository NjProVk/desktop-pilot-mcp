"""Linux backend logic that can be tested without an X server (runs on any OS)."""

import importlib

import pytest

from desktop_pilot.keys import MODIFIER_SET, NAMED_KEYS, PUNCTUATION
from desktop_pilot.platform.linux import xkeys
from desktop_pilot.platform.linux.xkeys import KeymapModel, char_keysyms, key_keysym, plan_text

ALL_KEYS = sorted(MODIFIER_SET | NAMED_KEYS | set(PUNCTUATION) | set("abcdefghijklmnopqrstuvwxyz0123456789"))

# A tiny us,ru keymap: keycode -> [G1L1, G1L2, G2L1, G2L2]
CYR_A, CYR_CAP_A = 0x6C1, 0x6E1  # Cyrillic_a / Cyrillic_A (legacy keysyms used by XKB 'ru')
US_RU = {
    38: [ord("a"), ord("A"), 0x6C6, 0x6E6],  # a / ф
    54: [ord("c"), ord("C"), 0x6D3, 0x6F3],  # c / с
    33: [ord("p"), ord("P"), 0x6DA, 0x6FA],  # p / з
    40: [ord("d"), ord("D"), 0x6D7, 0x6F7],  # d / в
    10: [ord("1"), ord("!"), ord("1"), ord("!")],
    65: [ord(" "), 0, ord(" "), 0],
    50: [0xFFE1, 0, 0xFFE1, 0],  # Shift_L
    58: [ord("m"), ord("M"), 0x6D8, 0x6F8],
    44: [ord("j"), 0, 0x6CF, 0x6EF],  # lower-case only in group 1 (core case rule)
    253: [0, 0, 0, 0],
    254: [0, 0, 0, 0],
    255: [0, 0, 0, 0],
}


def keymap() -> KeymapModel:
    first = 8
    rows = [US_RU.get(kc, [0, 0, 0, 0]) for kc in range(first, 256)]
    return KeymapModel(first, rows)


def test_every_canonical_key_has_an_x11_keysym():
    missing = [k for k in ALL_KEYS if not _has_keysym(k)]
    assert missing == []


def _has_keysym(k):
    try:
        key_keysym(k)
        return True
    except KeyError:
        return False


def test_every_canonical_key_has_evdev_and_windows_codes():
    from desktop_pilot.platform.linux.wayland import EVDEV

    assert [k for k in ALL_KEYS if k not in EVDEV] == []
    vk = pytest.importorskip("desktop_pilot.platform.windows.input", reason="Windows-only module")
    assert [k for k in ALL_KEYS if k not in vk.VK] == []


def test_char_keysyms():
    assert char_keysyms("a")[0] == ord("a")
    assert char_keysyms("é")[0] == 0xE9
    assert 0x01000430 in char_keysyms("а")  # Unicode keysym is always a candidate
    assert char_keysyms("😀")[-1] == 0x0101F600


def test_find_in_active_group():
    km = keymap()
    assert km.find(ord("a"), 0).keycode == 38 and km.find(ord("a"), 0).level == 0
    assert km.find(ord("A"), 0).level == 1
    assert km.find(ord("J"), 0).keycode == 44 and km.find(ord("J"), 0).level == 1  # case rule
    assert km.find(0x6C6, 1).keycode == 38  # 'ф' in group 2
    assert km.find(0x6C6, 0) is None  # not reachable while group 1 is active
    assert km.find(ord("a"), 1) is None  # Latin 'a' is not in the Russian group


def test_spare_keycodes_are_empty_keys():
    km = keymap()
    spares = km.spare_keycodes(3)
    assert spares == [255, 254, 253]


def test_plan_text_with_russian_group_active(monkeypatch):
    monkeypatch.setattr(xkeys, "_xkb", None)
    monkeypatch.setattr(xkeys, "_xkb_loaded", True)  # no libxkbcommon: only Unicode keysyms
    km = keymap()
    plan = plan_text("a!", km, group=1)
    # 'a' is not in group 2 -> must be remapped; '!' is on the same key in both groups
    assert plan[0] == ("remap", ord("a"), 0)
    assert plan[1] == ("key", 10, 1)


def test_plan_text_cyrillic_via_legacy_keysym(monkeypatch):
    class FakeXkb:
        @staticmethod
        def xkb_utf32_to_keysym(cp):
            return {0x0444: 0x6C6, 0x0424: 0x6E6}.get(cp, 0)

    monkeypatch.setattr(xkeys, "_xkb", FakeXkb)
    monkeypatch.setattr(xkeys, "_xkb_loaded", True)
    km = keymap()
    assert plan_text("фФ", km, group=1) == [("key", 38, 0), ("key", 38, 1)]
    # with the US group active the same letters need a remapped key (Unicode keysym)
    assert plan_text("ф", km, group=0) == [("remap", 0x01000444, 0)]


def test_detect_session(monkeypatch):
    from desktop_pilot.platform.linux import detect_session

    for k in ("DESKTOP_PILOT_LINUX_BACKEND", "XDG_SESSION_TYPE", "WAYLAND_DISPLAY", "DISPLAY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError):
        detect_session()
    monkeypatch.setenv("DISPLAY", ":0")
    assert detect_session() == "x11"
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert detect_session() == "wayland"
    monkeypatch.setenv("DESKTOP_PILOT_LINUX_BACKEND", "x11")
    assert detect_session() == "x11"


def test_x11_module_imports_with_python_xlib():
    pytest.importorskip("Xlib")
    mod = importlib.import_module("desktop_pilot.platform.linux.x11")
    assert mod.parse_wid("x11:0x3a00007") == 0x3A00007
    assert mod.format_wid(0x3A00007) == "x11:0x3a00007"


def test_tesseract_tsv_parsing(monkeypatch):
    from PIL import Image

    from desktop_pilot.platform.linux import common

    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t10\t20\t40\t12\t95\tПривет\n"
        "5\t1\t1\t1\t1\t2\t55\t20\t30\t12\t93\tмир\n"
        "5\t1\t1\t1\t2\t1\t10\t40\t50\t12\t90\tsecond\n"
    ).encode()
    monkeypatch.setattr(common, "run", lambda cmd, **kw: tsv if "tsv" in cmd else b"eng\nrus\n")
    lines = common.TesseractOcr().recognize(Image.new("RGB", (100, 60)), ["ru", "en"])
    assert [ln["text"] for ln in lines] == ["Привет мир", "second"]
    assert lines[0]["rect"].to_list() == [10, 20, 75, 12]
