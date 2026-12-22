"""Passive D-Bus desktop notification monitor and keyboard flash overlay engine.

Listens passively to `org.freedesktop.Notifications.Notify` method calls via
D-Bus `BecomeMonitor` (zero interference with KDE Plasma, GNOME, dunst, mako,
etc.) and composites a smooth ~2-second RGB overlay onto the active keyboard
frame without interrupting running animations or static presets.
"""

import math
import threading
import time
from typing import Any, Callable, Dict, Optional, Set, Tuple

from .keymap import KEYS, ZONES

RGB = Tuple[int, int, int]

NOTIFY_STYLES: Dict[str, Dict[str, str]] = {
    "edge-pulse": {
        "label": "Kenar Nabzı (Edge Halo)",
        "desc": "Klavyenin dış kenar tuşlarında 2 vuruşlu yumuşak bildirim halosu",
    },
    "top-bar": {
        "label": "Üst Sıra (Top F-Row)",
        "desc": "ESC ve F1–F12 üst sırasında merkezden dışa açılan bildirim ışığı",
    },
    "full-pulse": {
        "label": "Tüm Klavye (Full Breath)",
        "desc": "Tüm tuşlarda 2 vuruşlu yumuşak nefes parıltısı",
    },
    "ripple": {
        "label": "Merkez Dalgası (Center Wave)",
        "desc": "Klavyenin ortasından dışa doğru yayılan tekil bildirim halkası",
    },
}

# Smart app-aware notification colors (case-insensitive substring match on app_name)
APP_NOTIFY_COLORS: Tuple[Tuple[Tuple[str, ...], RGB], ...] = (
    (("discord", "vesktop", "webcord", "armcord", "equibop"), (88, 101, 242)),
    (("telegram", "ayugram", "kotatogram"), (34, 158, 217)),
    (("whatsapp", "signal", "element", "cinny", "schildichat"), (37, 211, 102)),
    (("steam", "lutris", "heroic", "bottles"), (27, 156, 252)),
    (("spotify", "rhythmbox", "elisa", "strawberry", "clementine"), (29, 185, 84)),
    (("thunderbird", "geary", "kmail", "evolution", "mail", "gmail"), (255, 94, 87)),
    (("kdeconnect", "kde connect", "gsconnect"), (0, 215, 195)),
    (("firefox", "chromium", "chrome", "brave", "vivaldi", "zen"), (255, 145, 25)),
)

CRITICAL_COLOR: RGB = (255, 32, 48)
DEFAULT_NOTIFY_COLOR: RGB = (0, 229, 255)

# Outer perimeter LEDs of GamePower EVA 7 (88-key TKL ISO — full luminous frame)
PERIMETER_LEDS: Set[int] = (
    set(ZONES["fkeys"])
    | {0, 13, 14, 15}  # Esc, PrtSc, ScrLk, Pause
    | {16, 37, 58, 75, 94}  # Left edge
    | {29, 70, 88}  # Right main block edge (Backspace, ISO Enter, Right Shift)
    | {30, 31, 32, 51, 52, 53, 89, 104, 105, 106}  # Nav cluster + Arrows
    | {95, 96, 98, 100, 101, 102, 103}  # Bottom row
)

TOP_ROW_LEDS: Set[int] = set(ZONES["fkeys"]) | {0, 13, 14, 15}
TOP_SECONDARY_LEDS: Set[int] = set(ZONES["numbers"]) | {16, 27, 28, 29, 30, 31, 32}

# Normalized key coordinates for smooth wave/ripple rendering
_KEY_POS: Dict[int, Tuple[float, float]] = {
    k.led: (max(0.0, min(1.0, (k.x + k.w * 0.5) / 600.0)), max(0.0, min(1.0, (k.y - 38.0 + k.h * 0.5) / 230.0)))
    for k in KEYS
}

# Volume / brightness / media OSD app names & hint keys to silently ignore
_OSD_APP_SUBSTRINGS = (
    "plasma_workspace",
    "org.kde.plasma.volume",
    "xfce4-notifyd-osd",
    "gnome-settings-daemon",
    "swayosd",
    "avizo",
)
_OSD_SYNC_KEYWORDS = ("volume", "brightness", "backlight", "mic", "audio", "osd")


