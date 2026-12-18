"""Live phone mirror viewport, transparent overlay host, and HUD controls."""
from __future__ import annotations

import time
from typing import Callable

from PyQt5.QtCore import QEvent, QPoint, QRect, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QImage, QKeyEvent, QMouseEvent, QPainter, QWheelEvent
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.config import SCREENSHOTS_DIR, ConfigManager
from core.control_protocol import (
    AMETA_ALT_ON,
    AMETA_CTRL_ON,
    AMETA_SHIFT_ON,
    AMOTION_EVENT_ACTION_DOWN,
    AMOTION_EVENT_ACTION_MOVE,
    AMOTION_EVENT_ACTION_UP,
    AMOTION_EVENT_BUTTON_PRIMARY,
    POINTER_ID_MOUSE,
)
from core.keycodes import resolve_qt_key_name
from core.keymap_engine import KeymapEngine
from core.scrcpy_engine import FramePacket, ScrcpyEngine, StreamStats
from ui.overlay_widget import OverlayWidget


def _qt_mods_to_android(mods: int) -> int:
    meta = 0
    if mods & Qt.ShiftModifier:
        meta |= AMETA_SHIFT_ON
    if mods & Qt.ControlModifier:
        meta |= AMETA_CTRL_ON
    if mods & Qt.AltModifier:
        meta |= AMETA_ALT_ON
    return meta


