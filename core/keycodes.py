"""Key mapping tables: Linux evdev / Qt keys -> canonical names, USB HID scancodes, and Android AKEYCODEs."""
from __future__ import annotations

# USB HID Modifier Bits (matches hid_keyboard.c SC_HID_MOD_*)
HID_MOD_LCTRL = 1 << 0
HID_MOD_LSHIFT = 1 << 1
HID_MOD_LALT = 1 << 2
HID_MOD_LGUI = 1 << 3
HID_MOD_RCTRL = 1 << 4
HID_MOD_RSHIFT = 1 << 5
HID_MOD_RALT = 1 << 6
HID_MOD_RGUI = 1 << 7

MODIFIER_KEY_TO_HID_BIT: dict[str, int] = {
    "LCtrl": HID_MOD_LCTRL,
    "LShift": HID_MOD_LSHIFT,
    "LAlt": HID_MOD_LALT,
    "LMeta": HID_MOD_LGUI,
    "RCtrl": HID_MOD_RCTRL,
    "RShift": HID_MOD_RSHIFT,
    "RAlt": HID_MOD_RALT,
    "RMeta": HID_MOD_RGUI,
}

# Standard USB HID Usage Page 0x07 scancodes (0x04..0x65)
KEY_NAME_TO_HID: dict[str, int] = {
    **{chr(ord("A") + i): 0x04 + i for i in range(26)},
    **{str(i): 0x1E + (i - 1) for i in range(1, 10)},
    "0": 0x27,
    "Enter": 0x28,
    "Esc": 0x29,
    "Backspace": 0x2A,
    "Tab": 0x2B,
    "Space": 0x2C,
    "Minus": 0x2D,
    "Equal": 0x2E,
    "BracketLeft": 0x2F,
    "BracketRight": 0x30,
    "Backslash": 0x31,
    "Semicolon": 0x33,
    "Apostrophe": 0x34,
    "Grave": 0x35,
    "Comma": 0x36,
    "Period": 0x37,
    "Slash": 0x38,
    "CapsLock": 0x39,
    **{f"F{i}": 0x3A + (i - 1) for i in range(1, 13)},
    "PrintScreen": 0x46,
    "ScrollLock": 0x47,
    "Pause": 0x48,
    "Insert": 0x49,
    "Home": 0x4A,
    "PageUp": 0x4B,
    "Delete": 0x4C,
    "End": 0x4D,
    "PageDown": 0x4E,
    "Right": 0x4F,
    "Left": 0x50,
    "Down": 0x51,
    "Up": 0x52,
    "NumLock": 0x53,
    "KP_Divide": 0x54,
    "KP_Multiply": 0x55,
    "KP_Minus": 0x56,
    "KP_Plus": 0x57,
    "KP_Enter": 0x58,
    **{f"KP_{i}": 0x59 + (i - 1) for i in range(1, 10)},
    "KP_0": 0x62,
    "KP_Dot": 0x63,
    "Menu": 0x65,
}

# Verified Android AKEYCODE values from scrcpy app/src/android/keycodes.h
KEY_NAME_TO_ANDROID: dict[str, int] = {
    **{str(i): 7 + i for i in range(10)},
    **{chr(ord("A") + i): 29 + i for i in range(26)},
    "Up": 19,
    "Down": 20,
    "Left": 21,
    "Right": 22,
    "Comma": 55,
    "Period": 56,
    "LAlt": 57,
    "RAlt": 58,
    "LShift": 59,
    "RShift": 60,
    "Tab": 61,
    "Space": 62,
    "Enter": 66,
    "Backspace": 67,
    "Grave": 68,
    "Minus": 69,
    "Equal": 70,
    "BracketLeft": 71,
    "BracketRight": 72,
    "Backslash": 73,
    "Semicolon": 74,
    "Apostrophe": 75,
    "Slash": 76,
    "Menu": 82,
    "PageUp": 92,
    "PageDown": 93,
    "Esc": 111,
    "Delete": 112,
    "LCtrl": 113,
    "RCtrl": 114,
    "CapsLock": 115,
    "ScrollLock": 116,
    "LMeta": 117,
    "RMeta": 118,
    "Home": 122,
    "End": 123,
    "Insert": 124,
    **{f"F{i}": 131 + (i - 1) for i in range(1, 13)},
    "NumLock": 143,
    **{f"KP_{i}": 144 + i for i in range(10)},
    "KP_Divide": 154,
    "KP_Multiply": 155,
    "KP_Minus": 156,
    "KP_Plus": 157,
    "KP_Dot": 158,
    "KP_Enter": 160,
    # Navigation / system shortcuts
    "ANDROID_HOME": 3,
    "ANDROID_BACK": 4,
    "ANDROID_VOL_UP": 24,
    "ANDROID_VOL_DOWN": 25,
    "ANDROID_POWER": 26,
    "ANDROID_APP_SWITCH": 187,
}

