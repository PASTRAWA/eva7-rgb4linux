"""Unit tests for the GamePower EVA 7 Linux RGB driver (no hardware required)."""

import math
import os
import tempfile
import unittest
from unittest import mock

import eva7_rgb.profiles as profiles_mod
from eva7_rgb.cli import build_parser

from eva7_rgb.ambilight import (
    AMBILIGHT_MODES,
    GRID_H,
    GRID_W,
    AmbilightEngine,
)
from eva7_rgb.audio import (
    AUDIO_MODES,
    FFT_SIZE,
    SAMPLE_RATE,
    AudioVisualizerEngine,
    build_capture_command,
)

from eva7_rgb.effects import (
    ANIMATIONS,
    PALETTES,
    STATIC_PRESETS,
    AnimationEngine,
    generate_gradient,
    generate_radial,
    generate_zones,
    parse_hex_color,
    rgb_to_hex,
)
from eva7_rgb.keymap import HID_USAGE_TO_LED, KEYS, KEYS_BY_LED, MAX_LED_INDEX, ZONES
from eva7_rgb.m3_theme import build_m3_dark_palette, build_qss, extract_seed_hue, lerp_m3_palette
from eva7_rgb.notify import (
    CRITICAL_COLOR,
    NOTIFY_STYLES,
    NotificationOverlay,
    is_osd_notification,
    resolve_notification_color,
)
from eva7_rgb.protocol import HW_MODES, _make_report
from eva7_rgb.reactive import (
    REACTIVE_MODES,
    ReactiveEngine,
    parse_boot_report,
    parse_nkro_report,
)
from eva7_rgb.service import (
    _build_static_frame,
    format_autostart_summary,
    render_service_unit,
)


class TestKeymap(unittest.TestCase):
    def test_key_count_and_uniqueness(self):
        self.assertEqual(len(KEYS), 88)
        self.assertEqual(len(KEYS_BY_LED), 88)
        self.assertEqual(MAX_LED_INDEX, 106)

    def test_zones_contain_valid_leds(self):
        for zone_name, leds in ZONES.items():
            self.assertTrue(len(leds) > 0, f"Empty zone: {zone_name}")
            for led in leds:
                self.assertIn(led, KEYS_BY_LED, f"Unknown LED {led} in zone {zone_name}")


class TestProtocolFraming(unittest.TestCase):
    def test_report_padding_and_length(self):
        rep = _make_report(bytes([0x88, 0x00, 0x05]))
        self.assertEqual(len(rep), 65)
        self.assertEqual(rep[0], 0x00)
        self.assertEqual(rep[1:4], bytes([0x88, 0x00, 0x05]))
        self.assertTrue(all(b == 0 for b in rep[4:]))

    def test_report_rejects_oversize_payload(self):
        with self.assertRaises(ValueError):
            _make_report(bytes(65))

    def test_hw_modes_ids_unique(self):
        ids = [m["id"] for m in HW_MODES.values()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_enter_streaming_wakes_hw_brightness_once(self):
        from eva7_rgb.protocol import Eva7Keyboard

        kb = Eva7Keyboard()
        kb._fd_mi02 = 99
        written = []
        kb._write = lambda _fd, payload: written.append(bytes(payload))

        # First call wakes hardware brightness (0x88 + 0x89 br=255) before 0xF0 0xF4 0x01
        kb.enter_streaming_mode()
        self.assertEqual(len(written), 3)
        self.assertEqual(written[0][:3], bytes([0x88, 0x00, 0x01]))
        self.assertEqual(written[1][0], 0x89)
        self.assertEqual(written[1][6], 255)
        self.assertEqual(written[2], bytes([0xF0, 0xF4, 0x01]))

        # Second call (e.g. streaming watchdog keepalive) does NOT re-send 0x88/0x89
        written.clear()
        kb.enter_streaming_mode()
        self.assertEqual(written, [bytes([0xF0, 0xF4, 0x01])])

        # After setting brightness=0 (lock-screen off), next enter_streaming_mode wakes brightness again
        kb.set_hw_mode(1, color=(0, 0, 0), brightness=0)
        written.clear()
        kb.enter_streaming_mode()
        self.assertEqual(len(written), 3)
        self.assertEqual(written[1][6], 255)
        self.assertEqual(written[2], bytes([0xF0, 0xF4, 0x01]))


class TestEffects(unittest.TestCase):
    def test_color_parsing_roundtrip(self):
        self.assertEqual(parse_hex_color("#ff00aa"), (255, 0, 170))
        self.assertEqual(parse_hex_color("0f8"), (0, 255, 136))
        self.assertEqual(rgb_to_hex((0, 212, 255)), "#00d4ff")
        with self.assertRaises(ValueError):
            parse_hex_color("not-a-color")

    def test_all_static_presets(self):
        for name, meta in STATIC_PRESETS.items():
            frame = meta["fn"]()
            self.assertEqual(len(frame), 88, f"Preset {name} missing keys")
            for led, (r, g, b) in frame.items():
                self.assertIn(led, KEYS_BY_LED)
                self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)

    def test_gradients_and_zones(self):
        grad = generate_gradient([(255, 0, 0), (0, 255, 255)], angle_deg=45)
        self.assertEqual(len(grad), 88)
        rad = generate_radial([(255, 255, 255), (0, 0, 255)])
        self.assertEqual(len(rad), 88)
        z = generate_zones((10, 10, 30), {"wasd": (0, 255, 200), "esc": (255, 0, 0)})
        self.assertEqual(z[0], (255, 0, 0))
        self.assertEqual(z[39], (0, 255, 200))

    def test_all_live_animations(self):
        for eff_name in ANIMATIONS:
            eng = AnimationEngine(eff_name, PALETTES["cyberpunk"], speed=1.2)
            for t in (0.0, 0.5, 1.5, 3.0):
                frame = eng.render(t)
                self.assertEqual(len(frame), 88, f"Animation {eff_name} missing keys")


