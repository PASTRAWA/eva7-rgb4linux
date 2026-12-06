"""Command-line interface for the GamePower EVA 7 Linux RGB controller."""

import argparse
import os
import signal
import sys
import time
from typing import Dict, List

from .effects import (
    ANIMATIONS,
    PALETTES,
    STATIC_PRESETS,
    AnimationEngine,
    generate_gradient,
    generate_zones,
    parse_hex_color,
)
from .protocol import (
    HW_MODES,
    Eva7Error,
    Eva7Keyboard,
    RGB,
    discover_nodes,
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

    print("\nHazır Renk Paletleri (--palette):")
    print("  " + ", ".join(PALETTES.keys()))

    print("\nDonanım Modları (eva7-rgb hw <mod>):")
    for name, meta in HW_MODES.items():
        print(f"  {name:18s} (id={meta['id']:2d}) - {meta['label']}")
    return 0


def _apply_frame(frame: Dict[int, RGB], brightness: int, save: bool) -> None:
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


def cmd_reset(_args: argparse.Namespace) -> int:
    with Eva7Keyboard() as kb:
        kb.factory_reset()
    print("Klavye fabrika ayarlarına sıfırlandı.")
    return 0


def cmd_gui(_args: argparse.Namespace) -> int:
    from .gui import run_gui
    run_gui()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="eva7-rgb",
        description="GamePower EVA 7 Linux Özel RGB Sürücüsü ve Aydınlatma Motoru",
    )
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="Klavye bağlantı ve hidraw izin durumunu göster").set_defaults(func=cmd_status)
    sub.add_parser("list", help="Tüm hazır renk kombinasyonlarını, animasyonları ve modları listele").set_defaults(func=cmd_list)
    sub.add_parser("gui", help="Grafik arayüzü (GTK3) başlat").set_defaults(func=cmd_gui)
    sub.add_parser("reset", help="Klavyeyi fabrika aydınlatma ayarlarına sıfırla").set_defaults(func=cmd_reset)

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

    sh = sub.add_parser("hw", help="Klavyenin dahili donanım modunu seç (0x88/0x89)")
    sh.add_argument("mode", help="Mod adı veya ID (örn: always-on, rotating-storm, spectrum, 1..11)")
    sh.add_argument("--color", default="#00d4ff", help="Renk (#RRGGBB)")
    sh.add_argument("--brightness", type=int, default=255, help="Parlaklık 0-255 (varsayılan: 255)")
    sh.add_argument("--speed", type=int, default=4, help="Hız 0-5")
    sh.add_argument("--direction", type=int, default=0, help="Yön 0-3")
    sh.add_argument("--colorful", action="store_true", help="Çok renkli (colorful) bayrağını aç")
    sh.set_defaults(func=cmd_hw)

    return p


def main(argv: List[str] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except (Eva7Error, ValueError) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
