"""Transparent multi-touch game keymapping engine for DroidDeck."""
from __future__ import annotations

import copy
import json
import math
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.config import PROFILES_DIR
from core.control_protocol import (
    AMOTION_EVENT_ACTION_DOWN,
    AMOTION_EVENT_ACTION_MOVE,
    AMOTION_EVENT_ACTION_UP,
)
from core.keycodes import canonicalize_key_name

POINTER_BASE_DPAD = 1001
POINTER_BASE_AIM = 1002
POINTER_BASE_TAP = 2000
POINTER_BASE_SWIPE = 3000


@dataclass
class KeymapNode:
    """Single keymapping node stored in normalized (0..1) screen coordinates."""

    id: str
    kind: str  # dpad | aim | tap | swipe | double_tap
    nx: float
    ny: float
    key: str = ""
    label: str = ""
    # dpad options
    up: str = "W"
    left: str = "A"
    down: str = "S"
    right: str = "D"
    radius: float = 0.11
    # aim options
    sensitivity: float = 1.0
    # swipe options
    nx2: float = 0.5
    ny2: float = 0.3
    duration_ms: int = 90

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "kind": self.kind,
            "nx": round(self.nx, 4),
            "ny": round(self.ny, 4),
            "key": self.key,
            "label": self.label,
        }
        if self.kind == "dpad":
            d.update({
                "up": self.up,
                "left": self.left,
                "down": self.down,
                "right": self.right,
                "radius": round(self.radius, 4),
            })
        elif self.kind == "aim":
            d["sensitivity"] = round(self.sensitivity, 2)
        elif self.kind == "swipe":
            d.update({
                "nx2": round(self.nx2, 4),
                "ny2": round(self.ny2, 4),
                "duration_ms": int(self.duration_ms),
            })
        return d

    @classmethod
    def from_dict(cls, raw: dict) -> KeymapNode:
        return cls(
            id=str(raw.get("id", f"n_{int(time.time()*1000)}")),
            kind=str(raw.get("kind", "tap")),
            nx=float(raw.get("nx", 0.5)),
            ny=float(raw.get("ny", 0.5)),
            key=canonicalize_key_name(str(raw.get("key", ""))),
            label=str(raw.get("label", "")),
            up=canonicalize_key_name(str(raw.get("up", "W"))),
            left=canonicalize_key_name(str(raw.get("left", "A"))),
            down=canonicalize_key_name(str(raw.get("down", "S"))),
            right=canonicalize_key_name(str(raw.get("right", "D"))),
            radius=float(raw.get("radius", 0.11)),
            sensitivity=float(raw.get("sensitivity", 1.0)),
            nx2=float(raw.get("nx2", 0.5)),
            ny2=float(raw.get("ny2", 0.3)),
            duration_ms=int(raw.get("duration_ms", 90)),
        )


@dataclass
class KeymapProfile:
    name: str
    description: str
    nodes: list[KeymapNode] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "nodes": [n.to_dict() for n in self.nodes],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> KeymapProfile:
        return cls(
            name=str(raw.get("name", "Custom")),
            description=str(raw.get("description", "")),
            nodes=[KeymapNode.from_dict(n) for n in raw.get("nodes", [])],
        )


