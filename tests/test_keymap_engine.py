"""Unit tests for KeymapEngine multi-touch WASD, Aim lock, Swipe, and JSON persistence."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.control_protocol import (
    AMOTION_EVENT_ACTION_DOWN,
    AMOTION_EVENT_ACTION_MOVE,
    AMOTION_EVENT_ACTION_UP,
)
from core.keymap_engine import POINTER_BASE_AIM, POINTER_BASE_DPAD, KeymapEngine


class KeymapEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.engine = KeymapEngine(profiles_dir=Path(self.tmpdir.name))
        self.engine.set_video_size(2400, 1080)
        self.engine.set_active_profile("Free Fire / Battle Royale")
        self.events: list[tuple[int, int, int, int, float]] = []

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _send(self, action: int, ptr: int, x: int, y: int, pressure: float) -> None:
        self.events.append((action, ptr, x, y, pressure))

    def test_wasd_diagonal_and_release(self) -> None:
        self.assertTrue(self.engine.handle_key("W", True, self._send))
        self.assertEqual(self.events[0][0], AMOTION_EVENT_ACTION_DOWN)
        self.assertEqual(self.events[0][1], POINTER_BASE_DPAD)
        self.assertEqual(self.events[1][0], AMOTION_EVENT_ACTION_MOVE)

        self.events.clear()
        self.engine.handle_key("D", True, self._send)
        dx, dy = self.engine.dpad_vector
        self.assertAlmostEqual(dx, 2 ** -0.5, places=3)
        self.assertAlmostEqual(dy, -(2 ** -0.5), places=3)

        # Release W while D still held -> stays down moving right
        self.events.clear()
        self.engine.handle_key("W", False, self._send)
        self.assertEqual(self.events[0][0], AMOTION_EVENT_ACTION_MOVE)
        self.assertAlmostEqual(self.engine.dpad_vector[0], 1.0, places=3)

        # Release D -> ACTION_UP
        self.events.clear()
        self.engine.handle_key("D", False, self._send)
        self.assertEqual(self.events[-1][0], AMOTION_EVENT_ACTION_UP)

    def test_multi_touch_simultaneous_dpad_and_taps(self) -> None:
        self.engine.handle_key("W", True, self._send)
        self.engine.handle_key("Space", True, self._send)
        self.engine.handle_key("MouseLeft", True, self._send)

        down_ptrs = {e[1] for e in self.events if e[0] == AMOTION_EVENT_ACTION_DOWN}
        self.assertEqual(len(down_ptrs), 3)  # Dpad + Space + Fire all distinct finger IDs

        self.events.clear()
        self.engine.release_all(self._send)
        up_ptrs = {e[1] for e in self.events if e[0] == AMOTION_EVENT_ACTION_UP}
        self.assertEqual(up_ptrs, down_ptrs)

    def test_aim_lock_and_edge_recenter(self) -> None:
        self.assertTrue(self.engine.handle_key("Grave", True, self._send))
        self.assertTrue(self.engine.aim_engaged)

        # Large rightward mouse delta should hit edge recenter (UP then DOWN at center)
        self.events.clear()
        for _ in range(10):
            self.engine.handle_aim_delta(180, 0, 1200, 540, self._send)

        actions = [e[0] for e in self.events if e[1] == POINTER_BASE_AIM]
        self.assertIn(AMOTION_EVENT_ACTION_DOWN, actions)
        self.assertIn(AMOTION_EVENT_ACTION_MOVE, actions)
        self.assertIn(AMOTION_EVENT_ACTION_UP, actions)

        # Unlocking Aim while MouseLeft is held must emit ACTION_UP for MouseLeft
        self.engine.handle_key("MouseLeft", True, self._send)
        self.events.clear()
        self.engine.toggle_aim_lock(self._send, force=False)
        self.assertFalse(self.engine.aim_engaged)
        self.assertTrue(any(e[0] == AMOTION_EVENT_ACTION_UP and e[1] != POINTER_BASE_AIM for e in self.events))

    def test_profile_save_and_reload(self) -> None:
        prof = self.engine.active_profile
        prof.name = "My FreeFire Custom"
        self.engine.save_profile(prof)

        reloaded = KeymapEngine(profiles_dir=Path(self.tmpdir.name))
        self.assertIn("My FreeFire Custom", reloaded.list_profile_names())


if __name__ == "__main__":
    unittest.main()
