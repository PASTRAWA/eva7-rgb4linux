"""Command-line interface for the GamePower EVA 7 Linux RGB controller."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from typing import Dict, List

from .ambilight import (
    AMBILIGHT_MODES,
    AmbilightEngine,
    ScreenAmbilightCapture,
    ScreenCaptureError,
    clear_restore_token,
)
from .audio import (
    AUDIO_MODES,
    AUDIO_SOURCES,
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
    generate_zones,
    parse_hex_color,
)
from .notify import NOTIFY_STYLES, NotificationOverlay
from .profiles import (
    PROFILES_PATH,
    SETTINGS_PATH,
    delete_profile,
    get_next_profile_name,
    load_profiles,
    load_settings,
    save_settings,
    upsert_profile,
)
from .protocol import (
    HW_MODES,
    Eva7Error,
    Eva7Keyboard,
    RGB,
    discover_nodes,
)
from .reactive import (
    REACTIVE_MODES,
    HidKeyListener,
    ReactiveEngine,
    ReactiveInputError,
)
from .service import (
    AUTOSTART_CONFIG_PATH,
    SERVICE_NAME,
    SERVICE_PATH,
    apply_config_via_service_or_usb,
    disable_autostart,
    enable_autostart,
    format_autostart_summary,
    is_service_active,
    is_service_enabled,
    load_autostart_config,
    reload_service_if_active,
    run_daemon,
    stop_service_if_running,
)


def _check_rw(path: str) -> str:
    if os.access(path, os.R_OK | os.W_OK):
        return "RW OK"
    return "İZİN YOK (udev kuralı gerekli)"


def cmd_status(_args: argparse.Namespace) -> int:
    nodes = discover_nodes()
    print("GamePower EVA 7 Linux Sürücü Durumu")
    print("-" * 42)
    if nodes.mi02:
        print(f"  Kablolu Kontrol (MI_02): {nodes.mi02} [{_check_rw(nodes.mi02)}]")
    else:
        print("  Kablolu Kontrol (MI_02): BULUNAMADI")
    if nodes.mi03:
        print(f"  Canlı RGB Akışı (MI_03): {nodes.mi03} [{_check_rw(nodes.mi03)}]")
    else:
        print("  Canlı RGB Akışı (MI_03): BULUNAMADI")
    if nodes.kbd_boot or nodes.kbd_nkro:
        in_nodes = ", ".join(p for p in (nodes.kbd_boot, nodes.kbd_nkro) if p)
        first_node = nodes.kbd_boot or nodes.kbd_nkro
        r_ok = "READ OK" if os.access(first_node, os.R_OK) else "İZİN YOK"
        print(f"  Tuş Girişi (Tepkili)   : {in_nodes} [{r_ok}]")
    if nodes.dongle:
        print(f"  2.4GHz Alıcı (1a2c:7fff): {nodes.dongle} [{_check_rw(nodes.dongle)}]")
    return 0


def cmd_list(_args: argparse.Namespace) -> int:
    print("Özel Renk Kombinasyonları (eva7-rgb preset <isim> [--save]):")
    for name, meta in STATIC_PRESETS.items():
        print(f"  {name:16s} - {meta['label']}")

    print("\nCanlı Animasyonlar (eva7-rgb animate <efekt> --palette <palet>):")
    for name, meta in ANIMATIONS.items():
        print(f"  {name:16s} - {meta['label']}")

    print("\nTuşa Bastıkça Çalışan Tepkili Modlar (eva7-rgb reactive <mod> --palette <palet>):")
    for name, meta in REACTIVE_MODES.items():
        print(f"  {name:16s} - {meta['label']}")

    print("\nEkran Ambilight Modları (eva7-rgb ambilight <mod>):")
    for name, meta in AMBILIGHT_MODES.items():
        print(f"  {name:16s} - {meta['label']}")

    print("\nSes & Müzik Modları (eva7-rgb audio <mod> [--source system|mic]):")
    for name, meta in AUDIO_MODES.items():
        print(f"  {name:16s} - {meta['label']}")

    print("\nHazır Renk Paletleri (--palette):")
    print("  " + ", ".join(PALETTES.keys()))

    print("\nDonanım Modları (eva7-rgb hw <mod>):")
    for name, meta in HW_MODES.items():
        print(f"  {name:18s} (id={meta['id']:2d}) - {meta['label']}")
    return 0


def _apply_frame(frame: Dict[int, RGB], brightness: int, save: bool) -> None:
    stop_service_if_running()
    with Eva7Keyboard() as kb:
        if save:
            kb.save_per_key(frame, brightness=brightness, activate_custom_mode=True)
            print("Klavye dahili hafızasına kaydedildi (Mod 11 — kalıcı).")
        else:
            kb.stream_frame(frame, brightness=brightness)
            print("Canlı renk çerçevesi uygulandı (MI_03).")


def cmd_preset(args: argparse.Namespace) -> int:
    name = args.name.lower()
    if name not in STATIC_PRESETS:
        print(f"Bilinmeyen preset: {name}. Mevcut liste için 'eva7-rgb list' çalıştırın.", file=sys.stderr)
        return 2
    frame = STATIC_PRESETS[name]["fn"]()
    _apply_frame(frame, brightness=args.brightness, save=args.save)
    return 0


def cmd_gradient(args: argparse.Namespace) -> int:
    colors = [parse_hex_color(c) for c in args.colors.split(",") if c.strip()]
    if len(colors) < 2:
        print("En az 2 renk girin, örnek: '#ff0066,#00ffff'", file=sys.stderr)
        return 2
    frame = generate_gradient(colors, angle_deg=args.angle)
    _apply_frame(frame, brightness=args.brightness, save=args.save)
    return 0


def cmd_zones(args: argparse.Namespace) -> int:
    base = parse_hex_color(args.base)
    zone_map: Dict[str, RGB] = {}
    for z in ("esc", "wasd", "qwer", "arrows", "fkeys", "numbers", "nav", "modifiers", "space", "alphas"):
        val = getattr(args, z, None)
        if val:
            zone_map[z] = parse_hex_color(val)
    frame = generate_zones(base, zone_map)
    _apply_frame(frame, brightness=args.brightness, save=args.save)
    return 0


def cmd_hw(args: argparse.Namespace) -> int:
    mode_key = args.mode.lower()
    if mode_key in HW_MODES:
        mode_id = HW_MODES[mode_key]["id"]
    elif mode_key.isdigit():
        mode_id = int(mode_key)
    else:
        print(f"Bilinmeyen donanım modu: {mode_key}. 'eva7-rgb list' ile kontrol edin.", file=sys.stderr)
        return 2

    color = parse_hex_color(args.color)
    stop_service_if_running()
    with Eva7Keyboard() as kb:
        kb.set_hw_mode(
            mode_id=mode_id,
            color=color,
            brightness=args.brightness,
            speed=args.speed,
            direction=args.direction,
            colorful=args.colorful,
        )
    print(f"Donanım modu uygulandı: {mode_key} (id={mode_id}, parlaklık={args.brightness})")
    return 0


def cmd_animate(args: argparse.Namespace) -> int:
    if args.effect not in ANIMATIONS:
        print(f"Bilinmeyen animasyon: {args.effect}. 'eva7-rgb list' ile kontrol edin.", file=sys.stderr)
        return 2

    if args.colors:
        palette: List[RGB] = [parse_hex_color(c) for c in args.colors.split(",") if c.strip()]
    else:
        pal_name = args.palette.lower()
        if pal_name not in PALETTES:
            print(f"Bilinmeyen palet: {pal_name}. Paletler: {', '.join(PALETTES)}", file=sys.stderr)
            return 2
        palette = list(PALETTES[pal_name])

    engine = AnimationEngine(effect=args.effect, palette=palette, speed=args.speed)
    interval = 1.0 / max(1, min(60, args.fps))
    running = True
    stop_service_if_running()

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"Canlı animasyon çalışıyor: {args.effect} | hız={args.speed} | parlaklık={args.brightness} | {args.fps} FPS "
        "(Durdurmak için Ctrl+C)"
    )
    t0 = time.monotonic()
    with Eva7Keyboard() as kb:
        kb.enter_streaming_mode()
        while running:
            tick = time.monotonic()
            frame = engine.render(tick - t0)
            kb.stream_frame(frame, brightness=args.brightness)
            elapsed = time.monotonic() - tick
            if elapsed < interval:
                time.sleep(interval - elapsed)
    print("\nAnimasyon durduruldu.")
    return 0


def cmd_audio(args: argparse.Namespace) -> int:
    if args.mode not in AUDIO_MODES:
        print(f"Bilinmeyen ses modu: {args.mode}. 'eva7-rgb list' ile kontrol edin.", file=sys.stderr)
        return 2

    if args.colors:
        palette: List[RGB] = [parse_hex_color(c) for c in args.colors.split(",") if c.strip()]
    else:
        pal_name = args.palette.lower()
        if pal_name not in PALETTES:
            print(f"Bilinmeyen palet: {pal_name}. Paletler: {', '.join(PALETTES)}", file=sys.stderr)
            return 2
        palette = list(PALETTES[pal_name])

    engine = AudioVisualizerEngine(mode=args.mode, palette=palette, sensitivity=args.sensitivity)
    interval = 1.0 / max(1, min(60, args.fps))
    running = True
    stop_service_if_running()

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"Ses/Müzik modu çalışıyor: {args.mode} | kaynak={args.source} | "
        f"hassasiyet={args.sensitivity} | parlaklık={args.brightness} | {args.fps} FPS "
        "(Durdurmak için Ctrl+C)"
    )
    t0 = time.monotonic()
    with PipeWireAudioCapture(source=args.source, device=args.device) as cap:
        with Eva7Keyboard() as kb:
            kb.enter_streaming_mode()
            while running:
                if cap.error:
                    raise AudioCaptureError(cap.error)
                tick = time.monotonic()
                frame = engine.render(cap.get_samples(), tick - t0)
                kb.stream_frame(frame, brightness=args.brightness)
                elapsed = time.monotonic() - tick
                if elapsed < interval:
                    time.sleep(interval - elapsed)
    print("\nSes/Müzik modu durduruldu.")
    return 0


def cmd_reactive(args: argparse.Namespace) -> int:
    if args.mode not in REACTIVE_MODES:
        print(f"Bilinmeyen tepkili mod: {args.mode}. 'eva7-rgb list' ile kontrol edin.", file=sys.stderr)
        return 2

    if args.colors:
        palette: List[RGB] = [parse_hex_color(c) for c in args.colors.split(",") if c.strip()]
    else:
        pal_name = args.palette.lower()
        if pal_name not in PALETTES:
            print(f"Bilinmeyen palet: {pal_name}. Paletler: {', '.join(PALETTES)}", file=sys.stderr)
            return 2
        palette = list(PALETTES[pal_name])

    bg_level = max(0.0, min(0.45, args.bg / 100.0))
    engine = ReactiveEngine(mode=args.mode, palette=palette, speed=args.speed, bg_level=bg_level)
    listener = HidKeyListener(on_key_down=engine.trigger)
    interval = 1.0 / max(1, min(60, args.fps))
    running = True
    stop_service_if_running()

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"Tuş tepkili mod çalışıyor: {args.mode} | hız={args.speed} | arka_plan=%{args.bg} | "
        f"parlaklık={args.brightness} | {args.fps} FPS (Durdurmak için Ctrl+C)"
    )
    listener.start()
    try:
        with Eva7Keyboard() as kb:
            kb.enter_streaming_mode()
            while running:
                if listener.error:
                    raise ReactiveInputError(listener.error)
                tick = time.monotonic()
                frame = engine.render(tick, held_leds=listener.held_leds)
                kb.stream_frame(frame, brightness=args.brightness)
                elapsed = time.monotonic() - tick
                if elapsed < interval:
                    time.sleep(interval - elapsed)
    finally:
        listener.stop()
    print("\nTuş tepkili mod durduruldu.")
    return 0


def cmd_ambilight(args: argparse.Namespace) -> int:
    if args.mode not in AMBILIGHT_MODES:
        print(f"Bilinmeyen ambilight modu: {args.mode}. 'eva7-rgb list' ile kontrol edin.", file=sys.stderr)
        return 2
    if args.reset_screen:
        clear_restore_token()

    engine = AmbilightEngine(
        mode=args.mode,
        saturation=args.saturation,
        smoothing=args.smoothing,
    )
    interval = 1.0 / max(5, min(30, args.fps))
    running = True
    stop_service_if_running()

    def _stop(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    print(
        f"Ekran Ambilight başlatılıyor: {args.mode} | canlılık={args.saturation}x | "
        f"yumuşatma={args.smoothing} | parlaklık={args.brightness} | {args.fps} FPS "
        "(Durdurmak için Ctrl+C)"
    )
    with ScreenAmbilightCapture(fps=args.fps, force_prompt=args.reset_screen) as cap:
        with Eva7Keyboard() as kb:
            entered = False
            while running:
                if cap.error:
                    raise ScreenCaptureError(cap.error)
                tick = time.monotonic()
                grid, has_frame = cap.get_grid()
                if has_frame:
                    if not entered:
                        kb.enter_streaming_mode()
                        entered = True
                    frame = engine.render(grid, has_frame=True)
                    kb.stream_frame(frame, brightness=args.brightness)
                elapsed = time.monotonic() - tick
                if elapsed < interval:
                    time.sleep(interval - elapsed)
    print("\nEkran Ambilight durduruldu.")
    return 0


def cmd_reset(_args: argparse.Namespace) -> int:
    stop_service_if_running()
    with Eva7Keyboard() as kb:
        kb.factory_reset()
    print("Klavye fabrika ayarlarına sıfırlandı.")
    return 0


def cmd_daemon(_args: argparse.Namespace) -> int:
    return run_daemon()


def cmd_autostart(args: argparse.Namespace) -> int:
    action = args.autostart_action
    if action == "status":
        cfg = load_autostart_config()
        enabled = "ETKİN" if is_service_enabled() else "KAPALI"
        active = "ÇALIŞIYOR" if is_service_active() else "DURMUŞ"
        print(f"systemd servisi ({SERVICE_NAME}): {enabled} | Durum: {active}")
        print(f"  Servis dosyası: {SERVICE_PATH}")
        print(f"  Ayar dosyası  : {AUTOSTART_CONFIG_PATH}")
        print(f"  Kayıtlı mod   : {format_autostart_summary(cfg)}")
        return 0

    if action == "disable":
        disable_autostart()
        print(f"Otomatik başlatma devre dışı bırakıldı ve {SERVICE_NAME} durduruldu.")
        return 0

    if action == "enable":
        cfg: Dict[str, object]
        if args.animate:
            if args.animate not in ANIMATIONS:
                print(f"Bilinmeyen animasyon: {args.animate}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "animate",
                "effect": args.animate,
                "speed": args.speed,
                "brightness": args.brightness,
                "fps": args.fps,
            }
            if args.colors:
                cfg["colors"] = [c.strip() for c in args.colors.split(",") if c.strip()]
            else:
                if args.palette.lower() not in PALETTES:
                    print(f"Bilinmeyen palet: {args.palette}", file=sys.stderr)
                    return 2
                cfg["palette"] = args.palette.lower()
        elif args.audio:
            if args.audio not in AUDIO_MODES:
                print(f"Bilinmeyen ses modu: {args.audio}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "audio",
                "mode": args.audio,
                "source": args.source,
                "sensitivity": args.sensitivity,
                "brightness": args.brightness,
                "fps": args.fps,
            }
            if args.device:
                cfg["device"] = args.device
            if args.colors:
                cfg["colors"] = [c.strip() for c in args.colors.split(",") if c.strip()]
            else:
                if args.palette.lower() not in PALETTES:
                    print(f"Bilinmeyen palet: {args.palette}", file=sys.stderr)
                    return 2
                cfg["palette"] = args.palette.lower()
        elif args.reactive:
            if args.reactive not in REACTIVE_MODES:
                print(f"Bilinmeyen tepkili mod: {args.reactive}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "reactive",
                "mode": args.reactive,
                "speed": args.speed,
                "bg_level": round(max(0.0, min(0.45, args.bg / 100.0)), 3),
                "brightness": args.brightness,
                "fps": args.fps,
            }
            if args.colors:
                cfg["colors"] = [c.strip() for c in args.colors.split(",") if c.strip()]
            else:
                if args.palette.lower() not in PALETTES:
                    print(f"Bilinmeyen palet: {args.palette}", file=sys.stderr)
                    return 2
                cfg["palette"] = args.palette.lower()
        elif args.ambilight:
            if args.ambilight not in AMBILIGHT_MODES:
                print(f"Bilinmeyen ambilight modu: {args.ambilight}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "ambilight",
                "mode": args.ambilight,
                "saturation": args.saturation,
                "smoothing": args.smoothing,
                "brightness": args.brightness,
                "fps": min(30, max(5, args.fps)),
            }
        elif args.preset:
            if args.preset.lower() not in STATIC_PRESETS:
                print(f"Bilinmeyen preset: {args.preset}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "preset",
                "name": args.preset.lower(),
                "brightness": args.brightness,
                "save_flash": args.save_flash,
            }
        elif args.gradient:
            cols = [c.strip() for c in args.gradient.split(",") if c.strip()]
            for c in cols:
                parse_hex_color(c)
            if len(cols) < 2:
                print("En az 2 renk girin, örnek: '#ff0066,#00ffff'", file=sys.stderr)
                return 2
            cfg = {
                "kind": "gradient",
                "colors": cols,
                "angle": args.angle,
                "brightness": args.brightness,
                "save_flash": args.save_flash,
            }
        elif args.hw:
            parse_hex_color(args.color)
            cfg = {
                "kind": "hw",
                "mode": args.hw.lower(),
                "color": args.color,
                "speed": int(args.hw_speed),
                "direction": args.direction,
                "colorful": args.colorful,
                "brightness": args.brightness,
            }
        else:
            existing = load_autostart_config()
            if not existing:
                print(
                    "Bir mod belirtin (--animate, --preset, --gradient veya --hw), "
                    "örnek: eva7-rgb autostart enable --animate plasma --palette aurora",
                    file=sys.stderr,
                )
                return 2
            cfg = existing

        unit_path = enable_autostart(cfg)
        print(f"Otomatik başlatma etkinleştirildi ve başlatıldı ({unit_path})!")
        print(f"  Aktif ayar: {format_autostart_summary(cfg)}")
        return 0

    return 2


def cmd_profile(args: argparse.Namespace) -> int:
    action = args.profile_action
    profiles = load_profiles()
    settings = load_settings()
    active_name = settings.get("active_profile", "")

    if action == "list":
        if not profiles:
            print(f"No saved profiles yet ({PROFILES_PATH}).")
            print("Save one from the GUI or run: eva7-rgb profile save Gaming --preset gamer-fps")
            return 0
        print(f"Saved Profiles ({len(profiles)}):")
        for name, cfg in profiles.items():
            mark = "*" if name == active_name else " "
            print(f"  {mark} {name:18s} — {format_autostart_summary(cfg)}")
        return 0

    if action == "save":
        cfg: Dict[str, object]
        if getattr(args, "preset", None):
            if args.preset.lower() not in STATIC_PRESETS:
                print(f"Unknown preset: {args.preset}", file=sys.stderr)
                return 2
            cfg = {"kind": "preset", "name": args.preset.lower(), "brightness": args.brightness}
        elif getattr(args, "animate", None):
            if args.animate not in ANIMATIONS:
                print(f"Unknown animation: {args.animate}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "animate",
                "effect": args.animate,
                "palette": args.palette.lower(),
                "speed": args.speed,
                "brightness": args.brightness,
                "fps": 28,
            }
        elif getattr(args, "reactive", None):
            if args.reactive not in REACTIVE_MODES:
                print(f"Unknown reactive mode: {args.reactive}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "reactive",
                "mode": args.reactive,
                "palette": args.palette.lower(),
                "speed": args.speed,
                "bg_level": 0.0,
                "brightness": args.brightness,
                "fps": 30,
            }
        elif getattr(args, "audio", None):
            if args.audio not in AUDIO_MODES:
                print(f"Unknown audio mode: {args.audio}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "audio",
                "mode": args.audio,
                "source": "system",
                "palette": args.palette.lower(),
                "sensitivity": 1.0,
                "brightness": args.brightness,
                "fps": 30,
            }
        elif getattr(args, "ambilight", None):
            if args.ambilight not in AMBILIGHT_MODES:
                print(f"Unknown ambilight mode: {args.ambilight}", file=sys.stderr)
                return 2
            cfg = {
                "kind": "ambilight",
                "mode": args.ambilight,
                "saturation": 1.5,
                "smoothing": 0.45,
                "brightness": args.brightness,
                "fps": 24,
            }
        else:
            existing = load_autostart_config()
            if not existing:
                print(
                    "No active autostart config found. Specify e.g. --preset cyberpunk or --animate plasma.",
                    file=sys.stderr,
                )
                return 2
            cfg = existing

        clean = upsert_profile(args.name, cfg)
        save_settings({"active_profile": clean})
        print(f"Profile saved: {clean} ({format_autostart_summary(cfg)})")
        return 0

    if action == "apply":
        name = args.name
        if name not in profiles:
            print(f"Profile not found: {name}. Run 'eva7-rgb profile list' to see available profiles.", file=sys.stderr)
            return 2
        cfg = profiles[name]
        via = apply_config_via_service_or_usb(cfg)
        save_settings({"active_profile": name})
        print(f"Profile applied ({via}): {name} — {format_autostart_summary(cfg)}")
        return 0

    if action in ("next", "prev"):
        step = 1 if action == "next" else -1
        nxt = get_next_profile_name(active_name, step=step)
        if not nxt:
            print("No saved profiles to cycle through.", file=sys.stderr)
            return 2
        cfg = profiles[nxt]
        via = apply_config_via_service_or_usb(cfg)
        save_settings({"active_profile": nxt})
        print(f"Switched profile ({via}): {nxt} — {format_autostart_summary(cfg)}")
        return 0

    if action == "delete":
        if delete_profile(args.name):
            if active_name == args.name:
                save_settings({"active_profile": ""})
            print(f"Profile deleted: {args.name}")
            return 0
        print(f"Profile not found: {args.name}", file=sys.stderr)
        return 2

    return 2


def cmd_config(args: argparse.Namespace) -> int:
    settings = load_settings()
    changed = False
    if args.lang is not None:
        settings["lang"] = args.lang
        changed = True
    if args.lock_off is not None:
        settings["off_on_lock"] = args.lock_off == "on"
        changed = True
    if args.notify is not None:
        settings["notify_enabled"] = args.notify == "on"
        changed = True
    if args.notify_style is not None:
        settings["notify_style"] = args.notify_style
        changed = True
    if args.notify_color is not None:
        col = parse_hex_color(args.notify_color)
        settings["notify_color"] = f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}"
        changed = True
    if args.notify_app_colors is not None:
        settings["notify_app_colors"] = args.notify_app_colors == "on"
        changed = True
    if changed:
        save_settings(settings)
        reload_service_if_active()
        print("Settings updated:")
    else:
        print(f"Current settings ({SETTINGS_PATH}):")
    print(f"  lang              : {settings['lang']}")
    print(f"  off_on_lock       : {'on' if settings['off_on_lock'] else 'off'}")
    print(f"  notify_enabled    : {'on' if settings['notify_enabled'] else 'off'}")
    print(f"  notify_style      : {settings['notify_style']}")
    print(f"  notify_color      : {settings['notify_color']}")
    print(f"  notify_app_colors : {'on' if settings['notify_app_colors'] else 'off'}")
    if settings.get("active_profile"):
        print(f"  active_profile    : {settings['active_profile']}")
    return 0


def cmd_notify(args: argparse.Namespace) -> int:
    settings = load_settings()
    app_name = args.app or "EVA 7"
    urgency = int(args.urgency)

    if not args.direct and is_service_active() and shutil.which("notify-send"):
        urg_str = "critical" if urgency >= 2 else ("low" if urgency <= 0 else "normal")
        subprocess.run(
            ["notify-send", "-a", app_name, "-u", urg_str, f"EVA 7 Test ({app_name})", "Notification flash preview"],
            check=False,
        )
        print(f"Sent desktop test notification (app={app_name}, urgency={urg_str}) — daemon will flash keyboard.")
        return 0

    style = args.style or settings.get("notify_style", "edge-pulse")
    default_col = parse_hex_color(args.color or settings.get("notify_color", "#00e5ff"))
    overlay = NotificationOverlay(
        style=style,
        default_color=default_col,
        use_app_colors=bool(settings.get("notify_app_colors", True)) and not bool(args.color),
    )
    chosen = overlay.trigger(app_name=app_name, urgency=urgency, color=parse_hex_color(args.color) if args.color else None)
    print(f"Playing direct notification flash: style={style} app={app_name} rgb={chosen}")
    stop_service_if_running()
    with Eva7Keyboard() as kb:
        kb.enter_streaming_mode()
        while overlay.is_active():
            tick = time.monotonic()
            kb.stream_frame(overlay.composite({}, tick), brightness=args.brightness)
            dt = time.monotonic() - tick
            if dt < 0.036:
                time.sleep(0.036 - dt)
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    backend = getattr(args, "backend", "auto")
    start_minimized = bool(getattr(args, "tray", False))
    if backend in ("auto", "qt"):
        try:
            from .gui_qt import run_gui as run_qt_gui
            run_qt_gui(start_minimized=start_minimized)
            return 0
        except ImportError:
            if backend == "qt":
                print("PySide6 kurulu değil. Kurmak için: sudo pacman -S pyside6 (veya pip install PySide6)", file=sys.stderr)
                return 1
    from .gui import run_gui as run_gtk_gui
    run_gtk_gui()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="eva7-rgb",
        description="GamePower EVA 7 Linux Özel RGB Sürücüsü ve Aydınlatma Motoru",
    )
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="Klavye bağlantı ve hidraw izin durumunu göster").set_defaults(func=cmd_status)
    sub.add_parser("list", help="Tüm hazır renk kombinasyonlarını, animasyonları ve modları listele").set_defaults(func=cmd_list)
    sgui = sub.add_parser("gui", help="Launch Material Design 3 GUI (PySide6, with GTK3 fallback)")
    sgui.add_argument("--backend", choices=["auto", "qt", "gtk"], default="auto", help="UI backend (default: auto)")
    sgui.add_argument("--tray", "--minimized", dest="tray", action="store_true", help="Start minimized directly to the system tray")
    sgui.set_defaults(func=cmd_gui)
    sub.add_parser("daemon", help="Otomatik başlatma arka plan servisini çalıştır (systemd kullanır)").set_defaults(func=cmd_daemon)
    sub.add_parser("reset", help="Klavyeyi fabrika aydınlatma ayarlarına sıfırla").set_defaults(func=cmd_reset)

    sauto = sub.add_parser("autostart", help="systemd --user ile açılışta otomatik başlatma ayarları")
    asub = sauto.add_subparsers(dest="autostart_action", required=True)
    asub.add_parser("status", help="Otomatik başlatma servis durumunu göster").set_defaults(func=cmd_autostart)
    asub.add_parser("disable", help="Otomatik başlatmayı kapat ve servisi durdur").set_defaults(func=cmd_autostart)
    aen = asub.add_parser("enable", help="Seçili efekti/modu açılışta otomatik başlayacak şekilde etkinleştir")
    aen.add_argument("--animate", choices=list(ANIMATIONS.keys()), help="Otomatik başlatılacak canlı animasyon")
    aen.add_argument("--reactive", choices=list(REACTIVE_MODES.keys()), help="Otomatik başlatılacak tuş tepkili animasyon")
    aen.add_argument("--bg", type=int, default=0, help="Tepkili mod arka plan ışığı 0-40%% (varsayılan: 0)")
    aen.add_argument("--ambilight", choices=list(AMBILIGHT_MODES.keys()), help="Otomatik başlatılacak ekran ambilight modu")
    aen.add_argument("--saturation", type=float, default=1.5, help="Ambilight renk canlılığı 0.8-2.5 (varsayılan: 1.5)")
    aen.add_argument("--smoothing", type=float, default=0.45, help="Ambilight geçiş yumuşatma 0.0-0.9 (varsayılan: 0.45)")
    aen.add_argument("--audio", choices=list(AUDIO_MODES.keys()), help="Otomatik başlatılacak ses/müzik modu")
    aen.add_argument("--source", choices=list(AUDIO_SOURCES.keys()), default="system", help="Ses kaynağı: system veya mic")
    aen.add_argument("--device", help="Özel PipeWire/PulseAudio cihaz adı")
    aen.add_argument("--sensitivity", type=float, default=1.0, help="Ses hassasiyeti (varsayılan: 1.0)")
    aen.add_argument("--palette", default="cyberpunk", help="Animasyon paleti (varsayılan: cyberpunk)")
    aen.add_argument("--colors", help="Animasyon için özel virgüllü renkler (örn: '#ff0066,#00ffff')")
    aen.add_argument("--speed", type=float, default=1.0, help="Animasyon hızı (varsayılan: 1.0)")
    aen.add_argument("--fps", type=int, default=28, help="Animasyon FPS (varsayılan: 28)")
    aen.add_argument("--preset", help="Otomatik başlatılacak hazır renk kombinasyonu")
    aen.add_argument("--gradient", help="Otomatik başlatılacak özel gradyan ('#c1,#c2')")
    aen.add_argument("--angle", type=float, default=0.0, help="Gradyan açısı (varsayılan: 0)")
    aen.add_argument("--save-flash", action="store_true", help="Statik modu flash'a da yaz")
    aen.add_argument("--hw", help="Otomatik başlatılacak dahili donanım modu")
    aen.add_argument("--color", default="#00d4ff", help="Donanım modu rengi (#RRGGBB)")
    aen.add_argument("--hw-speed", type=int, default=4, help="Donanım modu hızı (0-5)")
    aen.add_argument("--direction", type=int, default=0, help="Donanım modu yönü (0-3)")
    aen.add_argument("--colorful", action="store_true", help="Donanım modu colorful bayrağı")
    aen.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    aen.set_defaults(func=cmd_autostart)

    sp = sub.add_parser("preset", help="Özel renk kombinasyonu uygula")
    sp.add_argument("name", help="Preset adı (örn: cyberpunk, vaporwave, gamer-fps, ice-fire)")
    sp.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sp.add_argument("--save", action="store_true", help="Klavyenin kalıcı hafızasına kaydet (Mod 11)")
    sp.set_defaults(func=cmd_preset)

    sg = sub.add_parser("gradient", help="Özel çoklu renk gradyanı uygula")
    sg.add_argument("colors", help="Virgülle ayrılmış hex renkler (örn: '#ff0066,#00ffff,#ffee00')")
    sg.add_argument("--angle", type=float, default=0.0, help="Gradyan açısı derece (0=yatay, 90=dikey, 45=çapraz)")
    sg.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sg.add_argument("--save", action="store_true", help="Klavyenin kalıcı hafızasına kaydet (Mod 11)")
    sg.set_defaults(func=cmd_gradient)

    sz = sub.add_parser("zones", help="Bölge bazlı renk kombinasyonu uygula")
    sz.add_argument("--base", default="#101840", help="Taban rengi (varsayılan: #101840)")
    for z in ("esc", "wasd", "qwer", "arrows", "fkeys", "numbers", "nav", "modifiers", "space", "alphas"):
        sz.add_argument(f"--{z}", help=f"{z.upper()} bölgesi rengi (#RRGGBB)")
    sz.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sz.add_argument("--save", action="store_true", help="Klavyenin kalıcı hafızasına kaydet (Mod 11)")
    sz.set_defaults(func=cmd_zones)

    sa = sub.add_parser("animate", help="Canlı özel RGB animasyonu çalıştır (MI_03 streaming)")
    sa.add_argument("effect", choices=list(ANIMATIONS.keys()), help="Animasyon efekti")
    sa.add_argument("--palette", default="cyberpunk", help="Hazır palet adı (varsayılan: cyberpunk)")
    sa.add_argument("--colors", help="Özel virgüllü renkler (örn: '#ff0055,#00ffcc')")
    sa.add_argument("--speed", type=float, default=1.0, help="Animasyon hızı (varsayılan: 1.0)")
    sa.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sa.add_argument("--fps", type=int, default=28, help="Saniyedeki kare sayısı (varsayılan: 28)")
    sa.set_defaults(func=cmd_animate)

    sm = sub.add_parser("audio", help="PipeWire ses ve müziğe duyarlı canlı RGB modu")
    sm.add_argument("mode", nargs="?", default="spectrum", choices=list(AUDIO_MODES.keys()), help="Görselleştirme modu (varsayılan: spectrum)")
    sm.add_argument("--source", choices=list(AUDIO_SOURCES.keys()), default="system", help="Ses kaynağı: system (müzik) veya mic (mikrofon)")
    sm.add_argument("--device", help="Özel PipeWire/PulseAudio cihaz adı (opsiyonel)")
    sm.add_argument("--palette", default="cyberpunk", help="Hazır palet adı (varsayılan: cyberpunk)")
    sm.add_argument("--colors", help="Özel virgüllü renkler (örn: '#ff0055,#00ffcc')")
    sm.add_argument("--sensitivity", type=float, default=1.0, help="Hassasiyet 0.3-3.0 (varsayılan: 1.0)")
    sm.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sm.add_argument("--fps", type=int, default=30, help="Saniyedeki kare sayısı (varsayılan: 30)")
    sm.set_defaults(func=cmd_audio)

    sr = sub.add_parser("reactive", help="Tuşa bastıkça aktif olan canlı RGB animasyonu")
    sr.add_argument("mode", nargs="?", default="ripple", choices=list(REACTIVE_MODES.keys()), help="Tepkili efekt modu (varsayılan: ripple)")
    sr.add_argument("--palette", default="cyberpunk", help="Hazır palet adı (varsayılan: cyberpunk)")
    sr.add_argument("--colors", help="Özel virgüllü renkler (örn: '#ff0055,#00ffcc')")
    sr.add_argument("--speed", type=float, default=1.0, help="Dalga/sönme hızı 0.3-2.5 (varsayılan: 1.0)")
    sr.add_argument("--bg", type=int, default=0, help="Tuşa basılmadığında arka plan ışığı 0-40%% (varsayılan: 0)")
    sr.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sr.add_argument("--fps", type=int, default=30, help="Saniyedeki kare sayısı (varsayılan: 30)")
    sr.set_defaults(func=cmd_reactive)

    samb = sub.add_parser("ambilight", help="Ekran renklerini canlı olarak klavyeye yansıt (Screen Sync)")
    samb.add_argument("mode", nargs="?", default="full-screen", choices=list(AMBILIGHT_MODES.keys()), help="Eşleme modu (varsayılan: full-screen)")
    samb.add_argument("--saturation", type=float, default=1.5, help="Renk canlılığı / doygunluk 0.8-2.5 (varsayılan: 1.5)")
    samb.add_argument("--smoothing", type=float, default=0.45, help="Geçiş yumuşatma 0.0-0.9 (varsayılan: 0.45)")
    samb.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    samb.add_argument("--fps", type=int, default=24, help="Saniyedeki kare sayısı (varsayılan: 24)")
    samb.add_argument("--reset-screen", action="store_true", help="Kayıtlı ekran paylaşım iznini sıfırla ve yeniden monitör seç")
    samb.set_defaults(func=cmd_ambilight)

    sh = sub.add_parser("hw", help="Klavyenin dahili donanım modunu seç (0x88/0x89)")
    sh.add_argument("mode", help="Mod adı veya ID (örn: always-on, rotating-storm, spectrum, 1..11)")
    sh.add_argument("--color", default="#00d4ff", help="Renk (#RRGGBB)")
    sh.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sh.add_argument("--speed", type=int, default=4, help="Hız 0-5")
    sh.add_argument("--direction", type=int, default=0, help="Yön 0-3")
    sh.add_argument("--colorful", action="store_true", help="Çok renkli (colorful) bayrağını aç")
    sh.set_defaults(func=cmd_hw)

    sprof = sub.add_parser("profile", help="Manage and switch named RGB profiles (great for desktop shortcuts)")
    psub = sprof.add_subparsers(dest="profile_action", required=True)
    psub.add_parser("list", help="List saved profiles").set_defaults(func=cmd_profile)
    psave = psub.add_parser("save", help="Save active config (or specified mode) as a named profile")
    psave.add_argument("name", help="Profile name (e.g. Gaming, Night, Music)")
    psave.add_argument("--preset", help="Optional static preset to save")
    psave.add_argument("--animate", choices=list(ANIMATIONS.keys()), help="Optional live animation to save")
    psave.add_argument("--reactive", choices=list(REACTIVE_MODES.keys()), help="Optional reactive mode to save")
    psave.add_argument("--audio", choices=list(AUDIO_MODES.keys()), help="Optional audio mode to save")
    psave.add_argument("--ambilight", choices=list(AMBILIGHT_MODES.keys()), help="Optional ambilight mode to save")
    psave.add_argument("--palette", default="cyberpunk", help="Palette for live modes (default: cyberpunk)")
    psave.add_argument("--speed", type=float, default=1.0, help="Animation/reactive speed (default: 1.0)")
    psave.add_argument("--brightness", type=int, default=255, help="Brightness 0-255 (default: 255)")
    psave.set_defaults(func=cmd_profile)
    papply = psub.add_parser("apply", help="Apply a saved profile immediately")
    papply.add_argument("name", help="Profile name")
    papply.set_defaults(func=cmd_profile)
    psub.add_parser("next", help="Switch to the next saved profile").set_defaults(func=cmd_profile)
    psub.add_parser("prev", help="Switch to the previous saved profile").set_defaults(func=cmd_profile)
    pdel = psub.add_parser("delete", help="Delete a saved profile")
    pdel.add_argument("name", help="Profile name")
    pdel.set_defaults(func=cmd_profile)

    scfg = sub.add_parser("config", help="View or update persistent user settings (language, lock-screen off, notifications)")
    scfg.add_argument("--lang", choices=["en", "tr"], help="UI language (en or tr)")
    scfg.add_argument("--lock-off", choices=["on", "off"], help="Turn LEDs off while screen is locked (daemon)")
    scfg.add_argument("--notify", choices=["on", "off"], help="Enable or disable desktop notification flash")
    scfg.add_argument("--notify-style", choices=list(NOTIFY_STYLES.keys()), help="Notification flash style")
    scfg.add_argument("--notify-color", help="Default notification flash color (#RRGGBB)")
    scfg.add_argument("--notify-app-colors", choices=["on", "off"], help="Auto-color by app (Discord, Telegram, Steam, etc.)")
    scfg.set_defaults(func=cmd_config)

    snot = sub.add_parser("notify", help="Trigger a test desktop notification flash on the keyboard")
    snot.add_argument("--app", default="Discord", help="Simulated app name (e.g. Discord, Telegram, WhatsApp, Steam, Spotify)")
    snot.add_argument("--urgency", type=int, choices=[0, 1, 2], default=1, help="Urgency level (1=normal, 2=critical red)")
    snot.add_argument("--style", choices=list(NOTIFY_STYLES.keys()), help="Override flash style for direct preview")
    snot.add_argument("--color", help="Override hex color (#RRGGBB) for direct preview")
    snot.add_argument("--brightness", type=int, default=255, help="Brightness 0-255 (default: 255)")
    snot.add_argument("--direct", action="store_true", help="Stream flash directly over USB instead of sending notify-send")
    snot.set_defaults(func=cmd_notify)

    return p


def main(argv: List[str] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except (Eva7Error, AudioCaptureError, ReactiveInputError, ScreenCaptureError, ValueError, RuntimeError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