BUILTIN_PROFILES: dict[str, dict] = {
    "Free Fire / Battle Royale": {
        "name": "Free Fire / Battle Royale",
        "description": "WASD joystick, ~ / Alt aim-lock, LMB fire, RMB scope, Space jump, C crouch, Z prone, R reload, F loot",
        "nodes": [
            {"id": "dpad1", "kind": "dpad", "nx": 0.17, "ny": 0.68, "radius": 0.11, "up": "W", "left": "A", "down": "S", "right": "D", "label": "Move"},
            {"id": "aim1", "kind": "aim", "nx": 0.65, "ny": 0.45, "key": "Grave", "sensitivity": 1.1, "label": "Aim Lock (~)"},
            {"id": "fire", "kind": "tap", "nx": 0.87, "ny": 0.68, "key": "MouseLeft", "label": "Fire"},
            {"id": "scope", "kind": "tap", "nx": 0.92, "ny": 0.42, "key": "MouseRight", "label": "Scope"},
            {"id": "jump", "kind": "tap", "nx": 0.93, "ny": 0.56, "key": "Space", "label": "Jump"},
            {"id": "crouch", "kind": "tap", "nx": 0.93, "ny": 0.83, "key": "C", "label": "Crouch"},
            {"id": "prone", "kind": "tap", "nx": 0.85, "ny": 0.88, "key": "Z", "label": "Prone"},
            {"id": "reload", "kind": "tap", "nx": 0.77, "ny": 0.14, "key": "R", "label": "Reload"},
            {"id": "loot", "kind": "tap", "nx": 0.66, "ny": 0.66, "key": "F", "label": "Loot"},
            {"id": "bag", "kind": "tap", "nx": 0.08, "ny": 0.54, "key": "Tab", "label": "Bag"},
            {"id": "med", "kind": "tap", "nx": 0.08, "ny": 0.68, "key": "E", "label": "Medkit"},
            {"id": "map", "kind": "tap", "nx": 0.11, "ny": 0.16, "key": "M", "label": "Map"},
            {"id": "w1", "kind": "tap", "nx": 0.80, "ny": 0.16, "key": "1", "label": "Gun 1"},
            {"id": "w2", "kind": "tap", "nx": 0.88, "ny": 0.16, "key": "2", "label": "Gun 2"},
            {"id": "w3", "kind": "tap", "nx": 0.95, "ny": 0.16, "key": "3", "label": "Melee"},
            {"id": "sprint", "kind": "tap", "nx": 0.17, "ny": 0.36, "key": "LShift", "label": "Sprint"},
        ],
    },
    "BGMI / PUBG Mobile": {
        "name": "BGMI / PUBG Mobile",
        "description": "WASD joystick, ~ / Alt aim-lock, Q/E peek, Space jump, C crouch, Z prone, R reload, F pick",
        "nodes": [
            {"id": "dpad1", "kind": "dpad", "nx": 0.17, "ny": 0.69, "radius": 0.11, "up": "W", "left": "A", "down": "S", "right": "D", "label": "Move"},
            {"id": "aim1", "kind": "aim", "nx": 0.66, "ny": 0.45, "key": "Grave", "sensitivity": 1.0, "label": "Aim Lock (~)"},
            {"id": "fire", "kind": "tap", "nx": 0.86, "ny": 0.72, "key": "MouseLeft", "label": "Fire"},
            {"id": "scope", "kind": "tap", "nx": 0.94, "ny": 0.52, "key": "MouseRight", "label": "ADS"},
            {"id": "jump", "kind": "tap", "nx": 0.94, "ny": 0.68, "key": "Space", "label": "Jump"},
            {"id": "crouch", "kind": "tap", "nx": 0.88, "ny": 0.86, "key": "C", "label": "Crouch"},
            {"id": "prone", "kind": "tap", "nx": 0.95, "ny": 0.86, "key": "Z", "label": "Prone"},
            {"id": "peek_l", "kind": "tap", "nx": 0.14, "ny": 0.36, "key": "Q", "label": "Peek L"},
            {"id": "peek_r", "kind": "tap", "nx": 0.21, "ny": 0.36, "key": "E", "label": "Peek R"},
            {"id": "reload", "kind": "tap", "nx": 0.78, "ny": 0.88, "key": "R", "label": "Reload"},
            {"id": "pick", "kind": "tap", "nx": 0.64, "ny": 0.62, "key": "F", "label": "Pick"},
            {"id": "bag", "kind": "tap", "nx": 0.08, "ny": 0.86, "key": "Tab", "label": "Bag"},
        ],
    },
    "Subway Surfers (Portrait)": {
        "name": "Subway Surfers (Portrait)",
        "description": "WASD / Arrow swipe gestures + Space double-tap for Hoverboard",
        "nodes": [
            {"id": "sw_up", "kind": "swipe", "nx": 0.50, "ny": 0.65, "nx2": 0.50, "ny2": 0.35, "duration_ms": 80, "key": "W", "label": "Jump"},
            {"id": "sw_dn", "kind": "swipe", "nx": 0.50, "ny": 0.45, "nx2": 0.50, "ny2": 0.78, "duration_ms": 80, "key": "S", "label": "Roll"},
            {"id": "sw_lt", "kind": "swipe", "nx": 0.68, "ny": 0.58, "nx2": 0.26, "ny2": 0.58, "duration_ms": 75, "key": "A", "label": "Left"},
            {"id": "sw_rt", "kind": "swipe", "nx": 0.32, "ny": 0.58, "nx2": 0.74, "ny2": 0.58, "duration_ms": 75, "key": "D", "label": "Right"},
            {"id": "board", "kind": "double_tap", "nx": 0.50, "ny": 0.55, "key": "Space", "label": "Board"},
        ],
    },
    "Hill Climb Racing": {
        "name": "Hill Climb Racing",
        "description": "Hold D for Gas pedal, Hold A for Brake pedal",
        "nodes": [
            {"id": "brake", "kind": "tap", "nx": 0.13, "ny": 0.81, "key": "A", "label": "Brake"},
            {"id": "gas", "kind": "tap", "nx": 0.87, "ny": 0.81, "key": "D", "label": "Gas"},
        ],
    },
    "MOBA / Action": {
        "name": "MOBA / Action",
        "description": "WASD analog stick + J/K/L/Space skill taps",
        "nodes": [
            {"id": "dpad1", "kind": "dpad", "nx": 0.18, "ny": 0.72, "radius": 0.11, "up": "W", "left": "A", "down": "S", "right": "D", "label": "Move"},
            {"id": "atk", "kind": "tap", "nx": 0.88, "ny": 0.78, "key": "Space", "label": "Attack"},
            {"id": "s1", "kind": "tap", "nx": 0.75, "ny": 0.78, "key": "J", "label": "Skill 1"},
            {"id": "s2", "kind": "tap", "nx": 0.79, "ny": 0.61, "key": "K", "label": "Skill 2"},
            {"id": "s3", "kind": "tap", "nx": 0.90, "ny": 0.54, "key": "L", "label": "Ult"},
        ],
    },
    "Clean Custom": {
        "name": "Clean Custom",
        "description": "Empty canvas — click Edit Keys to place your own transparent buttons",
        "nodes": [],
    },
}


