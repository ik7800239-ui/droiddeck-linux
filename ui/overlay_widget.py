"""Modern transparent keymapping HUD overlay and visual drag-and-drop editor."""
from __future__ import annotations

import math
import time
from typing import Callable

from PyQt5.QtCore import QEvent, QPointF, QRect, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from core.keycodes import key_display_label, resolve_qt_key_name
from core.keymap_engine import KeymapEngine, KeymapNode


class OverlayWidget(QWidget):
    """Translucent HUD overlay drawn directly over the mirrored phone video rect."""

    def __init__(
        self,
        keymap_engine: KeymapEngine,
        on_profile_saved: Callable[[], None] | None = None,
        on_exit_edit: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = keymap_engine
        self.on_profile_saved = on_profile_saved
        self.on_exit_edit = on_exit_edit

        self.video_rect = QRect(0, 0, 1, 1)
        self.hud_opacity: float = 0.48
        self.hud_visible: bool = True
        self.edit_mode: bool = False

        self._selected_id: str | None = None
        self._drag_target: str | None = None  # "center" | "end" | "radius"
        self._listening_for_key: bool = False

        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._build_edit_bar()

    def _build_edit_bar(self) -> None:
        self.edit_bar = QWidget(self)
        self.edit_bar.setObjectName("EditToolbar")
        self.edit_bar.setStyleSheet(
            "QWidget#EditToolbar { background: rgba(15, 23, 42, 0.90); border: 1px solid #334155; border-radius: 10px; }"
            "QPushButton { background: #1E293B; color: #F1F5F9; border: 1px solid #334155; border-radius: 6px; padding: 5px 10px; font-size: 11.5px; font-weight: 600; }"
            "QPushButton:hover { background: #0891B2; border-color: #22D3EE; }"
        )
        lay = QHBoxLayout(self.edit_bar)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(6)

        for label, kind in [
            ("+ Tap", "tap"),
            ("+ WASD", "dpad"),
            ("+ Aim", "aim"),
            ("+ Swipe", "swipe"),
            ("+ 2xTap", "double_tap"),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _, k=kind: self._add_node(k))
            lay.addWidget(btn)

        self.btn_rebind = QPushButton("Rebind Key")
        self.btn_rebind.clicked.connect(self._start_rebind)
        lay.addWidget(self.btn_rebind)

        btn_del = QPushButton("Delete")
        btn_del.setStyleSheet(
            "QPushButton { background: rgba(244,63,94,0.22); border-color: rgba(244,63,94,0.5); color: #FDA4AF; }"
            "QPushButton:hover { background: #E11D48; color: #FFF; }"
        )
        btn_del.clicked.connect(self._delete_selected)
        lay.addWidget(btn_del)

        btn_save = QPushButton("Save & Done")
        btn_save.setStyleSheet(
            "QPushButton { background: #059669; border-color: #10B981; color: #FFF; }"
            "QPushButton:hover { background: #10B981; }"
        )
        btn_save.clicked.connect(self._save_and_done)
        lay.addWidget(btn_save)

        self.edit_bar.adjustSize()
        self.edit_bar.setVisible(False)

        self.lbl_edit_hint = QLabel("Drag icons onto game buttons · Double-click to rebind", self)
        self.lbl_edit_hint.setAlignment(Qt.AlignCenter)
        self.lbl_edit_hint.setStyleSheet(
            "background: rgba(15, 23, 42, 0.88); color: #E2E8F0; border: 1px solid #334155; "
            "border-radius: 8px; padding: 4px 12px; font-size: 11px; font-weight: 600;"
        )
        self.lbl_edit_hint.setVisible(False)

    def set_video_rect(self, rect: QRect) -> None:
        self.video_rect = rect
        self._position_edit_bar()
        self.update()

    def set_hud_opacity(self, opacity: float) -> None:
        self.hud_opacity = max(0.0, min(0.95, float(opacity)))
        self.update()

    def set_hud_visible(self, visible: bool) -> None:
        self.hud_visible = bool(visible)
        self.update()

    def set_edit_mode(self, enabled: bool) -> None:
        self.edit_mode = bool(enabled)
        self._listening_for_key = False
        self._drag_target = None
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not enabled)
        self.edit_bar.setVisible(enabled)
        self.lbl_edit_hint.setVisible(enabled)
        self._position_edit_bar()
        if enabled:
            self.setFocus()
            self._update_hint("Drag buttons onto mobile controls · Double-click a button to rebind key")
        self.update()

    def _position_edit_bar(self) -> None:
        if not self.edit_bar.isVisible():
            return
        self.edit_bar.adjustSize()
        bw = min(self.width() - 16, self.edit_bar.sizeHint().width())
        bh = self.edit_bar.sizeHint().height()
        bx = max(8, (self.width() - bw) // 2)
        by = max(8, self.height() - bh - 10)
        self.edit_bar.setGeometry(bx, by, bw, bh)

        self.lbl_edit_hint.adjustSize()
        hw = min(self.width() - 24, self.lbl_edit_hint.sizeHint().width() + 8)
        hh = self.lbl_edit_hint.sizeHint().height()
        self.lbl_edit_hint.setGeometry(max(12, (self.width() - hw) // 2), 10, hw, hh)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_edit_bar()

    def _to_screen(self, nx: float, ny: float) -> QPointF:
        r = self.video_rect
        return QPointF(r.x() + nx * r.width(), r.y() + ny * r.height())

    def _to_norm(self, pt: QPointF) -> tuple[float, float]:
        r = self.video_rect
        nx = max(0.02, min(0.98, (pt.x() - r.x()) / max(1, r.width())))
        ny = max(0.02, min(0.98, (pt.y() - r.y()) / max(1, r.height())))
        return nx, ny

    def _update_hint(self, text: str) -> None:
        self.lbl_edit_hint.setText(text)
        self._position_edit_bar()

    # ── Edit Actions ──────────────────────────────────────────────────────

    def _add_node(self, kind: str) -> None:
        prof = self.engine.active_profile
        nid = f"{kind}_{int(time.time() * 1000) % 100000}"
        if kind == "dpad":
            node = KeymapNode(id=nid, kind="dpad", nx=0.20, ny=0.68, radius=0.11, label="Move")
        elif kind == "aim":
            node = KeymapNode(id=nid, kind="aim", nx=0.68, ny=0.45, key="Grave", sensitivity=1.0, label="Aim (~)")
        elif kind == "swipe":
            node = KeymapNode(id=nid, kind="swipe", nx=0.50, ny=0.60, nx2=0.50, ny2=0.36, key="Space", label="Swipe")
        elif kind == "double_tap":
            node = KeymapNode(id=nid, kind="double_tap", nx=0.50, ny=0.50, key="Q", label="2xTap")
        else:
            node = KeymapNode(id=nid, kind="tap", nx=0.50, ny=0.50, key="F", label="Action")
        prof.nodes.append(node)
        self._selected_id = nid
        self._listening_for_key = kind in ("tap", "swipe", "double_tap", "aim")
        if self._listening_for_key:
            self.setFocus()
            self._update_hint("Press any keyboard key now to bind this button!")
        self.update()

    def _start_rebind(self) -> None:
        if not self._selected_id:
            self._update_hint("Click a button first, then click Rebind Key")
            return
        self._listening_for_key = True
        self.setFocus()
        self._update_hint("Listening: press any keyboard key or Shift+Click mouse button...")

    def event(self, ev: QEvent) -> bool:
        if self.edit_mode and self._listening_for_key and ev.type() == QEvent.KeyPress:
            self.keyPressEvent(ev)
            return True
        return super().event(ev)

    def _delete_selected(self) -> None:
        if not self._selected_id:
            return
        prof = self.engine.active_profile
        prof.nodes = [n for n in prof.nodes if n.id != self._selected_id]
        self._selected_id = None
        self._listening_for_key = False
        self.update()

    def _save_and_done(self) -> None:
        self.engine.save_profile(self.engine.active_profile)
        if self.on_profile_saved:
            self.on_profile_saved()
        if self.on_exit_edit:
            self.on_exit_edit()

    # ── Mouse & Key Events (Edit Mode Only) ───────────────────────────────

    def mousePressEvent(self, ev: QMouseEvent) -> None:
        if not self.edit_mode:
            ev.ignore()
            return
        pos = ev.localPos()

        if self._listening_for_key and self._selected_id:
            btn_name = {
                Qt.LeftButton: "MouseLeft",
                Qt.RightButton: "MouseRight",
                Qt.MiddleButton: "MouseMiddle",
            }.get(ev.button(), "")
            if btn_name and (ev.modifiers() & Qt.ShiftModifier):
                self._apply_rebind(btn_name)
                return

        prof = self.engine.active_profile
        for node in reversed(prof.nodes):
            c = self._to_screen(node.nx, node.ny)
            if node.kind == "swipe":
                e = self._to_screen(node.nx2, node.ny2)
                if math.hypot(pos.x() - e.x(), pos.y() - e.y()) <= 18:
                    self._selected_id = node.id
                    self._drag_target = "end"
                    self.update()
                    return
            if node.kind == "dpad":
                rad_px = node.radius * self.video_rect.width()
                dist = math.hypot(pos.x() - c.x(), pos.y() - c.y())
                if abs(dist - rad_px) <= 14:
                    self._selected_id = node.id
                    self._drag_target = "radius"
                    self.update()
                    return
                if dist <= rad_px:
                    self._selected_id = node.id
                    self._drag_target = "center"
                    self.update()
                    return
            elif math.hypot(pos.x() - c.x(), pos.y() - c.y()) <= 26:
                self._selected_id = node.id
                self._drag_target = "center"
                self.update()
                return

        self._selected_id = None
        self._listening_for_key = False
        self.update()

    def mouseDoubleClickEvent(self, ev: QMouseEvent) -> None:
        if not self.edit_mode:
            return
        if self._selected_id:
            self._start_rebind()

    def mouseMoveEvent(self, ev: QMouseEvent) -> None:
        if not self.edit_mode or not self._selected_id or not self._drag_target:
            return
        node = next((n for n in self.engine.active_profile.nodes if n.id == self._selected_id), None)
        if node is None:
            return
        pos = ev.localPos()
        nx, ny = self._to_norm(pos)
        if self._drag_target == "center":
            node.nx, node.ny = nx, ny
        elif self._drag_target == "end":
            node.nx2, node.ny2 = nx, ny
        elif self._drag_target == "radius":
            c = self._to_screen(node.nx, node.ny)
            dist = math.hypot(pos.x() - c.x(), pos.y() - c.y())
            node.radius = max(0.05, min(0.24, dist / max(1, self.video_rect.width())))
        self.update()

    def mouseReleaseEvent(self, ev: QMouseEvent) -> None:
        self._drag_target = None

    def keyPressEvent(self, ev) -> None:
        if not self.edit_mode:
            ev.ignore()
            return
        if ev.key() == Qt.Key_Delete and not self._listening_for_key:
            self._delete_selected()
            return
        if ev.key() == Qt.Key_F2:
            if self.on_exit_edit:
                self.on_exit_edit()
            return
        if self._listening_for_key and self._selected_id:
            kname = resolve_qt_key_name(ev.key(), ev.nativeScanCode())
            if kname:
                self._apply_rebind(kname)
            return
        super().keyPressEvent(ev)

    def _apply_rebind(self, kname: str) -> None:
        node = next((n for n in self.engine.active_profile.nodes if n.id == self._selected_id), None)
        if node:
            node.key = kname
            if not node.label or node.kind == "tap":
                node.label = kname
            self._listening_for_key = False
            self._update_hint(f"Bound '{node.label}' -> [{kname}] (Shift+Click for MouseLeft/Right)")
            self.update()

    # ── Painting Transparent HUD ──────────────────────────────────────────

    def paintEvent(self, ev) -> None:
        if (not self.hud_visible and not self.edit_mode) or self.video_rect.width() < 20:
            return
        alpha = 0.88 if self.edit_mode else self.hud_opacity
        if alpha <= 0.02 and not self.edit_mode:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        prof = self.engine.active_profile
        active_keys = self.engine.active_keys

        for node in prof.nodes:
            selected = self.edit_mode and (node.id == self._selected_id)
            if node.kind == "dpad":
                self._draw_dpad(p, node, alpha, selected)
            elif node.kind == "aim":
                self._draw_aim(p, node, alpha, selected)
            elif node.kind == "swipe":
                self._draw_swipe(p, node, alpha, selected, node.key in active_keys)
            else:
                self._draw_tap(p, node, alpha, selected, node.key in active_keys)

        if not self.edit_mode and self.engine.aim_engaged:
            pill_w, pill_h = 220, 26
            rx = self.video_rect.x() + (self.video_rect.width() - pill_w) / 2
            ry = self.video_rect.y() + 12
            p.setBrush(QColor(16, 185, 129, 175))
            p.setPen(QPen(QColor(52, 211, 153, 230), 1.2))
            p.drawRoundedRect(QRectF(rx, ry, pill_w, pill_h), 13, 13)
            p.setPen(QColor(255, 255, 255))
            p.setFont(QFont("Sans", 10, QFont.Bold))
            p.drawText(QRectF(rx, ry, pill_w, pill_h), Qt.AlignCenter, "AIM LOCKED · ~ or ESC to Free")

        p.end()

    def _draw_dpad(self, p: QPainter, node: KeymapNode, alpha: float, selected: bool) -> None:
        c = self._to_screen(node.nx, node.ny)
        rad = max(36.0, node.radius * self.video_rect.width())
        a_fill = int(95 * alpha)
        a_stroke = int(220 * alpha)

        p.setBrush(QColor(12, 18, 30, a_fill))
        stroke_col = QColor(34, 211, 238, 255) if selected else QColor(148, 163, 184, a_stroke)
        p.setPen(QPen(stroke_col, 2.2 if selected else 1.5))
        p.drawEllipse(c, rad, rad)

        p.setPen(QPen(QColor(148, 163, 184, int(90 * alpha)), 1.0, Qt.DashLine))
        p.drawLine(QPointF(c.x() - rad + 8, c.y()), QPointF(c.x() + rad - 8, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - rad + 8), QPointF(c.x(), c.y() + rad - 8))

        dx, dy = self.engine.dpad_vector
        knob = QPointF(c.x() + dx * (rad * 0.62), c.y() + dy * (rad * 0.62))
        moving = abs(dx) > 0.01 or abs(dy) > 0.01
        p.setBrush(QColor(6, 182, 212, int(225 * max(0.55, alpha))) if moving else QColor(148, 163, 184, int(130 * alpha)))
        p.setPen(QPen(QColor(255, 255, 255, int(200 * alpha)), 1.2))
        p.drawEllipse(knob, 13.0, 13.0)

        p.setFont(QFont("Sans", 9, QFont.Bold))
        dirs = [
            (node.up, 0, -rad + 14),
            (node.down, 0, rad - 14),
            (node.left, -rad + 14, 0),
            (node.right, rad - 14, 0),
        ]
        for k, ox, oy in dirs:
            is_on = k in self.engine.active_keys
            p.setPen(QColor(34, 211, 238, 255) if is_on else QColor(241, 245, 249, int(235 * alpha)))
            p.drawText(QRectF(c.x() + ox - 14, c.y() + oy - 9, 28, 18), Qt.AlignCenter, key_display_label(k))

    def _draw_aim(self, p: QPainter, node: KeymapNode, alpha: float, selected: bool) -> None:
        c = self._to_screen(node.nx, node.ny)
        engaged = self.engine.aim_engaged and not self.edit_mode
        col = QColor(16, 185, 129, 240) if engaged else (QColor(34, 211, 238, 255) if selected else QColor(245, 158, 11, int(225 * alpha)))

        p.setBrush(QColor(15, 23, 42, int(115 * max(0.5, alpha))))
        p.setPen(QPen(col, 2.0))
        p.drawEllipse(c, 19.0, 19.0)
        p.drawLine(QPointF(c.x() - 25, c.y()), QPointF(c.x() - 10, c.y()))
        p.drawLine(QPointF(c.x() + 10, c.y()), QPointF(c.x() + 25, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - 25), QPointF(c.x(), c.y() - 10))
        p.drawLine(QPointF(c.x(), c.y() + 10), QPointF(c.x(), c.y() + 25))

        p.setFont(QFont("Sans", 9, QFont.Bold))
        p.setPen(QColor(255, 255, 255, int(235 * max(0.6, alpha))))
        p.drawText(QRectF(c.x() - 32, c.y() + 21, 64, 16), Qt.AlignCenter, f"[{key_display_label(node.key)}] AIM")

    def _draw_tap(self, p: QPainter, node: KeymapNode, alpha: float, selected: bool, pressed: bool) -> None:
        c = self._to_screen(node.nx, node.ny)
        badge = key_display_label(node.key)
        r = 19.0

        if pressed and not self.edit_mode:
            p.setBrush(QColor(6, 182, 212, 210))
            p.setPen(QPen(QColor(165, 243, 252, 255), 2.2))
        elif selected:
            p.setBrush(QColor(14, 116, 144, 210))
            p.setPen(QPen(QColor(34, 211, 238, 255), 2.4))
        else:
            p.setBrush(QColor(12, 18, 30, int(155 * alpha)))
            p.setPen(QPen(QColor(203, 213, 225, int(210 * alpha)), 1.4))

        if node.kind == "double_tap":
            p.drawRoundedRect(QRectF(c.x() - 22, c.y() - 16, 44, 32), 10, 10)
        else:
            p.drawEllipse(c, r, r)

        p.setPen(QColor(255, 255, 255, int(245 * max(0.6, alpha))))
        p.setFont(QFont("Sans", 9, QFont.Bold))
        p.drawText(QRectF(c.x() - 22, c.y() - 12, 44, 24), Qt.AlignCenter, badge)

        if node.label and (self.edit_mode or alpha >= 0.30):
            p.setFont(QFont("Sans", 8))
            p.setPen(QColor(226, 232, 240, int(190 * max(0.55, alpha))))
            p.drawText(QRectF(c.x() - 36, c.y() + r + 1, 72, 14), Qt.AlignCenter, node.label)

    def _draw_swipe(self, p: QPainter, node: KeymapNode, alpha: float, selected: bool, pressed: bool) -> None:
        c1 = self._to_screen(node.nx, node.ny)
        c2 = self._to_screen(node.nx2, node.ny2)
        col = QColor(34, 211, 238, 245) if (pressed or selected) else QColor(148, 163, 184, int(195 * alpha))

        p.setPen(QPen(col, 2.2, Qt.DashLine))
        p.drawLine(c1, c2)

        ang = math.atan2(c2.y() - c1.y(), c2.x() - c1.x())
        arrow_len = 11.0
        a1 = QPointF(c2.x() - arrow_len * math.cos(ang - 0.45), c2.y() - arrow_len * math.sin(ang - 0.45))
        a2 = QPointF(c2.x() - arrow_len * math.cos(ang + 0.45), c2.y() - arrow_len * math.sin(ang + 0.45))
        path = QPainterPath(c2)
        path.lineTo(a1)
        path.lineTo(a2)
        path.closeSubpath()
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawPath(path)

        self._draw_tap(p, node, alpha, selected, pressed)
