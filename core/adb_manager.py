"""ADB discovery, Wireless pairing, and Phone Setup Readiness Diagnostics."""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import socket
import subprocess
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from core.config import (
    DATA_DIR,
    SCRCPY_SERVER_SHA256,
    SCRCPY_SERVER_VERSION,
    VENDOR_DIR,
    find_scrcpy_server,
    verify_sha256,
)


def find_adb() -> str | None:
    """Locate adb executable from bundled vendor, local install, or system PATH."""
    candidates = [
        VENDOR_DIR / "scrcpy-linux" / "adb",
        DATA_DIR / "bin" / "adb",
        DATA_DIR / "platform-tools" / "adb",
    ]
    for p in candidates:
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return shutil.which("adb")


def find_free_tcp_port(start: int = 27183, end: int = 27280) -> int:
    """Find an available localhost TCP port for ADB forwarding."""
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclass
class AdbDevice:
    serial: str
    state: str  # device | unauthorized | offline | unknown
    transport: str  # usb | wifi
    model: str = ""
    product: str = ""


@dataclass
class BrandGuidance:
    brand_label: str
    security_toggle_name: str
    steps: list[str]
    needs_security_toggle: bool


@dataclass
class ReadinessReport:
    # Host checks
    adb_ok: bool = False
    adb_path: str = ""
    server_ok: bool = False
    server_path: str = ""
    pyav_ok: bool = False
    ffmpeg_ok: bool = False
    audio_backend_ok: bool = False
    audio_backend_name: str = ""

    # Device checks
    devices: list[AdbDevice] = field(default_factory=list)
    selected_serial: str = ""
    device_state: str = "none"  # none | unauthorized | offline | device
    manufacturer: str = ""
    brand: str = ""
    model: str = ""
    android_version: str = ""
    sdk_int: int = 0
    screen_resolution: str = ""
    battery_pct: int | None = None
    wifi_ip: str = ""

    # Input & capability checks (critical for keyboard + touch keymapping!)
    uhid_ok: bool = False
    inject_events_ok: bool = False
    miui_adb_input: str = ""
    audio_supported: bool = False

    # Derived summary
    keyboard_ready: bool = False
    touch_keymap_ready: bool = False
    can_launch: bool = False
    guidance: BrandGuidance | None = None
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def get_brand_guidance(manufacturer: str, brand: str = "") -> BrandGuidance:
    """Return OEM-specific Developer Options steps required for keyboard + touch input."""
    m = f"{manufacturer} {brand}".lower()
    if any(k in m for k in ("xiaomi", "redmi", "poco")):
        return BrandGuidance(
            brand_label="Xiaomi / Redmi / Poco (MIUI / HyperOS)",
            security_toggle_name="USB debugging (Security settings)",
            needs_security_toggle=True,
            steps=[
                "1. Settings -> About phone -> Tap 'OS version' / 'MIUI version' 7 times.",
                "2. Settings -> Additional settings -> Developer options.",
                "3. Turn ON: 'USB debugging'.",
                "4. Turn ON: 'USB debugging (Security settings)' (essential for keyboard & touch keymapping!).",
                "5. Recommended: Set USB notification mode to 'File Transfer / Android Auto'.",
            ],
        )
    if any(k in m for k in ("oppo", "realme", "oneplus")):
        return BrandGuidance(
            brand_label="Oppo / Realme / OnePlus (ColorOS / OxygenOS)",
            security_toggle_name="Disable permission monitoring",
            needs_security_toggle=True,
            steps=[
                "1. Settings -> About device -> Version -> Tap 'Build number' 7 times.",
                "2. Settings -> System/Additional settings -> Developer options.",
                "3. Turn ON: 'USB debugging'.",
                "4. Scroll down and turn ON: 'Disable permission monitoring' (required for touch/keyboard control).",
                "5. Set Default USB configuration to 'File Transfer'.",
            ],
        )
    if any(k in m for k in ("vivo", "iqoo")):
        return BrandGuidance(
            brand_label="Vivo / iQOO (Funtouch OS / OriginOS)",
            security_toggle_name="USB debugging (Security settings)",
            needs_security_toggle=True,
            steps=[
                "1. Settings -> About phone -> Software information -> Tap 'Build number' 7 times.",
                "2. Settings -> System management -> Developer options.",
                "3. Turn ON: 'USB debugging' AND 'USB debugging (Security settings)'.",
                "4. Set USB mode to 'File Transfer' when plugged in.",
            ],
        )
    if "samsung" in m:
        return BrandGuidance(
            brand_label="Samsung (One UI)",
            security_toggle_name="USB debugging",
            needs_security_toggle=False,
            steps=[
                "1. Settings -> About phone -> Software information -> Tap 'Build number' 7 times.",
                "2. Settings -> Developer options -> Turn ON 'USB debugging'.",
                "3. Plug in cable and tap 'Allow' on the RSA key popup ('Always allow from this computer').",
            ],
        )
    return BrandGuidance(
        brand_label=manufacturer or "Android Device",
        security_toggle_name="USB debugging",
        needs_security_toggle=False,
        steps=[
            "1. Settings -> About phone -> Tap 'Build number' 7 times to enable Developer options.",
            "2. Settings -> System -> Developer options -> Turn ON 'USB debugging'.",
            "3. Plug USB cable (use data cable, choose 'File Transfer') and tap 'Allow' on popup.",
            "4. If touch/keyboard is blocked on a custom ROM, also enable 'USB debugging (Security settings)' or 'Disable permission monitoring'.",
        ],
    )