def is_osd_notification(app_name: str, summary: str, hints: Dict[str, Any]) -> bool:
    """Return True for transient system OSD popups (volume/brightness sliders) that should not flash."""
    low_app = (app_name or "").strip().lower()
    if any(sub in low_app for sub in _OSD_APP_SUBSTRINGS):
        return True
    if not isinstance(hints, dict):
        return False
    if "x-kde-show-osd" in hints:
        return True
    if "value" in hints and isinstance(hints["value"], (int, float)):
        return True
    sync_tag = str(hints.get("x-canonical-private-synchronous") or hints.get("x-dunst-stack-tag") or "").lower()
    if sync_tag and any(kw in sync_tag for kw in _OSD_SYNC_KEYWORDS):
        return True
    if hints.get("transient") and int(hints.get("urgency", 1)) == 0 and not summary.strip():
        return True
    return False


def resolve_notification_color(
    app_name: str,
    urgency: int = 1,
    default_color: RGB = DEFAULT_NOTIFY_COLOR,
    use_app_colors: bool = True,
) -> RGB:
    """Choose the flash RGB color based on urgency and sending application."""
    if int(urgency) >= 2:
        return CRITICAL_COLOR
    if use_app_colors and app_name:
        low = app_name.strip().lower()
        for needles, col in APP_NOTIFY_COLORS:
            if any(n in low for n in needles):
                return col
    return default_color


def _blend(base: RGB, overlay: RGB, alpha: float) -> RGB:
    a = max(0.0, min(1.0, alpha))
    if a <= 0.001:
        return base
    inv = 1.0 - a
    return (
        int(round(base[0] * inv + overlay[0] * a)),
        int(round(base[1] * inv + overlay[1] * a)),
        int(round(base[2] * inv + overlay[2] * a)),
    )


def _dim(col: RGB, factor: float) -> RGB:
    f = max(0.0, min(1.0, factor))
    return (int(round(col[0] * f)), int(round(col[1] * f)), int(round(col[2] * f)))


