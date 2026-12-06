"""Unit tests for the GamePower EVA 7 Linux RGB driver (no hardware required)."""

import unittest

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
from eva7_rgb.keymap import KEYS, KEYS_BY_LED, MAX_LED_INDEX, ZONES
from eva7_rgb.protocol import HW_MODES, _make_report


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


if __name__ == "__main__":
    unittest.main()