def evaluate_readiness(report: ReadinessReport) -> ReadinessReport:
    """Compute final launch readiness, blockers, and warnings on a ReadinessReport."""
    report.blockers.clear()
    report.warnings.clear()

    if not report.adb_ok:
        report.blockers.append("ADB tool missing on Linux PC. Click 'Install/Fix Tools' or run ./setup.sh.")
    if not report.server_ok:
        report.blockers.append(
            f"scrcpy-server v{SCRCPY_SERVER_VERSION} not found. Click 'Download scrcpy-server' below."
        )
    decoder_ok = report.pyav_ok or report.ffmpeg_ok
    if not decoder_ok:
        report.blockers.append("Video decoder missing: install 'ffmpeg' or 'python3-av' (run ./setup.sh).")

    if report.device_state == "none":
        report.blockers.append("No Android phone detected. Connect via USB cable or Wi-Fi ADB.")
    elif report.device_state == "unauthorized":
        report.blockers.append(
            "Phone connected, waiting for permission! Unlock phone and tap 'Always allow from this computer' -> Allow."
        )
    elif report.device_state == "offline":
        report.blockers.append("Device is offline. Unplug & replug USB cable or toggle USB debugging OFF/ON.")

    report.guidance = get_brand_guidance(report.manufacturer, report.brand)

    if report.device_state == "device":
        report.keyboard_ready = report.uhid_ok or report.inject_events_ok
        report.touch_keymap_ready = report.inject_events_ok
        report.audio_supported = report.sdk_int >= 30

        if not report.keyboard_ready:
            report.blockers.append(
                f"Phone blocked both UHID & input injection! Enable '{report.guidance.security_toggle_name}' in Developer options."
            )
        elif not report.touch_keymap_ready:
            report.warnings.append(
                f"UHID physical keyboard is ready, but Android blocked touch injection (keymapping/mouse taps need '{report.guidance.security_toggle_name}' ON)."
            )

        if not report.audio_supported and report.sdk_int > 0:
            report.warnings.append(
                f"Phone is Android {report.android_version} (SDK {report.sdk_int}). Native scrcpy audio requires Android 11+ (SDK 30+)."
            )

    if not report.audio_backend_ok:
        report.warnings.append(
            "No QtMultimedia / PipeWire / PulseAudio sink found; video will work without PC audio output."
        )

    report.can_launch = (
        report.adb_ok
        and report.server_ok
        and decoder_ok
        and report.device_state == "device"
        and report.keyboard_ready
    )
    return report


def parse_adb_devices(output: str) -> list[AdbDevice]:
    """Parse `adb devices -l` output cleanly."""
    devices: list[AdbDevice] = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        model = ""
        product = ""
        for token in parts[2:]:
            if token.startswith("model:"):
                model = token.split(":", 1)[1].replace("_", " ")
            elif token.startswith("product:"):
                product = token.split(":", 1)[1]
        transport = "wifi" if re.match(r"^\d+\.\d+\.\d+\.\d+:\d+$", serial) or "._adb-tls-connect._tcp" in serial else "usb"
        devices.append(
            AdbDevice(
                serial=serial,
                state=state,
                transport=transport,
                model=model,
                product=product,
            )
        )
    return devices