class NotificationOverlay:
    """Thread-safe smooth RGB overlay compositor for incoming desktop notifications."""

    def __init__(
        self,
        style: str = "edge-pulse",
        default_color: RGB = DEFAULT_NOTIFY_COLOR,
        use_app_colors: bool = True,
        duration: float = 2.6,
    ):
        self.style = style if style in NOTIFY_STYLES else "edge-pulse"
        self.default_color: RGB = default_color
        self.use_app_colors: bool = bool(use_app_colors)
        self.duration: float = max(0.6, min(6.0, float(duration)))

        self._lock = threading.Lock()
        self._active_t0: float = -100.0
        self._active_color: RGB = default_color
        self._active_style: str = self.style
        self._last_trigger_ts: float = 0.0

    def trigger(
        self,
        app_name: str = "",
        urgency: int = 1,
        color: Optional[RGB] = None,
        style: Optional[str] = None,
        now: Optional[float] = None,
    ) -> RGB:
        """Start (or refresh) a notification flash overlay and return the chosen RGB color."""
        ts = time.monotonic() if now is None else float(now)
        chosen = color if color is not None else resolve_notification_color(
            app_name=app_name,
            urgency=urgency,
            default_color=self.default_color,
            use_app_colors=self.use_app_colors,
        )
        with self._lock:
            # Soft debounce: ignore rapid duplicate bursts within 200ms unless critical
            if (ts - self._last_trigger_ts) < 0.20 and urgency < 2 and color is None:
                return self._active_color
            self._last_trigger_ts = ts
            self._active_t0 = ts
            self._active_color = chosen
            self._active_style = style if (style in NOTIFY_STYLES) else self.style
        return chosen

    def is_active(self, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            return 0.0 <= (ts - self._active_t0) < self.duration

    def composite(self, base_frame: Dict[int, RGB], now: Optional[float] = None) -> Dict[int, RGB]:
        """Blend the active notification flash cleanly over `base_frame`."""
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            elapsed = ts - self._active_t0
            if elapsed < 0.0 or elapsed >= self.duration:
                return base_frame
            p = elapsed / self.duration  # 0.0 .. 1.0
            color = self._active_color
            style = self._active_style

        # Smooth overall window envelope (quick ramp in, gentle fade out) used to duck background
        win_env = min(1.0, p / 0.12) * min(1.0, (1.0 - p) / 0.18)
        bg_duck = 1.0 - 0.78 * win_env

        # Ripple: thick bright expanding wave ring over dimmed background
        if style == "ripple":
            env = math.sin(p * math.pi) ** 0.7
            # Two crisp consecutive rings across 2.6s
            ring_p = (p * 2.0) % 1.0
            radius = ring_p * 0.98
            out: Dict[int, RGB] = {}
            for k in KEYS:
                base = _dim(base_frame.get(k.led, (0, 0, 0)), bg_duck)
                nx, ny = _KEY_POS[k.led]
                dist = math.hypot((nx - 0.5) * 1.15, (ny - 0.5) * 0.75)
                ring = max(0.0, 1.0 - abs(dist - radius) * 3.8)
                alpha = min(1.0, (ring ** 1.1) * env * 1.15)
                out[k.led] = _blend(base, color, alpha)
            return out

        # Punchy 2-beat pulse envelope (stays bright & unmistakable on real LEDs)
        pulse = (abs(math.sin(p * 2.0 * math.pi)) ** 1.15) * (1.0 - 0.15 * p)
        if style == "full-pulse":
            alpha = min(1.0, pulse * 0.96)
            return {k.led: _blend(_dim(base_frame.get(k.led, (0, 0, 0)), bg_duck), color, alpha) for k in KEYS}

        if style == "top-bar":
            out = {}
            sweep = abs(math.sin(p * 2.0 * math.pi))
            for k in KEYS:
                base = _dim(base_frame.get(k.led, (0, 0, 0)), 1.0 - 0.65 * win_env)
                if k.led in TOP_ROW_LEDS:
                    nx, _ = _KEY_POS[k.led]
                    center_bias = max(0.0, 1.0 - abs(nx - 0.5) * (1.4 - 0.9 * sweep))
                    alpha = min(1.0, (0.55 + 0.45 * center_bias) * pulse * 1.2)
                    out[k.led] = _blend(base, color, alpha)
                elif k.led in TOP_SECONDARY_LEDS:
                    out[k.led] = _blend(base, color, min(1.0, pulse * 0.55))
                else:
                    out[k.led] = base
            return out

        # Default: "edge-pulse" — full luminous perimeter frame over smoothly ducked center
        out = {}
        for k in KEYS:
            base = _dim(base_frame.get(k.led, (0, 0, 0)), bg_duck)
            if k.led in PERIMETER_LEDS:
                out[k.led] = _blend(base, color, min(1.0, pulse * 1.08))
            else:
                out[k.led] = _blend(base, color, pulse * 0.18)
        return out


class NotificationWatcher:
    """Passive session D-Bus monitor for `org.freedesktop.Notifications.Notify`."""

    def __init__(self, on_notify: Callable[[str, int], None]):
        self._on_notify = on_notify
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop = None

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            from gi.repository import Gio, GLib
        except Exception:
            return

        ctx = GLib.MainContext.new()
        ctx.push_thread_default()
        conn = None
        try:
            addr = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
            conn = Gio.DBusConnection.new_for_address_sync(
                addr,
                Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
                None,
                None,
            )
            conn.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus.Monitoring",
                "BecomeMonitor",
                GLib.Variant(
                    "(asu)",
                    (["type='method_call',path='/org/freedesktop/Notifications',member='Notify'"], 0),
                ),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )

            loop = GLib.MainLoop.new(ctx, False)
            self._loop = loop

            def _on_message(_conn, msg, incoming):
                if not incoming:
                    return msg
                try:
                    iface = msg.get_interface() or ""
                    if (
                        msg.get_member() == "Notify"
                        and iface in ("", "org.freedesktop.Notifications")
                    ):
                        body = msg.get_body()
                        if body is not None:
                            args = body.unpack()
                            if len(args) >= 7:
                                app_name = str(args[0] or "")
                                summary = str(args[3] or "")
                                hints = args[6] if isinstance(args[6], dict) else {}
                                if not is_osd_notification(app_name, summary, hints):
                                    urgency = int(hints.get("urgency", 1))
                                    self._on_notify(app_name, urgency)
                except Exception:
                    pass
                return None  # Drop inside monitor connection; never reply

            conn.add_filter(_on_message)
            loop.run()
        except Exception:
            pass
        finally:
            self._loop = None
            if conn is not None:
                try:
                    conn.close_sync(None)
                except Exception:
                    pass
            ctx.pop_thread_default()

    def stop(self) -> None:
        self._stop.set()
        loop = self._loop
        if loop is not None:
            try:
                loop.quit()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None
