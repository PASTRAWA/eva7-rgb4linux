"""PipeWire / PulseAudio real-time audio capture & FFT music visualizer for GamePower EVA 7."""

import math
import shutil
import struct
import subprocess
import threading
import time
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore
    _HAS_NUMPY = False

from .effects import PALETTES, lerp_rgb, sample_palette
from .keymap import KEY_NORM_POS, KEYS

RGB = Tuple[int, int, int]

SAMPLE_RATE = 44100
FFT_SIZE = 1024
CHUNK_FRAMES = 512  # ~11.6 ms per read chunk
NUM_BANDS = 17      # Matches the 17 physical columns of EVA 7

AUDIO_MODES: Dict[str, dict] = {
    "spectrum":    {"label": "17-Bant Ekolayzır (Spectrum Bars)"},
    "center-bars": {"label": "Merkezden Yayılan EQ (Symmetric Mirror)"},
    "bass-pulse":  {"label": "Bas Vuruşu & Ritim (Bass Pulse)"},
    "vu-meter":    {"label": "Yatay Ses Seviyesi (VU Meter)"},
    "beat-wave":   {"label": "Ritim Dalgası (Beat-Synced Wave)"},
}

AUDIO_SOURCES: Dict[str, dict] = {
    "system": {"label": "Sistem Sesi / Müzik (PipeWire Monitor)"},
    "mic":    {"label": "Mikrofon (Sese Duyarlı)"},
}


class AudioCaptureError(RuntimeError):
    """Raised when PipeWire/PulseAudio capture tools are unavailable or fail."""


def build_capture_command(source: str = "system", device: Optional[str] = None) -> List[str]:
    """Select the lowest-latency PipeWire/PulseAudio PCM capture command available."""
    parec = shutil.which("parec")
    pw_cat = shutil.which("pw-cat")

    if parec:
        cmd = [
            parec,
            "--raw",
            "--format=s16le",
            f"--rate={SAMPLE_RATE}",
            "--channels=1",
            "--latency-msec=20",
            "--process-time-msec=10",
            "--client-name=eva7-rgb",
            "--stream-name=EVA 7 Visualizer",
        ]
        if device:
            cmd.extend(["-d", device])
        elif source == "mic":
            cmd.extend(["-d", "@DEFAULT_SOURCE@"])
        else:
            cmd.extend(["-d", "@DEFAULT_MONITOR@"])
        return cmd

    if pw_cat:
        cmd = [
            pw_cat,
            "--record",
            "--raw",
            "--format", "s16",
            "--rate", str(SAMPLE_RATE),
            "--channels", "1",
            "--latency", "20ms",
        ]
        if device:
            cmd.extend(["--target", device])
        elif source != "mic":
            cmd.extend(["-P", "{ stream.capture.sink=true }"])
        cmd.append("-")
        return cmd

    raise AudioCaptureError(
        "PipeWire/PulseAudio yakalama aracı bulunamadı ('parec' veya 'pw-cat' gerekli). "
        "Arch/CachyOS: sudo pacman -S pipewire-pulse"
    )


