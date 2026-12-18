"""Localhost TCP integration test verifying scrcpy v5.0.1 socket handshake and control I/O."""
from __future__ import annotations

import socket
import struct
import threading
import unittest

from core.control_protocol import (
    AMOTION_EVENT_ACTION_DOWN,
    DEVICE_MSG_CLIPBOARD,
    MSG_INJECT_TOUCH_EVENT,
    MSG_UHID_CREATE,
    MSG_UHID_INPUT,
    DeviceMessageDecoder,
    UHIDKeyboardTracker,
    serialize_inject_touch,
    serialize_uhid_create,
)
from core.scrcpy_engine import recv_exact


class ScrcpyHandshakeTests(unittest.TestCase):
    def test_video_and_control_socket_handshake_and_uhid_flow(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        port = srv.getsockname()[1]

        pkt_create = serialize_uhid_create(1)
        tracker = UHIDKeyboardTracker(1)
        pkt_key = tracker.process_key("W", True)
        assert pkt_key is not None
        pkt_touch = serialize_inject_touch(AMOTION_EVENT_ACTION_DOWN, 1001, 500, 900, 1080, 2400)
        expected_total = len(pkt_create) + len(pkt_key) + len(pkt_touch)

        received_ctrl = bytearray()
        done = threading.Event()

        def mock_server() -> None:
            v_conn, _ = srv.accept()
            v_conn.sendall(b"\x00")
            v_conn.sendall(b"Redmi Note 13 Pro".ljust(64, b"\x00"))

            c_conn, _ = srv.accept()
            while len(received_ctrl) < expected_total:
                chunk = c_conn.recv(4096)
                if not chunk:
                    break
                received_ctrl.extend(chunk)
            msg = b"TestClip"
            c_conn.sendall(struct.pack(">BI", DEVICE_MSG_CLIPBOARD, len(msg)) + msg)
            done.wait(timeout=2.0)
            v_conn.close()
            c_conn.close()

        t = threading.Thread(target=mock_server, daemon=True)
        t.start()

        vsock = None
        csock = None
        try:
            vsock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
            self.assertEqual(recv_exact(vsock, 1), b"\x00")
            meta = recv_exact(vsock, 64)
            assert meta is not None
            self.assertEqual(meta.split(b"\x00", 1)[0].decode(), "Redmi Note 13 Pro")

            csock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
            csock.sendall(pkt_create)
            csock.sendall(pkt_key)
            csock.sendall(pkt_touch)

            dec = DeviceMessageDecoder()
            msgs = dec.feed(csock.recv(1024))
            self.assertEqual(len(msgs), 1)
            self.assertEqual(msgs[0].clipboard_text, "TestClip")

            # Verify exact packet sequence at their real offsets
            self.assertEqual(received_ctrl[0], MSG_UHID_CREATE)
            self.assertEqual(received_ctrl[len(pkt_create)], MSG_UHID_INPUT)
            self.assertEqual(received_ctrl[len(pkt_create) + len(pkt_key)], MSG_INJECT_TOUCH_EVENT)
            self.assertEqual(bytes(received_ctrl), pkt_create + pkt_key + pkt_touch)
        finally:
            done.set()
            if vsock is not None:
                vsock.close()
            if csock is not None:
                csock.close()
            srv.close()
            t.join(timeout=2.0)


if __name__ == "__main__":
    unittest.main()
