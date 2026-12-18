"""Modern dark Obsidian Slate & Electric Cyan QSS theme for DroidDeck."""

COLORS = {
    "bg_root": "#090D16",
    "bg_rail": "#0E1422",
    "bg_card": "#131B2C",
    "bg_elevated": "#192338",
    "bg_input": "#0C121E",
    "border": "#243047",
    "border_bright": "#334155",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "accent": "#06B6D4",
    "accent_hover": "#22D3EE",
    "emerald": "#10B981",
    "emerald_hover": "#34D399",
    "amber": "#F59E0B",
    "rose": "#F43F5E",
    "indigo": "#6366F1",
}

APP_QSS = """
QMainWindow, QWidget#RootWidget {
    background-color: #090D16;
    color: #F1F5F9;
    font-family: "Inter", "Cantarell", "Noto Sans", "Ubuntu", sans-serif;
    font-size: 13px;
}

QWidget#NavRail {
    background-color: #0E1422;
    border-right: 1px solid #1E293B;
}

QFrame#Card {
    background-color: #131B2C;
    border: 1px solid #243047;
    border-radius: 12px;
}

QFrame#SubCard {
    background-color: #0E1523;
    border: 1px solid #1E293B;
    border-radius: 10px;
}

QFrame#GateBar {
    background-color: #101829;
    border-top: 1px solid #243047;
}

QFrame#HudBar {
    background-color: #111827;
    border-bottom: 1px solid #1F2937;
}

QFrame#BottomNavBar {
    background-color: #0E1422;
    border-top: 1px solid #1F2937;
}

QLabel#TitleLarge {
    font-size: 21px;
    font-weight: 700;
    color: #F8FAFC;
}

QLabel#TitleSection {
    font-size: 15px;
    font-weight: 700;
    color: #E2E8F0;
}

QLabel#Muted {
    color: #94A3B8;
    font-size: 12px;
}

QLabel#BadgeOk {
    background-color: rgba(16, 185, 129, 0.16);
    color: #34D399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    border-radius: 9px;
    padding: 3px 10px;
    font-weight: 700;
    font-size: 11px;
}

QLabel#BadgeWarn {
    background-color: rgba(245, 158, 11, 0.16);
    color: #FBBF24;
    border: 1px solid rgba(245, 158, 11, 0.35);
    border-radius: 9px;
    padding: 3px 10px;
    font-weight: 700;
    font-size: 11px;
}

QLabel#BadgeErr {
    background-color: rgba(244, 63, 94, 0.16);
    color: #FB7185;
    border: 1px solid rgba(244, 63, 94, 0.35);
    border-radius: 9px;
    padding: 3px 10px;
    font-weight: 700;
    font-size: 11px;
}

QLabel#BadgeInfo {
    background-color: rgba(6, 182, 212, 0.15);
    color: #22D3EE;
    border: 1px solid rgba(6, 182, 212, 0.35);
    border-radius: 9px;
    padding: 3px 10px;
    font-weight: 700;
    font-size: 11px;
}

QPushButton {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #273549;
    border-color: #475569;
}
QPushButton:pressed {
    background-color: #0F172A;
}
QPushButton:disabled {
    background-color: #131B2C;
    color: #475569;
    border-color: #1E293B;
}

QPushButton#NavBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
    text-align: left;
    padding: 10px 14px;
    color: #94A3B8;
    font-weight: 600;
}
QPushButton#NavBtn:hover {
    background-color: #162033;
    color: #F1F5F9;
}
QPushButton#NavBtn:checked {
    background-color: rgba(6, 182, 212, 0.15);
    border: 1px solid rgba(6, 182, 212, 0.45);
    color: #22D3EE;
}

QPushButton#PrimaryBtn {
    background-color: #0891B2;
    border: 1px solid #06B6D4;
    color: #FFFFFF;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background-color: #06B6D4;
}

QPushButton#LaunchBtn {
    background-color: #059669;
    border: 1px solid #10B981;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 11px 24px;
    border-radius: 10px;
}
QPushButton#LaunchBtn:hover {
    background-color: #10B981;
}
QPushButton#LaunchBtn:disabled {
    background-color: #1E293B;
    border-color: #334155;
    color: #64748B;
}

QPushButton#DangerBtn {
    background-color: rgba(244, 63, 94, 0.18);
    border: 1px solid rgba(244, 63, 94, 0.45);
    color: #FDA4AF;
    font-weight: 700;
}
QPushButton#DangerBtn:hover {
    background-color: #E11D48;
    color: #FFFFFF;
}

QPushButton#SegBtn {
    background-color: #161F30;
    border: 1px solid #243047;
    border-radius: 7px;
    padding: 5px 11px;
    font-size: 12px;
    color: #94A3B8;
}
QPushButton#SegBtn:checked {
    background-color: rgba(6, 182, 212, 0.22);
    border-color: #06B6D4;
    color: #22D3EE;
}

QComboBox, QLineEdit, QSpinBox {
    background-color: #0C121E;
    color: #F1F5F9;
    border: 1px solid #293548;
    border-radius: 8px;
    padding: 6px 10px;
}
QComboBox:focus, QLineEdit:focus {
    border-color: #06B6D4;
}
QComboBox QAbstractItemView {
    background-color: #131B2C;
    color: #F1F5F9;
    selection-background-color: #0891B2;
    border: 1px solid #334155;
}

QCheckBox {
    spacing: 8px;
    color: #E2E8F0;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid #475569;
    background-color: #0C121E;
}
QCheckBox::indicator:checked {
    background-color: #06B6D4;
    border-color: #22D3EE;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #1E293B;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #22D3EE;
    width: 14px;
    height: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QSlider::sub-page:horizontal {
    background: #0891B2;
    border-radius: 3px;
}

QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    background: #090D16;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #293548;
    border-radius: 4px;
    min-height: 24px;
}
QPlainTextEdit {
    background-color: #0A0F1A;
    color: #CBD5E1;
    border: 1px solid #1E293B;
    border-radius: 8px;
    font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: 11.5px;
}
"""