class PipeWireAudioCapture:
    """Non-blocking background reader streaming PCM samples from PipeWire into a rolling buffer."""

    def __init__(self, source: str = "system", device: Optional[str] = None):
        self.source = source
        self.device = device
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._ring: List[float] = [0.0] * FFT_SIZE
        self._last_audio_ts: float = 0.0
        self.error: Optional[str] = None

    def start(self) -> None:
        self.stop()
        cmd = build_capture_command(self.source, self.device)
        self._stop.clear()
        self.error = None
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        except OSError as exc:
            raise AudioCaptureError(f"Ses yakalama başlatılamadı: {exc}") from exc

        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()

    def _reader_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        chunk_bytes = CHUNK_FRAMES * 2  # 16-bit mono
        stdout = self._proc.stdout

        while not self._stop.is_set():
            raw = stdout.read(chunk_bytes)
            if not raw:
                if not self._stop.is_set():
                    stderr_msg = ""
                    try:
                        if self._proc.stderr:
                            stderr_msg = self._proc.stderr.read().decode("utf-8", errors="ignore").strip()
                    except Exception:
                        pass
                    self.error = stderr_msg or "Ses akışı sonlandı (PipeWire bağlantısı koptu)."
                break

            n_samples = len(raw) // 2
            if n_samples == 0:
                continue
            if _HAS_NUMPY:
                arr = np.frombuffer(raw[: n_samples * 2], dtype="<i2").astype(np.float32) / 32768.0
                samples = arr.tolist()
            else:
                ints = struct.unpack(f"<{n_samples}h", raw[: n_samples * 2])
                samples = [v / 32768.0 for v in ints]

            with self._lock:
                if n_samples >= FFT_SIZE:
                    self._ring = samples[-FFT_SIZE:]
                else:
                    self._ring = self._ring[n_samples:] + samples
                self._last_audio_ts = time.monotonic()

    def get_samples(self) -> List[float]:
        with self._lock:
            # If no samples arrived for >150ms (e.g. silent PipeWire node), return silence
            if time.monotonic() - self._last_audio_ts > 0.15:
                return [0.0] * FFT_SIZE
            return list(self._ring)

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=0.4)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None

    def __enter__(self) -> "PipeWireAudioCapture":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