class MirrorCanvas(QWidget):
    """High-DPI aspect-preserving phone video canvas + unified mouse/keyboard dispatcher."""

    mode_changed = pyqtSignal(str)

    def __init__(
        self,
        engine: ScrcpyEngine,
        keymap: KeymapEngine,
        config: ConfigManager,
        on_edit_saved: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.keymap = keymap
        self.config = config

        self._frame_img: QImage | None = None
        self._frame_bytes: bytes = b""
        self.video_rect = QRect(0, 0, 1, 1)

        self.control_mode: str = "direct"  # direct | gamepad | edit
        self._mouse_down = False
        self._warping_cursor = False

        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 420)

        self.overlay = OverlayWidget(
            keymap_engine=keymap,
            on_profile_saved=on_edit_saved,
            on_exit_edit=lambda: self.set_control_mode("gamepad"),
            parent=self,
        )

    def set_frame(self, pkt: FramePacket) -> None:
        new_bytes = pkt.rgb_bytes
        new_img = QImage(
            new_bytes,
            pkt.width,
            pkt.height,
            pkt.line_size,
            QImage.Format_RGB888,
        )
        self._frame_img = new_img
        self._frame_bytes = new_bytes
        self._recalc_video_rect()
        self.update()
        if self.overlay.hud_visible:
            self.overlay.update()

    def clear_frame(self) -> None:
        self._frame_img = None
        self._frame_bytes = b""
        self.update()

    def save_screenshot(self) -> str | None:
        if self._frame_img is None:
            return None
        SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        path = SCREENSHOTS_DIR / f"DroidDeck_{time.strftime('%Y%m%d_%H%M%S')}.png"
        if self._frame_img.save(str(path), "PNG"):
            return str(path)
        return None

    def set_control_mode(self, mode: str) -> None:
        if mode == self.control_mode:
            return
        self.release_all()
        self.control_mode = mode
        self.overlay.set_edit_mode(mode == "edit")
        if mode != "edit":
            self.setFocus()
        self._sync_cursor_shape()
        self.mode_changed.emit(mode)

    def _sync_cursor_shape(self) -> None:
        if self.control_mode == "gamepad" and self.keymap.aim_engaged:
            self.setCursor(Qt.BlankCursor)
            self._warp_cursor_center()
        else:
            self.setCursor(Qt.ArrowCursor)

    def _warp_cursor_center(self) -> None:
        center = self.rect().center()
        global_center = self.mapToGlobal(center)
        self._warping_cursor = True
        QCursor.setPos(global_center)
        self._warping_cursor = False

    def _recalc_video_rect(self) -> None:
        if self._frame_img is None or self._frame_img.width() <= 0 or self._frame_img.height() <= 0:
            self.video_rect = self.rect()
            self.overlay.setGeometry(self.rect())
            self.overlay.set_video_rect(self.video_rect)
            return

        vw, vh = self._frame_img.width(), self._frame_img.height()
        aw, ah = max(1, self.width()), max(1, self.height())
        scale = min(aw / vw, ah / vh)
        dw = max(1, int(round(vw * scale)))
        dh = max(1, int(round(vh * scale)))
        dx = (aw - dw) // 2
        dy = (ah - dh) // 2
        self.video_rect = QRect(dx, dy, dw, dh)
        self.overlay.setGeometry(self.rect())
        self.overlay.set_video_rect(self.video_rect)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._recalc_video_rect()

    def _to_device_coords(self, pos) -> tuple[int, int] | None:
        dw, dh = self.engine.device_size
        if dw <= 0 or dh <= 0 or self.video_rect.width() <= 0 or self.video_rect.height() <= 0:
            return None
        rx = (pos.x() - self.video_rect.x()) / self.video_rect.width()
        ry = (pos.y() - self.video_rect.y()) / self.video_rect.height()
        px = max(0, min(dw - 1, int(round(rx * dw))))
        py = max(0, min(dh - 1, int(round(ry * dh))))
        return px, py

    def _touch_sender(self, action: int, pointer_id: int, x: int, y: int, pressure: float) -> None:
        self.engine.send_touch(action, pointer_id, x, y, pressure=pressure)

    # ── Critical Focus Guard: Prevents Qt from eating Tab/Arrows/Space ───

    def event(self, ev: QEvent) -> bool:
        if ev.type() == QEvent.KeyPress and self.control_mode != "edit":
            self.keyPressEvent(ev)  # type: ignore[arg-type]
            return True
        if ev.type() == QEvent.KeyRelease and self.control_mode != "edit":
            self.keyReleaseEvent(ev)  # type: ignore[arg-type]
            return True
        return super().event(ev)

    def focusOutEvent(self, ev) -> None:
        self.release_all()
        super().focusOutEvent(ev)

    def release_all(self) -> None:
        self.engine.release_all_inputs()
        self.keymap.release_all(self._touch_sender)
        self._mouse_down = False
        self.setCursor(Qt.ArrowCursor)
        self.overlay.update()

    # ── Keyboard Handling ─────────────────────────────────────────────────

    def keyPressEvent(self, ev: QKeyEvent) -> None:
        if ev.key() == Qt.Key_F1 and not ev.isAutoRepeat():
            next_mode = "direct" if self.control_mode == "gamepad" else "gamepad"
            self.set_control_mode(next_mode)
            return
        if ev.key() == Qt.Key_F2 and not ev.isAutoRepeat():
            next_mode = "gamepad" if self.control_mode == "edit" else "edit"
            self.set_control_mode(next_mode)
            return

        # Ctrl+Shift+V: paste Linux clipboard straight to Android
        if (
            not ev.isAutoRepeat()
            and (ev.modifiers() & Qt.ControlModifier)
            and (ev.modifiers() & Qt.ShiftModifier)
            and ev.key() == Qt.Key_V
        ):
            clip = QApplication.clipboard().text()
            if clip:
                self.engine.set_clipboard(clip, paste=True)
            return

        key_name = resolve_qt_key_name(ev.key(), ev.nativeScanCode())

        if self.control_mode == "gamepad":
            if ev.isAutoRepeat():
                return
            if ev.key() == Qt.Key_F3:
                self.keymap.toggle_aim_lock(self._touch_sender)
                self._sync_cursor_shape()
                self.overlay.update()
                return
            if ev.key() == Qt.Key_Escape and self.keymap.aim_engaged:
                self.keymap.toggle_aim_lock(self._touch_sender, force=False)
                self._sync_cursor_shape()
                self.overlay.update()
                return
            if key_name:
                was_aim = self.keymap.aim_engaged
                consumed = self.keymap.handle_key(key_name, True, self._touch_sender)
                if self.keymap.aim_engaged != was_aim:
                    self._sync_cursor_shape()
                if consumed:
                    self.overlay.update()
                    return

        # Direct Control (UHID handles key repeat on Android; SDK fallback uses Qt repeat)
        if self.control_mode == "direct":
            if ev.isAutoRepeat() and self.engine.is_uhid_active:
                return
            meta = _qt_mods_to_android(ev.modifiers())
            self.engine.send_key(
                key_name=key_name,
                pressed=True,
                metastate=meta,
                fallback_text=ev.text(),
            )

    def keyReleaseEvent(self, ev: QKeyEvent) -> None:
        if ev.isAutoRepeat():
            return
        key_name = resolve_qt_key_name(ev.key(), ev.nativeScanCode())
        if self.control_mode == "gamepad":
            if key_name and self.keymap.handle_key(key_name, False, self._touch_sender):
                self.overlay.update()
                return
        if self.control_mode == "direct" and key_name:
            self.engine.send_key(
                key_name=key_name,
                pressed=False,
                metastate=_qt_mods_to_android(ev.modifiers()),
            )

    # ── Mouse Handling ────────────────────────────────────────────────────

    def mousePressEvent(self, ev: QMouseEvent) -> None:
        self.setFocus()
        if self.control_mode == "edit":
            return

        if self.control_mode == "gamepad" and self.keymap.aim_engaged:
            mbtn = {
                Qt.LeftButton: "MouseLeft",
                Qt.RightButton: "MouseRight",
                Qt.MiddleButton: "MouseMiddle",
            }.get(ev.button(), "")
            if mbtn and self.keymap.handle_key(mbtn, True, self._touch_sender):
                self.overlay.update()
                return

        if ev.button() == Qt.RightButton:
            self.engine.send_back_or_screen_on()
            return
        if ev.button() == Qt.MiddleButton:
            self.engine.send_home()
            return
        if ev.button() == Qt.LeftButton:
            coords = self._to_device_coords(ev.localPos())
            if coords:
                self._mouse_down = True
                self.engine.send_touch(
                    AMOTION_EVENT_ACTION_DOWN,
                    POINTER_ID_MOUSE,
                    coords[0],
                    coords[1],
                    pressure=1.0,
                    action_button=AMOTION_EVENT_BUTTON_PRIMARY,
                    buttons=AMOTION_EVENT_BUTTON_PRIMARY,
                )

    def mouseMoveEvent(self, ev: QMouseEvent) -> None:
        if self.control_mode == "edit" or self._warping_cursor:
            return

        if self.control_mode == "gamepad" and self.keymap.aim_engaged:
            center = self.rect().center()
            pos = ev.localPos()
            dx = pos.x() - center.x()
            dy = pos.y() - center.y()
            if abs(dx) >= 1.0 or abs(dy) >= 1.0:
                self.keymap.handle_aim_delta(
                    dx, dy, self.video_rect.width(), self.video_rect.height(), self._touch_sender
                )
                self._warp_cursor_center()
            return

        if self._mouse_down:
            coords = self._to_device_coords(ev.localPos())
            if coords:
                self.engine.send_touch(
                    AMOTION_EVENT_ACTION_MOVE,
                    POINTER_ID_MOUSE,
                    coords[0],
                    coords[1],
                    pressure=1.0,
                    action_button=0,
                    buttons=AMOTION_EVENT_BUTTON_PRIMARY,
                )

    def mouseReleaseEvent(self, ev: QMouseEvent) -> None:
        if self.control_mode == "edit":
            return

        if self.control_mode == "gamepad" and self.keymap.aim_engaged:
            mbtn = {
                Qt.LeftButton: "MouseLeft",
                Qt.RightButton: "MouseRight",
                Qt.MiddleButton: "MouseMiddle",
            }.get(ev.button(), "")
            if mbtn and self.keymap.handle_key(mbtn, False, self._touch_sender):
                self.overlay.update()
                return

        if ev.button() == Qt.LeftButton and self._mouse_down:
            self._mouse_down = False
            coords = self._to_device_coords(ev.localPos())
            if coords:
                self.engine.send_touch(
                    AMOTION_EVENT_ACTION_UP,
                    POINTER_ID_MOUSE,
                    coords[0],
                    coords[1],
                    pressure=0.0,
                    action_button=AMOTION_EVENT_BUTTON_PRIMARY,
                    buttons=0,
                )

    def wheelEvent(self, ev: QWheelEvent) -> None:
        coords = self._to_device_coords(ev.pos())
        if not coords:
            return
        delta = ev.angleDelta()
        hs = max(-16.0, min(16.0, delta.x() / 120.0))
        vs = max(-16.0, min(16.0, delta.y() / 120.0))
        self.engine.send_scroll(coords[0], coords[1], hs, vs)

    def paintEvent(self, ev) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#05080F"))
        if self._frame_img is not None:
            if self.config.get("smooth_scaling", True):
                p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(self.video_rect, self._frame_img)
        else:
            p.setPen(QColor("#64748B"))
            p.drawText(
                self.rect(),
                Qt.AlignCenter,
                "Waiting for phone stream...\nConnect your phone in Phone Setup and click TURN ON & START MIRRORING.",
            )
        p.end()


