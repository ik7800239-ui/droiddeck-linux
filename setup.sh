#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"

echo "======================================================"
echo "  DroidDeck Setup — Lightweight PyQt5 + scrcpy App"
echo "  Optimized for Core 2 Duo / 2GB RAM & Modern Linux"
echo "======================================================"

# 1. Install lightweight system packages (PyQt5 + ADB + FFmpeg + Audio)
if command -v apt-get >/dev/null 2>&1; then
    echo "[1/4] Detected Debian / Ubuntu / Mint / antiX -> installing system PyQt5 + ADB + FFmpeg..."
    sudo apt-get update
    sudo apt-get install -y \
        python3 python3-venv python3-pip curl \
        python3-pyqt5 python3-pyqt5.qtmultimedia \
        adb ffmpeg pulseaudio-utils alsa-utils
    # Optional system PyAV package (Debian 12+/Ubuntu 22.04+/antiX 23)
    sudo apt-get install -y python3-av 2>/dev/null || true
elif command -v dnf >/dev/null 2>&1; then
    echo "[1/4] Detected Fedora -> installing PyQt5 + ADB + FFmpeg..."
    sudo dnf install -y \
        python3 python3-pip curl python3-qt5 python3-qt5-multimedia \
        android-tools ffmpeg pulseaudio-utils alsa-utils || true
elif command -v pacman >/dev/null 2>&1; then
    echo "[1/4] Detected Arch / Manjaro -> installing PyQt5 + ADB + FFmpeg..."
    sudo pacman -S --needed --noconfirm \
        python python-pip curl python-pyqt5 qt5-multimedia \
        android-tools ffmpeg libpulse alsa-utils
else
    echo "[1/4] Unknown package manager — ensure python3, PyQt5, adb, and ffmpeg are installed."
fi

# 2. Virtual environment inheriting lightweight system PyQt5/PyAV packages
echo "[2/4] Configuring Python environment (.venv with --system-site-packages)..."
python3 -m venv --system-site-packages "$APP_DIR/.venv"
VENV_PY="$APP_DIR/.venv/bin/python"

if ! "$VENV_PY" -c "import PyQt5.QtWidgets" >/dev/null 2>&1; then
    echo "System PyQt5 not found; installing PyQt5 via pip..."
    "$VENV_PY" -m pip install --upgrade pip
    "$VENV_PY" -m pip install "PyQt5>=5.15.0"
fi

if ! "$VENV_PY" -c "import av" >/dev/null 2>&1; then
    echo "Checking prebuilt PyAV wheel (falls back to system ffmpeg if unavailable)..."
    "$VENV_PY" -m pip install --only-binary=:all: av 2>/dev/null || echo "Using system ffmpeg fallback decoder (low RAM mode)."
fi

# 3. Verify bundled scrcpy-server v5.0.1 (or download if missing)
SERVER_PATH="$APP_DIR/vendor/scrcpy-server-v5.0.1"
EXPECTED_SHA="764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536"
echo "[3/4] Checking scrcpy-server v5.0.1..."
mkdir -p "$APP_DIR/vendor"
if [ ! -f "$SERVER_PATH" ]; then
    echo "Downloading official scrcpy-server-v5.0.1..."
    curl -fsSL -o "$SERVER_PATH" \
        "https://github.com/Genymobile/scrcpy/releases/download/v5.0.1/scrcpy-server-v5.0.1"
fi
echo "$EXPECTED_SHA  $SERVER_PATH" | sha256sum -c -

# 4. Create desktop launcher shortcut
echo "[4/4] Creating Linux desktop shortcut..."
chmod +x "$APP_DIR/run.sh" "$APP_DIR/create_shortcut.sh"
"$APP_DIR/create_shortcut.sh"

echo ""
echo "Setup complete! Launch DroidDeck anytime with:"
echo "  ./run.sh"
echo "Or open 'DroidDeck' from your Linux Applications menu."