# Android metastate flags (verified from app/src/android/input.h)
AMETA_SHIFT_ON = 0x01
AMETA_ALT_ON = 0x02
AMETA_ALT_LEFT_ON = 0x10
AMETA_ALT_RIGHT_ON = 0x20
AMETA_SHIFT_LEFT_ON = 0x40
AMETA_SHIFT_RIGHT_ON = 0x80
AMETA_CTRL_ON = 0x1000
AMETA_CTRL_LEFT_ON = 0x2000
AMETA_CTRL_RIGHT_ON = 0x4000
AMETA_META_ON = 0x10000
AMETA_META_LEFT_ON = 0x20000
AMETA_META_RIGHT_ON = 0x40000
AMETA_CAPS_LOCK_ON = 0x100000

# Linux evdev scancodes (X11/Wayland nativeScanCode() - 8) -> canonical key name
EVDEV_TO_KEY_NAME: dict[int, str] = {
    1: "Esc",
    2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    12: "Minus", 13: "Equal", 14: "Backspace", 15: "Tab",
    16: "Q", 17: "W", 18: "E", 19: "R", 20: "T", 21: "Y", 22: "U", 23: "I", 24: "O", 25: "P",
    26: "BracketLeft", 27: "BracketRight", 28: "Enter", 29: "LCtrl",
    30: "A", 31: "S", 32: "D", 33: "F", 34: "G", 35: "H", 36: "J", 37: "K", 38: "L",
    39: "Semicolon", 40: "Apostrophe", 41: "Grave", 42: "LShift", 43: "Backslash",
    44: "Z", 45: "X", 46: "C", 47: "V", 48: "B", 49: "N", 50: "M",
    51: "Comma", 52: "Period", 53: "Slash", 54: "RShift",
    55: "KP_Multiply", 56: "LAlt", 57: "Space", 58: "CapsLock",
    59: "F1", 60: "F2", 61: "F3", 62: "F4", 63: "F5",
    64: "F6", 65: "F7", 66: "F8", 67: "F9", 68: "F10",
    69: "NumLock", 70: "ScrollLock",
    71: "KP_7", 72: "KP_8", 73: "KP_9", 74: "KP_Minus",
    75: "KP_4", 76: "KP_5", 77: "KP_6", 78: "KP_Plus",
    79: "KP_1", 80: "KP_2", 81: "KP_3", 82: "KP_0", 83: "KP_Dot",
    87: "F11", 88: "F12",
    96: "KP_Enter", 97: "RCtrl", 98: "KP_Divide", 99: "PrintScreen", 100: "RAlt",
    102: "Home", 103: "Up", 104: "PageUp", 105: "Left", 106: "Right",
    107: "End", 108: "Down", 109: "PageDown", 110: "Insert", 111: "Delete",
    119: "Pause", 125: "LMeta", 126: "RMeta", 127: "Menu",
}

# Friendly aliases for keymap bindings (e.g. "Shift" matches LShift/RShift)
KEY_ALIASES: dict[str, str] = {
    "SPACE": "Space",
    "SPACEBAR": "Space",
    "RETURN": "Enter",
    "ENTER": "Enter",
    "ESC": "Esc",
    "ESCAPE": "Esc",
    "TAB": "Tab",
    "BACKSPACE": "Backspace",
    "SHIFT": "LShift",
    "LSHIFT": "LShift",
    "RSHIFT": "RShift",
    "CTRL": "LCtrl",
    "LCTRL": "LCtrl",
    "CONTROL": "LCtrl",
    "RCTRL": "RCtrl",
    "ALT": "LAlt",
    "LALT": "LAlt",
    "RALT": "RAlt",
    "UP": "Up",
    "DOWN": "Down",
    "LEFT": "Left",
    "RIGHT": "Right",
    "TILDE": "Grave",
    "`": "Grave",
    "~": "Grave",
    "-": "Minus",
    "=": "Equal",
    "[": "BracketLeft",
    "]": "BracketRight",
    "\\": "Backslash",
    ";": "Semicolon",
    "'": "Apostrophe",
    ",": "Comma",
    ".": "Period",
    "/": "Slash",
    "MOUSELEFT": "MouseLeft",
    "MOUSERIGHT": "MouseRight",
    "MOUSEMIDDLE": "MouseMiddle",
    "MOUSE4": "Mouse4",
    "MOUSE5": "Mouse5",
}


def canonicalize_key_name(raw: str) -> str:
    """Normalize key names for consistent keymap lookup and display."""
    s = raw.strip()
    if not s:
        return ""
    up = s.upper()
    if up in KEY_ALIASES:
        return KEY_ALIASES[up]
    if len(s) == 1 and s.isalpha():
        return up
    if s in KEY_NAME_TO_HID or s in MODIFIER_KEY_TO_HID_BIT:
        return s
    # Match case-insensitively against known key names
    for k in KEY_NAME_TO_HID:
        if k.upper() == up:
            return k
    for k in MODIFIER_KEY_TO_HID_BIT:
        if k.upper() == up:
            return k
    return s