# Touch callback signature: (action, pointer_id, x, y, pressure)
TouchSender = Callable[[int, int, int, int, float], None]


class KeymapEngine:
    """Executes real-time multi-touch actions from keyboard/mouse events using active KeymapProfile."""

    def __init__(self, profiles_dir: Path | None = None) -> None:
        self.profiles_dir = profiles_dir or PROFILES_DIR
        self.profiles: dict[str, KeymapProfile] = {}
        self.active_profile_name: str = "Free Fire / Battle Royale"
        self._load_all_profiles()

        self._lock = threading.RLock()
        self.video_w: int = 1080
        self.video_h: int = 2400

        # Active state for multi-touch tracking & HUD rendering
        self.active_keys: set[str] = set()
        self._dpad_held_dirs: dict[str, set[str]] = {}  # node_id -> set of {"up","left","down","right"}
        self._dpad_active_pointer: dict[str, bool] = {}
        self.dpad_vector: tuple[float, float] = (0.0, 0.0)

        self._active_taps: dict[str, int] = {}  # key_name -> pointer_id

        self.aim_engaged: bool = False
        self._aim_cur_nx: float = 0.65
        self._aim_cur_ny: float = 0.45
        self._aim_down: bool = False

    def _load_all_profiles(self) -> None:
        self.profiles = {
            name: KeymapProfile.from_dict(copy.deepcopy(data))
            for name, data in BUILTIN_PROFILES.items()
        }
        if self.profiles_dir.is_dir():
            for path in sorted(self.profiles_dir.glob("*.json")):
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    prof = KeymapProfile.from_dict(raw)
                    self.profiles[prof.name] = prof
                except Exception:
                    continue

    def list_profile_names(self) -> list[str]:
        return list(self.profiles.keys())

    @property
    def active_profile(self) -> KeymapProfile:
        if self.active_profile_name not in self.profiles:
            self.active_profile_name = next(iter(self.profiles))
        return self.profiles[self.active_profile_name]

    def set_active_profile(self, name: str, send_touch: TouchSender | None = None) -> KeymapProfile:
        if send_touch:
            self.release_all(send_touch)
        if name in self.profiles:
            self.active_profile_name = name
        return self.active_profile

    def save_profile(self, profile: KeymapProfile) -> Path:
        self.profiles[profile.name] = profile
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in profile.name).strip().replace(" ", "_")
        dest = self.profiles_dir / f"{safe or 'custom'}.json"
        dest.write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")
        return dest

    def set_video_size(self, w: int, h: int) -> None:
        if w > 0 and h > 0:
            self.video_w = w
            self.video_h = h

    def _to_px(self, nx: float, ny: float) -> tuple[int, int]:
        x = max(0, min(self.video_w - 1, int(round(nx * self.video_w))))
        y = max(0, min(self.video_h - 1, int(round(ny * self.video_h))))
        return x, y

    def has_aim_node(self) -> KeymapNode | None:
        for n in self.active_profile.nodes:
            if n.kind == "aim":
                return n
        return None

    def toggle_aim_lock(self, send_touch: TouchSender, force: bool | None = None) -> bool:
        with self._lock:
            aim = self.has_aim_node()
            if aim is None:
                self.aim_engaged = False
                return False
            new_state = (not self.aim_engaged) if force is None else force
            if new_state == self.aim_engaged:
                return self.aim_engaged
            self.aim_engaged = new_state
            if not new_state:
                if self._aim_down:
                    px, py = self._to_px(self._aim_cur_nx, self._aim_cur_ny)
                    send_touch(AMOTION_EVENT_ACTION_UP, POINTER_BASE_AIM, px, py, 0.0)
                    self._aim_down = False
                for mbtn in ("MouseLeft", "MouseRight", "MouseMiddle"):
                    if mbtn in self._active_taps:
                        ptr_id = self._active_taps.pop(mbtn)
                        self.active_keys.discard(mbtn)
                        send_touch(AMOTION_EVENT_ACTION_UP, ptr_id, self.video_w // 2, self.video_h // 2, 0.0)
            elif new_state:
                self._aim_cur_nx = aim.nx
                self._aim_cur_ny = aim.ny
            return self.aim_engaged

    def handle_aim_delta(self, dx_px: float, dy_px: float, viewport_w: int, viewport_h: int, send_touch: TouchSender) -> None:
        """Translate relative desktop mouse delta into continuous touch camera panning with edge recenter."""
        with self._lock:
            aim = self.has_aim_node()
            if not self.aim_engaged or aim is None or viewport_w <= 0 or viewport_h <= 0:
                return
            if abs(dx_px) < 0.01 and abs(dy_px) < 0.01:
                return

            if not self._aim_down:
                self._aim_cur_nx = aim.nx
                self._aim_cur_ny = aim.ny
                px, py = self._to_px(self._aim_cur_nx, self._aim_cur_ny)
                send_touch(AMOTION_EVENT_ACTION_DOWN, POINTER_BASE_AIM, px, py, 1.0)
                self._aim_down = True

            scale_x = (dx_px / max(1, viewport_w)) * aim.sensitivity * 1.15
            scale_y = (dy_px / max(1, viewport_h)) * aim.sensitivity * 1.15
            self._aim_cur_nx += scale_x
            self._aim_cur_ny += scale_y

            # Auto-recenter when nearing touch boundary so 360-degree turning never hits a wall
            if not (0.10 <= self._aim_cur_nx <= 0.96 and 0.08 <= self._aim_cur_ny <= 0.92):
                px, py = self._to_px(max(0.05, min(0.98, self._aim_cur_nx)), max(0.05, min(0.95, self._aim_cur_ny)))
                send_touch(AMOTION_EVENT_ACTION_UP, POINTER_BASE_AIM, px, py, 0.0)
                self._aim_cur_nx = aim.nx
                self._aim_cur_ny = aim.ny
                cx, cy = self._to_px(self._aim_cur_nx, self._aim_cur_ny)
                send_touch(AMOTION_EVENT_ACTION_DOWN, POINTER_BASE_AIM, cx, cy, 1.0)
                return

            px, py = self._to_px(self._aim_cur_nx, self._aim_cur_ny)
            send_touch(AMOTION_EVENT_ACTION_MOVE, POINTER_BASE_AIM, px, py, 1.0)

    def handle_key(self, raw_key: str, pressed: bool, send_touch: TouchSender) -> bool:
        """Process a key press/release against active KeymapProfile. Returns True if consumed."""
        key = canonicalize_key_name(raw_key)
        if not key:
            return False

        with self._lock:
            if pressed:
                self.active_keys.add(key)
            else:
                self.active_keys.discard(key)

            consumed = False
            profile = self.active_profile

            for idx, node in enumerate(profile.nodes):
                if node.kind == "aim" and pressed and self._key_matches(key, node.key):
                    self.toggle_aim_lock(send_touch)
                    consumed = True

                elif node.kind == "dpad":
                    dir_name = None
                    if self._key_matches(key, node.up):
                        dir_name = "up"
                    elif self._key_matches(key, node.left):
                        dir_name = "left"
                    elif self._key_matches(key, node.down):
                        dir_name = "down"
                    elif self._key_matches(key, node.right):
                        dir_name = "right"
                    if dir_name is not None:
                        self._update_dpad(node, dir_name, pressed, send_touch)
                        consumed = True

                elif node.kind == "tap" and self._key_matches(key, node.key):
                    ptr_id = POINTER_BASE_TAP + idx
                    px, py = self._to_px(node.nx, node.ny)
                    if pressed and key not in self._active_taps:
                        self._active_taps[key] = ptr_id
                        send_touch(AMOTION_EVENT_ACTION_DOWN, ptr_id, px, py, 1.0)
                    elif not pressed and key in self._active_taps:
                        del self._active_taps[key]
                        send_touch(AMOTION_EVENT_ACTION_UP, ptr_id, px, py, 0.0)
                    consumed = True

                elif node.kind == "swipe" and pressed and self._key_matches(key, node.key):
                    ptr_id = POINTER_BASE_SWIPE + idx
                    self._launch_swipe_async(node, ptr_id, send_touch)
                    consumed = True

                elif node.kind == "double_tap" and pressed and self._key_matches(key, node.key):
                    ptr_id = POINTER_BASE_TAP + idx
                    self._launch_double_tap_async(node, ptr_id, send_touch)
                    consumed = True

            return consumed

    @staticmethod
    def _key_matches(actual: str, bound: str) -> bool:
        if not bound:
            return False
        if actual == bound:
            return True
        # Allow Shift/Ctrl/Alt left-right equivalence when convenient
        pairs = {
            ("LShift", "RShift"),
            ("LCtrl", "RCtrl"),
            ("LAlt", "RAlt"),
        }
        return (actual, bound) in pairs or (bound, actual) in pairs

    def _update_dpad(self, node: KeymapNode, direction: str, pressed: bool, send_touch: TouchSender) -> None:
        held = self._dpad_held_dirs.setdefault(node.id, set())
        if pressed:
            held.add(direction)
        else:
            held.discard(direction)

        dx = (1.0 if "right" in held else 0.0) - (1.0 if "left" in held else 0.0)
        dy = (1.0 if "down" in held else 0.0) - (1.0 if "up" in held else 0.0)
        mag = math.hypot(dx, dy)
        if mag > 0:
            dx /= mag
            dy /= mag

        self.dpad_vector = (dx, dy)
        was_down = self._dpad_active_pointer.get(node.id, False)

        # Preserve screen aspect ratio so joystick drag circle stays circular in pixels
        aspect = self.video_w / max(1, self.video_h)
        rx = node.radius
        ry = node.radius * aspect

        if mag > 0:
            tx_nx = node.nx + dx * rx
            ty_ny = node.ny + dy * ry
            tx, ty = self._to_px(tx_nx, ty_ny)
            if not was_down:
                cx, cy = self._to_px(node.nx, node.ny)
                send_touch(AMOTION_EVENT_ACTION_DOWN, POINTER_BASE_DPAD, cx, cy, 1.0)
                self._dpad_active_pointer[node.id] = True
            send_touch(AMOTION_EVENT_ACTION_MOVE, POINTER_BASE_DPAD, tx, ty, 1.0)
        elif was_down:
            cx, cy = self._to_px(node.nx, node.ny)
            send_touch(AMOTION_EVENT_ACTION_UP, POINTER_BASE_DPAD, cx, cy, 0.0)
            self._dpad_active_pointer[node.id] = False

    def _launch_swipe_async(self, node: KeymapNode, ptr_id: int, send_touch: TouchSender) -> None:
        x1, y1 = self._to_px(node.nx, node.ny)
        x2, y2 = self._to_px(node.nx2, node.ny2)
        steps = 6
        step_sleep = max(0.005, (node.duration_ms / 1000.0) / steps)

        def _worker() -> None:
            send_touch(AMOTION_EVENT_ACTION_DOWN, ptr_id, x1, y1, 1.0)
            for i in range(1, steps + 1):
                time.sleep(step_sleep)
                t = i / steps
                ix = int(x1 + (x2 - x1) * t)
                iy = int(y1 + (y2 - y1) * t)
                send_touch(AMOTION_EVENT_ACTION_MOVE, ptr_id, ix, iy, 1.0)
            send_touch(AMOTION_EVENT_ACTION_UP, ptr_id, x2, y2, 0.0)

        threading.Thread(target=_worker, daemon=True).start()

    def _launch_double_tap_async(self, node: KeymapNode, ptr_id: int, send_touch: TouchSender) -> None:
        px, py = self._to_px(node.nx, node.ny)

        def _worker() -> None:
            send_touch(AMOTION_EVENT_ACTION_DOWN, ptr_id, px, py, 1.0)
            time.sleep(0.025)
            send_touch(AMOTION_EVENT_ACTION_UP, ptr_id, px, py, 0.0)
            time.sleep(0.05)
            send_touch(AMOTION_EVENT_ACTION_DOWN, ptr_id, px, py, 1.0)
            time.sleep(0.025)
            send_touch(AMOTION_EVENT_ACTION_UP, ptr_id, px, py, 0.0)

        threading.Thread(target=_worker, daemon=True).start()

    def release_all(self, send_touch: TouchSender) -> None:
        """Release all held virtual fingers cleanly on blur, mode switch, or disconnect."""
        with self._lock:
            self.active_keys.clear()
            self.dpad_vector = (0.0, 0.0)
            for node_id, is_down in list(self._dpad_active_pointer.items()):
                if is_down:
                    node = next((n for n in self.active_profile.nodes if n.id == node_id), None)
                    cx, cy = self._to_px(node.nx, node.ny) if node else (self.video_w // 2, self.video_h // 2)
                    send_touch(AMOTION_EVENT_ACTION_UP, POINTER_BASE_DPAD, cx, cy, 0.0)
                self._dpad_active_pointer[node_id] = False
            self._dpad_held_dirs.clear()

            for key, ptr_id in list(self._active_taps.items()):
                send_touch(AMOTION_EVENT_ACTION_UP, ptr_id, self.video_w // 2, self.video_h // 2, 0.0)
            self._active_taps.clear()

            if self._aim_down:
                px, py = self._to_px(self._aim_cur_nx, self._aim_cur_ny)
                send_touch(AMOTION_EVENT_ACTION_UP, POINTER_BASE_AIM, px, py, 0.0)
                self._aim_down = False
            self.aim_engaged = False
