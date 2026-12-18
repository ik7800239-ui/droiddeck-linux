# DroidDeck — Lightweight PyQt5 scrcpy Mirror, Audio & Transparent Keymapper

Run your real Android phone games and apps on Linux (**including Core 2 Duo + 2GB RAM PCs**) with **native mobile graphics**, **mobile-to-PC audio streaming**, **working physical keyboard + mouse**, and a **modern transparent drag-and-drop game keymapping overlay** powered directly by the `scrcpy v5.0.1` protocol.

## Quick Start on Linux PC

```bash
unzip DroidDeck.zip -d ~/DroidDeck
cd ~/DroidDeck
chmod +x setup.sh run.sh create_shortcut.sh
./setup.sh
./run.sh
```

## Key Features

- **Lightweight PyQt5 + Low-RAM Optimized**: Uses system `python3-pyqt5` (`apt`), single-slot frame coalescing (zero frame buildup on 2GB RAM), and supports both **PyAV** and **system `ffmpeg` pipe fallback** if `PyAV` is unavailable on older CPUs.
- **Native Mobile Graphics (Same-to-Same)**: Streams H.264 / H.265 at native mobile resolution (`max_size=0`, up to `32 Mbps` & `60/90/120 FPS`). Auto-tunes scaling for 2-core CPUs (`Core 2 Duo`) while keeping crisp Native resolution selectable.
- **Mobile Audio to PC Speakers**: Native `scrcpy` v5.0.1 `Opus` / `Raw PCM` (zero-CPU decode) 48kHz stereo audio streaming over PipeWire (`pw-cat`), PulseAudio (`paplay`), ALSA (`aplay`), or Qt5 Multimedia (requires Android 11+ on phone).
- **Why Keyboard Works Here (Fixed!)**:
  1. Uses **UHID Virtual Hardware Keyboard** (`/dev/uhid`) over the `scrcpy` control socket as primary — bypassing OEM security blocks for typing and shortcuts, with automatic Android `INJECT_KEYCODE` + `INJECT_TEXT` fallback.
  2. Uses direct **binary `scrcpy` multi-touch (`TYPE_INJECT_TOUCH_EVENT`)** instead of slow `adb shell input tap` — supporting simultaneous WASD + Aim + Fire + Jump holds at <5ms latency.
  3. Prevents Qt from stealing `Tab`, `Esc`, `Space`, and `Arrow` keys for widget focus traversal.
- **Transparent Keymapping Overlay + Visual Editor**:
  - Translucent frosted glass badges directly inside the mirror viewport (works on both X11 and Wayland).
  - Adjustable opacity (`0%–90%`), live thumbstick & press glow, built-in presets (**Free Fire / Battle Royale**, **BGMI / PUBG Mobile**, **Subway Surfers**, **Hill Climb Racing**, **MOBA**).
  - Press **`F1`** to toggle **Direct Typing Mode <-> Game Keymap Mode**, **`F2`** to open **Edit Keys** (drag & drop onto mobile UI buttons), **`~`** or **`F3`** to toggle **360° FPS Mouse-Aim Lock** (`Esc` to free cursor), **`Ctrl+Shift+V`** to paste PC clipboard to phone.
- **Guided Phone Setup Checklist**:
  - Automatically detects your phone brand (**Xiaomi/MIUI/HyperOS**, **Realme/Oppo/OnePlus**, **Vivo/iQOO**, **Samsung**, etc.), checks `/dev/uhid`, `INJECT_EVENTS`, USB Debugging, and Android Audio readiness, tells you exactly what toggles to turn ON, and unlocks **TURN ON & START MIRRORING** once ready.
