"""Background daemon and systemd --user autostart management for GamePower EVA 7."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional

from .ambilight import (
    AMBILIGHT_MODES,
    AmbilightEngine,
    ScreenAmbilightCapture,
    ScreenCaptureError,
)
from .notify import NotificationOverlay, NotificationWatcher
from .profiles import load_settings
from .audio import (
    AUDIO_MODES,
    AudioCaptureError,
    AudioVisualizerEngine,
    PipeWireAudioCapture,
)
from .effects import (
    ANIMATIONS,
    PALETTES,
    STATIC_PRESETS,
    AnimationEngine,
    generate_gradient,
    parse_hex_color,
    rgb_to_hex,
)
from .protocol import HW_MODES, Eva7Error, Eva7Keyboard, RGB, discover_nodes
from .reactive import (
    REACTIVE_MODES,
    HidKeyListener,
    ReactiveEngine,
    ReactiveInputError,
)

CONFIG_DIR = os.path.expanduser("~/.config/eva7-rgb")
AUTOSTART_CONFIG_PATH = os.path.join(CONFIG_DIR, "autostart.json")
SYSTEMD_USER_DIR = os.path.expanduser("~/.config/systemd/user")
SERVICE_NAME = "eva7-rgb.service"
SERVICE_PATH = os.path.join(SYSTEMD_USER_DIR, SERVICE_NAME)


def render_service_unit(exec_path: str) -> str:
    return f"""[Unit]
Description=GamePower EVA 7 Linux Custom RGB Autostart Daemon
After=graphical-session.target

[Service]
Type=simple
ExecStart={exec_path} daemon
ExecReload=/bin/kill -HUP $MAINPID
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
"""


def resolve_executable() -> str:
    local_bin = os.path.expanduser("~/.local/bin/eva7-rgb")
    if os.path.exists(local_bin):
        return local_bin
    if os.path.exists("/usr/bin/eva7-rgb"):
        return "/usr/bin/eva7-rgb"
    repo_bin = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "eva7-rgb"))
    return repo_bin


def load_autostart_config() -> Optional[Dict[str, Any]]:
    try:
        with open(AUTOSTART_CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def save_autostart_config(cfg: Dict[str, Any]) -> str:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(AUTOSTART_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    return AUTOSTART_CONFIG_PATH


def install_user_unit(exec_path: Optional[str] = None) -> str:
    os.makedirs(SYSTEMD_USER_DIR, exist_ok=True)
    unit_text = render_service_unit(exec_path or resolve_executable())
    with open(SERVICE_PATH, "w", encoding="utf-8") as f:
        f.write(unit_text)
    return SERVICE_PATH


def _run_systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["systemctl", "--user", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def is_service_active() -> bool:
    res = _run_systemctl("is-active", SERVICE_NAME)
    return res.returncode == 0 and res.stdout.strip() == "active"


def is_service_enabled() -> bool:
    res = _run_systemctl("is-enabled", SERVICE_NAME)
    return res.returncode == 0 and res.stdout.strip() == "enabled"


def stop_service_if_running() -> bool:
    """Stop the background daemon if active so interactive CLI/GUI doesn't clash on hidraw."""
    if is_service_active():
        _run_systemctl("stop", SERVICE_NAME)
        return True
    return False


def start_service(cfg: Dict[str, Any]) -> str:
    """Save config, ensure user unit exists, and start/restart service now (without changing boot-enable)."""
    save_autostart_config(cfg)
    install_user_unit()
    _run_systemctl("daemon-reload")
    res = _run_systemctl("restart", SERVICE_NAME)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip() or "systemctl --user restart başarısız oldu.")
    return SERVICE_PATH


def reload_service(cfg: Dict[str, Any]) -> bool:
    """Update saved config and send SIGHUP if the background daemon is active."""
    save_autostart_config(cfg)
    if is_service_active():
        res = _run_systemctl("reload", SERVICE_NAME)
        return res.returncode == 0
    return False


def reload_service_if_active() -> bool:
    """Send SIGHUP to the background daemon if running (e.g. after settings change)."""
    if is_service_active():
        res = _run_systemctl("reload", SERVICE_NAME)
        return res.returncode == 0
    return False


