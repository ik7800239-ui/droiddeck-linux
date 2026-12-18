"""Full native scrcpy v5.0.1 client engine (video, audio, control, UHID keyboard)."""
from __future__ import annotations

import importlib.util
import random
import shutil
import socket
import struct
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

from core.adb_manager import AdbManager, find_free_tcp_port
from core.audio_engine import PcmSink, ScrcpyAudioDecoder
from core.config import SCRCPY_SERVER_VERSION, find_scrcpy_server
from core.control_protocol import (
    AKEY_EVENT_ACTION_DOWN,
    AKEY_EVENT_ACTION_UP,
    DEVICE_MSG_CLIPBOARD,
    MSG_COLLAPSE_PANELS,
    MSG_EXPAND_NOTIFICATION_PANEL,
    MSG_RESET_VIDEO,
    MSG_ROTATE_DEVICE,
    SC_HID_KEYBOARD_ID,
    DeviceMessageDecoder,
    UHIDKeyboardTracker,
    serialize_back_or_screen_on,
    serialize_inject_keycode,
    serialize_inject_scroll,
    serialize_inject_text,
    serialize_inject_touch,
    serialize_set_clipboard,
    serialize_set_display_power,
    serialize_simple,
    serialize_uhid_create,
    serialize_uhid_destroy,
)
from core.keycodes import KEY_NAME_TO_ANDROID, KEY_NAME_TO_HID, MODIFIER_KEY_TO_HID_BIT

REMOTE_SERVER_PATH = "/data/local/tmp/scrcpy-server.jar"
PACKET_FLAG_CONFIG = 1 << 62
SESSION_FLAG_BIT = 0x80

VIDEO_CODEC_NAMES = {
    0x68323634: "h264",
    0x68323635: "hevc",
    0x00617631: "av1",
}


def recv_exact(sock: socket.socket, n: int) -> bytes | None:
    """Read exactly n bytes from sock or return None on EOF/error."""
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except OSError:
            return None
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


@dataclass
class StreamConfig:
    serial: str
    max_size: int = 0
    video_bit_rate: int = 20_000_000
    max_fps: int = 60
    video_codec: str = "h264"
    audio_enabled: bool = True
    audio_codec: str = "opus"
    audio_dup: bool = False
    stay_awake: bool = True
    show_touches: bool = False
    turn_screen_off: bool = False
    keyboard_mode: str = "auto"  # auto | uhid | sdk
    uhid_supported: bool = True


@dataclass
class FramePacket:
    width: int
    height: int
    line_size: int
    rgb_bytes: bytes


@dataclass
class StreamStats:
    fps: float = 0.0
    mbps: float = 0.0
    width: int = 0
    height: int = 0
    device_name: str = ""
    audio_status: str = "Initializing"
    keyboard_backend: str = "UHID"


