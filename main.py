#!/usr/bin/env python3
"""DroidDeck entrypoint — Lightweight PyQt5 scrcpy Mirror, Audio & Transparent Keymapper."""
from __future__ import annotations

import os
import sys


def main() -> int:
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" and not os.environ.get("QT_QPA_PLATFORM"):
        # XWayland ensures QCursor.setPos() warping works smoothly for 360 FPS Mouse-Aim lock.
        os.environ["QT_QPA_PLATFORM"] = "xcb"

    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    from ui.main_window import DroidDeckWindow

    app = QApplication(sys.argv)
    app.setApplicationName("DroidDeck")
    if hasattr(app, "setDesktopFileName"):
        app.setDesktopFileName("droiddeck")

    win = DroidDeckWindow()
    win.show()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