def apply_config_via_service_or_usb(cfg: Dict[str, Any]) -> str:
    """Apply a profile/autostart config immediately.

    - Live streaming modes (animate/reactive/audio/ambilight) always run via the
      systemd --user daemon so the CLI command returns immediately.
    - Static/hw modes reload the daemon if active, or write directly over USB.
    Returns 'service' or 'usb'.
    """
    kind = cfg.get("kind", "preset")
    is_live = kind in ("animate", "reactive", "audio", "ambilight")
    if is_live or is_service_active():
        if is_service_active():
            reload_service(cfg)
        else:
            start_service(cfg)
        return "service"

    save_autostart_config(cfg)
    brightness = max(0, min(255, int(cfg.get("brightness", 255))))
    with Eva7Keyboard() as kb:
        if kind == "hw":
            mode_key = str(cfg.get("mode", "always-on")).lower()
            mode_id = HW_MODES[mode_key]["id"] if mode_key in HW_MODES else int(mode_key)
            color = parse_hex_color(str(cfg.get("color", "#00d4ff")))
            kb.set_hw_mode(
                mode_id=mode_id,
                color=color,
                brightness=brightness,
                speed=int(cfg.get("speed", 4)),
                direction=int(cfg.get("direction", 0)),
                colorful=bool(cfg.get("colorful", False)),
            )
        else:
            frame = _build_static_frame(cfg)
            if cfg.get("save_flash"):
                kb.save_per_key(frame, brightness=brightness, activate_custom_mode=True)
            else:
                kb.stream_frame(frame, brightness=brightness)
    return "usb"


def enable_autostart(cfg: Dict[str, Any]) -> str:
    """Save startup config, install user unit, enable on login, and start/restart now."""
    save_autostart_config(cfg)
    install_user_unit()
    _run_systemctl("daemon-reload")
    res = _run_systemctl("enable", SERVICE_NAME)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip() or "systemctl --user enable başarısız oldu.")
    res2 = _run_systemctl("restart", SERVICE_NAME)
    if res2.returncode != 0:
        raise RuntimeError(res2.stderr.strip() or res2.stdout.strip() or "systemctl --user restart başarısız oldu.")
    return SERVICE_PATH


def disable_autostart() -> None:
    """Stop and disable the systemd --user autostart service."""
    _run_systemctl("disable", "--now", SERVICE_NAME)


def _resolve_colors(raw_colors: List[str]) -> List[RGB]:
    out: List[RGB] = []
    for c in raw_colors:
        if isinstance(c, str):
            out.append(parse_hex_color(c))
        elif isinstance(c, (list, tuple)) and len(c) == 3:
            out.append((int(c[0]), int(c[1]), int(c[2])))
    return out


def _build_static_frame(cfg: Dict[str, Any]) -> Dict[int, RGB]:
    kind = cfg.get("kind")
    if kind == "preset":
        name = str(cfg.get("name", "cyberpunk")).lower()
        if name not in STATIC_PRESETS:
            name = "cyberpunk"
        return STATIC_PRESETS[name]["fn"]()
    if kind == "gradient":
        cols = _resolve_colors(cfg.get("colors", ["#ff0066", "#00ffff"]))
        if len(cols) < 2:
            cols = [(255, 0, 102), (0, 255, 255)]
        return generate_gradient(cols, angle_deg=float(cfg.get("angle", 0.0)))
    if kind == "painter":
        raw_map = cfg.get("keys", {})
        return {int(k): (int(v[0]), int(v[1]), int(v[2])) for k, v in raw_map.items()}
    return STATIC_PRESETS["cyberpunk"]["fn"]()


