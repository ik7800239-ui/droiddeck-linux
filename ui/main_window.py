"""Main modern Linux desktop window orchestrating Phone Setup, Live Mirror, and Settings."""
from __future__ import annotations

import threading
import time

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.adb_manager import AdbManager, ReadinessReport
from core.config import ASSETS_DIR, ConfigManager
from core.keymap_engine import KeymapEngine
from core.scrcpy_engine import FramePacket, ScrcpyEngine, StreamConfig, StreamStats
from ui.mirror_page import MirrorPage
from ui.settings_page import SettingsPage
from ui.setup_wizard_page import SetupWizardPage
from ui.theme import APP_QSS


class DroidDeckWindow(QMainWindow):
    """Primary DroidDeck desktop application window."""

    frame_ready = pyqtSignal()
    resolution_ready = pyqtSignal(int, int)
    stats_ready = pyqtSignal(object)
    status_msg = pyqtSignal(str)
    clipboard_from_phone = pyqtSignal(str)
    stream_stopped = pyqtSignal(str)
    report_ready = pyqtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("DroidDeck — Lightweight scrcpy Mirror, Audio & Transparent Keymapper")
        self.resize(1024, 700)
        self.setMinimumSize(820, 560)

        icon_path = ASSETS_DIR / "icon.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.config = ConfigManager()
        self.adb = AdbManager()
        self.keymap = KeymapEngine()
        self._last_report: ReadinessReport | None = None
        self._inspect_busy = False
        self._frame_lock = threading.Lock()
        self._pending_frame: FramePacket | None = None

        self.engine = ScrcpyEngine(
            adb=self.adb,
            on_frame=self._submit_frame,
            on_resolution=lambda w, h: self.resolution_ready.emit(w, h),
            on_stats=lambda st: self.stats_ready.emit(st),
            on_status=lambda s: self.status_msg.emit(s),
            on_clipboard=lambda t: self.clipboard_from_phone.emit(t),
            on_stopped=lambda r: self.stream_stopped.emit(r),
        )

        # Wire cross-thread signals safely to GUI thread
        self.frame_ready.connect(self._on_frame)
        self.resolution_ready.connect(self._on_resolution)
        self.stats_ready.connect(self._on_stats)
        self.status_msg.connect(self._on_status_msg)
        self.clipboard_from_phone.connect(self._on_phone_clipboard)
        self.stream_stopped.connect(self._on_stream_stopped)
        self.report_ready.connect(self._on_report_ready)

        self._build_ui()
        self.setStyleSheet(APP_QSS)

        # Periodic readiness poll (runs in background thread, never blocks UI)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(2000)
        self._poll_timer.timeout.connect(self.refresh_readiness)
        self._poll_timer.start()
        self.refresh_readiness()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)

        hbox = QHBoxLayout(root)
        hbox.setContentsMargins(0, 0, 0, 0)
        hbox.setSpacing(0)

        # ── Left Navigation Rail ──
        rail = QWidget()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(185)
        rlay = QVBoxLayout(rail)
        rlay.setContentsMargins(14, 18, 14, 16)
        rlay.setSpacing(8)

        brand = QLabel("DroidDeck")
        brand.setStyleSheet("font-size: 20px; font-weight: 800; color: #22D3EE;")
        tagline = QLabel("Native scrcpy + Keymapper")
        tagline.setObjectName("Muted")
        rlay.addWidget(brand)
        rlay.addWidget(tagline)
        rlay.addSpacing(14)

        self.btn_nav_setup = QPushButton("1. Phone Setup")
        self.btn_nav_setup.setObjectName("NavBtn")
        self.btn_nav_setup.setCheckable(True)
        self.btn_nav_setup.setChecked(True)

        self.btn_nav_mirror = QPushButton("2. Live Mirror")
        self.btn_nav_mirror.setObjectName("NavBtn")
        self.btn_nav_mirror.setCheckable(True)

        self.btn_nav_settings = QPushButton("3. Settings & Logs")
        self.btn_nav_settings.setObjectName("NavBtn")
        self.btn_nav_settings.setCheckable(True)

        self.btn_nav_setup.clicked.connect(lambda: self.switch_page(0))
        self.btn_nav_mirror.clicked.connect(lambda: self.switch_page(1))
        self.btn_nav_settings.clicked.connect(lambda: self.switch_page(2))

        rlay.addWidget(self.btn_nav_setup)
        rlay.addWidget(self.btn_nav_mirror)
        rlay.addWidget(self.btn_nav_settings)
        rlay.addStretch(1)

        self.lbl_rail_status = QLabel("Scanning phone...")
        self.lbl_rail_status.setObjectName("Muted")
        self.lbl_rail_status.setWordWrap(True)
        rlay.addWidget(self.lbl_rail_status)

        hbox.addWidget(rail)

        # ── Main Page Stack ──
        self.stack = QStackedWidget()
        self.setup_page = SetupWizardPage(
            adb=self.adb,
            config=self.config,
            on_launch=self._launch_mirror,
            on_request_refresh=self.refresh_readiness,
        )
        self.mirror_page = MirrorPage(
            engine=self.engine,
            keymap=self.keymap,
            config=self.config,
            on_stop_clicked=self._stop_mirror,
        )
        self.settings_page = SettingsPage(config=self.config)

        self.stack.addWidget(self.setup_page)
        self.stack.addWidget(self.mirror_page)
        self.stack.addWidget(self.settings_page)
        hbox.addWidget(self.stack, 1)

    def switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        self.btn_nav_setup.setChecked(idx == 0)
        self.btn_nav_mirror.setChecked(idx == 1)
        self.btn_nav_settings.setChecked(idx == 2)
        if idx == 1:
            self.mirror_page.canvas.setFocus()

    def refresh_readiness(self) -> None:
        if self._inspect_busy or self.engine.is_running:
            return
        self._inspect_busy = True
        preferred = self.setup_page.selected_serial() or str(self.config.get("last_serial", ""))

        def _worker() -> None:
            try:
                report = self.adb.inspect_readiness(preferred_serial=preferred)
                self.report_ready.emit(report)
            finally:
                self._inspect_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def _on_report_ready(self, report: ReadinessReport) -> None:
        self._last_report = report
        self.setup_page.apply_report(report)
        if report.can_launch:
            self.lbl_rail_status.setStyleSheet("color: #34D399; font-size: 12px;")
            self.lbl_rail_status.setText(f"Ready: {report.model or report.selected_serial}")
        elif report.device_state == "unauthorized":
            self.lbl_rail_status.setStyleSheet("color: #FBBF24; font-size: 12px;")
            self.lbl_rail_status.setText("Tap Allow on phone!")
        elif report.device_state == "device":
            self.lbl_rail_status.setStyleSheet("color: #FBBF24; font-size: 12px;")
            self.lbl_rail_status.setText("Enable phone permissions")
        else:
            self.lbl_rail_status.setStyleSheet("color: #94A3B8; font-size: 12px;")
            self.lbl_rail_status.setText("Waiting for phone...")

    def _launch_mirror(self, serial: str) -> None:
        if self.engine.is_running:
            self.switch_page(1)
            return

        uhid_ok = self._last_report.uhid_ok if self._last_report else True
        cfg = StreamConfig(
            serial=serial,
            max_size=int(self.config.get("max_size", 0)),
            video_bit_rate=int(self.config.get("video_bit_rate", 20_000_000)),
            max_fps=int(self.config.get("max_fps", 60)),
            video_codec=str(self.config.get("video_codec", "h264")),
            audio_enabled=bool(self.config.get("audio_enabled", True)),
            audio_codec=str(self.config.get("audio_codec", "opus")),
            audio_dup=bool(self.config.get("audio_dup", False)),
            stay_awake=bool(self.config.get("stay_awake", True)),
            show_touches=bool(self.config.get("show_touches", False)),
            turn_screen_off=bool(self.config.get("turn_screen_off", False)),
            keyboard_mode=str(self.config.get("keyboard_mode", "auto")),
            uhid_supported=uhid_ok,
        )

        self.engine.audio_sink.set_volume(int(self.config.get("audio_volume", 100)))
        self.engine.audio_sink.set_muted(bool(self.config.get("audio_muted", False)))

        ok, msg = self.engine.start(cfg)
        if not ok:
            QMessageBox.critical(self, "Could Not Start Mirroring", msg)
            return

        self.setup_page.set_streaming_active(True)
        self.lbl_rail_status.setStyleSheet("color: #22D3EE; font-size: 12px;")
        self.lbl_rail_status.setText(f"Live: {serial}")
        self.switch_page(1)

    def _stop_mirror(self) -> None:
        self.mirror_page.canvas.release_all()
        self.engine.stop(reason="Stopped by user")

    def _submit_frame(self, pkt: FramePacket) -> None:
        with self._frame_lock:
            should_wake = self._pending_frame is None
            self._pending_frame = pkt
        if should_wake:
            self.frame_ready.emit()

    def _on_frame(self) -> None:
        with self._frame_lock:
            pkt = self._pending_frame
            self._pending_frame = None
        if pkt is not None:
            self.mirror_page.canvas.set_frame(pkt)

    def _on_resolution(self, w: int, h: int) -> None:
        self.keymap.set_video_size(w, h)
        self.mirror_page.canvas.overlay.update()

    def _on_stats(self, st: StreamStats) -> None:
        self.mirror_page.update_stats(st)

    def _on_status_msg(self, text: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.settings_page.append_log(f"[{stamp}] {text}")

    def _on_phone_clipboard(self, text: str) -> None:
        cb = QApplication.clipboard()
        if cb.text() != text:
            cb.setText(text)

    def _on_stream_stopped(self, reason: str) -> None:
        self.mirror_page.canvas.release_all()
        self.mirror_page.canvas.clear_frame()
        self.mirror_page.lbl_stats.setText(f"Stopped: {reason}")
        self.setup_page.set_streaming_active(False)
        self._on_status_msg(f"Session ended: {reason}")
        self.refresh_readiness()

    def closeEvent(self, ev) -> None:
        self._poll_timer.stop()
        self.mirror_page.canvas.release_all()
        self.engine.stop(reason="Window closed")
        super().closeEvent(ev)
