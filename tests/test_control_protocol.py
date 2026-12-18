"""Unit tests for scrcpy v5.0.1 binary control protocol and UHID keyboard tracker."""
from __future__ import annotations

import struct
import unittest

from core.control_protocol import (
    AMOTION_EVENT_ACTION_DOWN,
    AMOTION_EVENT_ACTION_UP,
    DEVICE_MSG_ACK_CLIPBOARD,
    DEVICE_MSG_CLIPBOARD,
    DEVICE_MSG_UHID_OUTPUT,
    MSG_INJECT_KEYCODE,
    MSG_INJECT_TOUCH_EVENT,
    MSG_UHID_CREATE,
    MSG_UHID_INPUT,
    SC_HID_ERROR_ROLL_OVER,
    SC_HID_KEYBOARD_REPORT_DESC,
    DeviceMessageDecoder,
    UHIDKeyboardTracker,
    float_to_u16fp,
    serialize_inject_keycode,
    serialize_inject_text,
    serialize_inject_touch,
    serialize_set_clipboard,
    serialize_uhid_create,
)


class ControlProtocolTests(unittest.TestCase):
    def test_inject_touch_exact_32_bytes(self) -> None:
        pkt = serialize_inject_touch(
            action=AMOTION_EVENT_ACTION_DOWN,
            pointer_id=1001,
            x=540,
            y=1200,
            width=1080,
            height=2400,
            pressure=1.0,
            action_button=1,
            buttons=1,
        )
        self.assertEqual(len(pkt), 32)
        mtype, action, ptr, x, y, w, h, press, abtn, btns = struct.unpack(">BBQiiHHHII", pkt)
        self.assertEqual(mtype, MSG_INJECT_TOUCH_EVENT)
        self.assertEqual(action, AMOTION_EVENT_ACTION_DOWN)
        self.assertEqual(ptr, 1001)
        self.assertEqual((x, y, w, h), (540, 1200, 1080, 2400))
        self.assertEqual(press, 0xFFFF)
        self.assertEqual((abtn, btns), (1, 1))

    def test_inject_keycode_exact_14_bytes(self) -> None:
        pkt = serialize_inject_keycode(action=0, keycode=29, repeat=0, metastate=0x1000)
        self.assertEqual(len(pkt), 14)
        mtype, act, kc, rep, meta = struct.unpack(">BBIII", pkt)
        self.assertEqual((mtype, act, kc, rep, meta), (MSG_INJECT_KEYCODE, 0, 29, 0, 0x1000))

    def test_uhid_create_contains_hid_descriptor(self) -> None:
        pkt = serialize_uhid_create(hid_id=1, name="DroidDeck")
        self.assertEqual(pkt[0], MSG_UHID_CREATE)
        hid_id, vid, pid, name_len = struct.unpack_from(">HHHB", pkt, 1)
        self.assertEqual((hid_id, vid, pid, name_len), (1, 0, 0, len(b"DroidDeck")))
        desc_len = struct.unpack_from(">H", pkt, 8 + name_len)[0]
        self.assertEqual(desc_len, len(SC_HID_KEYBOARD_REPORT_DESC))
        self.assertEqual(pkt[10 + name_len :], SC_HID_KEYBOARD_REPORT_DESC)

    def test_uhid_keyboard_multi_key_and_rollover(self) -> None:
        kb = UHIDKeyboardTracker(hid_id=1)
        pkt_w = kb.process_key("W", True)
        self.assertIsNotNone(pkt_w)
        assert pkt_w is not None
        self.assertEqual(pkt_w[0], MSG_UHID_INPUT)
        hid_id, sz = struct.unpack_from(">HH", pkt_w, 1)
        self.assertEqual((hid_id, sz), (1, 8))
        report = pkt_w[5:]
        self.assertEqual(report[0], 0)
        self.assertEqual(report[2], 0x1A)  # USB HID 'W' = 0x1A

        # Hold LShift + A simultaneously
        kb.process_key("LShift", True)
        pkt_a = kb.process_key("A", True)
        assert pkt_a is not None
        rep2 = pkt_a[5:]
        self.assertEqual(rep2[0], 0x02)  # LShift bit
        self.assertEqual(list(rep2[2:4]), [0x1A, 0x04])

        # Exceeding 6 keys triggers phantom rollover (0x01 * 6)
        for k in ("S", "D", "F", "G", "H"):
            pkt = kb.process_key(k, True)
        assert pkt is not None
        self.assertEqual(pkt[7:], bytes([SC_HID_ERROR_ROLL_OVER] * 6))

        # Reset clears everything cleanly
        clr = kb.reset_all()
        self.assertEqual(clr[5:], b"\x00" * 8)

    def test_utf8_truncation_safety(self) -> None:
        # 100 multi-byte Hindi / emoji characters (>300 bytes) must truncate cleanly
        pkt = serialize_inject_text("अ" * 120)
        text_len = struct.unpack_from(">I", pkt, 1)[0]
        self.assertLessEqual(text_len, 300)
        decoded = pkt[5 : 5 + text_len].decode("utf-8")
        self.assertTrue(decoded.startswith("अ"))

    def test_device_message_decoder_split_chunks(self) -> None:
        dec = DeviceMessageDecoder()
        clip = "नमस्ते DroidDeck".encode("utf-8")
        frame1 = struct.pack(">BI", DEVICE_MSG_CLIPBOARD, len(clip)) + clip
        frame2 = struct.pack(">BQ", DEVICE_MSG_ACK_CLIPBOARD, 42)
        frame3 = struct.pack(">BHH", DEVICE_MSG_UHID_OUTPUT, 1, 1) + b"\x02"
        stream = frame1 + frame2 + frame3

        # Feed 3 bytes at a time to simulate TCP fragmentation
        out = []
        for i in range(0, len(stream), 3):
            out.extend(dec.feed(stream[i : i + 3]))

        self.assertEqual(len(out), 3)
        self.assertEqual(out[0].clipboard_text, "नमस्ते DroidDeck")
        self.assertEqual(out[1].ack_sequence, 42)
        self.assertEqual((out[2].uhid_id, out[2].uhid_data), (1, b"\x02"))
        self.assertEqual(float_to_u16fp(1.0), 0xFFFF)
        self.assertEqual(float_to_u16fp(0.0), 0)

    def test_clipboard_packet_header(self) -> None:
        pkt = serialize_set_clipboard(9, "hello", paste=True)
        mtype, seq, paste, tlen = struct.unpack_from(">BQBI", pkt, 0)
        self.assertEqual((mtype, seq, paste, tlen), (9, 9, 1, 5))


if __name__ == "__main__":
    unittest.main()
