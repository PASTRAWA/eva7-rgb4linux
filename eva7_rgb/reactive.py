"""Real-time reactive typing RGB engine & passive HID key listener for GamePower EVA 7.

Reads keypress reports directly and passively from the EVA 7 USB HID keyboard interfaces
(input0 6KRO boot report + input1 NKRO 256-bit bitmap report) using the existing hidraw
udev permissions — works cleanly on Wayland, X11, TTY, and systemd user daemons without
requiring evdev/input group membership or grabbing the keyboard.
"""

from dataclasses import dataclass, field
import math
import os
import random
import select
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from .effects import PALETTES, sample_palette
from .keymap import HID_USAGE_TO_LED, KEYS, KEY_NORM_POS, KEYS_BY_LED
from .protocol import RGB, discover_nodes

# Aspect ratio of the EVA 7 physical deck (width ~586px, height ~199px -> ~2.94:1)
# Scaling dy by ~0.38 makes circular ripples look physically round on the keyboard!
_ASPECT_Y = 0.38


REACTIVE_MODES: Dict[str, dict] = {
    "ripple": {
        "label": "Dalga Yayılımı (Ripple)",
        "desc": "Bastığın tuştan dışa doğru dairesel ışık dalgası yayılır",
    },
    "fade": {
        "label": "Parla & Sön (Fade Trail)",
        "desc": "Bastığın her tuş anında parlayıp yumuşakça sönerek iz bırakır",
    },
    "cross": {
        "label": "Lazer Artı (Crosshair)",
        "desc": "Bastığın tuşun satır ve sütununa doğru artı şeklinde lazer ışını yayılır",
    },
    "splash": {
        "label": "Komşu Sıçrama (Splash)",
        "desc": "Bastığın tuş ve çevresindeki yakın tuşlar yumuşak parıltıyla yanar",
    },
    "spark": {
        "label": "Yıldız Patlaması (Spark Burst)",
        "desc": "Bastığın tuştan etrafa rastgele kıvılcım ve parıltı saçılır",
    },
    "heatmap": {
        "label": "Isı Haritası (Heatmap)",
        "desc": "En sık bastığın tuşlar sıcak renklere, az bastıkların soğuk tonlara bürünür",
    },
}


def parse_boot_report(data: bytes) -> Set[int]:
    """Parse an 8-byte standard USB HID boot keyboard report into pressed LED indices."""
    if len(data) < 8:
        return set()
    leds: Set[int] = set()
    mods = data[0]
    for bit in range(8):
        if mods & (1 << bit):
            led = HID_USAGE_TO_LED.get(0xE0 + bit)
            if led is not None:
                leds.add(led)
    for usage in data[2:8]:
        if usage and usage != 0x01:  # ignore RollOver error 0x01
            led = HID_USAGE_TO_LED.get(usage)
            if led is not None:
                leds.add(led)
    return leds


def parse_nkro_report(data: bytes) -> Optional[Set[int]]:
    """Parse an EVA 7 input1 NKRO bitmap report (Report ID 2 or 3, 33 bytes).

    Returns None when the packet is a mouse/consumer/system report (Report ID != 2, 3)
    so callers don't clobber the active keyboard state.
    """
    if len(data) < 2:
        return None
    rid = data[0]
    if rid not in (0x02, 0x03):
        return None
    leds: Set[int] = set()
    bitmap = data[1:33]
    for byte_idx, byte_val in enumerate(bitmap):
        if not byte_val:
            continue
        base_usage = byte_idx * 8
        for bit in range(8):
            if byte_val & (1 << bit):
                led = HID_USAGE_TO_LED.get(base_usage + bit)
                if led is not None:
                    leds.add(led)
    return leds


class ReactiveInputError(RuntimeError):
    """Raised when the EVA 7 HID input interfaces cannot be opened for passive key reading."""