def _build_log_band_edges(n_bands: int = NUM_BANDS, f_min: float = 40.0, f_max: float = 12000.0) -> List[Tuple[int, int]]:
    """Precompute logarithmic FFT bin ranges for each of the 17 keyboard columns."""
    bin_hz = SAMPLE_RATE / float(FFT_SIZE)
    edges: List[Tuple[int, int]] = []
    log_min = math.log10(f_min)
    log_max = math.log10(f_max)
    prev_bin = 1
    for i in range(n_bands):
        f0 = 10.0 ** (log_min + (log_max - log_min) * (i / n_bands))
        f1 = 10.0 ** (log_min + (log_max - log_min) * ((i + 1) / n_bands))
        b0 = max(prev_bin, int(round(f0 / bin_hz)))
        b1 = max(b0 + 1, int(round(f1 / bin_hz)))
        b1 = min(b1, FFT_SIZE // 2)
        b0 = min(b0, b1 - 1)
        edges.append((b0, b1))
        prev_bin = b0 + 1 if i < 3 else b1
    return edges


_BAND_EDGES = _build_log_band_edges()
_HANN_WINDOW = (
    np.hanning(FFT_SIZE).astype(np.float32) if _HAS_NUMPY else [0.5 - 0.5 * math.cos(math.tau * i / (FFT_SIZE - 1)) for i in range(FFT_SIZE)]
)


class AudioVisualizerEngine:
    """Converts raw PCM audio buffers into 88-key RGB frames in real time."""

    def __init__(
        self,
        mode: str = "spectrum",
        palette: Optional[Sequence[RGB]] = None,
        sensitivity: float = 1.0,
    ):
        self.mode = mode if mode in AUDIO_MODES else "spectrum"
        self.palette: List[RGB] = list(palette) if palette else list(PALETTES["cyberpunk"])
        self.sensitivity = max(0.2, min(4.0, float(sensitivity)))

        # Smoothed state for fluid visuals
        self._bands: List[float] = [0.0] * NUM_BANDS
        self._peaks: List[float] = [0.0] * NUM_BANDS
        self._level: float = 0.0
        self._peak_level: float = 0.0
        self._bass: float = 0.0
        self._bass_avg: float = 0.05
        self._beat_flash: float = 0.0
        self._agc_peak: float = 0.08
        self._wave_phase: float = 0.0
        self._last_t: float = 0.0

    def analyze(self, samples: Sequence[float]) -> Tuple[List[float], float, float]:
        """Extract 17 normalized frequency bands, overall RMS level, and bass energy."""
        n = len(samples)
        if n == 0:
            return [0.0] * NUM_BANDS, 0.0, 0.0

        if _HAS_NUMPY:
            arr = np.asarray(samples, dtype=np.float32)
            if len(arr) < FFT_SIZE:
                arr = np.pad(arr, (FFT_SIZE - len(arr), 0))
            elif len(arr) > FFT_SIZE:
                arr = arr[-FFT_SIZE:]
            rms = float(np.sqrt(np.mean(arr * arr)))
            spec = np.abs(np.fft.rfft(arr * _HANN_WINDOW)) / (FFT_SIZE * 0.25)
            raw_bands = []
            for idx, (b0, b1) in enumerate(_BAND_EDGES):
                # High frequencies naturally have less energy in music; apply gentle tilt boost
                tilt = 1.0 + 0.14 * idx
                val = float(np.mean(spec[b0:b1])) * tilt
                raw_bands.append(val)
        else:
            # Pure-Python fallback (RMS + coarse synthetic band spread if numpy missing)
            rms = math.sqrt(sum(s * s for s in samples) / n)
            raw_bands = [rms * (0.7 + 0.3 * math.sin(i * 0.5)) for i in range(NUM_BANDS)]

        # Adaptive Auto-Gain Control (AGC) so visuals stay punchy at any volume
        frame_peak = max(max(raw_bands), rms, 1e-5)
        if frame_peak > self._agc_peak:
            self._agc_peak = self._agc_peak * 0.65 + frame_peak * 0.35
        else:
            # Slowly relax AGC toward noise floor
            self._agc_peak = max(0.035, self._agc_peak * 0.992)

        gain = self.sensitivity / max(self._agc_peak, 0.035)
        norm_bands = [min(1.0, (v * gain) ** 0.78) for v in raw_bands]
        norm_rms = min(1.0, (rms * gain * 1.35) ** 0.8)
        bass = sum(norm_bands[:3]) / 3.0
        return norm_bands, norm_rms, bass

    def render(self, samples: Sequence[float], t: float) -> Dict[int, RGB]:
        dt = max(0.005, min(0.1, t - self._last_t)) if self._last_t > 0 else 0.033
        self._last_t = t

        raw_bands, raw_rms, raw_bass = self.analyze(samples)

        # Asymmetric attack/decay smoothing (snappy rise, smooth fall)
        for i in range(NUM_BANDS):
            if raw_bands[i] >= self._bands[i]:
                self._bands[i] = self._bands[i] * 0.25 + raw_bands[i] * 0.75
            else:
                self._bands[i] = max(0.0, self._bands[i] * 0.76 + raw_bands[i] * 0.24)
            if self._bands[i] >= self._peaks[i]:
                self._peaks[i] = self._bands[i]
            else:
                self._peaks[i] = max(0.0, self._peaks[i] - dt * 0.65)

        if raw_rms >= self._level:
            self._level = self._level * 0.28 + raw_rms * 0.72
        else:
            self._level = max(0.0, self._level * 0.78 + raw_rms * 0.22)
        if self._level >= self._peak_level:
            self._peak_level = self._level
        else:
            self._peak_level = max(0.0, self._peak_level - dt * 0.55)

        if raw_bass >= self._bass:
            self._bass = self._bass * 0.20 + raw_bass * 0.80
        else:
            self._bass = max(0.0, self._bass * 0.74 + raw_bass * 0.26)

        # Adaptive beat onset detection
        self._bass_avg = self._bass_avg * 0.94 + self._bass * 0.06
        if self._bass > max(0.28, self._bass_avg * 1.38):
            self._beat_flash = min(1.0, self._beat_flash + 0.65)
        else:
            self._beat_flash = max(0.0, self._beat_flash - dt * 3.8)

        pal = self.palette
        mode = self.mode
        frame: Dict[int, RGB] = {}

        if mode == "spectrum":
            for k in KEYS:
                col_idx = min(NUM_BANDS - 1, max(0, k.col))
                val = self._bands[col_idx]
                peak = self._peaks[col_idx]
                # Row 5 is bottom (0.0), Row 0 is top (1.0)
                row_norm = (5 - k.row) / 5.0
                base_col = sample_palette(pal, col_idx / float(NUM_BANDS - 1), cyclic=False)
                bg = (int(base_col[0] * 0.07), int(base_col[1] * 0.07), int(base_col[2] * 0.07))

                bar_h = val * 1.08
                if row_norm <= bar_h:
                    # Smooth anti-aliased tip intensity
                    edge = min(1.0, max(0.25, (bar_h - row_norm) * 4.5 + 0.35))
                    # Top rows shift slightly brighter for punch
                    c = lerp_rgb(base_col, (255, 255, 255), row_norm * 0.25)
                    frame[k.led] = (int(c[0] * edge), int(c[1] * edge), int(c[2] * edge))
                elif abs(row_norm - peak) < 0.11 and peak > 0.18:
                    # Crisp falling peak-hold cap
                    frame[k.led] = lerp_rgb(base_col, (255, 255, 255), 0.7)
                else:
                    frame[k.led] = bg

        elif mode == "center-bars":
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                dist_x = abs(x - 0.5) * 2.0  # 0 at center, 1 at outer edges
                band_idx = min(NUM_BANDS - 1, int(dist_x * (NUM_BANDS - 1)))
                val = self._bands[band_idx]
                row_norm = (5 - k.row) / 5.0
                base_col = sample_palette(pal, dist_x, cyclic=False)
                bg = (int(base_col[0] * 0.07), int(base_col[1] * 0.07), int(base_col[2] * 0.07))

                if row_norm <= val * 1.1:
                    c = lerp_rgb(base_col, (255, 255, 255), self._beat_flash * 0.35)
                    frame[k.led] = c
                else:
                    frame[k.led] = bg

        elif mode == "bass-pulse":
            shift = (t * 0.18 + self._beat_flash * 0.12) % 1.0
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                dist = math.hypot((x - 0.5) * 1.2, (y - 0.5))
                # Expanding radial ripple driven by bass & beat flash
                radius = 0.18 + self._bass * 0.95
                glow = max(0.0, 1.0 - max(0.0, dist - radius) * 2.4)
                intensity = max(0.10, min(1.0, glow * (0.30 + 0.70 * self._bass) + self._beat_flash * 0.35))
                c = sample_palette(pal, (dist * 0.6 + shift) % 1.0, cyclic=True)
                if self._beat_flash > 0.5 and dist < 0.35:
                    c = lerp_rgb(c, (255, 255, 255), (self._beat_flash - 0.5) * 0.9)
                frame[k.led] = (int(c[0] * intensity), int(c[1] * intensity), int(c[2] * intensity))

        elif mode == "vu-meter":
            for k in KEYS:
                x, _ = KEY_NORM_POS[k.led]
                base_col = sample_palette(pal, x, cyclic=False)
                bg = (int(base_col[0] * 0.06), int(base_col[1] * 0.06), int(base_col[2] * 0.06))
                if x <= self._level * 1.05:
                    frame[k.led] = base_col
                elif abs(x - self._peak_level) < 0.045 and self._peak_level > 0.12:
                    frame[k.led] = (255, 255, 255)
                else:
                    frame[k.led] = bg

        elif mode == "beat-wave":
            # Wave accelerates smoothly when music is loud/beating
            self._wave_phase = (self._wave_phase + dt * (0.25 + self._level * 1.4 + self._beat_flash * 1.8)) % 1.0
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                pos = (x * 0.75 + y * 0.25 - self._wave_phase) % 1.0
                c = sample_palette(pal, pos, cyclic=True)
                col_idx = min(NUM_BANDS - 1, max(0, k.col))
                intensity = max(0.14, min(1.0, 0.22 + self._bands[col_idx] * 0.65 + self._beat_flash * 0.30))
                frame[k.led] = (int(c[0] * intensity), int(c[1] * intensity), int(c[2] * intensity))

        else:
            for k in KEYS:
                frame[k.led] = pal[0]

        return frame
