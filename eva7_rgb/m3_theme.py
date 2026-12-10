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
"""