class TestService(unittest.TestCase):
    def test_render_service_unit(self):
        unit = render_service_unit("/usr/local/bin/eva7-rgb")
        self.assertIn("ExecStart=/usr/local/bin/eva7-rgb daemon", unit)
        self.assertIn("WantedBy=default.target", unit)

    def test_build_static_frame_variants(self):
        f1 = _build_static_frame({"kind": "preset", "name": "vaporwave"})
        self.assertEqual(len(f1), 88)
        f2 = _build_static_frame({"kind": "gradient", "colors": ["#ff0000", "#0000ff"], "angle": 45})
        self.assertEqual(len(f2), 88)
        f3 = _build_static_frame({"kind": "painter", "keys": {"0": [255, 0, 0], "39": [0, 255, 0]}})
        self.assertEqual(f3[0], (255, 0, 0))
        self.assertEqual(f3[39], (0, 255, 0))

    def test_format_summary(self):
        s = format_autostart_summary({"kind": "animate", "effect": "plasma", "palette": "aurora", "speed": 1.2, "brightness": 255})
        self.assertIn("plasma", s)
        self.assertIn("aurora", s)
        s2 = format_autostart_summary({"kind": "audio", "mode": "spectrum", "source": "system", "palette": "cyberpunk", "sensitivity": 1.2, "brightness": 255})
        self.assertIn("spectrum", s2)
        self.assertIn("system", s2)


class TestAudioVisualizer(unittest.TestCase):
    def test_build_capture_command(self):
        cmd_sys = build_capture_command("system")
        self.assertTrue(len(cmd_sys) >= 3)
        cmd_mic = build_capture_command("mic")
        self.assertTrue(len(cmd_mic) >= 3)

    def test_fft_distinguishes_bass_from_treble(self):
        eng = AudioVisualizerEngine("spectrum", PALETTES["cyberpunk"], sensitivity=1.5)
        bass_wave = [0.7 * math.sin(2.0 * math.pi * 100.0 * i / SAMPLE_RATE) for i in range(FFT_SIZE)]
        bands_bass, rms_bass, bass_val = eng.analyze(bass_wave)
        self.assertGreater(rms_bass, 0.2)
        self.assertGreater(bass_val, bands_bass[-1])

        eng2 = AudioVisualizerEngine("spectrum", PALETTES["cyberpunk"], sensitivity=1.5)
        treble_wave = [0.7 * math.sin(2.0 * math.pi * 6000.0 * i / SAMPLE_RATE) for i in range(FFT_SIZE)]
        bands_treble, _, bass_val2 = eng2.analyze(treble_wave)
        self.assertGreater(max(bands_treble[-4:]), bass_val2)

    def test_all_audio_modes_render_88_keys(self):
        signal_wave = [0.5 * math.sin(2.0 * math.pi * 180.0 * i / SAMPLE_RATE) for i in range(FFT_SIZE)]
        silence = [0.0] * FFT_SIZE
        for mode in AUDIO_MODES:
            eng = AudioVisualizerEngine(mode, PALETTES["aurora"], sensitivity=1.2)
            for idx, buf in enumerate((silence, signal_wave, signal_wave, silence)):
                frame = eng.render(buf, idx * 0.033)
                self.assertEqual(len(frame), 88, f"Audio mode {mode} missing keys")
                for led, (r, g, b) in frame.items():
                    self.assertIn(led, KEYS_BY_LED)
                    self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)


