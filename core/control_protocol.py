"""Exact binary control protocol and UHID keyboard builder for scrcpy v5.0.1."""
from __future__ import annotations

import struct
from dataclasses import dataclass

from core.keycodes import (
    KEY_NAME_TO_HID,
    MODIFIER_KEY_TO_HID_BIT,
)

# Control message types (scrcpy v5.0.1 control_msg.h)
MSG_INJECT_KEYCODE = 0
MSG_INJECT_TEXT = 1
MSG_INJECT_TOUCH_EVENT = 2
MSG_INJECT_SCROLL_EVENT = 3
MSG_BACK_OR_SCREEN_ON = 4
MSG_EXPAND_NOTIFICATION_PANEL = 5
MSG_EXPAND_SETTINGS_PANEL = 6
MSG_COLLAPSE_PANELS = 7
MSG_GET_CLIPBOARD = 8
MSG_SET_CLIPBOARD = 9
MSG_SET_DISPLAY_POWER = 10
MSG_ROTATE_DEVICE = 11
MSG_UHID_CREATE = 12
MSG_UHID_INPUT = 13
MSG_UHID_DESTROY = 14
MSG_RESET_VIDEO = 17

# Device-to-client message types (device_msg.c)
DEVICE_MSG_CLIPBOARD = 0
DEVICE_MSG_ACK_CLIPBOARD = 1
DEVICE_MSG_UHID_OUTPUT = 2

# Android KeyEvent / MotionEvent actions
AKEY_EVENT_ACTION_DOWN = 0
AKEY_EVENT_ACTION_UP = 1

AMOTION_EVENT_ACTION_DOWN = 0
AMOTION_EVENT_ACTION_UP = 1
AMOTION_EVENT_ACTION_MOVE = 2
AMOTION_EVENT_ACTION_CANCEL = 3

AMOTION_EVENT_BUTTON_PRIMARY = 1 << 0
AMOTION_EVENT_BUTTON_SECONDARY = 1 << 1
AMOTION_EVENT_BUTTON_TERTIARY = 1 << 2

POINTER_ID_MOUSE = (1 << 64) - 1          # UINT64_C(-1)
POINTER_ID_GENERIC_FINGER = (1 << 64) - 2  # UINT64_C(-2)

INJECT_TEXT_MAX_LENGTH = 300
CLIPBOARD_TEXT_MAX_LENGTH = (1 << 18) - 14

# Exact USB HID Keyboard Report Descriptor from scrcpy app/src/hid/hid_keyboard.c
SC_HID_KEYBOARD_ID = 1
SC_HID_KEYBOARD_KEYS = 0x66
SC_HID_KEYBOARD_MAX_KEYS = 6
SC_HID_ERROR_ROLL_OVER = 0x01

SC_HID_KEYBOARD_REPORT_DESC = bytes([
    0x05, 0x01,  # Usage Page (Generic Desktop)
    0x09, 0x06,  # Usage (Keyboard)
    0xA1, 0x01,  # Collection (Application)
    0x05, 0x07,  # Usage Page (Key Codes)
    0x19, 0xE0,  # Usage Minimum (224)
    0x29, 0xE7,  # Usage Maximum (231)
    0x15, 0x00,  # Logical Minimum (0)
    0x25, 0x01,  # Logical Maximum (1)
    0x75, 0x01,  # Report Size (1)
    0x95, 0x08,  # Report Count (8)
    0x81, 0x02,  # Input (Data, Variable, Absolute): Modifier byte
    0x75, 0x08,  # Report Size (8)
    0x95, 0x01,  # Report Count (1)
    0x81, 0x01,  # Input (Constant): Reserved byte
    0x05, 0x08,  # Usage Page (LEDs)
    0x19, 0x01,  # Usage Minimum (1)
    0x29, 0x05,  # Usage Maximum (5)
    0x75, 0x01,  # Report Size (1)
    0x95, 0x05,  # Report Count (5)
    0x91, 0x02,  # Output (Data, Variable, Absolute): LED report
    0x75, 0x03,  # Report Size (3)
    0x95, 0x01,  # Report Count (1)
    0x91, 0x01,  # Output (Constant): LED report padding
    0x05, 0x07,  # Usage Page (Key Codes)
    0x19, 0x00,  # Usage Minimum (0)
    0x29, SC_HID_KEYBOARD_KEYS - 1,  # Usage Maximum (101)
    0x15, 0x00,  # Logical Minimum (0)
    0x25, SC_HID_KEYBOARD_KEYS - 1,  # Logical Maximum (101)
    0x75, 0x08,  # Report Size (8)
    0x95, SC_HID_KEYBOARD_MAX_KEYS,  # Report Count (6)
    0x81, 0x00,  # Input (Data, Array): Keys
    0xC0,        # End Collection
])