class HidKeyListener:
    """Passive, non-grabbing background listener for EVA 7 physical keypresses via hidraw."""

    def __init__(self, on_key_down: Optional[Callable[[int], None]] = None):
        self._on_key_down = on_key_down
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._fds: List[Tuple[int, str]] = []  # (fd, "boot" | "nkro")
        self._lock = threading.Lock()
        self._held_boot: Set[int] = set()
        self._held_nkro: Set[int] = set()
        self._held: Set[int] = set()
        self.error: Optional[str] = None
        self.active_paths: List[str] = []

    @property
    def held_leds(self) -> Set[int]:
        with self._lock:
            return set(self._held)

    def start(self) -> None:
        self.stop()
        self._stop.clear()
        self.error = None
        self._fds = []
        self.active_paths = []

        nodes = discover_nodes()
        candidates: List[Tuple[Optional[str], str]] = [
            (nodes.kbd_boot, "boot"),
            (nodes.kbd_nkro, "nkro"),
        ]
        last_err: Optional[Exception] = None
        for path, kind in candidates:
            if not path:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                # Flush any stale buffered HID input reports
                while select.select([fd], [], [], 0.0)[0]:
                    try:
                        os.read(fd, 64)
                    except OSError:
                        break
                self._fds.append((fd, kind))
                self.active_paths.append(path)
            except OSError as exc:
                last_err = exc

        if not self._fds:
            msg = "EVA 7 klavye HID girişi (/dev/hidraw*) açılamadı."
            if last_err is not None:
                msg = f"{msg} ({last_err})"
            self.error = msg
            raise ReactiveInputError(msg)

        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        fd_map = {fd: kind for fd, kind in self._fds}
        fd_list = list(fd_map.keys())
        while not self._stop.is_set():
            try:
                readable, _, _ = select.select(fd_list, [], [], 0.03)
            except (OSError, ValueError):
                break
            for fd in readable:
                kind = fd_map[fd]
                try:
                    data = os.read(fd, 64)
                except BlockingIOError:
                    continue
                except OSError as exc:
                    self.error = f"Klavye bağlantısı koptu: {exc}"
                    self._stop.set()
                    break
                if not data:
                    continue
                self._process_report(kind, data)

    def _process_report(self, kind: str, data: bytes) -> None:
        newly_pressed: Set[int] = set()
        with self._lock:
            prev = set(self._held)
            if kind == "boot":
                self._held_boot = parse_boot_report(data)
            else:
                parsed = parse_nkro_report(data)
                if parsed is None:
                    return
                self._held_nkro = parsed
            self._held = self._held_boot | self._held_nkro
            newly_pressed = self._held - prev

        if newly_pressed and self._on_key_down is not None:
            for led in newly_pressed:
                self._on_key_down(led)

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None
        for fd, _ in self._fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self._fds = []
        with self._lock:
            self._held_boot.clear()
            self._held_nkro.clear()
            self._held.clear()


@dataclass
class _KeyEvent:
    led: int
    nx: float
    ny: float
    row: int
    col: int
    t0: float
    color: RGB
    sparks: List[Tuple[int, float, float]] = field(default_factory=list)


# Precompute nearest neighbors for spark bursts & static black idle frame
_BLACK_FRAME: Dict[int, RGB] = {k.led: (0, 0, 0) for k in KEYS}
_KEY_NEIGHBORS: Dict[int, List[int]] = {}
for _k in KEYS:
    _x0, _y0 = KEY_NORM_POS[_k.led]
    _dists = []
    for _other in KEYS:
        if _other.led == _k.led:
            continue
        _x1, _y1 = KEY_NORM_POS[_other.led]
        _d = math.hypot(_x1 - _x0, (_y1 - _y0) * _ASPECT_Y)
        if _d <= 0.24:
            _dists.append((_d, _other.led))
    _dists.sort()
    _KEY_NEIGHBORS[_k.led] = [led for _, led in _dists[:14]]