class TestReactiveTyping(unittest.TestCase):
    def test_hid_usage_table_unique_88(self):
        self.assertEqual(len(HID_USAGE_TO_LED), 88)

    def test_parse_boot_and_nkro_reports(self):
        # LCtrl (bit 0 -> 0xE0) + LShift (bit 1 -> 0xE1) + 'W' (0x1A) + 'A' (0x04)
        boot = bytes([0x03, 0x00, 0x1A, 0x04, 0x00, 0x00, 0x00, 0x00])
        leds = parse_boot_report(boot)
        self.assertEqual(leds, {HID_USAGE_TO_LED[0xE0], HID_USAGE_TO_LED[0xE1], HID_USAGE_TO_LED[0x1A], HID_USAGE_TO_LED[0x04]})

        # NKRO report ID 0x02 with bits set for 0x04 ('A') and 0x2C ('Space')
        nkro = bytearray(33)
        nkro[0] = 0x02
        nkro[1 + (0x04 // 8)] |= 1 << (0x04 % 8)
        nkro[1 + (0x2C // 8)] |= 1 << (0x2C % 8)
        self.assertEqual(parse_nkro_report(bytes(nkro)), {HID_USAGE_TO_LED[0x04], HID_USAGE_TO_LED[0x2C]})

        # Non-keyboard mouse report ID 0x01 must return None
        self.assertIsNone(parse_nkro_report(bytes([0x01, 0x00, 0x05, 0x00])))

    def test_all_reactive_modes_trigger_and_render_88(self):
        for mode in REACTIVE_MODES:
            eng = ReactiveEngine(mode=mode, palette=PALETTES["cyberpunk"], speed=1.0, bg_level=0.0)
            idle = eng.render(now=0.0)
            self.assertEqual(len(idle), 88)
            self.assertEqual(sum(sum(c) for c in idle.values()), 0)

            eng.trigger(64, now=1.0)  # 'H' key center
            active = eng.render(now=1.12)
            self.assertEqual(len(active), 88)
            self.assertGreater(sum(sum(c) for c in active.values()), 0, f"Reactive mode {mode} produced no light")
            for led, (r, g, b) in active.items():
                self.assertIn(led, KEYS_BY_LED)
                self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)

        summary = format_autostart_summary({"kind": "reactive", "mode": "ripple", "palette": "cyberpunk", "speed": 1.2, "bg_level": 0.1, "brightness": 255})
        self.assertIn("ripple", summary)
        self.assertIn("%10", summary)


class TestAmbilight(unittest.TestCase):
    def _make_split_grid(self) -> bytes:
        # Left half pure red, right half pure cyan (bottom row vivid green)
        buf = bytearray(GRID_W * GRID_H * 3)
        for y in range(GRID_H):
            for x in range(GRID_W):
                i = (y * GRID_W + x) * 3
                if y >= GRID_H - 3:
                    buf[i : i + 3] = bytes((0, 230, 60))
                elif x < GRID_W // 2:
                    buf[i : i + 3] = bytes((240, 20, 20))
                else:
                    buf[i : i + 3] = bytes((0, 210, 255))
        return bytes(buf)

    def test_all_ambilight_modes_render_88_keys_and_spatial_mapping(self):
        grid = self._make_split_grid()
        for mode in AMBILIGHT_MODES:
            eng = AmbilightEngine(mode=mode, saturation=1.4, smoothing=0.0)
            frame = eng.render(grid, has_frame=True)
            self.assertEqual(len(frame), 88, f"Ambilight mode {mode} missing keys")
            for led, (r, g, b) in frame.items():
                self.assertIn(led, KEYS_BY_LED)
                self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)

        # Full-screen spatial verification: Esc (top-left) is red, Pause (top-right) is cyan
        fs = AmbilightEngine(mode="full-screen", saturation=1.2, smoothing=0.0).render(grid, has_frame=True)
        self.assertGreater(fs[0][0], fs[0][2] + 100)    # Esc red > blue
        self.assertGreater(fs[15][2], fs[15][0] + 100)  # Pause blue > red

        summary = format_autostart_summary({"kind": "ambilight", "mode": "full-screen", "saturation": 1.5, "smoothing": 0.45, "brightness": 255})
        self.assertIn("full-screen", summary)
        self.assertIn("1.5x", summary)


class TestM3Theme(unittest.TestCase):
    def test_seed_hue_and_palette_generation(self):
        hue = extract_seed_hue([(0, 240, 255), (0, 0, 0)])
        self.assertTrue(0.45 <= hue <= 0.55)
        pal = build_m3_dark_palette(hue)
        self.assertTrue(pal.surface.startswith("#"))
        self.assertTrue(pal.primary.startswith("#"))
        qss = build_qss(pal)
        self.assertIn(pal.primary, qss)
        self.assertIn("QFrame#NavRail", qss)

        pal2 = build_m3_dark_palette(0.05)
        mid = lerp_m3_palette(pal, pal2, 0.5)
        self.assertNotEqual(mid.primary, pal.primary)
        self.assertNotEqual(mid.primary, pal2.primary)
        self.assertEqual(lerp_m3_palette(pal, pal2, 0.0), pal)
        self.assertEqual(lerp_m3_palette(pal, pal2, 1.0), pal2)


class TestProfilesAndI18n(unittest.TestCase):
    def test_settings_and_profiles_crud_and_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(profiles_mod, "CONFIG_DIR", tmp), \
                 mock.patch.object(profiles_mod, "SETTINGS_PATH", os.path.join(tmp, "settings.json")), \
                 mock.patch.object(profiles_mod, "PROFILES_PATH", os.path.join(tmp, "profiles.json")):
                # Settings persistence & partial merge
                profiles_mod.save_settings({"lang": "en", "off_on_lock": False})
                s = profiles_mod.load_settings()
                self.assertEqual(s["lang"], "en")
                self.assertFalse(s["off_on_lock"])
                profiles_mod.save_settings({"active_profile": "Gaming", "minimize_to_tray": False})
                s2 = profiles_mod.load_settings()
                self.assertEqual(s2["lang"], "en")
                self.assertFalse(s2["off_on_lock"])
                self.assertEqual(s2["active_profile"], "Gaming")
                self.assertFalse(s2["minimize_to_tray"])

                # Named profiles upsert, ordering, cycling, delete
                profiles_mod.upsert_profile("Gaming", {"kind": "preset", "name": "gamer-fps", "brightness": 255})
                profiles_mod.upsert_profile("Night", {"kind": "animate", "effect": "aurora-curtain", "palette": "nord"})
                profiles_mod.upsert_profile("Music", {"kind": "audio", "mode": "spectrum", "palette": "aurora"})

                loaded = profiles_mod.load_profiles()
                self.assertEqual(list(loaded.keys()), ["Gaming", "Night", "Music"])
                self.assertEqual(profiles_mod.get_next_profile_name("Gaming", step=1), "Night")
                self.assertEqual(profiles_mod.get_next_profile_name("Music", step=1), "Gaming")
                self.assertEqual(profiles_mod.get_next_profile_name("Gaming", step=-1), "Music")
                self.assertEqual(profiles_mod.get_next_profile_name("", step=1), "Gaming")

                self.assertTrue(profiles_mod.delete_profile("Night"))
                self.assertFalse(profiles_mod.delete_profile("NonExistent"))
                self.assertEqual(list(profiles_mod.load_profiles().keys()), ["Gaming", "Music"])

    def test_tr_en_translations_complete(self):
        en_keys = set(profiles_mod.UI_STRINGS["en"].keys())
        tr_keys = set(profiles_mod.UI_STRINGS["tr"].keys())
        self.assertEqual(en_keys, tr_keys)

        for key in STATIC_PRESETS:
            self.assertIn(f"preset:{key}", profiles_mod.EN_MODE_LABELS)
        for key in ANIMATIONS:
            self.assertIn(f"anim:{key}", profiles_mod.EN_MODE_LABELS)
        for key in REACTIVE_MODES:
            self.assertIn(f"reactive:{key}", profiles_mod.EN_MODE_LABELS)
        for key in AUDIO_MODES:
            self.assertIn(f"audio:{key}", profiles_mod.EN_MODE_LABELS)
        for key in AMBILIGHT_MODES:
            self.assertIn(f"ambilight:{key}", profiles_mod.EN_MODE_LABELS)
        for key in HW_MODES:
            self.assertIn(f"hw:{key}", profiles_mod.EN_MODE_LABELS)
        for key in NOTIFY_STYLES:
            self.assertIn(f"notify:{key}", profiles_mod.EN_MODE_LABELS)

        self.assertEqual(profiles_mod.tr_text("en", "chk_lock_off"), "Off on Lock")
        self.assertEqual(profiles_mod.tr_text("tr", "chk_lock_off"), "Kilitte Kapat")

    def test_cli_profile_and_config_parser(self):
        parser = build_parser()
        args = parser.parse_args(["profile", "save", "Gaming", "--preset", "gamer-fps"])
        self.assertEqual(args.command, "profile")
        self.assertEqual(args.profile_action, "save")
        self.assertEqual(args.name, "Gaming")
        self.assertEqual(args.preset, "gamer-fps")

        args_next = parser.parse_args(["profile", "next"])
        self.assertEqual(args_next.profile_action, "next")

        args_cfg = parser.parse_args(["config", "--lang", "en", "--lock-off", "on", "--notify", "on", "--notify-style", "top-bar"])
        self.assertEqual(args_cfg.command, "config")
        self.assertEqual(args_cfg.lang, "en")
        self.assertEqual(args_cfg.lock_off, "on")
        self.assertEqual(args_cfg.notify, "on")
        self.assertEqual(args_cfg.notify_style, "top-bar")

        args_not = parser.parse_args(["notify", "--app", "Telegram", "--urgency", "2", "--direct"])
        self.assertEqual(args_not.command, "notify")
        self.assertEqual(args_not.app, "Telegram")
        self.assertEqual(args_not.urgency, 2)
        self.assertTrue(args_not.direct)

        args_gui = parser.parse_args(["gui", "--tray"])
        self.assertEqual(args_gui.command, "gui")
        self.assertTrue(args_gui.tray)


class TestNotificationFlash(unittest.TestCase):
    def test_app_color_resolution_and_critical_override(self):
        self.assertEqual(resolve_notification_color("Discord", urgency=1), (88, 101, 242))
        self.assertEqual(resolve_notification_color("Telegram Desktop", urgency=1), (34, 158, 217))
        self.assertEqual(resolve_notification_color("WhatsApp", urgency=1), (37, 211, 102))
        self.assertEqual(resolve_notification_color("Steam", urgency=1), (27, 156, 252))
        self.assertEqual(resolve_notification_color("Discord", urgency=2), CRITICAL_COLOR)
        self.assertEqual(resolve_notification_color("Discord", urgency=1, default_color=(10, 20, 30), use_app_colors=False), (10, 20, 30))

    def test_osd_filtering(self):
        self.assertTrue(is_osd_notification("org.kde.plasma.volume", "Volume", {}))
        self.assertTrue(is_osd_notification("kded", "Brightness", {"x-kde-show-osd": True}))
        self.assertTrue(is_osd_notification("notify-send", "Vol", {"value": 65}))
        self.assertFalse(is_osd_notification("plasma_workspace", "Wi-Fi Connected", {}))
        self.assertFalse(is_osd_notification("Discord", "New message from Eren", {"urgency": 1}))
        self.assertFalse(is_osd_notification("Telegram", "Ping", {}))

    def test_all_notify_styles_composite_and_expire(self):
        base = {k.led: (10, 20, 30) for k in KEYS}
        for style in NOTIFY_STYLES:
            ov = NotificationOverlay(style=style, default_color=(0, 229, 255), duration=2.0)
            self.assertFalse(ov.is_active(now=0.0))
            ov.trigger(app_name="Discord", urgency=1, now=10.0)
            self.assertTrue(ov.is_active(now=10.5))
            mid = ov.composite(base, now=10.5)
            self.assertEqual(len(mid), 88)
            self.assertNotEqual(mid, base, f"Notify style {style} produced no visible change")
            for led, (r, g, b) in mid.items():
                self.assertIn(led, KEYS_BY_LED)
                self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)
            # After duration expires, composite returns exact base_frame unchanged
            self.assertFalse(ov.is_active(now=12.5))
            self.assertIs(ov.composite(base, now=12.5), base)


if __name__ == "__main__":
    unittest.main()
