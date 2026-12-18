"""Interactive Guided Phone Setup Checklist & Launch Readiness Gate."""
from __future__ import annotations

import threading
from typing import Callable

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.adb_manager import AdbManager, ReadinessReport, get_brand_guidance
from core.config import SCRCPY_SERVER_VERSION, ConfigManager


def _set_badge(label: QLabel, text: str, kind: str) -> None:
    """Update pill badge style: ok | warn | err | info."""
    obj = {
        "ok": "BadgeOk",
        "warn": "BadgeWarn",
        "err": "BadgeErr",
        "info": "BadgeInfo",
    }.get(kind, "BadgeInfo")
    label.setObjectName(obj)
    label.setText(text)
    label.style().unpolish(label)
    label.style().polish(label)


class SetupWizardPage(QWidget):
    """Guides user through enabling required phone settings and gates Launch until ready."""

    wifi_action_done = pyqtSignal(bool, str)
    test_action_done = pyqtSignal(bool, str)
    server_dl_done = pyqtSignal(bool, str)

    def __init__(
        self,
        adb: AdbManager,
        config: ConfigManager,
        on_launch: Callable[[str], None],
        on_request_refresh: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.adb = adb
        self.config = config
        self.on_launch = on_launch
        self.on_request_refresh = on_request_refresh
        self._last_report: ReadinessReport | None = None
        self._streaming = False

        self.wifi_action_done.connect(self._on_wifi_result)
        self.test_action_done.connect(self._on_test_result)
        self.server_dl_done.connect(self._on_server_dl_result)

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t = QLabel("Phone Setup & Readiness Checklist")
        t.setObjectName("TitleLarge")
        sub = QLabel(
            "Follow each step on your Android phone. Once every check turns green, the Start button unlocks automatically."
        )
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        title_box.addWidget(t)
        title_box.addWidget(sub)
        hdr.addLayout(title_box, 1)

        self.btn_refresh = QPushButton("Scan Phone")
        self.btn_refresh.clicked.connect(self.on_request_refresh)
        hdr.addWidget(self.btn_refresh)
        layout.addLayout(hdr)

        # ── Step 1: Host Engine ──
        c1, self.badge_host = self._step_card(
            layout, "Step 1 · Linux Host Tools (ADB, scrcpy-server, Video/Audio Engine)"
        )
        self.lbl_host_detail = QLabel("Checking installed tools...")
        self.lbl_host_detail.setObjectName("Muted")
        self.lbl_host_detail.setWordWrap(True)
        c1.addWidget(self.lbl_host_detail)

        host_btns = QHBoxLayout()
        self.btn_dl_server = QPushButton(f"Download scrcpy-server v{SCRCPY_SERVER_VERSION}")
        self.btn_dl_server.setObjectName("PrimaryBtn")
        self.btn_dl_server.setVisible(False)
        self.btn_dl_server.clicked.connect(self._download_server)
        host_btns.addWidget(self.btn_dl_server)
        host_btns.addStretch(1)
        c1.addLayout(host_btns)

        # ── Step 2: Connect Phone (USB or Wi-Fi) ──
        c2, self.badge_conn = self._step_card(layout, "Step 2 · Connect Phone (USB Cable or Wireless Wi-Fi)")
        dev_row = QHBoxLayout()
        dev_row.addWidget(QLabel("Detected Device:"))
        self.combo_devices = QComboBox()
        self.combo_devices.setMinimumWidth(260)
        self.combo_devices.currentIndexChanged.connect(self._on_device_selected)
        dev_row.addWidget(self.combo_devices, 1)

        self.btn_usb_wifi = QPushButton("Switch USB -> Wi-Fi")
        self.btn_usb_wifi.setEnabled(False)
        self.btn_usb_wifi.clicked.connect(self._switch_to_wifi)
        dev_row.addWidget(self.btn_usb_wifi)
        c2.addLayout(dev_row)

        usb_tip = QLabel(
            "USB tip: Use a data cable (not charge-only) and choose 'File Transfer / Android Auto' on your phone."
        )
        usb_tip.setObjectName("Muted")
        usb_tip.setWordWrap(True)
        c2.addWidget(usb_tip)

        # Wireless connect / pair subcard
        wbox = QFrame()
        wbox.setObjectName("SubCard")
        wlay = QVBoxLayout(wbox)
        wlay.setContentsMargins(12, 10, 12, 10)
        wlay.setSpacing(8)
        wlbl = QLabel("Wireless ADB (Optional — Play without USB cable on same Wi-Fi)")
        wlbl.setStyleSheet("font-weight: 600; color: #CBD5E1;")
        wlay.addWidget(wlbl)

        wrow1 = QHBoxLayout()
        self.edit_wifi_host = QLineEdit(str(self.config.get("last_wifi_host", "")))
        self.edit_wifi_host.setPlaceholderText("Phone IP:Port (e.g. 192.168.1.45:5555 or Wireless Debugging port)")
        self.btn_wifi_connect = QPushButton("Connect Wi-Fi")
        self.btn_wifi_connect.clicked.connect(self._connect_wifi)
        wrow1.addWidget(self.edit_wifi_host, 1)
        wrow1.addWidget(self.btn_wifi_connect)
        wlay.addLayout(wrow1)

        wrow2 = QHBoxLayout()
        self.edit_pair_host = QLineEdit()
        self.edit_pair_host.setPlaceholderText("Pairing IP:Port (Android 11+ Wireless Debugging)")
        self.edit_pair_code = QLineEdit()
        self.edit_pair_code.setPlaceholderText("6-digit Code")
        self.edit_pair_code.setMaximumWidth(130)
        self.btn_wifi_pair = QPushButton("Pair")
        self.btn_wifi_pair.clicked.connect(self._pair_wifi)
        wrow2.addWidget(self.edit_pair_host, 1)
        wrow2.addWidget(self.edit_pair_code)
        wrow2.addWidget(self.btn_wifi_pair)
        wlay.addLayout(wrow2)

        self.lbl_wifi_status = QLabel("")
        self.lbl_wifi_status.setObjectName("Muted")
        wlay.addWidget(self.lbl_wifi_status)
        c2.addWidget(wbox)

        # ── Step 3: Developer Options & USB Debugging ──
        c3, self.badge_dbg = self._step_card(layout, "Step 3 · Turn ON Developer Options & USB Debugging")
        self.lbl_dbg_status = QLabel(
            "1. Open Phone Settings -> About phone -> Tap 'Build number' (or OS/MIUI version) 7 times.\n"
            "2. Open Developer options -> Turn ON 'USB debugging'.\n"
            "3. When popup appears on phone, check 'Always allow from this computer' and tap Allow."
        )
        self.lbl_dbg_status.setStyleSheet("color: #CBD5E1; line-height: 1.45;")
        self.lbl_dbg_status.setWordWrap(True)
        c3.addWidget(self.lbl_dbg_status)

        # ── Step 4: Keyboard & Touch Control Permissions ──
        c4, self.badge_input = self._step_card(
            layout, "Step 4 · Keyboard & Touch Keymap Permissions (Fixes Keyboard Not Working)"
        )
        self.lbl_brand_title = QLabel("Waiting for phone to detect brand-specific toggles...")
        self.lbl_brand_title.setStyleSheet("font-weight: 700; color: #22D3EE;")
        c4.addWidget(self.lbl_brand_title)

        self.lbl_brand_steps = QLabel("")
        self.lbl_brand_steps.setStyleSheet("color: #CBD5E1; line-height: 1.45;")
        self.lbl_brand_steps.setWordWrap(True)
        c4.addWidget(self.lbl_brand_steps)

        pills_row = QHBoxLayout()
        self.badge_uhid = QLabel("UHID Keyboard: Waiting")
        _set_badge(self.badge_uhid, "UHID Keyboard: Waiting", "info")
        self.badge_inj = QLabel("Touch Keymapper: Waiting")
        _set_badge(self.badge_inj, "Touch Keymapper: Waiting", "info")
        self.btn_test_input = QPushButton("Test Keyboard & Touch")
        self.btn_test_input.setEnabled(False)
        self.btn_test_input.clicked.connect(self._run_input_test)
        pills_row.addWidget(self.badge_uhid)
        pills_row.addWidget(self.badge_inj)
        pills_row.addStretch(1)
        pills_row.addWidget(self.btn_test_input)
        c4.addLayout(pills_row)

        self.lbl_test_result = QLabel("")
        self.lbl_test_result.setObjectName("Muted")
        self.lbl_test_result.setWordWrap(True)
        c4.addWidget(self.lbl_test_result)

        # ── Step 5: Mobile Audio & Graphics Mode ──
        c5, self.badge_audio = self._step_card(layout, "Step 5 · Mobile Audio to PC & Graphics Quality")
        self.lbl_audio_detail = QLabel("Checking Android audio capability (requires Android 11+ for game audio).")
        self.lbl_audio_detail.setObjectName("Muted")
        self.lbl_audio_detail.setWordWrap(True)
        c5.addWidget(self.lbl_audio_detail)

        qrow = QHBoxLayout()
        qrow.addWidget(QLabel("Graphics Profile:"))
        self.combo_quality = QComboBox()
        self._quality_presets = [
            ("Same as Mobile (Native · 12 Mbps · 60 FPS)", 0, 12_000_000, 60),
            ("Same as Mobile High (Native · 20 Mbps · 60 FPS)", 0, 20_000_000, 60),
            ("Balanced (1080p · 12 Mbps · 60 FPS)", 1080, 12_000_000, 60),
            ("Core 2 Duo Fast (720p · 6 Mbps · 60 FPS)", 720, 6_000_000, 60),
        ]
        for label, *_ in self._quality_presets:
            self.combo_quality.addItem(label)
        cur_tuple = (
            int(self.config.get("max_size", 0)),
            int(self.config.get("video_bit_rate", 12_000_000)),
            int(self.config.get("max_fps", 60)),
        )
        for i, (_, ms, bps, fps) in enumerate(self._quality_presets):
            if (ms, bps, fps) == cur_tuple:
                self.combo_quality.setCurrentIndex(i)
                break
        self.combo_quality.currentIndexChanged.connect(self._on_quick_quality_changed)
        qrow.addWidget(self.combo_quality, 1)
        c5.addLayout(qrow)

        trow = QHBoxLayout()
        self.chk_audio = QCheckBox("Stream Mobile Audio to Computer Speakers")
        self.chk_audio.setChecked(bool(self.config.get("audio_enabled", True)))
        self.chk_audio.toggled.connect(lambda v: self.config.set("audio_enabled", v))
        self.chk_screen_off = QCheckBox("Turn Phone Screen OFF while playing")
        self.chk_screen_off.setChecked(bool(self.config.get("turn_screen_off", False)))
        self.chk_screen_off.toggled.connect(lambda v: self.config.set("turn_screen_off", v))
        trow.addWidget(self.chk_audio)
        trow.addWidget(self.chk_screen_off)
        trow.addStretch(1)
        c5.addLayout(trow)

        layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        # ── Sticky Readiness Gate Bar ──
        gate = QFrame()
        gate.setObjectName("GateBar")
        glay = QHBoxLayout(gate)
        glay.setContentsMargins(24, 14, 24, 14)
        glay.setSpacing(16)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        top_line = QHBoxLayout()
        self.lbl_gate_title = QLabel("Waiting for phone setup...")
        self.lbl_gate_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #F8FAFC;")
        self.progress = QProgressBar()
        self.progress.setMaximum(4)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(130)
        self.progress.setFixedHeight(8)
        self.progress.setStyleSheet(
            "QProgressBar { background:#1E293B; border-radius:4px; } "
            "QProgressBar::chunk { background:#10B981; border-radius:4px; }"
        )
        top_line.addWidget(self.lbl_gate_title)
        top_line.addSpacing(10)
        top_line.addWidget(self.progress)
        top_line.addStretch(1)

        self.lbl_gate_sub = QLabel("Connect your Android phone and turn ON USB debugging.")
        self.lbl_gate_sub.setObjectName("Muted")
        self.lbl_gate_sub.setWordWrap(True)
        info_col.addLayout(top_line)
        info_col.addWidget(self.lbl_gate_sub)
        glay.addLayout(info_col, 1)

        self.btn_launch = QPushButton("TURN ON & START MIRRORING")
        self.btn_launch.setObjectName("LaunchBtn")
        self.btn_launch.setEnabled(False)
        self.btn_launch.clicked.connect(self._handle_launch_click)
        glay.addWidget(self.btn_launch)

        root.addWidget(gate)

        # Populate default brand instructions until phone connects
        default_guide = get_brand_guidance("")
        self.lbl_brand_steps.setText("\n".join(default_guide.steps))

    def _step_card(self, parent_layout: QVBoxLayout, title: str) -> tuple[QVBoxLayout, QLabel]:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        head = QHBoxLayout()
        lbl = QLabel(title)
        lbl.setObjectName("TitleSection")
        badge = QLabel("Checking")
        _set_badge(badge, "Checking", "info")
        head.addWidget(lbl, 1)
        head.addWidget(badge)
        lay.addLayout(head)

        parent_layout.addWidget(card)
        return lay, badge

    def set_streaming_active(self, active: bool) -> None:
        self._streaming = active
        if active:
            self.btn_launch.setText("MIRRORING ACTIVE (OPEN VIEW)")
            self.btn_launch.setEnabled(True)
        elif self._last_report is not None:
            self.apply_report(self._last_report)

    def selected_serial(self) -> str:
        idx = self.combo_devices.currentIndex()
        if idx >= 0:
            val = self.combo_devices.itemData(idx)
            if isinstance(val, str):
                return val
        return ""

    def apply_report(self, report: ReadinessReport) -> None:
        self._last_report = report

        # 1. Host engine
        dec_lbl = "PyAV" if report.pyav_ok else ("FFmpeg" if report.ffmpeg_ok else "Missing")
        decoder_ok = report.pyav_ok or report.ffmpeg_ok
        host_parts = [
            f"ADB: {'OK (' + report.adb_path + ')' if report.adb_ok else 'Missing'}",
            f"scrcpy-server v{SCRCPY_SERVER_VERSION}: {'OK' if report.server_ok else 'Missing'}",
            f"Video Decoder: {dec_lbl}",
            f"Audio Sink: {report.audio_backend_name if report.audio_backend_ok else 'Not detected'}",
        ]
        self.lbl_host_detail.setText("  |  ".join(host_parts))
        self.btn_dl_server.setVisible(not report.server_ok)
        if report.adb_ok and report.server_ok and decoder_ok:
            _set_badge(self.badge_host, "READY", "ok")
        else:
            _set_badge(self.badge_host, "ACTION NEEDED", "err")

        # 2. Devices dropdown (preserve selection without firing signal)
        self.combo_devices.blockSignals(True)
        prev_sel = report.selected_serial
        self.combo_devices.clear()
        if not report.devices:
            self.combo_devices.addItem("No phone detected (Plug USB or Connect Wi-Fi)", "")
        else:
            for d in report.devices:
                label = f"{d.model or d.serial}  [{d.transport.upper()} · {d.state}]  ({d.serial})"
                self.combo_devices.addItem(label, d.serial)
                if d.serial == prev_sel:
                    self.combo_devices.setCurrentIndex(self.combo_devices.count() - 1)
        self.combo_devices.blockSignals(False)

        if report.device_state == "device":
            _set_badge(self.badge_conn, f"CONNECTED ({report.model or report.selected_serial})", "ok")
            self.btn_usb_wifi.setEnabled(bool(report.wifi_ip) and ":" not in report.selected_serial)
        elif report.device_state in ("unauthorized", "offline"):
            _set_badge(self.badge_conn, report.device_state.upper(), "warn")
            self.btn_usb_wifi.setEnabled(False)
        else:
            _set_badge(self.badge_conn, "WAITING", "warn")
            self.btn_usb_wifi.setEnabled(False)

        # 3. USB Debugging
        if report.device_state == "device":
            _set_badge(self.badge_dbg, "AUTHORIZED", "ok")
            bat = f" · Battery {report.battery_pct}%" if report.battery_pct is not None else ""
            res = f" · Screen {report.screen_resolution}" if report.screen_resolution else ""
            self.lbl_dbg_status.setText(
                f"Authorized: {report.manufacturer} {report.model} · Android {report.android_version} (SDK {report.sdk_int}){res}{bat}"
            )
        elif report.device_state == "unauthorized":
            _set_badge(self.badge_dbg, "TAP ALLOW ON PHONE", "warn")
            self.lbl_dbg_status.setText(
                "Unlock your phone right now! A popup 'Allow USB debugging?' is waiting -> tick 'Always allow' and tap Allow."
            )
        else:
            _set_badge(self.badge_dbg, "PENDING", "warn")

        # 4. Keyboard & Touch Permissions
        if report.guidance:
            self.lbl_brand_title.setText(f"Guide for: {report.guidance.brand_label}")
            self.lbl_brand_steps.setText("\n".join(report.guidance.steps))

        self.btn_test_input.setEnabled(report.device_state == "device")

        if report.device_state != "device":
            _set_badge(self.badge_uhid, "UHID Keyboard: Waiting", "info")
            _set_badge(self.badge_inj, "Touch Keymapper: Waiting", "info")
            _set_badge(self.badge_input, "PENDING", "warn")
        else:
            _set_badge(
                self.badge_uhid,
                "UHID Keyboard: READY" if report.uhid_ok else "UHID Keyboard: BLOCKED",
                "ok" if report.uhid_ok else "err",
            )
            _set_badge(
                self.badge_inj,
                "Touch Keymapper: READY" if report.inject_events_ok else "Touch Keymapper: TURN ON SECURITY TOGGLE",
                "ok" if report.inject_events_ok else "warn",
            )
            if report.keyboard_ready and report.touch_keymap_ready:
                _set_badge(self.badge_input, "KEYBOARD + KEYMAP READY", "ok")
            elif report.keyboard_ready:
                _set_badge(self.badge_input, "KEYBOARD OK · CHECK KEYMAP", "warn")
            else:
                _set_badge(self.badge_input, "ACTION NEEDED", "err")

        # 5. Audio
        if report.device_state != "device":
            _set_badge(self.badge_audio, "INFO", "info")
        elif report.audio_supported and report.audio_backend_ok:
            _set_badge(self.badge_audio, "MOBILE AUDIO READY", "ok")
            self.lbl_audio_detail.setText(
                f"Android {report.android_version} supports low-latency Opus/PCM audio -> {report.audio_backend_name}."
            )
        elif not report.audio_supported:
            _set_badge(self.badge_audio, "ANDROID <11", "warn")
            self.lbl_audio_detail.setText(
                f"Phone runs Android {report.android_version} (SDK {report.sdk_int}). Native scrcpy audio requires Android 11+; video & controls still work."
            )
        else:
            _set_badge(self.badge_audio, "NO PC SINK", "warn")

        # Readiness Gate Progress
        score = int(report.adb_ok and report.server_ok and decoder_ok)
        score += int(report.device_state != "none")
        score += int(report.device_state == "device")
        score += int(report.can_launch)
        self.progress.setValue(score)

        if self._streaming:
            self.lbl_gate_title.setText("Mirroring Running")
            self.lbl_gate_sub.setText(f"Active device: {report.model or report.selected_serial}")
            self.btn_launch.setText("OPEN LIVE MIRROR VIEW")
            self.btn_launch.setEnabled(True)
            return

        self.btn_launch.setText("TURN ON & START MIRRORING")
        if report.can_launch:
            self.btn_launch.setEnabled(True)
            self.lbl_gate_title.setText(f"Phone Ready! ({score}/4 Checks Passed)")
            if report.warnings:
                self.lbl_gate_sub.setText("Note: " + report.warnings[0])
            else:
                self.lbl_gate_sub.setText(
                    f"Everything is ON for {report.model or report.selected_serial}. Click TURN ON & START MIRRORING!"
                )
        else:
            self.btn_launch.setEnabled(False)
            self.lbl_gate_title.setText(f"Setup Incomplete ({score}/4 Ready)")
            self.lbl_gate_sub.setText(report.blockers[0] if report.blockers else "Complete the steps above.")

    # ── Button Actions ────────────────────────────────────────────────────

    def _on_device_selected(self) -> None:
        serial = self.selected_serial()
        if serial:
            self.config.set("last_serial", serial)
            self.on_request_refresh()

    def _on_quick_quality_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._quality_presets):
            _, max_sz, bps, fps = self._quality_presets[idx]
            self.config.set("max_size", max_sz, persist=False)
            self.config.set("video_bit_rate", bps, persist=False)
            self.config.set("max_fps", fps, persist=True)

    def _handle_launch_click(self) -> None:
        serial = self.selected_serial()
        if serial:
            self.on_launch(serial)

    def _download_server(self) -> None:
        self.btn_dl_server.setEnabled(False)
        self.btn_dl_server.setText("Downloading...")

        def _work() -> None:
            ok, msg = AdbManager.download_scrcpy_server()
            self.server_dl_done.emit(ok, msg)

        threading.Thread(target=_work, daemon=True).start()

    def _on_server_dl_result(self, ok: bool, msg: str) -> None:
        self.btn_dl_server.setEnabled(True)
        self.btn_dl_server.setText(f"Download scrcpy-server v{SCRCPY_SERVER_VERSION}")
        if not ok:
            QMessageBox.warning(self, "Download Failed", msg)
        self.on_request_refresh()

    def _connect_wifi(self) -> None:
        host = self.edit_wifi_host.text().strip()
        if not host:
            return
        self.config.set("last_wifi_host", host)
        self.lbl_wifi_status.setText(f"Connecting to {host}...")

        def _work() -> None:
            ok, msg = self.adb.connect_wireless(host)
            self.wifi_action_done.emit(ok, msg)

        threading.Thread(target=_work, daemon=True).start()

    def _pair_wifi(self) -> None:
        host = self.edit_pair_host.text().strip()
        code = self.edit_pair_code.text().strip()
        if not host or not code:
            self.lbl_wifi_status.setText("Enter both Pairing IP:Port and 6-digit code from Wireless Debugging.")
            return
        self.lbl_wifi_status.setText(f"Pairing with {host}...")

        def _work() -> None:
            ok, msg = self.adb.pair_wireless(host, code)
            self.wifi_action_done.emit(ok, msg)

        threading.Thread(target=_work, daemon=True).start()

    def _switch_to_wifi(self) -> None:
        if not self._last_report or not self._last_report.selected_serial:
            return
        serial = self._last_report.selected_serial
        ip = self._last_report.wifi_ip
        self.lbl_wifi_status.setText(f"Switching {serial} to Wi-Fi ({ip}:5555)...")

        def _work() -> None:
            ok, msg = self.adb.switch_usb_to_wifi(serial, ip)
            if ok:
                self.config.set("last_wifi_host", f"{ip}:5555")
            self.wifi_action_done.emit(ok, msg)

        threading.Thread(target=_work, daemon=True).start()

    def _on_wifi_result(self, ok: bool, msg: str) -> None:
        color = "#34D399" if ok else "#FB7185"
        self.lbl_wifi_status.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.lbl_wifi_status.setText(msg)
        self.on_request_refresh()

    def _run_input_test(self) -> None:
        serial = self.selected_serial()
        if not serial:
            return
        self.lbl_test_result.setText("Running live keyboard & touch check...")

        def _work() -> None:
            ok, msg = self.adb.test_keyboard_and_touch(serial)
            self.test_action_done.emit(ok, msg)

        threading.Thread(target=_work, daemon=True).start()

    def _on_test_result(self, ok: bool, msg: str) -> None:
        color = "#34D399" if ok else "#FB7185"
        self.lbl_test_result.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.lbl_test_result.setText(msg)
        self.on_request_refresh()