class LockScreenWatcher:
    """Watches ScreenSaver ActiveChanged(bool) on session D-Bus and logind PrepareForSleep(bool) on system D-Bus."""

    def __init__(self):
        self._locked = False
        self._sleeping = False
        self._resume_gen = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop = None

    @property
    def locked(self) -> bool:
        return self._locked

    @property
    def sleeping(self) -> bool:
        return self._sleeping

    @property
    def paused(self) -> bool:
        return self._locked or self._sleeping

    @property
    def resume_gen(self) -> int:
        return self._resume_gen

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
        session_conn = None
        session_sub = 0
        system_conn = None
        system_sub = 0
        try:
            loop = GLib.MainLoop.new(ctx, False)
            self._loop = loop

            # 1) Session D-Bus: Screen lock / unlock (KDE Plasma, GNOME, XFCE, etc.)
            try:
                session_conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

                def _on_lock_signal(_conn, _sender, _path, _iface, _sig, params):
                    try:
                        self._locked = bool(params.unpack()[0])
                    except Exception:
                        pass

                session_sub = session_conn.signal_subscribe(
                    None,
                    "org.freedesktop.ScreenSaver",
                    "ActiveChanged",
                    None,
                    None,
                    Gio.DBusSignalFlags.NONE,
                    _on_lock_signal,
                )
                try:
                    res = session_conn.call_sync(
                        "org.freedesktop.ScreenSaver",
                        "/ScreenSaver",
                        "org.freedesktop.ScreenSaver",
                        "GetActive",
                        None,
                        None,
                        Gio.DBusCallFlags.NONE,
                        1500,
                        None,
                    )
                    if res:
                        self._locked = bool(res.unpack()[0])
                except Exception:
                    pass
            except Exception:
                session_conn = None

            # 2) System D-Bus: Suspend / hibernate & resume (systemd-logind)
            try:
                system_conn = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

                def _on_sleep_signal(_conn, _sender, _path, _iface, _sig, params):
                    try:
                        going_to_sleep = bool(params.unpack()[0])
                        self._sleeping = going_to_sleep
                        if not going_to_sleep:
                            self._resume_gen += 1
                    except Exception:
                        pass

                system_sub = system_conn.signal_subscribe(
                    "org.freedesktop.login1",
                    "org.freedesktop.login1.Manager",
                    "PrepareForSleep",
                    "/org/freedesktop/login1",
                    None,
                    Gio.DBusSignalFlags.NONE,
                    _on_sleep_signal,
                )
            except Exception:
                system_conn = None

            if session_conn is None and system_conn is None:
                return

            try:
                loop.run()
            finally:
                if session_conn is not None and session_sub:
                    session_conn.signal_unsubscribe(session_sub)
                if system_conn is not None and system_sub:
                    system_conn.signal_unsubscribe(system_sub)
        except Exception:
            pass
        finally:
            self._loop = None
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