def float_to_u16fp(val: float) -> int:
    """Convert float in [0.0, 1.0] to unsigned 16-bit fixed-point (binary.h)."""
    clamped = max(0.0, min(1.0, float(val)))
    u = int(clamped * 65536.0)
    return 0xFFFF if u >= 0xFFFF else u


def float_to_i16fp(val: float) -> int:
    """Convert float in [-1.0, 1.0] to signed 16-bit fixed-point (binary.h)."""
    clamped = max(-1.0, min(1.0, float(val)))
    i = int(clamped * 32768.0)
    if i >= 0x7FFF:
        return 0x7FFF
    if i < -0x8000:
        return -0x8000
    return i


def _truncate_utf8(text: str, max_bytes: int) -> bytes:
    """Truncate text cleanly at UTF-8 codepoint boundary within max_bytes."""
    raw = text.encode("utf-8", errors="ignore")
    if len(raw) <= max_bytes:
        return raw
    cut = max_bytes
    # Step back past UTF-8 continuation bytes (10xxxxxx)
    while cut > 0 and (raw[cut] & 0xC0) == 0x80:
        cut -= 1
    return raw[:cut]


def serialize_inject_keycode(
    action: int,
    keycode: int,
    repeat: int = 0,
    metastate: int = 0,
) -> bytes:
    return struct.pack(">BBIII", MSG_INJECT_KEYCODE, action & 0xFF, keycode, repeat, metastate)


def serialize_inject_text(text: str) -> bytes:
    payload = _truncate_utf8(text, INJECT_TEXT_MAX_LENGTH)
    return struct.pack(">BI", MSG_INJECT_TEXT, len(payload)) + payload


def serialize_inject_touch(
    action: int,
    pointer_id: int,
    x: int,
    y: int,
    width: int,
    height: int,
    pressure: float = 1.0,
    action_button: int = 0,
    buttons: int = 0,
) -> bytes:
    px = max(0, min(int(width) - 1, int(x))) if width > 0 else int(x)
    py = max(0, min(int(height) - 1, int(y))) if height > 0 else int(y)
    return struct.pack(
        ">BBQiiHHHII",
        MSG_INJECT_TOUCH_EVENT,
        action & 0xFF,
        pointer_id & 0xFFFFFFFFFFFFFFFF,
        px,
        py,
        int(width) & 0xFFFF,
        int(height) & 0xFFFF,
        float_to_u16fp(pressure),
        action_button & 0xFFFFFFFF,
        buttons & 0xFFFFFFFF,
    )


def serialize_inject_scroll(
    x: int,
    y: int,
    width: int,
    height: int,
    hscroll: float,
    vscroll: float,
    buttons: int = 0,
) -> bytes:
    h_fp = float_to_i16fp(max(-1.0, min(1.0, hscroll / 16.0)))
    v_fp = float_to_i16fp(max(-1.0, min(1.0, vscroll / 16.0)))
    return struct.pack(
        ">BiiHHhhI",
        MSG_INJECT_SCROLL_EVENT,
        int(x),
        int(y),
        int(width) & 0xFFFF,
        int(height) & 0xFFFF,
        h_fp,
        v_fp,
        buttons & 0xFFFFFFFF,
    )


def serialize_back_or_screen_on(action: int = AKEY_EVENT_ACTION_DOWN) -> bytes:
    return struct.pack(">BB", MSG_BACK_OR_SCREEN_ON, action & 0xFF)


def serialize_simple(msg_type: int) -> bytes:
    return struct.pack(">B", msg_type & 0xFF)


def serialize_get_clipboard(copy_key: int = 0) -> bytes:
    return struct.pack(">BB", MSG_GET_CLIPBOARD, copy_key & 0xFF)


def serialize_set_clipboard(sequence: int, text: str, paste: bool = True) -> bytes:
    payload = _truncate_utf8(text, CLIPBOARD_TEXT_MAX_LENGTH)
    return struct.pack(">BQBI", MSG_SET_CLIPBOARD, sequence, 1 if paste else 0, len(payload)) + payload


def serialize_set_display_power(on: bool) -> bytes:
    return struct.pack(">BB", MSG_SET_DISPLAY_POWER, 1 if on else 0)


def serialize_uhid_create(
    hid_id: int = SC_HID_KEYBOARD_ID,
    vendor_id: int = 0,
    product_id: int = 0,
    name: str = "DroidDeck Keyboard",
    report_desc: bytes = SC_HID_KEYBOARD_REPORT_DESC,
) -> bytes:
    name_bytes = _truncate_utf8(name, 127)
    header = struct.pack(">BHHHB", MSG_UHID_CREATE, hid_id, vendor_id, product_id, len(name_bytes))
    desc_part = struct.pack(">H", len(report_desc)) + report_desc
    return header + name_bytes + desc_part