class MirrorPage(QWidget):
    """Full-bleed mirror workspace with top control bar, overlay HUD, and bottom phone nav."""

    def __init__(
        self,
        engine: ScrcpyEngine,
        keymap: KeymapEngine,
        config: ConfigManager,
        on_stop_clicked: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.keymap = keymap
        self.config = config
        self.on_stop_clicked = on_stop_clicked
        self._screen_off = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Top HUD Bar ──
        hud = QFrame()
        hud.setObjectName("HudBar")
        hlay = QHBoxLayout(hud)
        hlay.setContentsMargins(10, 7, 10, 7)
        hlay.setSpacing(6)

        # Mode segmented buttons
        self.btn_mode_direct = QPushButton("Direct")
        self.btn_mode_direct.setObjectName("SegBtn")
        self.btn_mode_direct.setCheckable(True)
        self.btn_mode_direct.setChecked(True)
        self.btn_mode_direct.setFocusPolicy(Qt.NoFocus)

        self.btn_mode_game = QPushButton("Keymap [F1]")
        self.btn_mode_game.setObjectName("SegBtn")
        self.btn_mode_game.setCheckable(True)
        self.btn_mode_game.setFocusPolicy(Qt.NoFocus)

        self.btn_mode_edit = QPushButton("Edit [F2]")
        self.btn_mode_edit.setObjectName("SegBtn")
        self.btn_mode_edit.setCheckable(True)
        self.btn_mode_edit.setFocusPolicy(Qt.NoFocus)

        hlay.addWidget(self.btn_mode_direct)
        hlay.addWidget(self.btn_mode_game)
        hlay.addWidget(self.btn_mode_edit)

        # Profile selector
        self.combo_profile = QComboBox()
        self.combo_profile.setMinimumWidth(145)
        self.combo_profile.setMaximumWidth(210)
        self.combo_profile.setFocusPolicy(Qt.ClickFocus)
        self._reload_profiles()
        self.combo_profile.currentTextChanged.connect(self._on_profile_changed)
        hlay.addWidget(self.combo_profile)

        # Opacity slider
        hlay.addWidget(QLabel("HUD:"))
        self.slider_opacity = QSlider(Qt.Horizontal)
        self.slider_opacity.setRange(0, 90)
        self.slider_opacity.setValue(int(float(self.config.get("overlay_opacity", 0.48)) * 100))
        self.slider_opacity.setFixedWidth(65)
        self.slider_opacity.setFocusPolicy(Qt.NoFocus)
        self.slider_opacity.valueChanged.connect(self._on_opacity_changed)
        hlay.addWidget(self.slider_opacity)

        self.btn_eye = QPushButton("Show" if not self.config.get("overlay_visible", True) else "Hide")
        self.btn_eye.setCheckable(True)
        self.btn_eye.setChecked(bool(self.config.get("overlay_visible", True)))
        self.btn_eye.setFocusPolicy(Qt.NoFocus)
        self.btn_eye.toggled.connect(self._on_eye_toggled)
        hlay.addWidget(self.btn_eye)

        hlay.addStretch(1)

        # Audio controls
        self.btn_mute = QPushButton("Audio ON")
        self.btn_mute.setCheckable(True)
        self.btn_mute.setChecked(bool(self.config.get("audio_muted", False)))
        self.btn_mute.setFocusPolicy(Qt.NoFocus)
        self._update_mute_label(self.btn_mute.isChecked())
        self.btn_mute.toggled.connect(self._on_mute_toggled)
        hlay.addWidget(self.btn_mute)

        self.slider_vol = QSlider(Qt.Horizontal)
        self.slider_vol.setRange(0, 150)
        self.slider_vol.setValue(int(self.config.get("audio_volume", 100)))
        self.slider_vol.setFixedWidth(62)
        self.slider_vol.setFocusPolicy(Qt.NoFocus)
        self.slider_vol.valueChanged.connect(self._on_vol_changed)
        hlay.addWidget(self.slider_vol)

        btn_stop = QPushButton("Stop")
        btn_stop.setObjectName("DangerBtn")
        btn_stop.setFocusPolicy(Qt.NoFocus)
        btn_stop.clicked.connect(self.on_stop_clicked)
        hlay.addWidget(btn_stop)

        root.addWidget(hud)

        # ── Video Viewport ──
        self.canvas = MirrorCanvas(
            engine=self.engine,
            keymap=self.keymap,
            config=self.config,
            on_edit_saved=self._reload_profiles,
        )
        self.canvas.overlay.set_hud_opacity(self.slider_opacity.value() / 100.0)
        self.canvas.overlay.set_hud_visible(self.btn_eye.isChecked())
        self.canvas.mode_changed.connect(self._sync_mode_buttons)

        self.btn_mode_direct.clicked.connect(lambda: self.canvas.set_control_mode("direct"))
        self.btn_mode_game.clicked.connect(lambda: self.canvas.set_control_mode("gamepad"))
        self.btn_mode_edit.clicked.connect(lambda: self.canvas.set_control_mode("edit"))

        root.addWidget(self.canvas, 1)

        # ── Bottom Navigation & Telemetry Bar ──
        nav = QFrame()
        nav.setObjectName("BottomNavBar")
        nlay = QHBoxLayout(nav)
        nlay.setContentsMargins(10, 6, 10, 6)
        nlay.setSpacing(4)

        for label, cb in [
            ("Back", self.engine.send_back_or_screen_on),
            ("Home", self.engine.send_home),
            ("Recents", self.engine.send_app_switch),
            ("Rotate", self.engine.rotate_device),
            ("Notifs", self.engine.expand_notifications),
            ("Vol -", lambda: self.engine.send_volume(False)),
            ("Vol +", lambda: self.engine.send_volume(True)),
            ("Paste", self._paste_clipboard),
        ]:
            b = QPushButton(label)
            b.setFocusPolicy(Qt.NoFocus)
            b.setStyleSheet("padding: 4px 8px; font-size: 11px;")
            b.clicked.connect(cb)
            nlay.addWidget(b)

        self.btn_screen_pwr = QPushButton("Screen Off")
        self.btn_screen_pwr.setFocusPolicy(Qt.NoFocus)
        self.btn_screen_pwr.setStyleSheet("padding: 4px 8px; font-size: 11px;")
        self.btn_screen_pwr.clicked.connect(self._toggle_phone_screen)
        nlay.addWidget(self.btn_screen_pwr)

        btn_shot = QPushButton("Shot")
        btn_shot.setFocusPolicy(Qt.NoFocus)
        btn_shot.setStyleSheet("padding: 4px 8px; font-size: 11px;")
        btn_shot.clicked.connect(self._take_screenshot)
        nlay.addWidget(btn_shot)

        nlay.addStretch(1)
        self.lbl_stats = QLabel("Idle")
        self.lbl_stats.setObjectName("Muted")
        self.lbl_stats.setMinimumWidth(60)
        nlay.addWidget(self.lbl_stats)
        root.addWidget(nav)

    def _reload_profiles(self) -> None:
        self.combo_profile.blockSignals(True)
        self.combo_profile.clear()
        names = self.keymap.list_profile_names()
        self.combo_profile.addItems(names)
        active = str(self.config.get("active_profile", names[0] if names else ""))
        if active in names:
            self.combo_profile.setCurrentText(active)
            self.keymap.set_active_profile(active)
        self.combo_profile.blockSignals(False)

    def _on_profile_changed(self, name: str) -> None:
        if not name:
            return
        self.keymap.set_active_profile(name, self.canvas._touch_sender)
        self.config.set("active_profile", name)
        self.canvas.overlay.update()
        self.canvas.setFocus()

    def _sync_mode_buttons(self, mode: str) -> None:
        self.btn_mode_direct.setChecked(mode == "direct")
        self.btn_mode_game.setChecked(mode == "gamepad")
        self.btn_mode_edit.setChecked(mode == "edit")

    def _on_opacity_changed(self, val: int) -> None:
        op = val / 100.0
        self.config.set("overlay_opacity", op)
        self.canvas.overlay.set_hud_opacity(op)

    def _on_eye_toggled(self, checked: bool) -> None:
        self.btn_eye.setText("Hide" if checked else "Show")
        self.config.set("overlay_visible", checked)
        self.canvas.overlay.set_hud_visible(checked)

    def _update_mute_label(self, muted: bool) -> None:
        self.btn_mute.setText("Muted" if muted else "Audio ON")

    def _on_mute_toggled(self, muted: bool) -> None:
        self._update_mute_label(muted)
        self.config.set("audio_muted", muted)
        self.engine.audio_sink.set_muted(muted)

    def _on_vol_changed(self, val: int) -> None:
        self.config.set("audio_volume", val)
        self.engine.audio_sink.set_volume(val)

    def _toggle_phone_screen(self) -> None:
        self._screen_off = not self._screen_off
        self.engine.set_display_power(not self._screen_off)
        self.btn_screen_pwr.setText("Screen On" if self._screen_off else "Screen Off")

    def _take_screenshot(self) -> None:
        saved = self.canvas.save_screenshot()
        self.lbl_stats.setText(f"Saved: {saved}" if saved else "No frame to capture")

    def _paste_clipboard(self) -> None:
        txt = QApplication.clipboard().text()
        if txt:
            self.engine.set_clipboard(txt, paste=True)

    def update_stats(self, st: StreamStats) -> None:
        self.lbl_stats.setText(
            f"{st.fps:.1f} FPS · {st.mbps:.1f} Mbps · {st.width}x{st.height} · {st.keyboard_backend} · Audio: {st.audio_status}"
        )
