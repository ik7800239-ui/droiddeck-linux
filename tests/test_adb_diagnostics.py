"""Unit tests for ADB device parsing, OEM readiness gating, PCM scaling, and PyQt5 purity."""
from __future__ import annotations

import array
import unittest
from pathlib import Path

from core.adb_manager import (
    ReadinessReport,
    evaluate_readiness,
    get_brand_guidance,
    parse_adb_devices,
)
from core.audio_engine import scale_pcm_s16le

APP_ROOT = Path(__file__).resolve().parent.parent


class AdbDiagnosticsTests(unittest.TestCase):
    def test_parse_adb_devices_usb_and_wifi(self) -> None:
        raw = (
            "List of devices attached\n"
            "abc12345       device usb:1-2 product:redfin model:Pixel_5 device:redfin\n"
            "192.168.1.25:5555      unauthorized transport_id:4\n"
        )
        devs = parse_adb_devices(raw)
        self.assertEqual(len(devs), 2)
        self.assertEqual((devs[0].serial, devs[0].transport, devs[0].model), ("abc12345", "usb", "Pixel 5"))
        self.assertEqual((devs[1].serial, devs[1].transport, devs[1].state), ("192.168.1.25:5555", "wifi", "unauthorized"))

    def test_xiaomi_security_guidance_and_readiness_gate(self) -> None:
        g = get_brand_guidance("Xiaomi", "Redmi")
        self.assertTrue(g.needs_security_toggle)
        self.assertIn("Security settings", g.security_toggle_name)

        rep = ReadinessReport(
            adb_ok=True,
            server_ok=True,
            pyav_ok=False,
            ffmpeg_ok=True,  # System ffmpeg fallback works without PyAV
            audio_backend_ok=True,
            device_state="device",
            manufacturer="Xiaomi",
            sdk_int=34,
            android_version="14",
            uhid_ok=False,
            inject_events_ok=False,
        )
        evaluate_readiness(rep)
        self.assertFalse(rep.can_launch)
        self.assertTrue(any("Security settings" in b for b in rep.blockers))

        rep.uhid_ok = True
        evaluate_readiness(rep)
        self.assertTrue(rep.can_launch)
        self.assertTrue(rep.keyboard_ready)
        self.assertTrue(len(rep.warnings) >= 1)

    def test_android_10_audio_warning_does_not_block_video(self) -> None:
        rep = ReadinessReport(
            adb_ok=True,
            server_ok=True,
            pyav_ok=True,
            audio_backend_ok=True,
            device_state="device",
            manufacturer="Samsung",
            sdk_int=29,
            android_version="10",
            uhid_ok=True,
            inject_events_ok=True,
        )
        evaluate_readiness(rep)
        self.assertTrue(rep.can_launch)
        self.assertFalse(rep.audio_supported)
        self.assertTrue(any("Android 11+" in w for w in rep.warnings))

    def test_pcm_scaling_and_clipping(self) -> None:
        raw = array.array("h", [1000, -1000, 30000, -30000]).tobytes()
        scaled = scale_pcm_s16le(raw, 1.5)
        out = array.array("h")
        out.frombytes(scaled)
        self.assertEqual(list(out), [1500, -1500, 32767, -32768])

        muted = scale_pcm_s16le(raw, 0.0)
        self.assertEqual(muted, b"\x00" * len(raw))

    def test_no_pyqt6_remnants_in_app_sources(self) -> None:
        forbidden = [
            "PyQt6",
            ".position()",
            "Qt.AlignmentFlag",
            "Qt.WidgetAttribute",
            "Qt.FocusPolicy",
            "Qt.MouseButton",
            "Qt.KeyboardModifier",
            "Qt.CursorShape",
            "Qt.Orientation",
            "Qt.PenStyle",
            "Qt.Key.",
            "QEvent.Type",
            "QImage.Format.",
            "QFont.Weight",
            "QPainter.RenderHint",
            "QAudioSink",
            "QMediaDevices",
        ]
        py_files = [APP_ROOT / "main.py", *(APP_ROOT / "core").glob("*.py"), *(APP_ROOT / "ui").glob("*.py")]
        for path in py_files:
            text = path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, text, f"Found Qt6-only token {token!r} in {path.name}")


if __name__ == "__main__":
    unittest.main()