class ScrcpyEngine:
    """Manages ADB forward tunnel, scrcpy-server lifecycle, video/audio streams, and input injection."""

    def __init__(
        self,
        adb: AdbManager,
        on_frame: Callable[[FramePacket], None],
        on_resolution: Callable[[int, int], None],
        on_stats: Callable[[StreamStats], None],
        on_status: Callable[[str], None],
        on_clipboard: Callable[[str], None] | None = None,
        on_stopped: Callable[[str], None] | None = None,
    ) -> None:
        self.adb = adb
        self.on_frame = on_frame
        self.on_resolution = on_resolution
        self.on_stats = on_stats
        self.on_status = on_status
        self.on_clipboard = on_clipboard
        self.on_stopped = on_stopped

        self._running = False
        self._stop_event = threading.Event()
        self._cfg: StreamConfig | None = None
        self._server_proc: subprocess.Popen[str] | None = None
        self._forward_port: int | None = None

        self._video_sock: socket.socket | None = None
        self._audio_sock: socket.socket | None = None
        self._control_sock: socket.socket | None = None
        self._send_lock = threading.Lock()

        self._video_w = 0
        self._video_h = 0
        self._device_name = ""
        self._stats = StreamStats()

        self._uhid_tracker = UHIDKeyboardTracker(SC_HID_KEYBOARD_ID)
        self._uhid_active = False
        self._clipboard_seq = 1

        self.audio_sink = PcmSink(on_status=on_status)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_uhid_active(self) -> bool:
        return self._uhid_active

    @property
    def device_size(self) -> tuple[int, int]:
        return self._video_w, self._video_h

    def start(self, cfg: StreamConfig) -> tuple[bool, str]:
        """Push scrcpy-server, open ADB tunnel, and launch video/audio/control threads."""
        if self._running:
            return False, "Session already active"

        server_file = find_scrcpy_server()
        if not server_file:
            return False, f"scrcpy-server v{SCRCPY_SERVER_VERSION} not found."
        adb_exe = self.adb.refresh_adb_path()
        if not adb_exe:
            return False, "ADB executable not found."

        self._cfg = cfg
        self._stop_event.clear()
        self._running = True
        self._uhid_active = False
        self._uhid_tracker.reset_all()

        self.on_status("Pushing scrcpy-server to phone...")
        rc, _, err = self.adb.run_adb(["push", str(server_file), REMOTE_SERVER_PATH], serial=cfg.serial, timeout=15.0)
        if rc != 0:
            self._running = False
            return False, f"Failed to push scrcpy-server: {err}"

        scid = random.randint(1, 0x7FFFFFFF)
        scid_hex = f"{scid:08x}"
        port = find_free_tcp_port()
        self._forward_port = port

        rc, _, err = self.adb.run_adb(
            ["forward", f"tcp:{port}", f"localabstract:scrcpy_{scid_hex}"],
            serial=cfg.serial,
            timeout=6.0,
        )
        if rc != 0:
            self._running = False
            return False, f"ADB forward failed: {err}"

        has_pyav = importlib.util.find_spec("av") is not None
        effective_audio_codec = cfg.audio_codec if has_pyav else "raw"

        server_args = [
            adb_exe, "-s", cfg.serial, "shell",
            f"CLASSPATH={REMOTE_SERVER_PATH}",
            "app_process", "/", "com.genymobile.scrcpy.Server", SCRCPY_SERVER_VERSION,
            f"scid={scid_hex}",
            "log_level=info",
            "tunnel_forward=true",
            f"video_codec={cfg.video_codec}",
            f"video_bit_rate={cfg.video_bit_rate}",
            f"audio={'true' if cfg.audio_enabled else 'false'}",
            f"audio_codec={effective_audio_codec}",
            f"stay_awake={'true' if cfg.stay_awake else 'false'}",
            f"show_touches={'true' if cfg.show_touches else 'false'}",
            "power_off_on_close=false",
            "cleanup=true",
            "power_on=true",
        ]
        if cfg.audio_dup and cfg.audio_enabled:
            server_args.append("audio_dup=true")
        if cfg.max_size > 0:
            server_args.append(f"max_size={cfg.max_size}")
        if cfg.max_fps > 0:
            server_args.append(f"max_fps={cfg.max_fps}")

        self.on_status("Starting scrcpy-server on phone...")
        try:
            self._server_proc = subprocess.Popen(
                server_args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            self._cleanup_forward()
            self._running = False
            return False, str(exc)

        threading.Thread(target=self._pump_server_logs, daemon=True).start()
        threading.Thread(target=self._connect_and_run, args=(cfg, port), daemon=True).start()
        return True, "Connecting..."

    def _pump_server_logs(self) -> None:
        proc = self._server_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            txt = line.strip()
            if txt:
                self.on_status(f"[server] {txt}")
            if self._stop_event.is_set():
                break

    def _connect_and_run(self, cfg: StreamConfig, port: int) -> None:
        stop_reason = "Disconnected"
        try:
            video_sock = self._connect_first_socket(port)
            if video_sock is None:
                stop_reason = "Could not connect to scrcpy-server video socket"
                return
            self._video_sock = video_sock

            audio_sock = None
            if cfg.audio_enabled:
                audio_sock = self._connect_plain_socket(port)
                if audio_sock is None:
                    stop_reason = "Could not connect audio socket"
                    return
                self._audio_sock = audio_sock

            control_sock = self._connect_plain_socket(port)
            if control_sock is None:
                stop_reason = "Could not connect control socket"
                return
            control_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._control_sock = control_sock

            self._cleanup_forward()

            # Read 64-byte device name sent on first socket
            meta = recv_exact(video_sock, 64)
            if not meta:
                stop_reason = "Failed to receive device metadata"
                return
            self._device_name = meta.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip()
            self._stats.device_name = self._device_name

            # Initialize UHID virtual hardware keyboard if configured & supported
            use_uhid = (
                cfg.keyboard_mode == "uhid"
                or (cfg.keyboard_mode == "auto" and cfg.uhid_supported)
            )
            if use_uhid:
                if self._send_raw(serialize_uhid_create(SC_HID_KEYBOARD_ID)):
                    self._uhid_active = True
                    self._stats.keyboard_backend = "UHID Hardware Keyboard"
                else:
                    self._stats.keyboard_backend = "Android Keycode (Fallback)"
            else:
                self._stats.keyboard_backend = "Android SDK Keycode"

            if cfg.turn_screen_off:
                self.set_display_power(False)

            self.on_status(f"Connected: {self._device_name} ({self._stats.keyboard_backend})")

            if audio_sock is not None:
                threading.Thread(target=self._run_audio_loop, args=(audio_sock,), daemon=True).start()
            else:
                self._stats.audio_status = "Disabled"

            threading.Thread(target=self._run_control_recv_loop, args=(control_sock,), daemon=True).start()
            self._run_video_loop(video_sock)
        except Exception as exc:
            stop_reason = f"Stream error: {exc}"
        finally:
            self.stop(reason=stop_reason)

    def _connect_first_socket(self, port: int) -> socket.socket | None:
        for _ in range(60):
            if self._stop_event.is_set():
                return None
            if self._server_proc and self._server_proc.poll() is not None:
                return None
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2.0)
            try:
                s.connect(("127.0.0.1", port))
                dummy = s.recv(1)
                if len(dummy) == 1:
                    s.settimeout(None)
                    return s
                s.close()
            except OSError:
                try:
                    s.close()
                except OSError:
                    pass
            time.sleep(0.08)
        return None

    def _connect_plain_socket(self, port: int) -> socket.socket | None:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(4.0)
        try:
            s.connect(("127.0.0.1", port))
            s.settimeout(None)
            return s
        except OSError:
            try:
                s.close()
            except OSError:
                pass
            return None

    def _run_video_loop(self, sock: socket.socket) -> None:
        raw_codec = recv_exact(sock, 4)
        if not raw_codec:
            return
        codec_id = struct.unpack(">I", raw_codec)[0]
        if codec_id in (0, 1):
            self.on_status("Video stream disabled/error on phone")
            return
        codec_name = VIDEO_CODEC_NAMES.get(codec_id)
        if not codec_name:
            self.on_status(f"Unsupported video codec id: 0x{codec_id:08x}")
            return

        sess = recv_exact(sock, 12)
        if not sess or not (sess[0] & SESSION_FLAG_BIT):
            self.on_status("Invalid initial video session header")
            return
        self._video_w, self._video_h = struct.unpack(">II", sess[4:12])
        self._stats.width = self._video_w
        self._stats.height = self._video_h
        self.on_resolution(self._video_w, self._video_h)

        if importlib.util.find_spec("av") is not None:
            self._decode_video_pyav(sock, codec_name)
        elif shutil.which("ffmpeg"):
            self._decode_video_ffmpeg(sock, codec_name)
        else:
            self.on_status("Error: Neither PyAV nor ffmpeg is installed for video decoding.")

    def _decode_video_pyav(self, sock: socket.socket, codec_name: str) -> None:
        import av

        ctx = av.CodecContext.create(codec_name, "r")
        ctx.thread_type = "SLICE"
        ctx.open()

        config_buf = b""
        frame_count = 0
        bytes_accum = 0
        stat_t0 = time.monotonic()

        while not self._stop_event.is_set():
            hdr = recv_exact(sock, 12)
            if not hdr:
                break
            if hdr[0] & SESSION_FLAG_BIT:
                new_w, new_h = struct.unpack(">II", hdr[4:12])
                if new_w > 0 and new_h > 0:
                    self._video_w, self._video_h = new_w, new_h
                    self._stats.width = new_w
                    self._stats.height = new_h
                    self.on_resolution(new_w, new_h)
                continue

            pts_flags, pkt_size = struct.unpack(">QI", hdr)
            if pkt_size == 0:
                continue
            payload = recv_exact(sock, pkt_size)
            if payload is None:
                break
            bytes_accum += pkt_size

            if pts_flags & PACKET_FLAG_CONFIG:
                config_buf = payload
                continue
            if config_buf:
                payload = config_buf + payload
                config_buf = b""

            try:
                frames = ctx.decode(av.Packet(payload))
            except Exception:
                continue

            for frame in frames:
                rgb = frame.reformat(format="rgb24")
                plane = rgb.planes[0]
                self.on_frame(
                    FramePacket(
                        width=rgb.width,
                        height=rgb.height,
                        line_size=plane.line_size,
                        rgb_bytes=bytes(plane),
                    )
                )
                frame_count += 1

            now = time.monotonic()
            dt = now - stat_t0
            if dt >= 0.5:
                self._stats.fps = frame_count / dt
                self._stats.mbps = (bytes_accum * 8.0) / (dt * 1_000_000.0)
                self.on_stats(self._stats)
                frame_count = 0
                bytes_accum = 0
                stat_t0 = now

    def _decode_video_ffmpeg(self, sock: socket.socket, codec_name: str) -> None:
        """Fallback low-RAM subprocess decoder using system ffmpeg when PyAV is absent."""
        fmt_name = "hevc" if codec_name == "hevc" else "h264"
        ff_proc: subprocess.Popen[bytes] | None = None
        ff_stop: threading.Event | None = None
        frame_counter = [0]

        def spawn_ffmpeg(w: int, h: int) -> tuple[subprocess.Popen[bytes], threading.Event]:
            local_stop = threading.Event()
            proc = subprocess.Popen(
                [
                    "ffmpeg", "-loglevel", "error",
                    "-fflags", "nobuffer", "-flags", "low_delay",
                    "-probesize", "32768", "-analyzeduration", "100000",
                    "-f", fmt_name, "-i", "pipe:0",
                    "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{w}x{h}", "pipe:1",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )

            def _read_frames() -> None:
                frame_bytes = w * h * 3
                out = proc.stdout
                if out is None:
                    return
                while not local_stop.is_set() and not self._stop_event.is_set():
                    buf = bytearray()
                    while len(buf) < frame_bytes:
                        chunk = out.read(frame_bytes - len(buf))
                        if not chunk:
                            return
                        buf.extend(chunk)
                    self.on_frame(
                        FramePacket(width=w, height=h, line_size=w * 3, rgb_bytes=bytes(buf))
                    )
                    frame_counter[0] += 1

            threading.Thread(target=_read_frames, daemon=True).start()
            return proc, local_stop

        def close_ffmpeg(proc: subprocess.Popen[bytes] | None, stop_ev: threading.Event | None) -> None:
            if stop_ev is not None:
                stop_ev.set()
            if proc is None:
                return
            try:
                if proc.stdin:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        ff_proc, ff_stop = spawn_ffmpeg(self._video_w, self._video_h)
        config_buf = b""
        bytes_accum = 0
        stat_t0 = time.monotonic()

        try:
            while not self._stop_event.is_set():
                hdr = recv_exact(sock, 12)
                if not hdr:
                    break
                if hdr[0] & SESSION_FLAG_BIT:
                    new_w, new_h = struct.unpack(">II", hdr[4:12])
                    if new_w > 0 and new_h > 0 and (new_w != self._video_w or new_h != self._video_h):
                        self._video_w, self._video_h = new_w, new_h
                        self._stats.width = new_w
                        self._stats.height = new_h
                        self.on_resolution(new_w, new_h)
                        config_buf = b""
                        close_ffmpeg(ff_proc, ff_stop)
                        ff_proc, ff_stop = spawn_ffmpeg(new_w, new_h)
                    continue

                pts_flags, pkt_size = struct.unpack(">QI", hdr)
                if pkt_size == 0:
                    continue
                payload = recv_exact(sock, pkt_size)
                if payload is None:
                    break
                bytes_accum += pkt_size

                if pts_flags & PACKET_FLAG_CONFIG:
                    config_buf = payload
                    continue
                if config_buf:
                    payload = config_buf + payload
                    config_buf = b""

                if ff_proc and ff_proc.stdin:
                    try:
                        ff_proc.stdin.write(payload)
                        ff_proc.stdin.flush()
                    except OSError:
                        break

                now = time.monotonic()
                dt = now - stat_t0
                if dt >= 0.5:
                    self._stats.fps = frame_counter[0] / dt
                    self._stats.mbps = (bytes_accum * 8.0) / (dt * 1_000_000.0)
                    self.on_stats(self._stats)
                    frame_counter[0] = 0
                    bytes_accum = 0
                    stat_t0 = now
        finally:
            close_ffmpeg(ff_proc, ff_stop)

    def _run_audio_loop(self, sock: socket.socket) -> None:
        raw_codec = recv_exact(sock, 4)
        if not raw_codec:
            self._stats.audio_status = "Disconnected"
            return
        codec_id = struct.unpack(">I", raw_codec)[0]
        if codec_id == 0:
            self._stats.audio_status = "Unavailable (Android <11 or blocked by app)"
            self.on_status("Audio: phone disabled audio capture (requires Android 11+)")
            return
        if codec_id == 1:
            self._stats.audio_status = "Config Error"
            return

        decoder = ScrcpyAudioDecoder(codec_id)
        if not decoder.codec_name:
            self._stats.audio_status = f"Unsupported codec 0x{codec_id:08x}"
            return

        if not self.audio_sink.start():
            self._stats.audio_status = "No PC audio sink"
            return

        self._stats.audio_status = f"Active ({decoder.codec_name.upper()} · {self.audio_sink.backend_name})"

        while not self._stop_event.is_set():
            hdr = recv_exact(sock, 12)
            if not hdr:
                break
            if hdr[0] & SESSION_FLAG_BIT:
                continue
            pts_flags, pkt_size = struct.unpack(">QI", hdr)
            if pkt_size == 0:
                continue
            payload = recv_exact(sock, pkt_size)
            if payload is None:
                break
            is_config = bool(pts_flags & PACKET_FLAG_CONFIG)
            try:
                pcm = decoder.decode_packet(payload, is_config)
                if pcm:
                    self.audio_sink.write_pcm(pcm)
            except Exception as exc:
                self.on_status(f"Audio decode warning: {exc}")

    def _run_control_recv_loop(self, sock: socket.socket) -> None:
        decoder = DeviceMessageDecoder()
        while not self._stop_event.is_set():
            try:
                chunk = sock.recv(4096)
            except OSError:
                break
            if not chunk:
                break
            for msg in decoder.feed(chunk):
                if msg.msg_type == DEVICE_MSG_CLIPBOARD and msg.clipboard_text is not None:
                    if self.on_clipboard:
                        self.on_clipboard(msg.clipboard_text)

    def _send_raw(self, payload: bytes) -> bool:
        sock = self._control_sock
        if not sock or self._stop_event.is_set():
            return False
        with self._send_lock:
            try:
                sock.sendall(payload)
                return True
            except OSError:
                return False

    # ── Public Input & Control Methods ────────────────────────────────────

    def send_touch(
        self,
        action: int,
        pointer_id: int,
        x: int,
        y: int,
        pressure: float = 1.0,
        action_button: int = 0,
        buttons: int = 0,
    ) -> None:
        if self._video_w <= 0 or self._video_h <= 0:
            return
        self._send_raw(
            serialize_inject_touch(
                action=action,
                pointer_id=pointer_id,
                x=x,
                y=y,
                width=self._video_w,
                height=self._video_h,
                pressure=pressure,
                action_button=action_button,
                buttons=buttons,
            )
        )

    def send_scroll(self, x: int, y: int, hscroll: float, vscroll: float, buttons: int = 0) -> None:
        if self._video_w <= 0 or self._video_h <= 0:
            return
        self._send_raw(
            serialize_inject_scroll(x, y, self._video_w, self._video_h, hscroll, vscroll, buttons)
        )

    def send_key(
        self,
        key_name: str,
        pressed: bool,
        metastate: int = 0,
        fallback_text: str = "",
    ) -> None:
        """Send a key press/release via UHID keyboard (primary) or SDK Keycode/Text fallback."""
        if self._uhid_active and (key_name in KEY_NAME_TO_HID or key_name in MODIFIER_KEY_TO_HID_BIT):
            pkt = self._uhid_tracker.process_key(key_name, pressed)
            if pkt is not None:
                self._send_raw(pkt)
            return

        if key_name in KEY_NAME_TO_ANDROID:
            action = AKEY_EVENT_ACTION_DOWN if pressed else AKEY_EVENT_ACTION_UP
            self._send_raw(serialize_inject_keycode(action, KEY_NAME_TO_ANDROID[key_name], 0, metastate))
        elif pressed and fallback_text:
            self.send_text(fallback_text)

    def send_android_keycode(self, keycode: int) -> None:
        self._send_raw(serialize_inject_keycode(AKEY_EVENT_ACTION_DOWN, keycode, 0, 0))
        self._send_raw(serialize_inject_keycode(AKEY_EVENT_ACTION_UP, keycode, 0, 0))

    def send_text(self, text: str) -> None:
        if text:
            self._send_raw(serialize_inject_text(text))

    def send_back_or_screen_on(self) -> None:
        self._send_raw(serialize_back_or_screen_on(AKEY_EVENT_ACTION_DOWN))
        self._send_raw(serialize_back_or_screen_on(AKEY_EVENT_ACTION_UP))

    def send_home(self) -> None:
        self.send_android_keycode(KEY_NAME_TO_ANDROID["ANDROID_HOME"])

    def send_app_switch(self) -> None:
        self.send_android_keycode(KEY_NAME_TO_ANDROID["ANDROID_APP_SWITCH"])

    def send_volume(self, up: bool) -> None:
        self.send_android_keycode(
            KEY_NAME_TO_ANDROID["ANDROID_VOL_UP" if up else "ANDROID_VOL_DOWN"]
        )

    def set_display_power(self, on: bool) -> None:
        self._send_raw(serialize_set_display_power(on))

    def rotate_device(self) -> None:
        self._send_raw(serialize_simple(MSG_ROTATE_DEVICE))

    def expand_notifications(self) -> None:
        self._send_raw(serialize_simple(MSG_EXPAND_NOTIFICATION_PANEL))

    def collapse_panels(self) -> None:
        self._send_raw(serialize_simple(MSG_COLLAPSE_PANELS))

    def reset_video(self) -> None:
        self._send_raw(serialize_simple(MSG_RESET_VIDEO))

    def set_clipboard(self, text: str, paste: bool = True) -> None:
        self._clipboard_seq += 1
        self._send_raw(serialize_set_clipboard(self._clipboard_seq, text, paste=paste))

    def release_all_inputs(self) -> None:
        if self._uhid_active:
            self._send_raw(self._uhid_tracker.reset_all())

    def _cleanup_forward(self) -> None:
        if self._forward_port is not None and self._cfg is not None:
            self.adb.run_adb(["forward", "--remove", f"tcp:{self._forward_port}"], serial=self._cfg.serial, timeout=3.0)
            self._forward_port = None

    def stop(self, reason: str = "Stopped") -> None:
        if self._stop_event.is_set() and not self._running:
            return
        self._stop_event.set()
        was_running = self._running
        self._running = False

        if self._uhid_active and self._control_sock:
            try:
                with self._send_lock:
                    self._control_sock.sendall(self._uhid_tracker.reset_all())
                    self._control_sock.sendall(serialize_uhid_destroy(SC_HID_KEYBOARD_ID))
            except OSError:
                pass
        self._uhid_active = False

        for s in (self._video_sock, self._audio_sock, self._control_sock):
            if s is not None:
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    s.close()
                except OSError:
                    pass
        self._video_sock = None
        self._audio_sock = None
        self._control_sock = None

        self.audio_sink.stop()
        self._cleanup_forward()

        if self._server_proc is not None:
            try:
                self._server_proc.terminate()
                self._server_proc.wait(timeout=1.5)
            except Exception:
                try:
                    self._server_proc.kill()
                except Exception:
                    pass
            self._server_proc = None

        if was_running and self.on_stopped:
            self.on_stopped(reason)
