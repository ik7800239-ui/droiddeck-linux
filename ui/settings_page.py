"""Graphics, audio, keyboard backend, and diagnostics log settings page."""
from __future__ import annotations

from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.config import ConfigManager


class SettingsPage(QWidget):
    """Settings and live scrcpy diagnostics view."""

    def __init__(self, config: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 22, 24, 24)
        lay.setSpacing(14)

        title = QLabel("Settings & Diagnostics")
        title.setObjectName("TitleLarge")
        sub = QLabel("Tune video sharpness, audio codec, keyboard injection mode, and inspect live stream logs.")
        sub.setObjectName("Muted")
        lay.addWidget(title)
        lay.addWidget(sub)

        # ── Video / Graphics Card ──
        vc = self._card(lay, "Video & Mobile-Identical Graphics")
        self.combo_res = self._row_combo(
            vc,
            "Max Resolution:",
            [
                ("Native (Same as Mobile)", 0),
                ("1440p Crisp", 1440),
                ("1080p Balanced", 1080),
                ("720p Low-Spec PC", 720),
            ],
            int(self.config.get("max_size", 0)),
            lambda v: self.config.set("max_size", v),
        )
        self.combo_bps = self._row_combo(
            vc,
            "Video Bitrate:",
            [
                ("32 Mbps (Ultra Lossless)", 32_000_000),
                ("20 Mbps (High Native)", 20_000_000),
                ("12 Mbps (Balanced)", 12_000_000),
                ("6 Mbps (Wi-Fi / Low-Spec)", 6_000_000),
            ],
            int(self.config.get("video_bit_rate", 20_000_000)),
            lambda v: self.config.set("video_bit_rate", v),
        )
        self.combo_fps = self._row_combo(
            vc,
            "Target FPS:",
            [
                ("120 FPS", 120),
                ("90 FPS", 90),
                ("60 FPS (Recommended)", 60),
                ("Unlimited (Native)", 0),
            ],
            int(self.config.get("max_fps", 60)),
            lambda v: self.config.set("max_fps", v),
        )
        self.combo_vcodec = self._row_combo(
            vc,
            "Video Codec:",
            [("H.264 (Fastest Compatibility)", "h264"), ("H.265 / HEVC (Sharper at same bitrate)", "hevc")],
            str(self.config.get("video_codec", "h264")),
            lambda v: self.config.set("video_codec", v),
        )
        self.chk_smooth = QCheckBox("High-quality bilinear image smoothing (recommended)")
        self.chk_smooth.setChecked(bool(self.config.get("smooth_scaling", True)))
        self.chk_smooth.toggled.connect(lambda v: self.config.set("smooth_scaling", v))
        vc.addWidget(self.chk_smooth)

        # ── Audio & Keyboard Card ──
        ac = self._card(lay, "Mobile Audio & Keyboard Control Engine")
        self.combo_acodec = self._row_combo(
            ac,
            "Audio Codec:",
            [
                ("Opus 48kHz Stereo (Recommended)", "opus"),
                ("Raw PCM 48kHz (Zero-CPU for USB)", "raw"),
                ("AAC", "aac"),
                ("FLAC Lossless", "flac"),
            ],
            str(self.config.get("audio_codec", "opus")),
            lambda v: self.config.set("audio_codec", v),
        )
        self.chk_audio_dup = QCheckBox("Play sound on BOTH Phone speaker and Computer (Android 13+)")
        self.chk_audio_dup.setChecked(bool(self.config.get("audio_dup", False)))
        self.chk_audio_dup.toggled.connect(lambda v: self.config.set("audio_dup", v))
        ac.addWidget(self.chk_audio_dup)

        self.combo_kb = self._row_combo(
            ac,
            "Keyboard Mode:",
            [
                ("Auto (UHID Hardware Keyboard + SDK Fallback)", "auto"),
                ("UHID Hardware Keyboard Only (Bypasses MIUI blocks)", "uhid"),
                ("Android SDK Keycode + Text", "sdk"),
            ],
            str(self.config.get("keyboard_mode", "auto")),
            lambda v: self.config.set("keyboard_mode", v),
        )
        self.chk_awake = QCheckBox("Keep phone awake while connected via USB")
        self.chk_awake.setChecked(bool(self.config.get("stay_awake", True)))
        self.chk_awake.toggled.connect(lambda v: self.config.set("stay_awake", v))
        ac.addWidget(self.chk_awake)

        self.chk_touches = QCheckBox("Show visual touch taps on phone screen")
        self.chk_touches.setChecked(bool(self.config.get("show_touches", False)))
        self.chk_touches.toggled.connect(lambda v: self.config.set("show_touches", v))
        ac.addWidget(self.chk_touches)

        # ── Shortcuts Reference ──
        sc = self._card(lay, "Keyboard Shortcuts")
        sc_lbl = QLabel(
            "• F1 : Switch between Direct Typing Mode and Game Keymap Mode\n"
            "• F2 : Open / Close Visual Keymap Editor (Drag & drop transparent buttons)\n"
            "• ~ (Grave) : Toggle FPS Mouse-Aim Crosshair Lock (when preset has Aim node)\n"
            "• Esc : Free Mouse Aim Lock (Game Mode) or send Esc (Direct Mode)\n"
            "• Ctrl + Shift + V : Paste Linux PC clipboard directly into Android\n"
            "• Right-Click / Middle-Click (Direct Mode) : Android Back / Home"
        )
        sc_lbl.setStyleSheet("color: #CBD5E1; line-height: 1.5;")
        sc_lbl.setWordWrap(True)
        sc.addWidget(sc_lbl)

        # ── Live Logs ──
        lc = self._card(lay, "Diagnostics & Stream Logs")
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(180)
        lc.addWidget(self.log_box)
        btn_clr = QPushButton("Clear Logs")
        btn_clr.clicked.connect(self.log_box.clear)
        lc.addWidget(btn_clr, 0)

        lay.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll)

    def _card(self, parent: QVBoxLayout, title: str) -> QVBoxLayout:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lbl = QLabel(title)
        lbl.setObjectName("TitleSection")
        lay.addWidget(lbl)
        parent.addWidget(card)
        return lay

    def _row_combo(self, parent: QVBoxLayout, label: str, items: list[tuple[str, object]], current_val, on_change) -> QComboBox:
        row = QHBoxLayout()
        lbl = QLabel(label)
        lbl.setMinimumWidth(150)
        cb = QComboBox()
        sel_idx = 0
        for idx, (text, val) in enumerate(items):
            cb.addItem(text, val)
            if val == current_val:
                sel_idx = idx
        cb.setCurrentIndex(sel_idx)
        cb.currentIndexChanged.connect(lambda i: on_change(cb.itemData(i)))
        row.addWidget(lbl)
        row.addWidget(cb, 1)
        parent.addLayout(row)
        return cb

    def append_log(self, line: str) -> None:
        self.log_box.appendPlainText(line)
