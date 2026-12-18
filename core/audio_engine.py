"""Low-latency mobile-to-PC audio decoder and playback engine for scrcpy v5.0.1."""
from __future__ import annotations

import array
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable


def scale_pcm_s16le(data: bytes, gain: float) -> bytes:
    """Scale signed 16-bit little-endian PCM bytes by gain without Python 3.13+ removed audioop."""
    if abs(gain - 1.0) < 0.01:
        return data
    if gain <= 0.001:
        return b"\x00" * len(data)
    samples = array.array("h")
    samples.frombytes(data)
    if sys.byteorder != "little":
        samples.byteswap()
    for idx, val in enumerate(samples):
        scaled = int(val * gain)
        if scaled > 32767:
            scaled = 32767
        elif scaled < -32768:
            scaled = -32768
        samples[idx] = scaled
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


class PcmSink:
    """Plays 48kHz stereo S16LE PCM frames via PipeWire, PulseAudio, ALSA, or QtMultimedia."""

    def __init__(self, on_status: Callable[[str], None] | None = None) -> None:
        self._on_status = on_status
        self._proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self._volume_pct: int = 100
        self._muted: bool = False
        self._backend_name: str = ""
        self._failed_backends: set[str] = set()
        self._qt_sink = None
        self._qt_io = None

    @property
    def backend_name(self) -> str:
        return self._backend_name

    def set_volume(self, volume_pct: int) -> None:
        self._volume_pct = max(0, min(150, int(volume_pct)))

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)

    def start(self, reset_failures: bool = True) -> bool:
        """Initialize the best available Linux audio playback sink."""
        with self._lock:
            if reset_failures:
                self._failed_backends.clear()
            return self._start_locked()

    def _start_locked(self) -> bool:
        self.stop_locked()
        cmds: list[tuple[str, list[str]]] = []
        if shutil.which("pw-cat"):
            cmds.append((
                "PipeWire (pw-cat)",
                [
                    "pw-cat", "--playback", "--raw",
                    "--rate=48000", "--channels=2", "--format=s16",
                    "--latency=40ms", "-",
                ],
            ))
        if shutil.which("paplay"):
            cmds.append((
                "PulseAudio (paplay)",
                [
                    "paplay", "--raw",
                    "--rate=48000", "--channels=2", "--format=s16le",
                    "--latency-msec=40", "--process-time-msec=15",
                    "--client-name=DroidDeck",
                ],
            ))
        if shutil.which("aplay"):
            cmds.append((
                "ALSA (aplay)",
                ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", "48000", "-c", "2"],
            ))

        for name, cmd in cmds:
            if name in self._failed_backends:
                continue
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    bufsize=0,
                )
                time.sleep(0.10)
                if proc.poll() is None and proc.stdin is not None:
                    self._proc = proc
                    self._backend_name = name
                    if self._on_status:
                        self._on_status(f"Audio output active: {name}")
                    return True
                self._failed_backends.add(name)
            except OSError:
                self._failed_backends.add(name)
                continue

        if self._try_init_qt_audio():
            return True

        if self._on_status:
            self._on_status("Audio warning: No Linux audio sink (pw-cat/paplay/aplay/QtMultimedia) available")
        return False

    def _try_init_qt_audio(self) -> bool:
        try:
            from PyQt5.QtMultimedia import QAudioDeviceInfo, QAudioFormat, QAudioOutput

            fmt = QAudioFormat()
            fmt.setSampleRate(48000)
            fmt.setChannelCount(2)
            fmt.setSampleSize(16)
            fmt.setCodec("audio/pcm")
            fmt.setByteOrder(QAudioFormat.LittleEndian)
            fmt.setSampleType(QAudioFormat.SignedInt)
            dev = QAudioDeviceInfo.defaultOutputDevice()
            if dev.isNull():
                return False
            sink = QAudioOutput(dev, fmt)
            sink.setBufferSize(19200)  # ~100ms safety buffer
            io = sink.start()
            if io is None:
                return False
            self._qt_sink = sink
            self._qt_io = io
            self._backend_name = "Qt5 Multimedia"
            if self._on_status:
                self._on_status("Audio output active: Qt5 Multimedia")
            return True
        except Exception:
            return False

    def write_pcm(self, pcm_bytes: bytes) -> None:
        if not pcm_bytes:
            return
        gain = 0.0 if self._muted else (self._volume_pct / 100.0)
        payload = scale_pcm_s16le(pcm_bytes, gain)
        with self._lock:
            if self._proc and self._proc.stdin:
                try:
                    self._proc.stdin.write(payload)
                    self._proc.stdin.flush()
                    return
                except (BrokenPipeError, OSError):
                    if self._backend_name:
                        self._failed_backends.add(self._backend_name)
                    self.stop_locked()
                    if self._start_locked() and self._proc and self._proc.stdin:
                        try:
                            self._proc.stdin.write(payload)
                            self._proc.stdin.flush()
                            return
                        except (BrokenPipeError, OSError):
                            self.stop_locked()
            if self._qt_io is not None:
                try:
                    self._qt_io.write(payload)
                except Exception:
                    pass

    def stop_locked(self) -> None:
        if self._proc:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
            try:
                self._proc.terminate()
                self._proc.wait(timeout=1.5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if self._qt_sink is not None:
            try:
                self._qt_sink.stop()
            except Exception:
                pass
            self._qt_sink = None
            self._qt_io = None

    def stop(self) -> None:
        with self._lock:
            self.stop_locked()


class ScrcpyAudioDecoder:
    """Decodes scrcpy audio stream (opus, aac, flac, or raw PCM) into 48kHz stereo S16LE."""

    CODEC_NAMES = {
        0x6F707573: "opus",
        0x00616163: "aac",
        0x666C6163: "flac",
        0x00726177: "raw",
    }

    def __init__(self, codec_id: int) -> None:
        self.codec_id = codec_id
        self.codec_name = self.CODEC_NAMES.get(codec_id, "")
        self._ctx = None
        self._resampler = None
        self._opened = False

    def decode_packet(self, payload: bytes, is_config: bool) -> bytes:
        if self.codec_name == "raw":
            return b"" if is_config else payload
        if not self.codec_name:
            return b""

        import av

        if self._ctx is None:
            self._ctx = av.CodecContext.create(self.codec_name, "r")
            self._ctx.sample_rate = 48000
            self._ctx.layout = "stereo"
            self._resampler = av.AudioResampler(format="s16", layout="stereo", rate=48000)

        if is_config:
            if not self._opened:
                self._ctx.extradata = payload
            return b""

        if not self._opened:
            self._ctx.open()
            self._opened = True

        pkt = av.Packet(payload)
        chunks: list[bytes] = []
        for frame in self._ctx.decode(pkt):
            for resampled in self._resampler.resample(frame):
                chunks.append(bytes(resampled.planes[0]))
        return b"".join(chunks)
