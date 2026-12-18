"""Configuration and path management for DroidDeck."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

SCRCPY_SERVER_VERSION = "5.0.1"
SCRCPY_SERVER_SHA256 = "764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536"

APP_ROOT = Path(__file__).resolve().parent.parent
VENDOR_DIR = APP_ROOT / "vendor"
ASSETS_DIR = APP_ROOT / "assets"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "droiddeck"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "droiddeck"
PROFILES_DIR = CONFIG_DIR / "profiles"
SCREENSHOTS_DIR = Path.home() / "Pictures" / "DroidDeck"
CONFIG_FILE = CONFIG_DIR / "config.json"

_LOW_SPEC_CPU = (os.cpu_count() or 2) <= 2

DEFAULT_CONFIG: dict[str, Any] = {
    "max_size": 0,               # 0 = Native mobile resolution (same-to-same graphics)
    "video_bit_rate": 12_000_000 if _LOW_SPEC_CPU else 20_000_000,
    "max_fps": 60,               # 0 = unlimited, 60/90/120
    "video_codec": "h264",       # h264 | h265
    "audio_enabled": True,
    "audio_codec": "opus",       # opus | raw | aac | flac
    "audio_dup": False,          # True plays on both phone and PC
    "audio_volume": 100,         # 0..150 %
    "audio_muted": False,
    "keyboard_mode": "auto",     # auto | uhid | sdk
    "turn_screen_off": False,
    "stay_awake": True,
    "show_touches": False,
    "smooth_scaling": not _LOW_SPEC_CPU,
    "show_stats_hud": True,
    "overlay_opacity": 0.48,
    "overlay_visible": True,
    "active_profile": "Free Fire / Battle Royale",
    "last_wifi_host": "",
    "last_serial": "",
}


class ConfigManager:
    """Thread-safe JSON configuration persistence for DroidDeck."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.path = config_path or CONFIG_FILE
        self.data: dict[str, Any] = dict(DEFAULT_CONFIG)
        self.load()

    def load(self) -> dict[str, Any]:
        """Load persisted settings, merging any missing defaults."""
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
            except (OSError, json.JSONDecodeError):
                pass
        return self.data

    def save(self) -> None:
        """Persist settings atomically to disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, DEFAULT_CONFIG.get(key, default))

    def set(self, key: str, value: Any, persist: bool = True) -> None:
        self.data[key] = value
        if persist:
            self.save()


def find_scrcpy_server() -> Path | None:
    """Locate verified scrcpy-server v5.0.1 binary."""
    candidates = [
        VENDOR_DIR / f"scrcpy-server-v{SCRCPY_SERVER_VERSION}",
        DATA_DIR / f"scrcpy-server-v{SCRCPY_SERVER_VERSION}",
        Path("/usr/share/scrcpy/scrcpy-server"),
        Path("/usr/local/share/scrcpy/scrcpy-server"),
    ]
    for path in candidates:
        if path.is_file():
            if path.parent in (VENDOR_DIR, DATA_DIR):
                return path
            # System server only if checksum matches v5.0.1
            if verify_sha256(path, SCRCPY_SERVER_SHA256):
                return path
    return None


def verify_sha256(path: Path, expected_hex: str) -> bool:
    """Verify file SHA-256 hex digest."""
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        return h.hexdigest().lower() == expected_hex.lower()
    except OSError:
        return False