class AdbManager:
    """Runs ADB diagnostics, device probing, wireless pairing, and quick tests."""

    def __init__(self) -> None:
        self.adb_path = find_adb() or ""

    def refresh_adb_path(self) -> str:
        self.adb_path = find_adb() or ""
        return self.adb_path

    def run_adb(self, args: list[str], serial: str | None = None, timeout: float = 5.0) -> tuple[int, str, str]:
        if not self.adb_path:
            self.refresh_adb_path()
        if not self.adb_path:
            return 127, "", "adb executable not found"
        cmd = [self.adb_path]
        if serial:
            cmd += ["-s", serial]
        cmd += args
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except subprocess.TimeoutExpired:
            return 124, "", "ADB command timed out"
        except OSError as exc:
            return 1, "", str(exc)

    def list_devices(self) -> list[AdbDevice]:
        rc, out, _ = self.run_adb(["devices", "-l"], timeout=4.0)
        if rc != 0:
            return []
        return parse_adb_devices(out)

    def _detect_audio_backend(self) -> tuple[bool, str]:
        for tool in ("pw-cat", "paplay", "aplay"):
            if shutil.which(tool):
                return True, f"CLI Audio Sink ({tool})"
        if importlib.util.find_spec("PyQt5.QtMultimedia") is not None:
            return True, "Qt5 Multimedia (PulseAudio/ALSA)"
        return False, ""

    def inspect_readiness(self, preferred_serial: str = "") -> ReadinessReport:
        """Inspect full host + phone readiness without mutating phone state."""
        report = ReadinessReport()
        self.refresh_adb_path()
        report.adb_ok = bool(self.adb_path)
        report.adb_path = self.adb_path

        srv = find_scrcpy_server()
        report.server_ok = srv is not None
        report.server_path = str(srv) if srv else ""

        report.pyav_ok = importlib.util.find_spec("av") is not None
        report.ffmpeg_ok = shutil.which("ffmpeg") is not None
        report.audio_backend_ok, report.audio_backend_name = self._detect_audio_backend()

        if not report.adb_ok:
            return evaluate_readiness(report)

        report.devices = self.list_devices()
        if not report.devices:
            return evaluate_readiness(report)

        chosen = None
        if preferred_serial:
            for d in report.devices:
                if d.serial == preferred_serial:
                    chosen = d
                    break
        if chosen is None:
            # Prefer online authorized device first
            for d in report.devices:
                if d.state == "device":
                    chosen = d
                    break
            if chosen is None:
                chosen = report.devices[0]

        report.selected_serial = chosen.serial
        report.device_state = chosen.state
        report.model = chosen.model

        if chosen.state != "device":
            return evaluate_readiness(report)

        # Single fast batched shell probe to keep UI polling snappy
        probe_script = (
            "echo MFR=$(getprop ro.product.manufacturer);"
            "echo BRD=$(getprop ro.product.brand);"
            "echo MDL=$(getprop ro.product.model);"
            "echo REL=$(getprop ro.build.version.release);"
            "echo SDK=$(getprop ro.build.version.sdk);"
            "echo MIUI=$(getprop persist.security.adbinput);"
            "echo WM=$(wm size 2>/dev/null | tail -n 1);"
            "echo BAT=$(dumpsys battery 2>/dev/null | grep -m1 level:);"
            "echo IP=$(ip -4 route get 1.1.1.1 2>/dev/null | head -n 1);"
            "if test -r /dev/uhid -a -w /dev/uhid; then echo UHID=1; else echo UHID=0; fi;"
            "if input keyevent 0 >/dev/null 2>&1; then echo INJ=1; else echo INJ=0; fi"
        )
        rc, out, _ = self.run_adb(["shell", probe_script], serial=chosen.serial, timeout=6.0)
        if rc == 0:
            kv = {}
            for line in out.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    kv[k.strip()] = v.strip()

            report.manufacturer = kv.get("MFR", "")
            report.brand = kv.get("BRD", "")
            report.model = kv.get("MDL", report.model)
            report.android_version = kv.get("REL", "")
            try:
                report.sdk_int = int(kv.get("SDK", "0") or "0")
            except ValueError:
                report.sdk_int = 0
            report.miui_adb_input = kv.get("MIUI", "")

            wm_line = kv.get("WM", "")
            if ":" in wm_line:
                report.screen_resolution = wm_line.split(":", 1)[1].strip()

            bat_line = kv.get("BAT", "")
            m_bat = re.search(r"(\d+)", bat_line)
            if m_bat:
                report.battery_pct = int(m_bat.group(1))

            ip_line = kv.get("IP", "")
            m_ip = re.search(r"src\s+(\d+\.\d+\.\d+\.\d+)", ip_line)
            if m_ip:
                report.wifi_ip = m_ip.group(1)

            report.uhid_ok = kv.get("UHID") == "1"
            report.inject_events_ok = kv.get("INJ") == "1"

        return evaluate_readiness(report)

    def test_keyboard_and_touch(self, serial: str) -> tuple[bool, str]:
        """Run a live non-destructive input diagnostic on the selected phone."""
        _, out_uhid, _ = self.run_adb(
            ["shell", "test -r /dev/uhid -a -w /dev/uhid && echo OK || echo BLOCKED"],
            serial=serial,
            timeout=4.0,
        )
        rc_inj, out_inj, err_inj = self.run_adb(
            ["shell", "input keyevent 0"],
            serial=serial,
            timeout=5.0,
        )
        uhid_ok = "OK" in out_uhid
        inj_ok = rc_inj == 0
        details = [
            f"UHID Virtual Hardware Keyboard (/dev/uhid): {'PASS ✅' if uhid_ok else 'BLOCKED ❌'}",
            f"Android Touch & Keycode Injection (INJECT_EVENTS): {'PASS ✅' if inj_ok else 'BLOCKED ❌'}",
        ]
        if not inj_ok:
            msg = err_inj or out_inj
            if "SecurityException" in msg or "INJECT_EVENTS" in msg:
                details.append(
                    "Reason: Phone OEM security blocked simulated touch/keys. Turn ON 'USB debugging (Security settings)' or 'Disable permission monitoring'."
                )
            elif msg:
                details.append(f"Detail: {msg}")
        return (uhid_ok or inj_ok), "\n".join(details)

    def pair_wireless(self, host_port: str, pairing_code: str) -> tuple[bool, str]:
        rc, out, err = self.run_adb(["pair", host_port.strip(), pairing_code.strip()], timeout=15.0)
        msg = out or err
        return rc == 0 and "successfully paired" in msg.lower(), msg

    def connect_wireless(self, host_port: str) -> tuple[bool, str]:
        target = host_port.strip()
        if ":" not in target:
            target = f"{target}:5555"
        rc, out, err = self.run_adb(["connect", target], timeout=10.0)
        msg = out or err
        ok = rc == 0 and ("connected to" in msg.lower() or "already connected" in msg.lower())
        return ok, msg

    def switch_usb_to_wifi(self, serial: str, wifi_ip: str, port: int = 5555) -> tuple[bool, str]:
        if not wifi_ip:
            return False, "Could not detect phone Wi-Fi IP. Connect phone to same Wi-Fi as PC."
        rc, out, err = self.run_adb(["tcpip", str(port)], serial=serial, timeout=8.0)
        if rc != 0:
            return False, err or out or "Failed to enable adb tcpip mode"
        return self.connect_wireless(f"{wifi_ip}:{port}")

    def disconnect_wireless(self, serial: str) -> tuple[bool, str]:
        rc, out, err = self.run_adb(["disconnect", serial], timeout=5.0)
        return rc == 0, out or err

    @staticmethod
    def download_scrcpy_server() -> tuple[bool, str]:
        """Download and SHA-256 verify scrcpy-server v5.0.1 into local data dir."""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        dest = DATA_DIR / f"scrcpy-server-v{SCRCPY_SERVER_VERSION}"
        tmp = dest.with_suffix(".tmp")
        url = (
            f"https://github.com/Genymobile/scrcpy/releases/download/"
            f"v{SCRCPY_SERVER_VERSION}/scrcpy-server-v{SCRCPY_SERVER_VERSION}"
        )
        try:
            urllib.request.urlretrieve(url, tmp)
            if not verify_sha256(tmp, SCRCPY_SERVER_SHA256):
                tmp.unlink(missing_ok=True)
                return False, "Downloaded scrcpy-server checksum verification failed!"
            tmp.replace(dest)
            return True, str(dest)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            return False, str(exc)