class ReactiveEngine:
    """Stateful real-time reactive typing RGB renderer for all 88 EVA 7 keys."""

    def __init__(
        self,
        mode: str = "ripple",
        palette: Sequence[RGB] = PALETTES["cyberpunk"],
        speed: float = 1.0,
        bg_level: float = 0.0,
    ):
        self.mode = mode if mode in REACTIVE_MODES else "ripple"
        self.palette: List[RGB] = list(palette) if palette else list(PALETTES["cyberpunk"])
        self.speed = max(0.25, min(3.0, float(speed)))
        self.bg_level = max(0.0, min(0.45, float(bg_level)))

        self._lock = threading.Lock()
        self._events: List[_KeyEvent] = []
        self._key_decay: Dict[int, Tuple[float, RGB]] = {}  # led -> (last_hit_t, color)
        self._heat: Dict[int, float] = {k.led: 0.0 for k in KEYS}
        self._last_render_t: Optional[float] = None
        self._color_step = 0
        self._rng = random.Random()

    def trigger(self, led: int, now: Optional[float] = None) -> None:
        """Record a key-down impulse at `led`."""
        k = KEYS_BY_LED.get(led)
        if k is None:
            return
        t = time.monotonic() if now is None else float(now)
        nx, ny = KEY_NORM_POS[led]

        with self._lock:
            # Cycle smoothly through the active palette on each keypress
            pos = (self._color_step * 0.17) % 1.0
            self._color_step += 1
            col = sample_palette(self.palette, pos)

            # Generate spark targets for "spark" mode
            nbrs = _KEY_NEIGHBORS.get(led, [])
            sparks: List[Tuple[int, float, float]] = []
            if nbrs:
                chosen = self._rng.sample(nbrs, k=min(6, len(nbrs)))
                for n_led in chosen:
                    delay = self._rng.uniform(0.02, 0.16)
                    strength = self._rng.uniform(0.55, 1.0)
                    sparks.append((n_led, delay, strength))

            self._events.append(_KeyEvent(led, nx, ny, k.row, k.col, t, col, sparks))
            if len(self._events) > 28:
                self._events = self._events[-28:]

            self._key_decay[led] = (t, col)
            self._heat[led] = min(1.0, self._heat.get(led, 0.0) + 0.34)

    def reset_state(self) -> None:
        with self._lock:
            self._events.clear()
            self._key_decay.clear()
            for k in KEYS:
                self._heat[k.led] = 0.0

    def render(self, now: Optional[float] = None, held_leds: Optional[Set[int]] = None) -> Dict[int, RGB]:
        t = time.monotonic() if now is None else float(now)
        held = held_leds or set()

        with self._lock:
            mode = self.mode
            pal = list(self.palette)
            spd = self.speed
            bg = self.bg_level

            # Time delta for smooth heatmap cooling
            dt = 0.033 if self._last_render_t is None else max(0.0, min(0.25, t - self._last_render_t))
            self._last_render_t = t

            # Refresh held keys so holding a key keeps it softly alive
            for led in held:
                if led in self._key_decay:
                    _, col = self._key_decay[led]
                    self._key_decay[led] = (t, col)
                else:
                    self._key_decay[led] = (t, sample_palette(pal, (led * 0.03) % 1.0))
                if mode == "heatmap":
                    self._heat[led] = min(1.0, self._heat.get(led, 0.0) + dt * 0.45)

            # Prune expired wave events & fully decayed fade trails
            max_age = 2.4 / spd
            self._events = [ev for ev in self._events if (t - ev.t0) <= max_age]
            events = list(self._events)
            if self._key_decay:
                fade_max = 2.6 / spd
                self._key_decay = {
                    led: v for led, v in self._key_decay.items()
                    if led in held or (t - v[0]) <= fade_max
                }
            key_decay = dict(self._key_decay)

            if mode == "heatmap":
                cool = math.exp(-dt * 0.14 * spd)
                any_heat = False
                for led in self._heat:
                    val = self._heat[led] * cool
                    if val < 0.004:
                        self._heat[led] = 0.0
                    else:
                        self._heat[led] = val
                        any_heat = True
                heat_snap = dict(self._heat) if any_heat else {}
            else:
                heat_snap = {}

        # Zero-cost idle fast path when nothing is lit and background glow is off
        if bg <= 0.005 and not events and not key_decay and not heat_snap and not held:
            return dict(_BLACK_FRAME)

        # Optional low-glow ambient palette backdrop so keys remain readable in the dark
        acc: Dict[int, List[float]] = {}
        if bg > 0.005:
            for k in KEYS:
                nx, ny = KEY_NORM_POS[k.led]
                bc = sample_palette(pal, (nx * 0.85 + ny * 0.15 + t * 0.03) % 1.0)
                acc[k.led] = [bc[0] * bg, bc[1] * bg, bc[2] * bg]
        else:
            acc = {k.led: [0.0, 0.0, 0.0] for k in KEYS}

        if mode == "ripple":
            ring_speed = 0.85 * spd
            ring_width = 0.125
            for ev in events:
                age = t - ev.t0
                radius = age * ring_speed
                env = math.exp(-age * 1.45 * spd)
                if env < 0.01:
                    continue
                cr, cg, cb = ev.color
                for k in KEYS:
                    nx, ny = KEY_NORM_POS[k.led]
                    dist = math.hypot(nx - ev.nx, (ny - ev.ny) * _ASPECT_Y)
                    band = math.exp(-((dist - radius) / ring_width) ** 2)
                    # Subtle center glow right after keypress
                    core = math.exp(-age * 5.0 * spd) if k.led == ev.led else 0.0
                    intensity = min(1.0, band * env + core)
                    if intensity > 0.01:
                        buf = acc[k.led]
                        buf[0] += cr * intensity
                        buf[1] += cg * intensity
                        buf[2] += cb * intensity

        elif mode == "fade":
            decay_rate = 2.1 * spd
            for led, (hit_t, col) in key_decay.items():
                age = max(0.0, t - hit_t)
                intensity = 1.0 if led in held else math.exp(-age * decay_rate)
                if intensity > 0.008 and led in acc:
                    buf = acc[led]
                    buf[0] += col[0] * intensity
                    buf[1] += col[1] * intensity
                    buf[2] += col[2] * intensity

        elif mode == "cross":
            beam_speed = 16.0 * spd  # keys per second along row/col
            for ev in events:
                age = t - ev.t0
                reach = age * beam_speed
                env = math.exp(-age * 2.0 * spd)
                if env < 0.01:
                    continue
                cr, cg, cb = ev.color
                for k in KEYS:
                    if k.row != ev.row and k.col != ev.col:
                        continue
                    d_steps = abs(k.col - ev.col) if k.row == ev.row else abs(k.row - ev.row) * 2.0
                    trail = math.exp(-((d_steps - reach) / 2.2) ** 2)
                    center = math.exp(-age * 4.5 * spd) if k.led == ev.led else 0.0
                    intensity = min(1.0, trail * env + center)
                    if intensity > 0.01:
                        buf = acc[k.led]
                        buf[0] += cr * intensity
                        buf[1] += cg * intensity
                        buf[2] += cb * intensity

        elif mode == "splash":
            decay_rate = 2.6 * spd
            splash_rad = 0.165
            for ev in events:
                age = t - ev.t0
                env = math.exp(-age * decay_rate)
                if env < 0.01:
                    continue
                cr, cg, cb = ev.color
                for k in KEYS:
                    nx, ny = KEY_NORM_POS[k.led]
                    dist = math.hypot(nx - ev.nx, (ny - ev.ny) * _ASPECT_Y)
                    if dist > splash_rad:
                        continue
                    falloff = (1.0 - dist / splash_rad) ** 1.4
                    if k.led == ev.led:
                        falloff = 1.0
                    intensity = falloff * env
                    buf = acc[k.led]
                    buf[0] += cr * intensity
                    buf[1] += cg * intensity
                    buf[2] += cb * intensity

        elif mode == "spark":
            for ev in events:
                age = t - ev.t0
                cr, cg, cb = ev.color
                # Bright core flash on the pressed key
                core_env = math.exp(-age * 3.8 * spd)
                if core_env > 0.01 and ev.led in acc:
                    buf = acc[ev.led]
                    # Subtle hot-white highlight peak at impact
                    w = core_env ** 2 * 0.45
                    buf[0] += cr * core_env + 255 * w
                    buf[1] += cg * core_env + 255 * w
                    buf[2] += cb * core_env + 255 * w
                # Scattered glittering ember sparks on neighboring keys
                for n_led, delay, strength in ev.sparks:
                    s_age = age - (delay / spd)
                    if s_age < 0.0:
                        continue
                    twinkle = 0.65 + 0.35 * math.sin(s_age * 28.0 + n_led)
                    s_env = math.exp(-s_age * 3.4 * spd) * strength * twinkle
                    if s_env > 0.01 and n_led in acc:
                        buf = acc[n_led]
                        buf[0] += cr * s_env
                        buf[1] += cg * s_env
                        buf[2] += cb * s_env

        elif mode == "heatmap":
            for k in KEYS:
                h = heat_snap.get(k.led, 0.0)
                if h > 0.01:
                    col = sample_palette(pal, h)
                    gain = min(1.0, 0.25 + h * 0.95)
                    buf = acc[k.led]
                    buf[0] = max(buf[0], col[0] * gain)
                    buf[1] = max(buf[1], col[1] * gain)
                    buf[2] = max(buf[2], col[2] * gain)

        frame: Dict[int, RGB] = {}
        for led, rgb in acc.items():
            frame[led] = (
                min(255, int(rgb[0])),
                min(255, int(rgb[1])),
                min(255, int(rgb[2])),
            )
        return frame