def run_daemon() -> int:
    """Hotplug-resilient background daemon driven by ~/.config/eva7-rgb/autostart.json."""
    running = True
    reload_flag = False

    def _on_stop(_sig, _frame):
        nonlocal running
        running = False

    def _on_reload(_sig, _frame):
        nonlocal reload_flag
        reload_flag = True

    signal.signal(signal.SIGINT, _on_stop)
    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGHUP, _on_reload)

    cfg = load_autostart_config() or {
        "kind": "animate",
        "effect": "wave",
        "palette": "cyberpunk",
        "speed": 1.0,
        "brightness": 255,
        "fps": 28,
    }
    settings = load_settings()
    off_on_lock = bool(settings.get("off_on_lock", True))
    notify_enabled = bool(settings.get("notify_enabled", True))
    try:
        init_notify_col = parse_hex_color(str(settings.get("notify_color", "#00e5ff")))
    except ValueError:
        init_notify_col = (0, 229, 255)
    notif_overlay = NotificationOverlay(
        style=str(settings.get("notify_style", "edge-pulse")),
        default_color=init_notify_col,
        use_app_colors=bool(settings.get("notify_app_colors", True)),
    )

    lock_watcher = LockScreenWatcher()
    lock_watcher.start()
    seen_resume_gen = lock_watcher.resume_gen

    def _should_pause_now() -> bool:
        return lock_watcher.sleeping or (off_on_lock and lock_watcher.paused)

    def _on_desktop_notify(app_name: str, urgency: int) -> None:
        if notify_enabled and not _should_pause_now():
            col = notif_overlay.trigger(app_name=app_name, urgency=urgency)
            print(
                f"[eva7-rgb daemon] notify flash: app={app_name or 'unknown'} urgency={urgency} color={rgb_to_hex(col)}",
                file=sys.stderr,
                flush=True,
            )

    notif_watcher = NotificationWatcher(on_notify=_on_desktop_notify)
    notif_watcher.start()

    try:
        while running:
            if reload_flag:
                reload_flag = False
                loaded = load_autostart_config()
                if loaded:
                    cfg = loaded
                settings = load_settings()
                off_on_lock = bool(settings.get("off_on_lock", True))
                notify_enabled = bool(settings.get("notify_enabled", True))
                notif_overlay.style = str(settings.get("notify_style", "edge-pulse"))
                notif_overlay.use_app_colors = bool(settings.get("notify_app_colors", True))
                try:
                    notif_overlay.default_color = parse_hex_color(str(settings.get("notify_color", "#00e5ff")))
                except ValueError:
                    pass

            if lock_watcher.resume_gen != seen_resume_gen:
                seen_resume_gen = lock_watcher.resume_gen
                # Allow USB HID hub a short moment to re-enumerate cleanly after system resume
                time.sleep(0.6)

            nodes = discover_nodes()
            if not nodes.mi02:
                time.sleep(2.0)
                continue

            if _should_pause_now():
                was_sleeping = lock_watcher.sleeping
                print("[eva7-rgb daemon] paused (lock/sleep) — LEDs off", file=sys.stderr, flush=True)
                kb_off = Eva7Keyboard()
                try:
                    kb_off.open()
                    kb_off.set_hw_mode(1, color=(0, 0, 0), brightness=0)
                except (Eva7Error, OSError):
                    pass
                finally:
                    kb_off.close()
                while running and not reload_flag and _should_pause_now():
                    if lock_watcher.sleeping:
                        was_sleeping = True
                    time.sleep(0.35)
                if running and not reload_flag:
                    seen_resume_gen = lock_watcher.resume_gen
                    if was_sleeping:
                        time.sleep(0.6)
                    print("[eva7-rgb daemon] resumed — restoring lighting", file=sys.stderr, flush=True)
                continue

            kb = Eva7Keyboard()
            try:
                kb.open()
                kind = cfg.get("kind", "animate")
                brightness = int(cfg.get("brightness", 255))
                print(f"[eva7-rgb daemon] applying: {format_autostart_summary(cfg)}", file=sys.stderr, flush=True)

                def should_pause_lock() -> bool:
                    return _should_pause_now() or (lock_watcher.resume_gen != seen_resume_gen)

                if kind == "animate":
                    effect = str(cfg.get("effect", "wave"))
                    if effect not in ANIMATIONS:
                        effect = "wave"
                    raw_cols = cfg.get("colors")
                    if raw_cols:
                        palette = _resolve_colors(raw_cols)
                    else:
                        pal_name = str(cfg.get("palette", "cyberpunk")).lower()
                        palette = list(PALETTES.get(pal_name, PALETTES["cyberpunk"]))
                    speed = float(cfg.get("speed", 1.0))
                    fps = max(1, min(60, int(cfg.get("fps", 28))))
                    interval = 1.0 / fps

                    engine = AnimationEngine(effect=effect, palette=palette, speed=speed)
                    kb.enter_streaming_mode()
                    t0 = time.monotonic()

                    while running and not reload_flag and not should_pause_lock():
                        tick = time.monotonic()
                        frame = engine.render(tick - t0)
                        if notif_overlay.is_active(tick):
                            frame = notif_overlay.composite(frame, tick)
                        kb.stream_frame(frame, brightness=brightness)
                        elapsed = time.monotonic() - tick
                        if elapsed < interval:
                            time.sleep(interval - elapsed)

                elif kind == "audio":
                    mode = str(cfg.get("mode", "spectrum"))
                    if mode not in AUDIO_MODES:
                        mode = "spectrum"
                    source = str(cfg.get("source", "system"))
                    device = cfg.get("device")
                    raw_cols = cfg.get("colors")
                    if raw_cols:
                        palette = _resolve_colors(raw_cols)
                    else:
                        pal_name = str(cfg.get("palette", "cyberpunk")).lower()
                        palette = list(PALETTES.get(pal_name, PALETTES["cyberpunk"]))
                    sensitivity = float(cfg.get("sensitivity", 1.0))
                    fps = max(1, min(60, int(cfg.get("fps", 30))))
                    interval = 1.0 / fps

                    engine = AudioVisualizerEngine(mode=mode, palette=palette, sensitivity=sensitivity)
                    kb.enter_streaming_mode()
                    t0 = time.monotonic()

                    with PipeWireAudioCapture(source=source, device=device) as cap:
                        while running and not reload_flag and not should_pause_lock():
                            if cap.error:
                                raise AudioCaptureError(cap.error)
                            tick = time.monotonic()
                            frame = engine.render(cap.get_samples(), tick - t0)
                            if notif_overlay.is_active(tick):
                                frame = notif_overlay.composite(frame, tick)
                            kb.stream_frame(frame, brightness=brightness)
                            elapsed = time.monotonic() - tick
                            if elapsed < interval:
                                time.sleep(interval - elapsed)

                elif kind == "reactive":
                    mode = str(cfg.get("mode", "ripple"))
                    if mode not in REACTIVE_MODES:
                        mode = "ripple"
                    raw_cols = cfg.get("colors")
                    if raw_cols:
                        palette = _resolve_colors(raw_cols)
                    else:
                        pal_name = str(cfg.get("palette", "cyberpunk")).lower()
                        palette = list(PALETTES.get(pal_name, PALETTES["cyberpunk"]))
                    speed = float(cfg.get("speed", 1.0))
                    bg_level = float(cfg.get("bg_level", 0.0))
                    fps = max(1, min(60, int(cfg.get("fps", 30))))
                    interval = 1.0 / fps

                    engine = ReactiveEngine(mode=mode, palette=palette, speed=speed, bg_level=bg_level)
                    listener = HidKeyListener(on_key_down=engine.trigger)
                    kb.enter_streaming_mode()
                    listener.start()
                    try:
                        while running and not reload_flag and not should_pause_lock():
                            if listener.error:
                                raise ReactiveInputError(listener.error)
                            tick = time.monotonic()
                            frame = engine.render(tick, held_leds=listener.held_leds)
                            if notif_overlay.is_active(tick):
                                frame = notif_overlay.composite(frame, tick)
                            kb.stream_frame(frame, brightness=brightness)
                            elapsed = time.monotonic() - tick
                            if elapsed < interval:
                                time.sleep(interval - elapsed)
                    finally:
                        listener.stop()

                elif kind == "ambilight":
                    mode = str(cfg.get("mode", "full-screen"))
                    if mode not in AMBILIGHT_MODES:
                        mode = "full-screen"
                    saturation = float(cfg.get("saturation", 1.5))
                    smoothing = float(cfg.get("smoothing", 0.45))
                    fps = max(5, min(30, int(cfg.get("fps", 24))))
                    interval = 1.0 / fps

                    engine = AmbilightEngine(mode=mode, saturation=saturation, smoothing=smoothing)
                    with ScreenAmbilightCapture(fps=fps) as cap:
                        entered = False
                        while running and not reload_flag and not should_pause_lock():
                            if cap.error:
                                raise ScreenCaptureError(cap.error)
                            tick = time.monotonic()
                            grid, has_frame = cap.get_grid()
                            if has_frame:
                                if not entered:
                                    kb.enter_streaming_mode()
                                    entered = True
                                frame = engine.render(grid, has_frame=True)
                                if notif_overlay.is_active(tick):
                                    frame = notif_overlay.composite(frame, tick)
                                kb.stream_frame(frame, brightness=brightness)
                            elapsed = time.monotonic() - tick
                            if elapsed < interval:
                                time.sleep(interval - elapsed)

                elif kind == "hw":
                    mode_raw = str(cfg.get("mode", "rotating-storm")).lower()
                    if mode_raw in HW_MODES:
                        mode_id = HW_MODES[mode_raw]["id"]
                    elif mode_raw.isdigit():
                        mode_id = int(mode_raw)
                    else:
                        mode_id = 5
                    color = parse_hex_color(str(cfg.get("color", "#00d4ff")))
                    hw_speed = int(cfg.get("speed", 4))
                    hw_dir = int(cfg.get("direction", 0))
                    hw_colorful = bool(cfg.get("colorful", False))
                    kb.set_hw_mode(
                        mode_id=mode_id,
                        color=color,
                        brightness=brightness,
                        speed=hw_speed,
                        direction=hw_dir,
                        colorful=hw_colorful,
                    )
                    poll_i = 0
                    while running and not reload_flag and not should_pause_lock():
                        if notif_overlay.is_active():
                            kb.enter_streaming_mode()
                            while running and not reload_flag and not should_pause_lock() and notif_overlay.is_active():
                                tick = time.monotonic()
                                kb.stream_frame(notif_overlay.composite({}, tick), brightness=brightness)
                                dt = time.monotonic() - tick
                                if dt < 0.036:
                                    time.sleep(0.036 - dt)
                            if running and not reload_flag and not should_pause_lock():
                                kb.set_hw_mode(
                                    mode_id=mode_id,
                                    color=color,
                                    brightness=brightness,
                                    speed=hw_speed,
                                    direction=hw_dir,
                                    colorful=hw_colorful,
                                )
                            continue
                        poll_i = (poll_i + 1) % 5
                        if poll_i == 0 and not discover_nodes().mi02:
                            break
                        time.sleep(0.15)

                else:
                    frame = _build_static_frame(cfg)
                    if cfg.get("save_flash"):
                        kb.save_per_key(frame, brightness=brightness, activate_custom_mode=True)
                    else:
                        kb.stream_frame(frame, brightness=brightness)
                    poll_i = 0
                    while running and not reload_flag and not should_pause_lock():
                        if notif_overlay.is_active():
                            kb.enter_streaming_mode()
                            while running and not reload_flag and not should_pause_lock() and notif_overlay.is_active():
                                tick = time.monotonic()
                                kb.stream_frame(notif_overlay.composite(frame, tick), brightness=brightness)
                                dt = time.monotonic() - tick
                                if dt < 0.036:
                                    time.sleep(0.036 - dt)
                            if running and not reload_flag and not should_pause_lock():
                                if cfg.get("save_flash"):
                                    kb.save_per_key(frame, brightness=brightness, activate_custom_mode=True)
                                else:
                                    kb.stream_frame(frame, brightness=brightness)
                            continue
                        poll_i = (poll_i + 1) % 5
                        if poll_i == 0 and not discover_nodes().mi02:
                            break
                        time.sleep(0.15)

            except (Eva7Error, AudioCaptureError, ReactiveInputError, ScreenCaptureError, OSError) as exc:
                print(f"[eva7-rgb daemon] waiting for device ({exc})", file=sys.stderr, flush=True)
                time.sleep(2.0)
            finally:
                kb.close()
    finally:
        notif_watcher.stop()
        lock_watcher.stop()

    return 0


