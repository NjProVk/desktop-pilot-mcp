import pytest

from desktop_pilot import keys
from desktop_pilot.errors import DesktopError, ErrorCode
from desktop_pilot.keys import KeyCombo, normalize_key, parse_combo, parse_key_sequence


@pytest.mark.parametrize(
    "name,expected",
    [("Ctrl", "ctrl"), ("control", "ctrl"), ("CMD", "win"), ("super", "win"), ("Return", "enter"),
     ("ESC", "esc"), ("PgDn", "pagedown"), ("page_up", "pageup"), ("Del", "delete"), ("F12", "f12"),
     ("A", "a"), ("7", "7"), ("plus", "="), ("minus", "-"), ("ArrowLeft", "left"), ("kp_5", "numpad5"),
     ("AltGr", "ralt"), ("space", "space"), (" ", "space"), ("prtsc", "printscreen")],
)
def test_normalize(name, expected):
    assert normalize_key(name) == expected


def test_unknown_key_is_invalid_argument():
    with pytest.raises(DesktopError) as e:
        normalize_key("hyperdrive")
    assert e.value.code == ErrorCode.INVALID_ARGUMENT
    with pytest.raises(DesktopError):
        normalize_key("ж")  # characters belong to type_text


def test_parse_combos():
    assert parse_combo("ctrl+shift+t") == KeyCombo(("ctrl", "shift"), "t")
    assert parse_combo("Alt+F4") == KeyCombo(("alt",), "f4")
    assert parse_combo("shift") == KeyCombo(("shift",), None)
    assert parse_combo("ctrl+plus") == KeyCombo(("ctrl",), "=")
    # a literal "+" means the shifted '=' key
    assert parse_combo("ctrl++") == KeyCombo(("ctrl", "shift"), "=")
    assert parse_combo("ctrl+?") == KeyCombo(("ctrl", "shift"), "/")
    assert parse_combo("win+e") == KeyCombo(("win",), "e")


def test_two_keys_in_one_combo_rejected():
    with pytest.raises(DesktopError) as e:
        parse_combo("ctrl+a+b")
    assert e.value.code == ErrorCode.INVALID_ARGUMENT


def test_sequences():
    seq = parse_key_sequence("ctrl+a delete")
    assert [str(c) for c in seq] == ["ctrl+a", "delete"]
    assert [str(c) for c in parse_key_sequence(["ctrl+c", "ctrl+v"])] == ["ctrl+c", "ctrl+v"]
    assert [str(c) for c in parse_key_sequence(" ")] == ["space"]
    with pytest.raises(DesktopError):
        parse_key_sequence([])
    with pytest.raises(DesktopError):
        parse_key_sequence(["a"] * 101)


def test_secure_attention_sequence_refused():
    with pytest.raises(DesktopError) as e:
        parse_combo("ctrl+alt+delete")
    assert e.value.code == ErrorCode.UNSUPPORTED


def test_reserved_hotkey(monkeypatch):
    monkeypatch.setattr(keys, "RESERVED_COMBOS", [])
    keys.reserve_combo("ctrl+alt+end", "estop")
    with pytest.raises(DesktopError) as e:
        parse_combo("Control+Alt+End")
    assert e.value.code == ErrorCode.INVALID_ARGUMENT
    # left/right variants are the same shortcut
    with pytest.raises(DesktopError):
        parse_combo("lctrl+ralt+end")
    # the server itself can still parse it
    assert parse_combo("ctrl+alt+end", check=False).key == "end"


def test_normalize_text():
    assert keys.normalize_text("a\r\nb\rc\n") == "a\nb\nc\n"