def serialize_uhid_input(hid_id: int, data: bytes) -> bytes:
    return struct.pack(">BHH", MSG_UHID_INPUT, hid_id, len(data)) + data


def serialize_uhid_destroy(hid_id: int = SC_HID_KEYBOARD_ID) -> bytes:
    return struct.pack(">BH", MSG_UHID_DESTROY, hid_id)


class UHIDKeyboardTracker:
    """Maintains pressed USB HID key state and builds 8-byte HID input reports."""

    def __init__(self, hid_id: int = SC_HID_KEYBOARD_ID) -> None:
        self.hid_id = hid_id
        self.modifiers_mask: int = 0
        self.pressed_scancodes: list[int] = []

    def process_key(self, key_name: str, pressed: bool) -> bytes | None:
        """Update key state and return serialized UHID_INPUT bytes, or None if unsupported."""
        changed = False
        if key_name in MODIFIER_KEY_TO_HID_BIT:
            bit = MODIFIER_KEY_TO_HID_BIT[key_name]
            new_mask = (self.modifiers_mask | bit) if pressed else (self.modifiers_mask & ~bit)
            if new_mask != self.modifiers_mask:
                self.modifiers_mask = new_mask
                changed = True
        elif key_name in KEY_NAME_TO_HID:
            scancode = KEY_NAME_TO_HID[key_name]
            if scancode < SC_HID_KEYBOARD_KEYS:
                if pressed and scancode not in self.pressed_scancodes:
                    self.pressed_scancodes.append(scancode)
                    changed = True
                elif not pressed and scancode in self.pressed_scancodes:
                    self.pressed_scancodes.remove(scancode)
                    changed = True

        if not changed:
            return None
        return self.build_report_msg()

    def reset_all(self) -> bytes:
        """Release all active modifiers and keys cleanly (prevents stuck keys)."""
        self.modifiers_mask = 0
        self.pressed_scancodes.clear()
        return self.build_report_msg()

    def build_report_msg(self) -> bytes:
        """Build 8-byte HID report: [mod, 0x00, k0..k5] wrapped in UHID_INPUT."""
        if len(self.pressed_scancodes) > SC_HID_KEYBOARD_MAX_KEYS:
            keys = bytes([SC_HID_ERROR_ROLL_OVER] * SC_HID_KEYBOARD_MAX_KEYS)
        else:
            padded = self.pressed_scancodes + [0] * (SC_HID_KEYBOARD_MAX_KEYS - len(self.pressed_scancodes))
            keys = bytes(padded[:SC_HID_KEYBOARD_MAX_KEYS])
        report = bytes([self.modifiers_mask & 0xFF, 0x00]) + keys
        return serialize_uhid_input(self.hid_id, report)


@dataclass
class DeviceMessage:
    """Decoded asynchronous message received from scrcpy-server over control socket."""

    msg_type: int
    clipboard_text: str | None = None
    ack_sequence: int | None = None
    uhid_id: int | None = None
    uhid_data: bytes | None = None


class DeviceMessageDecoder:
    """Incremental stream parser matching scrcpy device_msg.c."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[DeviceMessage]:
        self._buf.extend(chunk)
        messages: list[DeviceMessage] = []
        while self._buf:
            msg_type = self._buf[0]
            if msg_type == DEVICE_MSG_CLIPBOARD:
                if len(self._buf) < 5:
                    break
                text_len = struct.unpack_from(">I", self._buf, 1)[0]
                if len(self._buf) < 5 + text_len:
                    break
                text = bytes(self._buf[5 : 5 + text_len]).decode("utf-8", errors="replace")
                del self._buf[: 5 + text_len]
                messages.append(DeviceMessage(msg_type=msg_type, clipboard_text=text))
            elif msg_type == DEVICE_MSG_ACK_CLIPBOARD:
                if len(self._buf) < 9:
                    break
                seq = struct.unpack_from(">Q", self._buf, 1)[0]
                del self._buf[:9]
                messages.append(DeviceMessage(msg_type=msg_type, ack_sequence=seq))
            elif msg_type == DEVICE_MSG_UHID_OUTPUT:
                if len(self._buf) < 5:
                    break
                hid_id, size = struct.unpack_from(">HH", self._buf, 1)
                if len(self._buf) < 5 + size:
                    break
                data = bytes(self._buf[5 : 5 + size])
                del self._buf[: 5 + size]
                messages.append(DeviceMessage(msg_type=msg_type, uhid_id=hid_id, uhid_data=data))
            else:
                # Unknown frame byte; clear buffer to avoid infinite loop
                self._buf.clear()
                break
        return messages