def format_autostart_summary(cfg: Optional[Dict[str, Any]]) -> str:
    if not cfg:
        return "Henüz kayıtlı bir otomatik başlatma ayarı yok."
    kind = cfg.get("kind", "?")
    bright = cfg.get("brightness", 255)
    if kind == "animate":
        pal = cfg.get("palette") or ",".join(
            c if isinstance(c, str) else rgb_to_hex(tuple(c)) for c in cfg.get("colors", [])
        )
        return f"Canlı Animasyon: {cfg.get('effect')} | palet={pal} | hız={cfg.get('speed', 1.0)} | parlaklık={bright}"
    if kind == "audio":
        pal = cfg.get("palette") or ",".join(
            c if isinstance(c, str) else rgb_to_hex(tuple(c)) for c in cfg.get("colors", [])
        )
        return (
            f"Ses/Müzik ({cfg.get('source', 'system')}): {cfg.get('mode', 'spectrum')} | "
            f"palet={pal} | hassasiyet={cfg.get('sensitivity', 1.0)} | parlaklık={bright}"
        )
    if kind == "reactive":
        pal = cfg.get("palette") or ",".join(
            c if isinstance(c, str) else rgb_to_hex(tuple(c)) for c in cfg.get("colors", [])
        )
        bg_pct = int(round(float(cfg.get("bg_level", 0.0)) * 100))
        return (
            f"Tuş Tepkili: {cfg.get('mode', 'ripple')} | palet={pal} | "
            f"hız={cfg.get('speed', 1.0)} | arka_plan=%{bg_pct} | parlaklık={bright}"
        )
    if kind == "ambilight":
        return (
            f"Ekran Ambilight: {cfg.get('mode', 'full-screen')} | "
            f"canlılık={cfg.get('saturation', 1.5)}x | yumuşatma={int(round(float(cfg.get('smoothing', 0.45)) * 100))}% | "
            f"parlaklık={bright}"
        )
    if kind == "preset":
        return f"Renk Kombinasyonu: {cfg.get('name')} | parlaklık={bright}"
    if kind == "gradient":
        return f"Özel Gradyan: {','.join(cfg.get('colors', []))} | açı={cfg.get('angle', 0)}° | parlaklık={bright}"
    if kind == "painter":
        return f"Özel Tuş Boyaması ({len(cfg.get('keys', {}))} tuş) | parlaklık={bright}"
    if kind == "hw":
        return f"Donanım Modu: {cfg.get('mode')} | renk={cfg.get('color', '#00d4ff')} | parlaklık={bright}"
    return json.dumps(cfg)