def key_display_label(key_name: str) -> str:
    """Short badge label rendered inside transparent keymap pills."""
    short = {
        "Space": "SPC",
        "LShift": "SHF",
        "RShift": "RSH",
        "LCtrl": "CTL",
        "RCtrl": "RCT",
        "LAlt": "ALT",
        "RAlt": "RAL",
        "Backspace": "BSP",
        "Enter": "ENT",
        "Esc": "ESC",
        "Grave": "~",
        "MouseLeft": "LMB",
        "MouseRight": "RMB",
        "MouseMiddle": "MMB",
        "Mouse4": "M4",
        "Mouse5": "M5",
        "Up": "↑",
        "Down": "↓",
        "Left": "←",
        "Right": "→",
    }
    return short.get(key_name, key_name.upper() if len(key_name) <= 3 else key_name[:3].upper())


def _build_qt_key_map() -> dict[int, str]:
    """Lazily construct Qt.Key -> canonical key name map when PyQt5 is available."""
    try:
        from PyQt5.QtCore import Qt
    except ImportError:
        return {}

    m: dict[int, str] = {}
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        m[int(getattr(Qt, f"Key_{ch}"))] = ch
    for d in "0123456789":
        m[int(getattr(Qt, f"Key_{d}"))] = d
    for i in range(1, 13):
        m[int(getattr(Qt, f"Key_F{i}"))] = f"F{i}"

    extra = {
        Qt.Key_Space: "Space",
        Qt.Key_Return: "Enter",
        Qt.Key_Enter: "KP_Enter",
        Qt.Key_Escape: "Esc",
        Qt.Key_Backspace: "Backspace",
        Qt.Key_Tab: "Tab",
        Qt.Key_Backtab: "Tab",
        Qt.Key_Shift: "LShift",
        Qt.Key_Control: "LCtrl",
        Qt.Key_Alt: "LAlt",
        Qt.Key_AltGr: "RAlt",
        Qt.Key_Meta: "LMeta",
        Qt.Key_CapsLock: "CapsLock",
        Qt.Key_NumLock: "NumLock",
        Qt.Key_ScrollLock: "ScrollLock",
        Qt.Key_Insert: "Insert",
        Qt.Key_Delete: "Delete",
        Qt.Key_Home: "Home",
        Qt.Key_End: "End",
        Qt.Key_PageUp: "PageUp",
        Qt.Key_PageDown: "PageDown",
        Qt.Key_Left: "Left",
        Qt.Key_Up: "Up",
        Qt.Key_Right: "Right",
        Qt.Key_Down: "Down",
        Qt.Key_Minus: "Minus",
        Qt.Key_Equal: "Equal",
        Qt.Key_BracketLeft: "BracketLeft",
        Qt.Key_BracketRight: "BracketRight",
        Qt.Key_Backslash: "Backslash",
        Qt.Key_Semicolon: "Semicolon",
        Qt.Key_Apostrophe: "Apostrophe",
        Qt.Key_QuoteLeft: "Grave",
        Qt.Key_AsciiTilde: "Grave",
        Qt.Key_Comma: "Comma",
        Qt.Key_Period: "Period",
        Qt.Key_Slash: "Slash",
        Qt.Key_Menu: "Menu",
        # Shifted ASCII keys map back to base physical HID key
        Qt.Key_Exclam: "1",
        Qt.Key_At: "2",
        Qt.Key_NumberSign: "3",
        Qt.Key_Dollar: "4",
        Qt.Key_Percent: "5",
        Qt.Key_AsciiCircum: "6",
        Qt.Key_Ampersand: "7",
        Qt.Key_Asterisk: "8",
        Qt.Key_ParenLeft: "9",
        Qt.Key_ParenRight: "0",
        Qt.Key_Underscore: "Minus",
        Qt.Key_Plus: "Equal",
        Qt.Key_BraceLeft: "BracketLeft",
        Qt.Key_BraceRight: "BracketRight",
        Qt.Key_Bar: "Backslash",
        Qt.Key_Colon: "Semicolon",
        Qt.Key_QuoteDbl: "Apostrophe",
        Qt.Key_Less: "Comma",
        Qt.Key_Greater: "Period",
        Qt.Key_Question: "Slash",
    }
    for k, v in extra.items():
        m[int(k)] = v
    return m


_QT_KEY_MAP: dict[int, str] | None = None


def resolve_qt_key_name(qt_key: int, native_scan_code: int = 0) -> str:
    """Resolve a Qt key event into a canonical key name (preferring physical evdev scan code on Linux)."""
    global _QT_KEY_MAP
    if _QT_KEY_MAP is None:
        _QT_KEY_MAP = _build_qt_key_map()

    # On Linux X11 & Wayland XKB, nativeScanCode is evdev + 8.
    # Preferring nativeScanCode distinguishes LShift/RShift, LCtrl/RCtrl, keypad, and non-Latin layouts!
    if native_scan_code and native_scan_code >= 9:
        evdev = native_scan_code - 8
        if evdev in EVDEV_TO_KEY_NAME:
            return EVDEV_TO_KEY_NAME[evdev]

    return _QT_KEY_MAP.get(int(qt_key), "")
