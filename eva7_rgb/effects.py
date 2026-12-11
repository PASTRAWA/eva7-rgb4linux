"""Custom color combination presets, gradient generator, zone painter, and live animation engine."""

import colorsys
import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

from .keymap import KEY_NORM_POS, KEYS, ZONES

RGB = Tuple[int, int, int]


def parse_hex_color(value: str) -> RGB:
    """Parse '#RRGGBB' or 'RRGGBB' into an (R, G, B) tuple."""
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError(f"Geçersiz hex renk kodu: {value!r} (örnek: #ff00aa)")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def rgb_to_hex(color: RGB) -> str:
    return f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"


def lerp_rgb(c1: RGB, c2: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def sample_palette(colors: Sequence[RGB], t: float, cyclic: bool = False) -> RGB:
    """Sample smoothly along a multi-color stop list at position t in [0, 1]."""
    if not colors:
        return (255, 255, 255)
    if len(colors) == 1:
        return colors[0]
    if cyclic:
        t = t % 1.0
        n = len(colors)
        pos = t * n
        i = int(pos) % n
        frac = pos - int(pos)
        return lerp_rgb(colors[i], colors[(i + 1) % n], frac)
    t = max(0.0, min(1.0, t))
    n = len(colors) - 1
    pos = t * n
    i = min(n - 1, int(pos))
    frac = pos - i
    return lerp_rgb(colors[i], colors[i + 1], frac)


def hsv_rgb(h: float, s: float = 1.0, v: float = 1.0) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (int(r * 255), int(g * 255), int(b * 255))


# Named multi-color palettes (used by both static gradients and live animations)
PALETTES: Dict[str, List[RGB]] = {
    "cyberpunk":    [(255, 0, 128), (140, 0, 255), (0, 240, 255)],
    "vaporwave":    [(255, 113, 206), (185, 103, 255), (1, 205, 254), (5, 255, 161)],
    "sunset":       [(255, 45, 0), (255, 115, 0), (255, 0, 128), (75, 0, 175)],
    "aurora":       [(0, 255, 140), (0, 210, 255), (110, 60, 255), (180, 0, 255)],
    "miami":        [(255, 35, 130), (255, 125, 195), (0, 235, 255)],
    "dracula":      [(189, 147, 249), (255, 121, 198), (80, 250, 123), (139, 233, 253)],
    "catppuccin":   [(245, 194, 231), (203, 166, 247), (137, 180, 250), (148, 226, 213), (250, 179, 135)],
    "nord":         [(136, 192, 208), (94, 129, 172), (180, 142, 173), (163, 190, 140)],
    "galaxy":       [(32, 0, 95), (120, 0, 255), (255, 0, 170), (0, 185, 255)],
    "blood-moon":   [(55, 0, 10), (220, 0, 22), (255, 75, 0), (255, 210, 165)],
    "fire":         [(255, 15, 0), (255, 95, 0), (255, 205, 0)],
    "ocean":        [(0, 25, 130), (0, 110, 255), (0, 255, 220)],
    "forest":       [(15, 130, 25), (80, 255, 40), (220, 255, 30)],
    "toxic":        [(120, 255, 0), (0, 220, 90), (155, 0, 255)],
    "cyber-lime":   [(20, 60, 0), (170, 255, 0), (0, 255, 175)],
    "emerald-gold": [(0, 130, 70), (0, 255, 135), (255, 205, 0)],
    "ice-fire":     [(255, 30, 0), (255, 140, 0), (0, 170, 255), (0, 40, 255)],
    "amber-retro":  [(255, 85, 0), (255, 155, 15), (255, 228, 155)],
    "gruvbox":      [(215, 35, 25), (235, 100, 15), (240, 175, 25), (155, 180, 25), (70, 175, 165)],
    "pastel":       [(255, 160, 190), (190, 160, 255), (140, 235, 255), (170, 255, 195)],
    "candy":        [(255, 35, 110), (255, 210, 0), (0, 225, 255)],
    "gold-noir":    [(40, 25, 0), (255, 165, 0), (255, 230, 90)],
    "sakura":       [(255, 180, 210), (255, 70, 145), (255, 240, 248)],
    "turkish":      [(230, 0, 20), (255, 255, 255), (230, 0, 20)],
    "rainbow":      [(255, 0, 0), (255, 180, 0), (0, 255, 0), (0, 230, 255), (90, 0, 255), (255, 0, 180)],
}


def generate_gradient(colors: Sequence[RGB], angle_deg: float = 0.0) -> Dict[int, RGB]:
    """Generate a smooth directional multi-color gradient across the 88 keys."""
    rad = math.radians(angle_deg)
    dx, dy = math.cos(rad), math.sin(rad)
    # Project all normalized coordinates onto the direction vector and normalize [0, 1]
    proj = {led: x * dx + y * dy for led, (x, y) in KEY_NORM_POS.items()}
    lo = min(proj.values())
    hi = max(proj.values())
    span = max(hi - lo, 1e-6)
    return {led: sample_palette(colors, (val - lo) / span, cyclic=False) for led, val in proj.items()}


def generate_radial(colors: Sequence[RGB], cx: float = 0.5, cy: float = 0.5) -> Dict[int, RGB]:
    """Generate a radial gradient from center (cx, cy) outward."""
    dists = {led: math.hypot(x - cx, y - cy) for led, (x, y) in KEY_NORM_POS.items()}
    hi = max(dists.values()) or 1.0
    return {led: sample_palette(colors, d / hi, cyclic=False) for led, d in dists.items()}


def generate_zones(
    base: RGB,
    zone_colors: Dict[str, RGB],
) -> Dict[int, RGB]:
    """Build a per-key color map from a base color plus zone overrides."""
    frame: Dict[int, RGB] = {k.led: base for k in KEYS}
    for zone_name, color in zone_colors.items():
        leds = ZONES.get(zone_name.lower())
        if leds:
            for led in leds:
                frame[led] = color
    return frame


def _preset_cyberpunk() -> Dict[int, RGB]:
    frame = generate_gradient(PALETTES["cyberpunk"], angle_deg=25)
    for led in ZONES["wasd"]:
        frame[led] = (255, 235, 0)
    frame[0] = (255, 235, 0)  # Esc
    for led in ZONES["arrows"]:
        frame[led] = (255, 235, 0)
    return frame


def _preset_gamer_fps() -> Dict[int, RGB]:
    frame = generate_zones(
        base=(12, 22, 95),
        zone_colors={
            "modifiers": (25, 0, 120),
            "fkeys": (0, 80, 180),
            "numbers": (255, 130, 0),
            "wasd": (0, 255, 230),
            "arrows": (0, 255, 230),
            "space": (0, 200, 255),
            "esc": (255, 20, 40),
        },
    )
    # Highlight R (reload), E/F (use), G (grenade), C/Shift/Ctrl
    for led in (40, 41, 62, 63):
        frame[led] = (255, 45, 70)
    return frame


def _preset_gamer_moba() -> Dict[int, RGB]:
    frame = generate_zones(
        base=(15, 20, 65),
        zone_colors={
            "numbers": (160, 0, 255),
            "qwer": (255, 200, 0),
            "space": (0, 220, 255),
            "esc": (255, 30, 30),
        },
    )
    for led in (61, 62):  # D, F (summoner spells)
        frame[led] = (0, 255, 110)
    for led in (81, 47):  # B (recall), P (shop)
        frame[led] = (0, 200, 255)
    return frame


def _preset_turkish() -> Dict[int, RGB]:
    frame = {k.led: (235, 0, 15) for k in KEYS}
    # White crescent & star inspired center highlight
    crescent = {39, 40, 41, 59, 60, 77, 78, 79, 80}
    star = {43, 64, 65}
    for led in crescent | star:
        frame[led] = (255, 255, 255)
    return frame


def _preset_matrix_static() -> Dict[int, RGB]:
    frame: Dict[int, RGB] = {}
    for k in KEYS:
        _, y = KEY_NORM_POS[k.led]
        # Brighter green toward bottom, crisp lime on WASD/Enter
        g = int(70 + 185 * (1.0 - abs(y - 0.5) * 1.3))
        frame[k.led] = (0, max(50, min(255, g)), 18)
    for led in ZONES["wasd"] | {70, 0}:
        frame[led] = (140, 255, 140)
    return frame


def _preset_ice_fire() -> Dict[int, RGB]:
    frame: Dict[int, RGB] = {}
    for k in KEYS:
        x, y = KEY_NORM_POS[k.led]
        if x < 0.48:
            frame[k.led] = sample_palette([(255, 15, 0), (255, 110, 0), (255, 210, 40)], x / 0.48)
        elif x > 0.52:
            frame[k.led] = sample_palette([(150, 240, 255), (0, 160, 255), (0, 30, 255)], (x - 0.52) / 0.48)
        else:
            frame[k.led] = (255, 255, 255)
    return frame


def _preset_retro_synth() -> Dict[int, RGB]:
    frame = generate_gradient([(255, 0, 110), (255, 140, 0), (140, 0, 255)], angle_deg=90)
    for led in ZONES["modifiers"]:
        frame[led] = (0, 235, 255)
    for led in ZONES["space"]:
        frame[led] = (255, 230, 0)
    return frame


def _preset_stealth_red() -> Dict[int, RGB]:
    return generate_zones(
        base=(110, 0, 8),
        zone_colors={
            "wasd": (255, 0, 0),
            "arrows": (255, 0, 0),
            "esc": (255, 180, 0),
            "modifiers": (45, 0, 5),
        },
    )


def _preset_arctic_mint() -> Dict[int, RGB]:
    frame = generate_gradient([(0, 255, 180), (0, 180, 255), (170, 230, 255)], angle_deg=15)
    for led in ZONES["modifiers"]:
        frame[led] = (180, 245, 255)
    return frame


def _preset_blood_moon() -> Dict[int, RGB]:
    frame = generate_radial([(255, 210, 165), (255, 65, 0), (210, 0, 18), (55, 0, 10)], 0.5, 0.45)
    for led in ZONES["wasd"] | {0}:
        frame[led] = (255, 235, 210)
    return frame


def _preset_emerald_gold() -> Dict[int, RGB]:
    frame = generate_gradient([(0, 120, 65), (0, 255, 130), (0, 140, 75)], angle_deg=20)
    for led in ZONES["wasd"] | ZONES["arrows"] | ZONES["esc"] | ZONES["space"]:
        frame[led] = (255, 205, 0)
    return frame


STATIC_PRESETS: Dict[str, dict] = {
    "cyberpunk":    {"label": "Cyberpunk 2077 (Pembe / Cyan + Sarı WASD)", "fn": _preset_cyberpunk},
    "miami":        {"label": "Miami Vice (Neon Pembe → Turkuaz)",         "fn": lambda: generate_gradient(PALETTES["miami"], 25)},
    "vaporwave":    {"label": "Vaporwave (Pembe → Mor → Turkuaz)",         "fn": lambda: generate_gradient(PALETTES["vaporwave"], 0)},
    "sunset":       {"label": "Gün Batımı (Turuncu → Pembe → Mor)",        "fn": lambda: generate_gradient(PALETTES["sunset"], 35)},
    "aurora":       {"label": "Kuzey Işıkları (Yeşil → Mavi → Mor)",       "fn": lambda: generate_gradient(PALETTES["aurora"], 15)},
    "galaxy":       {"label": "Galaksi Bulutsusu (Derin Uzay → Magenta)",  "fn": lambda: generate_radial(PALETTES["galaxy"], 0.48, 0.5)},
    "dracula":      {"label": "Dracula (Mor → Pembe → Yeşil → Cyan)",      "fn": lambda: generate_gradient(PALETTES["dracula"], 15)},
    "catppuccin":   {"label": "Catppuccin Mocha (Yumuşak Pastel)",         "fn": lambda: generate_gradient(PALETTES["catppuccin"], 0)},
    "nord":         {"label": "Nordic Frost (Kutup Mavisi & Buz)",         "fn": lambda: generate_gradient(PALETTES["nord"], 20)},
    "gruvbox":      {"label": "Gruvbox Retro (Sıcak Terminal Tonları)",    "fn": lambda: generate_gradient(PALETTES["gruvbox"], 0)},
    "amber-retro":  {"label": "Sıcak Kehribar (Gece Kodlama / Göz Dostu)", "fn": lambda: generate_gradient(PALETTES["amber-retro"], 90)},
    "blood-moon":   {"label": "Kanlı Ay (Kızıl Tutulma + Parlak WASD)",    "fn": _preset_blood_moon},
    "emerald-gold": {"label": "Zümrüt & Altın (Lüks Yeşil + Altın WASD)",  "fn": _preset_emerald_gold},
    "ice-fire":     {"label": "Buz & Ateş (Sol Ateş / Sağ Buz)",           "fn": _preset_ice_fire},
    "gamer-fps":    {"label": "FPS Oyuncu (Cyan WASD + Kırmızı Aksiyon)",  "fn": _preset_gamer_fps},
    "gamer-moba":   {"label": "MOBA Oyuncu (Altın QWER + Yeşil DF)",       "fn": _preset_gamer_moba},
    "retro-synth":  {"label": "Synthwave (Gün Batımı + Cyan Kenarlar)",    "fn": _preset_retro_synth},
    "lava":         {"label": "Lav & Kor (Kırmızı → Turuncu → Altın)",     "fn": lambda: generate_gradient(PALETTES["fire"], 90)},
    "ocean":        {"label": "Derin Okyanus (Lacivert → Turkuaz)",        "fn": lambda: generate_gradient(PALETTES["ocean"], 20)},
    "toxic":        {"label": "Toksik Neon (Asit Yeşil ↔ Mor)",            "fn": lambda: generate_gradient(PALETTES["toxic"], 30)},
    "cyber-lime":   {"label": "Hyper Lime (Asit Yeşil → Mint)",            "fn": lambda: generate_gradient(PALETTES["cyber-lime"], 20)},
    "arctic-mint":  {"label": "Arktik Nane (Mint → Buz Mavisi)",           "fn": _preset_arctic_mint},
    "pastel":       {"label": "Pastel Gökkuşağı",                          "fn": lambda: generate_gradient(PALETTES["pastel"], 0)},
    "sakura":       {"label": "Sakura (Pembe & Beyaz)",                    "fn": lambda: generate_radial(PALETTES["sakura"], 0.5, 0.5)},
    "matrix":       {"label": "Matrix (Yeşil Kod)",                        "fn": _preset_matrix_static},
    "stealth-red":  {"label": "Karanlık Kırmızı (Stealth)",                "fn": _preset_stealth_red},
    "turkish":      {"label": "Ay Yıldız (Kırmızı & Beyaz)",               "fn": _preset_turkish},
}


# --- Real-time Animation Engine (streamed via MI_03 0xF1) ---

ANIMATIONS: Dict[str, dict] = {
    "wave":           {"label": "Akıcı Renk Dalgası (Palette Wave)"},
    "diagonal-wave":  {"label": "Çapraz Neon Dalga (Diagonal Wave)"},
    "plasma":         {"label": "2D Plazma Alanı (Organic Plasma)"},
    "radar":          {"label": "Dönen Radar Taraması (Color Radar)"},
    "breathing":      {"label": "Çoklu Renk Nefes (Multi-Color Breath)"},
    "gradient-shift": {"label": "Kayan Gradyan (Drifting Gradient)"},
    "fire":           {"label": "Canlı Alev Simülasyonu (Fire)"},
    "matrix-rain":    {"label": "Matrix Dijital Yağmur (Matrix Rain)"},
    "twinkle":        {"label": "Yıldız Parıltısı (Palette Twinkle)"},
    "dual-clash":     {"label": "Çift Renk Çarpışması (Dual Clash)"},
    "knight-rider":   {"label": "Kara Şimşek Tarama (KITT Scanner)"},
    "lightning":      {"label": "Fırtına & Şimşek (Electric Storm)"},
    "lava-lamp":      {"label": "Lav Lambası (Metaballs)"},
    "heartbeat-ring": {"label": "Kalp Atışı Halkası (Pulse Ring)"},
    "aurora-curtain": {"label": "Kuzey Işıkları Perdesi (Aurora Veil)"},
}


class AnimationEngine:
    """Stateful real-time per-key RGB frame generator."""

    def __init__(
        self,
        effect: str = "wave",
        palette: Optional[Sequence[RGB]] = None,
        speed: float = 1.0,
    ):
        self.effect = effect if effect in ANIMATIONS else "wave"
        self.palette: List[RGB] = list(palette) if palette else list(PALETTES["cyberpunk"])
        self.speed = max(0.1, float(speed))
        # Persistent state for stateful effects (matrix rain, twinkle, fire)
        self._rng = random.Random(42)
        self._rain_drops = [self._rng.uniform(-1.5, 1.5) for _ in range(18)]
        self._rain_speeds = [self._rng.uniform(0.55, 1.35) for _ in range(18)]
        self._twinkle_phase = {k.led: self._rng.uniform(0, math.tau) for k in KEYS}
        self._twinkle_rate = {k.led: self._rng.uniform(0.7, 2.2) for k in KEYS}
        self._twinkle_color = {k.led: self._rng.random() for k in KEYS}
        self._bolt_next_t: float = 0.0
        self._bolt_t0: float = -10.0
        self._bolt_leds: set = set()
        self._bolt_col: RGB = (220, 240, 255)
        self._last_t: Optional[float] = None
        self._phase: float = 0.0

    def render(self, t: float) -> Dict[int, RGB]:
        if self._last_t is None or t < self._last_t:
            dt = 0.033
            self._phase = t * self.speed
        else:
            dt = max(0.0, min(0.25, t - self._last_t))
            self._phase += dt * self.speed
        self._last_t = t
        ts = self._phase
        pal = self.palette
        eff = self.effect
        frame: Dict[int, RGB] = {}

        if eff == "wave":
            for k in KEYS:
                x, _ = KEY_NORM_POS[k.led]
                frame[k.led] = sample_palette(pal, (x * 0.9 - ts * 0.35) % 1.0, cyclic=True)

        elif eff == "diagonal-wave":
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                frame[k.led] = sample_palette(pal, (x * 0.65 + y * 0.45 - ts * 0.4) % 1.0, cyclic=True)

        elif eff == "plasma":
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                v = (
                    math.sin(x * 5.0 + ts * 1.7)
                    + math.sin(y * 4.5 - ts * 1.3)
                    + math.sin((x + y) * 4.0 + ts * 1.1)
                    + math.sin(math.hypot(x - 0.5, y - 0.5) * 7.0 - ts * 2.0)
                )
                u = (v / 8.0) + 0.5
                frame[k.led] = sample_palette(pal, u, cyclic=True)

        elif eff == "radar":
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                angle = (math.atan2(y - 0.5, x - 0.5) / math.tau + 0.5 + ts * 0.35) % 1.0
                frame[k.led] = sample_palette(pal, angle, cyclic=True)

        elif eff == "breathing":
            cycle = ts * 0.45
            idx = int(cycle) % len(pal)
            c = pal[idx]
            # Smooth raised-cosine pulse 0.22 .. 1.0 (keeps keys visible even at trough)
            level = 0.22 + 0.78 * (0.5 - 0.5 * math.cos((cycle % 1.0) * math.tau))
            col = (int(c[0] * level), int(c[1] * level), int(c[2] * level))
            for k in KEYS:
                frame[k.led] = col

        elif eff == "gradient-shift":
            shift = (ts * 0.15) % 1.0
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                pos = (x * 0.75 + y * 0.25 + shift) % 1.0
                frame[k.led] = sample_palette(pal, pos, cyclic=True)

        elif eff == "fire":
            fire_pal = [(110, 8, 0), (225, 35, 0), (255, 105, 0), (255, 200, 20), (255, 255, 175)]
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                # Heat rises from bottom (y=1) to top (y=0)
                flicker = (
                    0.55
                    + 0.22 * math.sin(x * 11.0 + ts * 5.2 + y * 4.0)
                    + 0.14 * math.sin(x * 19.0 - ts * 7.8)
                    + 0.09 * math.cos(y * 9.0 + ts * 9.1)
                )
                heat = max(0.0, min(1.0, (y * 0.72 + 0.28) * (0.62 + 0.58 * flicker)))
                frame[k.led] = sample_palette(fire_pal, heat, cyclic=False)

        elif eff == "matrix-rain":
            head_col = (210, 255, 225)
            tail_col = pal[0] if pal != PALETTES["cyberpunk"] else (0, 255, 70)
            bg_col = (0, 48, 18)
            for col_i in range(len(self._rain_drops)):
                self._rain_drops[col_i] += dt * self.speed * self._rain_speeds[col_i]
                if self._rain_drops[col_i] > 1.75:
                    self._rain_drops[col_i] = self._rng.uniform(-0.6, -0.05)
                    self._rain_speeds[col_i] = self._rng.uniform(0.6, 1.4)
            for k in KEYS:
                _, y = KEY_NORM_POS[k.led]
                drop_y = self._rain_drops[k.col % len(self._rain_drops)]
                dist = drop_y - y
                if 0.0 <= dist < 0.16:
                    frame[k.led] = head_col
                elif 0.16 <= dist < 0.88:
                    fade = 1.0 - (dist - 0.16) / 0.72
                    frame[k.led] = lerp_rgb(bg_col, tail_col, fade ** 1.25)
                else:
                    frame[k.led] = bg_col

        elif eff == "twinkle":
            for k in KEYS:
                ph = self._twinkle_phase[k.led] + ts * 2.5 * self._twinkle_rate[k.led]
                glow = (0.5 + 0.5 * math.sin(ph)) ** 1.6
                base = sample_palette(pal, self._twinkle_color[k.led], cyclic=True)
                frame[k.led] = (
                    int(base[0] * (0.35 + 0.65 * glow)),
                    int(base[1] * (0.35 + 0.65 * glow)),
                    int(base[2] * (0.35 + 0.65 * glow)),
                )

        elif eff == "dual-clash":
            c_left = pal[0]
            c_right = pal[-1] if len(pal) > 1 else (0, 240, 255)
            split = 0.5 + 0.38 * math.sin(ts * 1.4)
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                wave_split = split + 0.08 * math.sin(y * 6.0 + ts * 3.0)
                blend = max(0.0, min(1.0, (x - wave_split + 0.12) / 0.24))
                col = lerp_rgb(c_left, c_right, blend)
                # Bright white spark right on the clash boundary
                spark = max(0.0, 1.0 - abs(x - wave_split) / 0.07)
                if spark > 0:
                    col = lerp_rgb(col, (255, 255, 255), spark * 0.75)
                frame[k.led] = col

        elif eff == "knight-rider":
            # Smooth sweeping scanner bar with hot white core and trailing glow
            pos = 0.5 + 0.48 * math.sin(ts * 2.4)
            vel = math.cos(ts * 2.4)
            col_main = sample_palette(pal, (ts * 0.12) % 1.0, cyclic=True)
            col_bg = (int(col_main[0] * 0.08), int(col_main[1] * 0.08), int(col_main[2] * 0.08))
            for k in KEYS:
                x, _ = KEY_NORM_POS[k.led]
                diff = x - pos
                # Asymmetric tail behind the moving head
                behind = (diff < 0.0) if vel >= 0.0 else (diff > 0.0)
                width = 0.22 if behind else 0.075
                glow = math.exp(-((diff / width) ** 2))
                c = lerp_rgb(col_bg, col_main, glow)
                if glow > 0.72:
                    c = lerp_rgb(c, (255, 255, 255), (glow - 0.72) / 0.28 * 0.55)
                frame[k.led] = c

        elif eff == "lightning":
            # Moody dark storm deck punctuated by jagged branching lightning strikes
            if ts >= self._bolt_next_t:
                self._bolt_t0 = ts
                self._bolt_next_t = ts + self._rng.uniform(0.45, 1.55)
                self._bolt_col = sample_palette(pal, self._rng.random(), cyclic=True)
                # Build a jagged top-to-bottom column path across the 6 rows
                col_c = self._rng.randint(1, 15)
                bolt = set()
                for row_i in range(6):
                    for k in KEYS:
                        if k.row == row_i and abs(k.col - col_c) <= 1:
                            bolt.add(k.led)
                    col_c = max(0, min(16, col_c + self._rng.choice([-1, 0, 1])))
                self._bolt_leds = bolt

            bolt_age = max(0.0, ts - self._bolt_t0)
            # Double-flicker electric flash envelope
            flash = math.exp(-bolt_age * 11.0) * (0.65 + 0.35 * abs(math.sin(bolt_age * 42.0)))
            ambient_flash = flash * 0.28
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                cloud = 0.10 + 0.08 * math.sin(x * 4.5 + ts * 0.9 + y * 2.5)
                base_c = sample_palette(pal, (x * 0.6 + ts * 0.06) % 1.0, cyclic=True)
                c = (
                    int(base_c[0] * (cloud + ambient_flash)),
                    int(base_c[1] * (cloud + ambient_flash)),
                    int(base_c[2] * (cloud + ambient_flash)),
                )
                if k.led in self._bolt_leds and flash > 0.04:
                    core = lerp_rgb(self._bolt_col, (255, 255, 255), min(1.0, flash * 1.15))
                    c = lerp_rgb(c, core, min(1.0, flash * 1.35))
                frame[k.led] = c

        elif eff == "lava-lamp":
            # 3 organic drifting 2D metaballs merging and splitting across the deck
            blobs = [
                (0.5 + 0.36 * math.sin(ts * 0.72), 0.5 + 0.34 * math.cos(ts * 0.95), 0.0),
                (0.5 + 0.38 * math.cos(ts * 0.58 + 2.1), 0.5 + 0.30 * math.sin(ts * 0.83 + 1.0), 0.45),
                (0.5 + 0.32 * math.sin(ts * 0.91 + 4.0), 0.5 + 0.36 * math.cos(ts * 0.64 + 2.7), 0.82),
            ]
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                field = 0.0
                weighted_u = 0.0
                for bx, by, bu in blobs:
                    d2 = (x - bx) ** 2 + ((y - by) * 0.45) ** 2 + 0.018
                    contrib = 0.032 / d2
                    field += contrib
                    weighted_u += contrib * bu
                u = (weighted_u / max(field, 1e-5) + ts * 0.06) % 1.0
                intensity = max(0.08, min(1.0, (field - 0.32) * 0.88))
                col = sample_palette(pal, u, cyclic=True)
                frame[k.led] = (int(col[0] * intensity), int(col[1] * intensity), int(col[2] * intensity))

        elif eff == "heartbeat-ring":
            # Lub-dub double pulse radial shockwave expanding from keyboard center
            cycle = (ts * 0.75) % 1.0
            c_col = sample_palette(pal, (ts * 0.14) % 1.0, cyclic=True)
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                dist = math.hypot(x - 0.48, (y - 0.52) * 0.42)
                # Primary beat at 0.0 and secondary echo beat at 0.22
                r1 = cycle * 0.95
                r2 = max(0.0, (cycle - 0.22)) * 0.95
                w1 = math.exp(-((dist - r1) / 0.11) ** 2) * max(0.0, 1.0 - cycle * 1.1)
                w2 = (math.exp(-((dist - r2) / 0.09) ** 2) * max(0.0, 1.0 - (cycle - 0.22) * 1.25)) if cycle > 0.22 else 0.0
                glow = min(1.0, 0.10 + w1 + w2 * 0.8)
                col = sample_palette(pal, (dist * 0.9 + ts * 0.14) % 1.0, cyclic=True)
                frame[k.led] = (int(col[0] * glow), int(col[1] * glow), int(col[2] * glow))

        elif eff == "aurora-curtain":
            # Hypnotic swaying vertical northern-lights curtains
            for k in KEYS:
                x, y = KEY_NORM_POS[k.led]
                sway = math.sin(x * 7.5 + ts * 0.85) * 0.5 + math.sin(x * 13.0 - ts * 1.15) * 0.5
                curtain = 0.5 + 0.5 * math.sin(x * 5.2 + sway * 1.4 - ts * 0.55)
                vertical = 0.45 + 0.55 * (1.0 - abs(y - (0.45 + 0.2 * sway)))
                glow = max(0.14, min(1.0, (curtain ** 1.35) * vertical))
                col = sample_palette(pal, (x * 0.65 + y * 0.25 + ts * 0.08) % 1.0, cyclic=True)
                frame[k.led] = (int(col[0] * glow), int(col[1] * glow), int(col[2] * glow))

        else:
            for k in KEYS:
                frame[k.led] = pal[0]

        return frame
