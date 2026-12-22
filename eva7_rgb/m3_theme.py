"""Material Design 3 Dark + Dynamic Material You tonal color scheme generator.

Computes calm, low-chroma dark surface containers and legible pastel tonal accents
inspired by Google's Material 3 HCT color system — avoiding harsh neon saturation.
"""

import colorsys
from dataclasses import dataclass
from typing import Sequence, Tuple

RGB = Tuple[int, int, int]


def _hsl_hex(h: float, s: float, l: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return f"#{int(round(r * 255)):02x}{int(round(g * 255)):02x}{int(round(b * 255)):02x}"


def _hsl_rgb(h: float, s: float, l: float) -> RGB:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def extract_seed_hue(colors: Sequence[RGB], fallback_hue: float = 0.60) -> float:
    """Pick the most expressive chromatic hue from a list of RGB colors."""
    best_hue = fallback_hue
    best_score = -1.0
    for r, g, b in colors:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        score = s * v
        if score > best_score and s > 0.12 and v > 0.15:
            best_score = score
            best_hue = h
    return best_hue


@dataclass(frozen=True)
class M3Palette:
    seed_hue: float
    # Surface elevation ladder (Material 3 Dark)
    surface_dim: str
    surface: str
    surface_container_low: str
    surface_container: str
    surface_container_high: str
    surface_container_highest: str
    # Text & outlines
    on_surface: str
    on_surface_variant: str
    outline: str
    outline_variant: str
    # Primary tonal roles
    primary: str
    primary_rgb: RGB
    on_primary: str
    primary_container: str
    on_primary_container: str
    # Secondary tonal roles (for Navigation Rail active pill & chips)
    secondary_container: str
    on_secondary_container: str
    # Status accents (desaturated M3 semantic tones)
    success: str
    warning: str
    error_container: str
    on_error_container: str


def build_m3_dark_palette(seed_hue: float = 0.60) -> M3Palette:
    """Generate a cohesive Material 3 Dark palette from a seed hue in [0, 1]."""
    h = seed_hue % 1.0
    return M3Palette(
        seed_hue=h,
        # Subtle 8-12% chroma tint on dark neutral surfaces (signature Material You look)
        surface_dim=_hsl_hex(h, 0.10, 0.065),
        surface=_hsl_hex(h, 0.10, 0.082),
        surface_container_low=_hsl_hex(h, 0.11, 0.102),
        surface_container=_hsl_hex(h, 0.12, 0.122),
        surface_container_high=_hsl_hex(h, 0.13, 0.152),
        surface_container_highest=_hsl_hex(h, 0.14, 0.188),
        on_surface=_hsl_hex(h, 0.08, 0.90),
        on_surface_variant=_hsl_hex(h, 0.10, 0.68),
        outline=_hsl_hex(h, 0.10, 0.48),
        outline_variant=_hsl_hex(h, 0.12, 0.24),
        # Calm pastel primary (Tone 80) + deep container (Tone 30)
        primary=_hsl_hex(h, 0.62, 0.78),
        primary_rgb=_hsl_rgb(h, 0.62, 0.78),
        on_primary=_hsl_hex(h, 0.55, 0.14),
        primary_container=_hsl_hex(h, 0.45, 0.25),
        on_primary_container=_hsl_hex(h, 0.68, 0.88),
        secondary_container=_hsl_hex(h, 0.26, 0.24),
        on_secondary_container=_hsl_hex(h, 0.35, 0.88),
        success="#7dd8a5",
        warning="#f2c472",
        error_container="#5c1d24",
        on_error_container="#ffd9dc",
    )


def _lerp_hex(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(round(r1 + (r2 - r1) * t))
    g = int(round(g1 + (g2 - g1) * t))
    b = int(round(b1 + (b2 - b1) * t))
    return f"#{r:02x}{g:02x}{b:02x}"


def lerp_m3_palette(a: M3Palette, b: M3Palette, t: float) -> M3Palette:
    """Smoothly interpolate every color token between two M3Palette instances in RGB space."""
    t = max(0.0, min(1.0, float(t)))
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    # Shortest-arc hue interpolation for seed_hue metadata
    dh = ((b.seed_hue - a.seed_hue + 0.5) % 1.0) - 0.5
    pr = int(round(a.primary_rgb[0] + (b.primary_rgb[0] - a.primary_rgb[0]) * t))
    pg = int(round(a.primary_rgb[1] + (b.primary_rgb[1] - a.primary_rgb[1]) * t))
    pb = int(round(a.primary_rgb[2] + (b.primary_rgb[2] - a.primary_rgb[2]) * t))
    return M3Palette(
        seed_hue=(a.seed_hue + dh * t) % 1.0,
        surface_dim=_lerp_hex(a.surface_dim, b.surface_dim, t),
        surface=_lerp_hex(a.surface, b.surface, t),
        surface_container_low=_lerp_hex(a.surface_container_low, b.surface_container_low, t),
        surface_container=_lerp_hex(a.surface_container, b.surface_container, t),
        surface_container_high=_lerp_hex(a.surface_container_high, b.surface_container_high, t),
        surface_container_highest=_lerp_hex(a.surface_container_highest, b.surface_container_highest, t),
        on_surface=_lerp_hex(a.on_surface, b.on_surface, t),
        on_surface_variant=_lerp_hex(a.on_surface_variant, b.on_surface_variant, t),
        outline=_lerp_hex(a.outline, b.outline, t),
        outline_variant=_lerp_hex(a.outline_variant, b.outline_variant, t),
        primary=_lerp_hex(a.primary, b.primary, t),
        primary_rgb=(pr, pg, pb),
        on_primary=_lerp_hex(a.on_primary, b.on_primary, t),
        primary_container=_lerp_hex(a.primary_container, b.primary_container, t),
        on_primary_container=_lerp_hex(a.on_primary_container, b.on_primary_container, t),
        secondary_container=_lerp_hex(a.secondary_container, b.secondary_container, t),
        on_secondary_container=_lerp_hex(a.on_secondary_container, b.on_secondary_container, t),
        success=_lerp_hex(a.success, b.success, t),
        warning=_lerp_hex(a.warning, b.warning, t),
        error_container=_lerp_hex(a.error_container, b.error_container, t),
        on_error_container=_lerp_hex(a.on_error_container, b.on_error_container, t),
    )


def build_qss(p: M3Palette) -> str:
    """Build clean Material Design 3 Qt stylesheet from an M3Palette."""
    return f"""
QMainWindow, QWidget#Root {{
    background-color: {p.surface};
    color: {p.on_surface};
    font-family: "Inter", "Roboto", "Noto Sans", "Segoe UI", sans-serif;
    font-size: 13px;
}}

QFrame#NavRail {{
    background-color: {p.surface_container_low};
    border-right: 1px solid {p.outline_variant};
}}

QFrame#StageCard, QFrame#PanelCard {{
    background-color: {p.surface_container};
    border: 1px solid {p.outline_variant};
    border-radius: 20px;
}}

QFrame#SubCard {{
    background-color: {p.surface_container_high};
    border: 1px solid {p.outline_variant};
    border-radius: 16px;
}}

QLabel#AppTitle {{
    font-size: 15px;
    font-weight: 600;
    color: {p.on_surface};
}}

QLabel#SectionTitle {{
    font-size: 13px;
    font-weight: 600;
    color: {p.on_surface};
}}

QLabel#MutedLabel {{
    font-size: 12px;
    color: {p.on_surface_variant};
}}

QLabel#StatusOk {{
    font-size: 12px;
    font-weight: 600;
    color: {p.success};
}}

QLabel#StatusWarn {{
    font-size: 12px;
    font-weight: 600;
    color: {p.warning};
}}

/* Standard M3 Tonal Pill Button */
QPushButton {{
    background-color: {p.surface_container_high};
    color: {p.on_surface};
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 6px 16px;
    min-height: 20px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {p.surface_container_highest};
    border-color: {p.outline_variant};
}}
QPushButton:pressed {{
    background-color: {p.secondary_container};
}}
QPushButton:disabled {{
    color: {p.outline};
    background-color: {p.surface_container_low};
}}

/* M3 Filled Primary Pill Button */
QPushButton[variant="filled"] {{
    background-color: {p.primary};
    color: {p.on_primary};
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 6px 18px;
    min-height: 20px;
    font-weight: 600;
}}
QPushButton[variant="filled"]:hover {{
    background-color: {p.on_primary_container};
}}

/* M3 Primary Tonal Button */
QPushButton[variant="tonal"] {{
    background-color: {p.primary_container};
    color: {p.on_primary_container};
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 6px 16px;
    min-height: 20px;
    font-weight: 600;
}}
QPushButton[variant="tonal"]:hover {{
    border-color: {p.primary};
}}

/* M3 Outlined Chip / Filter Button */
QPushButton[variant="chip"] {{
    background-color: {p.surface_container_low};
    color: {p.on_surface_variant};
    border: 1px solid {p.outline_variant};
    border-radius: 14px;
    padding: 6px 13px;
    font-size: 12px;
}}
QPushButton[variant="chip"]:hover {{
    background-color: {p.surface_container_high};
    color: {p.on_surface};
}}
QPushButton[variant="chip"][selected="true"] {{
    background-color: {p.secondary_container};
    color: {p.on_secondary_container};
    border-color: {p.primary};
    font-weight: 600;
}}

/* M3 Compact Square Icon Button (e.g. Delete Profile ×) */
QPushButton[variant="icon"] {{
    background-color: {p.surface_container_low};
    color: {p.on_surface_variant};
    border: 1px solid {p.outline_variant};
    border-radius: 14px;
    padding: 0px;
    font-size: 15px;
    font-weight: 600;
}}
QPushButton[variant="icon"]:hover {{
    background-color: {p.error_container};
    color: {p.on_error_container};
    border-color: {p.on_error_container};
}}
QPushButton[variant="icon"]:disabled {{
    color: {p.outline_variant};
    background-color: {p.surface_container_low};
}}

/* M3 Error Tonal Button */
QPushButton[variant="danger"] {{
    background-color: {p.error_container};
    color: {p.on_error_container};
    border: 1px solid transparent;
    border-radius: 15px;
    padding: 6px 16px;
    min-height: 20px;
    font-weight: 500;
}}
QPushButton[variant="danger"]:hover {{
    border-color: {p.on_error_container};
}}

/* M3 Sliders */
QSlider::groove:horizontal {{
    height: 6px;
    background: {p.surface_container_highest};
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    background: {p.primary};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: {p.primary};
    border: 2px solid {p.surface_container};
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}}
QSlider::handle:horizontal:hover {{
    background: {p.on_primary_container};
}}

/* M3 ScrollArea */
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 4px 0;
}}
QScrollBar::handle:vertical {{
    background: {p.outline_variant};
    border-radius: 3px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.outline};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

/* M3 CheckBox */
QCheckBox {{
    spacing: 8px;
    color: {p.on_surface};
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1.5px solid {p.outline};
    background: {p.surface_container_low};
}}
QCheckBox::indicator:checked {{
    background: {p.primary};
    border-color: {p.primary};
}}

/* M3 ComboBox (Profile Selector) */
QComboBox {{
    background-color: {p.surface_container_low};
    color: {p.on_surface};
    border: 1px solid {p.outline_variant};
    border-radius: 14px;
    padding: 4px 12px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 500;
}}
QComboBox:hover {{
    background-color: {p.surface_container_high};
    border-color: {p.outline};
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
}}
QComboBox QAbstractItemView {{
    background-color: {p.surface_container_high};
    color: {p.on_surface};
    border: 1px solid {p.outline_variant};
    border-radius: 10px;
    selection-background-color: {p.secondary_container};
    selection-color: {p.on_secondary_container};
    outline: 0;
    padding: 4px;
}}

/* M3 Dialog & LineEdit */
QDialog {{
    background-color: {p.surface_container};
    color: {p.on_surface};
}}
QLineEdit {{
    background-color: {p.surface_container_low};
    color: {p.on_surface};
    border: 1px solid {p.outline};
    border-radius: 10px;
    padding: 6px 10px;
    font-size: 13px;
}}
QLineEdit:focus {{
    border-color: {p.primary};
}}

/* M3 Context / System Tray Menu */
QMenu {{
    background-color: {p.surface_container_high};
    color: {p.on_surface};
    border: 1px solid {p.outline_variant};
    border-radius: 12px;
    padding: 6px;
}}
QMenu::item {{
    padding: 6px 22px 6px 14px;
    border-radius: 8px;
}}
QMenu::item:selected {{
    background-color: {p.secondary_container};
    color: {p.on_secondary_container};
}}
QMenu::item:disabled {{
    color: {p.outline};
}}
QMenu::separator {{
    height: 1px;
    background: {p.outline_variant};
    margin: 5px 8px;
}}
"""
