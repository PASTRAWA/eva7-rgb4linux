"""Material Design 3 Dark + Dynamic Material You PySide6 (Qt 6) GUI for GamePower EVA 7."""

import colorsys
import json
import math
import os
import sys
import threading
import time
from typing import Dict, List, Optional, Sequence, Tuple

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal, QObject
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .ambilight import (
    AMBILIGHT_MODES,
    AmbilightEngine,
    ScreenAmbilightCapture,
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
    parse_hex_color,
    rgb_to_hex,
)
from .keymap import KEYS, ZONES
from .m3_theme import M3Palette, build_m3_dark_palette, build_qss, extract_seed_hue, lerp_m3_palette
from .notify import NOTIFY_STYLES, NotificationOverlay, NotificationWatcher
from .profiles import (
    delete_profile,
    load_profiles,
    load_settings,
    save_settings,
    tr_mode_label,
    tr_text,
    upsert_profile,
)
from .protocol import HW_MODES, Eva7Error, Eva7Keyboard, RGB, discover_nodes
from .reactive import (
    REACTIVE_MODES,
    HidKeyListener,
    ReactiveEngine,
    ReactiveInputError,
)
from .service import (
    disable_autostart,
    enable_autostart,
    format_autostart_summary,
    is_service_active,
    is_service_enabled,
    load_autostart_config,
    reload_service,
    reload_service_if_active,
    start_service,
    stop_service_if_running,
)

CONFIG_DIR = os.path.expanduser("~/.config/eva7-rgb")
CUSTOM_MAP_PATH = os.path.join(CONFIG_DIR, "custom_keys.json")


def _preset_preview_colors(key: str) -> List[RGB]:
    """Return representative color stops for a static preset swatch strip."""
    if key in PALETTES:
        return list(PALETTES[key])
    mapping = {
        "gamer-fps": [(0, 255, 230), (255, 45, 70), (255, 130, 0), (18, 36, 130)],
        "gamer-moba": [(255, 200, 0), (0, 255, 110), (160, 0, 255), (0, 200, 255)],
        "retro-synth": [(255, 0, 110), (255, 140, 0), (140, 0, 255), (0, 235, 255)],
        "lava": PALETTES["fire"],
        "arctic-mint": [(0, 255, 180), (0, 180, 255), (180, 245, 255)],
        "matrix": [(0, 65, 20), (0, 230, 65), (150, 255, 150)],
        "stealth-red": [(50, 0, 8), (150, 0, 15), (255, 20, 20)],
    }
    return list(mapping.get(key, [(255, 0, 128), (0, 240, 255)]))


def make_eva7_icon(accent: RGB = (140, 195, 255)) -> QIcon:
    """Render a crisp 64x64 vector mechanical keycap icon with glowing RGB accent."""
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    r, g, b = accent
    glow = QColor(r, g, b, 90)
    rim = QColor(r, g, b, 245)

    # Outer RGB underglow halo
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawRoundedRect(QRectF(3, 3, 58, 58), 13, 13)

    # Machined matte-dark mechanical keycap outer bevel
    body_grad = QLinearGradient(0, 6, 0, 58)
    body_grad.setColorAt(0.0, QColor("#343844"))
    body_grad.setColorAt(0.25, QColor("#20232b"))
    body_grad.setColorAt(1.0, QColor("#12141a"))
    p.setBrush(QBrush(body_grad))
    p.setPen(QPen(rim, 2.6))
    p.drawRoundedRect(QRectF(7, 7, 50, 50), 10, 10)

    # Sculpted inner keycap top face
    face_grad = QLinearGradient(0, 12, 0, 50)
    face_grad.setColorAt(0.0, QColor("#1b1e25"))
    face_grad.setColorAt(1.0, QColor("#252933"))
    p.setBrush(QBrush(face_grad))
    p.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
    p.drawRoundedRect(QRectF(13, 12, 38, 36), 6, 6)

    # Shine-through "E7" legend
    f = QFont("Sans Serif")
    f.setPixelSize(21)
    f.setWeight(QFont.Weight.Bold)
    p.setFont(f)
    lr = min(255, int(r * 0.72 + 255 * 0.28))
    lg = min(255, int(g * 0.72 + 255 * 0.28))
    lb = min(255, int(b * 0.72 + 255 * 0.28))
    p.setPen(QColor(lr, lg, lb))
    p.drawText(QRectF(13, 12, 38, 36), Qt.AlignmentFlag.AlignCenter, "E7")

    p.end()
    return QIcon(pm)


class WorkerSignals(QObject):
    frame_ready = Signal(object)
    status_text = Signal(str)
    notify_received = Signal(str, int)


class NavRailButton(QWidget):
    """Material 3 Navigation Rail destination with custom crisp vector icon and pill indicator."""

    clicked = Signal()

    def __init__(self, icon_name: str, label: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.icon_name = icon_name
        self.label_text = label
        self._selected = False
        self._hovered = False
        self._palette: M3Palette = build_m3_dark_palette()
        self.setFixedSize(84, 52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def set_label(self, label: str) -> None:
        self.label_text = label
        self.update()

    def set_m3_palette(self, pal: M3Palette) -> None:
        self._palette = pal
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def _draw_icon(self, p: QPainter, cx: float, cy: float, color: QColor) -> None:
        pen = QPen(color, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if self.icon_name == "presets":
            # 2x2 rounded color tiles
            for dx, dy in ((-5.5, -5.5), (1.5, -5.5), (-5.5, 1.5), (1.5, 1.5)):
                p.drawRoundedRect(QRectF(cx + dx, cy + dy, 4.5, 4.5), 1.4, 1.4)
        elif self.icon_name == "anim":
            # Smooth flowing wave
            path = QPainterPath()
            path.moveTo(cx - 8, cy + 1)
            path.cubicTo(cx - 4, cy - 7, cx, cy + 8, cx + 4, cy - 2)
            path.cubicTo(cx + 6, cy - 6, cx + 8, cy - 2, cx + 8.5, cy)
            p.drawPath(path)
        elif self.icon_name == "reactive":
            # Concentric key-press ripple rings + bright center tap dot
            p.drawEllipse(QPointF(cx, cy), 7.4, 7.4)
            p.drawEllipse(QPointF(cx, cy), 4.1, 4.1)
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), 1.6, 1.6)
        elif self.icon_name == "audio":
            # 4 clean equalizer bars
            bars = [(-6.5, 5), (-2.2, 11), (2.2, 8), (6.5, 13)]
            for bx, bh in bars:
                p.drawLine(QPointF(cx + bx, cy + 6.5), QPointF(cx + bx, cy + 6.5 - bh))
        elif self.icon_name == "ambilight":
            # Clean monitor screen with subtle Ambilight halo rays
            p.drawRoundedRect(QRectF(cx - 7.2, cy - 5.8, 14.4, 9.6), 1.6, 1.6)
            p.drawLine(QPointF(cx - 3.2, cy + 6.4), QPointF(cx + 3.2, cy + 6.4))
            p.drawLine(QPointF(cx, cy + 3.8), QPointF(cx, cy + 6.4))
        elif self.icon_name == "paint":
            # Single sculpted keycap with center LED dot
            p.drawRoundedRect(QRectF(cx - 7.5, cy - 6.5, 15, 13), 3.0, 3.0)
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
        elif self.icon_name == "hw":
            # Minimal hardware sliders
            for y_off, knob_x in ((-4.5, -2.5), (0.5, 3.0), (5.5, -1.0)):
                p.drawLine(QPointF(cx - 7.5, cy + y_off), QPointF(cx + 7.5, cy + y_off))
                p.setBrush(color)
                p.drawEllipse(QPointF(cx + knob_x, cy + y_off), 2.0, 2.0)
                p.setBrush(Qt.BrushStyle.NoBrush)
        elif self.icon_name == "notify":
            # Crisp geometric notification bell
            bell = QPainterPath()
            bell.moveTo(cx - 6.2, cy + 3.8)
            bell.lineTo(cx - 4.8, cy + 1.8)
            bell.lineTo(cx - 4.8, cy - 1.5)
            bell.arcTo(QRectF(cx - 4.8, cy - 6.3, 9.6, 9.6), 180, -180)
            bell.lineTo(cx + 4.8, cy + 1.8)
            bell.lineTo(cx + 6.2, cy + 3.8)
            bell.closeSubpath()
            p.drawPath(bell)
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy + 6.1), 1.5, 1.5)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        pill_rect = QRectF((self.width() - 56) / 2.0, 3, 56, 30)
        if self._selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._palette.secondary_container))
            p.drawRoundedRect(pill_rect, 16, 16)
            icon_col = QColor(self._palette.on_secondary_container)
            txt_col = QColor(self._palette.on_surface)
            weight = QFont.Weight.DemiBold
        else:
            if self._hovered:
                p.setPen(Qt.PenStyle.NoPen)
                c = QColor(self._palette.on_surface)
                c.setAlpha(20)
                p.setBrush(c)
                p.drawRoundedRect(pill_rect, 16, 16)
            icon_col = QColor(self._palette.on_surface_variant)
            txt_col = QColor(self._palette.on_surface_variant)
            weight = QFont.Weight.Medium

        self._draw_icon(p, pill_rect.center().x(), pill_rect.center().y(), icon_col)

        font = QFont(self.font())
        font.setPointSizeF(9.0)
        font.setWeight(weight)
        p.setFont(font)
        p.setPen(txt_col)
        p.drawText(QRectF(0, 36, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.label_text)


class SwatchCard(QWidget):
    """Material 3 preset card displaying a live gradient strip and crisp label."""

    clicked = Signal(str)

    def __init__(self, key: str, title: str, colors: Sequence[RGB], tooltip: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.key = key
        self.title = title
        self.colors = list(colors)
        self._selected = False
        self._hovered = False
        self._palette: M3Palette = build_m3_dark_palette()
        self.setMinimumHeight(54)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def set_title(self, title: str, tooltip: str = "") -> None:
        self.title = title
        if tooltip:
            self.setToolTip(tooltip)
        self.update()

    def set_m3_palette(self, pal: M3Palette) -> None:
        self._palette = pal
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if self._selected:
            bg = QColor(self._palette.secondary_container)
            border = QColor(self._palette.primary)
            border_w = 1.6
        elif self._hovered:
            bg = QColor(self._palette.surface_container_highest)
            border = QColor(self._palette.outline)
            border_w = 1.0
        else:
            bg = QColor(self._palette.surface_container_high)
            border = QColor(self._palette.outline_variant)
            border_w = 1.0

        p.setBrush(bg)
        p.setPen(QPen(border, border_w))
        p.drawRoundedRect(rect, 14, 14)

        # Smooth multi-stop color preview bar across top inside card
        bar_rect = QRectF(10, 9, self.width() - 20, 12)
        grad = QLinearGradient(bar_rect.left(), 0, bar_rect.right(), 0)
        stops = self.colors if len(self.colors) >= 2 else (self.colors * 2 or [(160, 190, 255), (160, 190, 255)])
        for idx, (r, g, b) in enumerate(stops):
            grad.setColorAt(idx / float(len(stops) - 1), QColor(r, g, b))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(bar_rect, 6, 6)

        font = QFont(self.font())
        font.setPointSizeF(9.5)
        font.setWeight(QFont.Weight.DemiBold if self._selected else QFont.Weight.Medium)
        p.setFont(font)
        p.setPen(QColor(self._palette.on_secondary_container if self._selected else self._palette.on_surface))
        p.drawText(
            QRectF(10, 25, self.width() - 20, 22),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.title,
        )


class PaletteChip(QWidget):
    """Compact Material 3 pill chip showing mini color dots + palette name."""

    clicked = Signal(str)

    def __init__(self, key: str, label: str, colors: Sequence[RGB], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.key = key
        self.label_text = label
        self.colors = list(colors)[:4]
        self._selected = False
        self._hovered = False
        self._palette: M3Palette = build_m3_dark_palette()
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        dots_w = len(self.colors) * 9 + 10 if self.colors else 0
        return QSize(dots_w + fm.horizontalAdvance(self.label_text) + 26, 32)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def set_label(self, label: str) -> None:
        self.label_text = label
        self.updateGeometry()
        self.update()

    def set_m3_palette(self, pal: M3Palette) -> None:
        self._palette = pal
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if self._selected:
            bg = QColor(self._palette.secondary_container)
            border = QColor(self._palette.primary)
            txt = QColor(self._palette.on_secondary_container)
        elif self._hovered:
            bg = QColor(self._palette.surface_container_highest)
            border = QColor(self._palette.outline)
            txt = QColor(self._palette.on_surface)
        else:
            bg = QColor(self._palette.surface_container_low)
            border = QColor(self._palette.outline_variant)
            txt = QColor(self._palette.on_surface_variant)

        p.setBrush(bg)
        p.setPen(QPen(border, 1.3 if self._selected else 1.0))
        p.drawRoundedRect(rect, 15, 15)

        x = 11.0
        for r, g, b in self.colors:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(r, g, b))
            p.drawEllipse(QPointF(x + 4, self.height() / 2.0), 4.2, 4.2)
            x += 9.5

        font = QFont(self.font())
        font.setPointSizeF(9.2)
        font.setWeight(QFont.Weight.DemiBold if self._selected else QFont.Weight.Medium)
        p.setFont(font)
        p.setPen(txt)
        tx = x + 4 if self.colors else 12
        p.drawText(QRectF(tx, 0, self.width() - tx - 8, self.height()), Qt.AlignmentFlag.AlignVCenter, self.label_text)


class ColorSwatchButton(QPushButton):
    """Rounded Material 3 color swatch trigger opening QColorDialog."""

    color_changed = Signal(tuple)

    def __init__(self, initial: RGB, label: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._color: RGB = initial
        self._label = label
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(32)
        self.setMinimumWidth(56 if not label else 96)
        self.clicked.connect(self._pick)

    @property
    def rgb(self) -> RGB:
        return self._color

    def set_rgb(self, color: RGB) -> None:
        self._color = color
        self.update()

    def set_label(self, label: str) -> None:
        self._label = label
        self.update()

    def _pick(self) -> None:
        initial = QColor(*self._color)
        picked = QColorDialog.getColor(initial, self, "Select Color")
        if picked.isValid():
            self._color = (picked.red(), picked.green(), picked.blue())
            self.update()
            self.color_changed.emit(self._color)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r, g, b = self._color
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setBrush(QColor(r, g, b))
        p.setPen(QPen(QColor(255, 255, 255, 70), 1.3))
        p.drawRoundedRect(rect, 15, 15)
        if self._label:
            luma = 0.299 * r + 0.587 * g + 0.114 * b
            p.setPen(QColor("#111318") if luma > 155 else QColor("#f5f7fc"))
            font = QFont(self.font())
            font.setPointSizeF(9.0)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._label)


# Clean Turkish-Q ISO primary/secondary legends for GamePower EVA 7
# Special vector glyphs handled natively via QPainter: "_bksp", "_win", "_menu", "_up", "_down", "_left", "_right"
EVA7_TR_LEGENDS: Dict[int, Tuple[str, str]] = {
    0: ("ESC", ""),
    1: ("F1", ""),
    2: ("F2", ""),
    3: ("F3", ""),
    4: ("F4", ""),
    5: ("F5", ""),
    6: ("F6", ""),
    7: ("F7", ""),
    8: ("F8", ""),
    9: ("F9", ""),
    10: ("F10", ""),
    11: ("F11", ""),
    12: ("F12", ""),
    13: ("PRTSC", ""),
    14: ("SCRLK", ""),
    15: ("PAUSE", ""),
    16: ('"', "é"),
    17: ("1", "!"),
    18: ("2", "'"),
    19: ("3", "^"),
    20: ("4", "+"),
    21: ("5", "%"),
    22: ("6", "&"),
    23: ("7", "/"),
    24: ("8", "("),
    25: ("9", ")"),
    26: ("0", "="),
    27: ("*", "?"),
    28: ("-", "_"),
    29: ("_bksp", ""),
    30: ("INS", ""),
    31: ("HOME", ""),
    32: ("PGUP", ""),
    37: ("TAB", ""),
    48: ("Ğ", ""),
    49: ("Ü", ""),
    50: (",", ";"),
    51: ("DEL", ""),
    52: ("END", ""),
    53: ("PGDN", ""),
    58: ("CAPS", ""),
    68: ("Ş", ""),
    69: ("İ", ""),
    70: ("ENTER", ""),
    75: ("SHIFT", ""),
    76: ("<", ">"),
    86: (".", ":"),
    88: ("SHIFT", ""),
    89: ("_up", ""),
    94: ("CTRL", ""),
    95: ("_win", ""),
    96: ("ALT", ""),
    98: ("", ""),  # Clean blank matte spacebar
    100: ("ALTGR", ""),
    101: ("FN", ""),
    102: ("_menu", ""),
    103: ("CTRL", ""),
    104: ("_left", ""),
    105: ("_down", ""),
    106: ("_right", ""),
}


def _pick_keycap_font_family() -> str:
    """Select the sharpest industrial condensed font installed for mechanical keycaps."""
    available = set(QFontDatabase.families())
    for fam in (
        "Roboto Condensed",
        "Fira Sans Condensed",
        "Fira Sans",
        "Hack",
        "Roboto Mono",
        "Liberation Sans",
        "Cantarell",
    ):
        if fam in available:
            return fam
    return "Sans Serif"


class SculptedKeyboardWidget(QWidget):
    """Sharp-edged, photo-accurate GamePower EVA 7 (Turkish-Q ISO) mechanical keyboard visualizer."""

    key_painted = Signal(int)
    key_triggered = Signal(int)

    CANVAS_W = 616.0
    CANVAS_H = 240.0
    OX_SHIFT = 8.0
    OY_SHIFT = -26.0

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.key_colors: Dict[int, RGB] = STATIC_PRESETS["cyberpunk"]["fn"]()
        self.brightness: int = 255
        self.paint_enabled = False
        self.click_trigger_enabled = False
        self._dragging = False
        self._hovered_led: Optional[int] = None
        self._legend_family = _pick_keycap_font_family()
        self._fonts: Dict[Tuple[float, bool], QFont] = {}
        for sz in (8.6, 7.6, 7.4, 6.8, 6.2, 5.6):
            f = QFont(self._legend_family)
            f.setWeight(QFont.Weight.Bold)
            f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
            f.setPointSizeF(sz)
            self._fonts[(sz, True)] = f
        f_sub = QFont(self._legend_family)
        f_sub.setWeight(QFont.Weight.Medium)
        f_sub.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        f_sub.setPointSizeF(5.8)
        self._fonts[(5.8, False)] = f_sub

        # Precompute per-key geometries once so paintEvent allocates zero geometry objects
        self._key_geoms = []
        for k in KEYS:
            vr = self._visual_rect(k)
            is_iso = (k.led == 70)
            soft_r = vr.adjusted(-2.8, -3.2, 2.8, 3.0)
            core_r = vr.adjusted(-1.3, -1.7, 1.3, 1.5)
            soft_poly = self._iso_enter_poly(soft_r) if is_iso else None
            core_poly = self._iso_enter_poly(core_r) if is_iso else None
            face_rect = QRectF(vr.left() + 2.6, vr.top() + 1.8, vr.width() - 5.2, vr.height() - 6.4)
            self._key_geoms.append((k, vr, soft_r, core_r, soft_poly, core_poly, face_rect, is_iso))

        self._clip_path = QPainterPath()
        self._clip_path.addRect(QRectF(3.0, 3.0, self.CANVAS_W - 6.0, self.CANVAS_H - 20.5))

        # HiDPI-aware cached static layers (rebuilt only on resize / DPR change)
        self._cache_key: Tuple[int, int, float] = (0, 0, 0.0)
        self._chassis_pixmap: Optional[QPixmap] = None
        self._keycaps_pixmap: Optional[QPixmap] = None

        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def set_frame(self, colors: Dict[int, RGB]) -> None:
        if colors == self.key_colors:
            return
        self.key_colors = dict(colors)
        self.update()

    def set_brightness(self, brightness: int) -> None:
        val = max(0, min(255, int(brightness)))
        if val != self.brightness:
            self.brightness = val
            self.update()

    def _transform(self) -> Tuple[float, float, float]:
        pad_x, pad_y = 14.0, 8.0
        scale = min((self.width() - pad_x * 2) / self.CANVAS_W, (self.height() - pad_y * 2) / self.CANVAS_H)
        scale = max(0.4, scale)
        ox = (self.width() - self.CANVAS_W * scale) / 2.0
        oy = (self.height() - self.CANVAS_H * scale) / 2.0
        return scale, ox, oy

    def _visual_rect(self, k) -> QRectF:
        """Map KeyInfo to authentic Turkish-Q ISO visual rect on the gunmetal deck."""
        if k.led == 50:
            # ISO Turkish ', ;' sits on Home row (Row 3) right after 'İ'
            return QRectF(416.0 + self.OX_SHIFT, 143.0 + self.OY_SHIFT, 31.0, 30.0)
        if k.led == 70:
            # ISO Enter bounding box (rendered as sharp L-shape polygon)
            return QRectF(440.0 + self.OX_SHIFT, 111.0 + self.OY_SHIFT, 46.0, 62.0)
        h = 30.0
        return QRectF(float(k.x) + self.OX_SHIFT, float(k.y) + self.OY_SHIFT, float(k.w), h)

    @staticmethod
    def _iso_enter_poly(r: QRectF, inset_l: float = 0.0, inset_t: float = 0.0, inset_r: float = 0.0, inset_b: float = 0.0) -> QPolygonF:
        """Construct the crisp sharp-cornered L-shaped Turkish-Q ISO Enter polygon."""
        x0 = r.left() + inset_l
        y0 = r.top() + inset_t
        x1 = r.right() - inset_r
        y1 = r.bottom() - inset_b
        step_x = r.left() + 8.0 + inset_l
        step_y = r.top() + 30.5 - inset_b * 0.45
        return QPolygonF([
            QPointF(x0, y0),
            QPointF(x1, y0),
            QPointF(x1, y1),
            QPointF(step_x, y1),
            QPointF(step_x, step_y),
            QPointF(x0, step_y),
        ])

    def _hit_test(self, px: float, py: float) -> Optional[int]:
        scale, ox, oy = self._transform()
        kx = (px - ox) / scale
        ky = (py - oy) / scale
        pt = QPointF(kx, ky)
        for k in KEYS:
            vr = self._visual_rect(k)
            if k.led == 70:
                if self._iso_enter_poly(vr).containsPoint(pt, Qt.FillRule.OddEvenFill):
                    return k.led
            elif vr.contains(pt):
                return k.led
        return None

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            led = self._hit_test(event.position().x(), event.position().y())
            if self.paint_enabled:
                self._dragging = True
                if led is not None:
                    self.key_painted.emit(led)
            elif self.click_trigger_enabled and led is not None:
                self.key_triggered.emit(led)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:
        led = self._hit_test(event.position().x(), event.position().y())
        if led != self._hovered_led:
            self._hovered_led = led
            if self.paint_enabled:
                self.setCursor(Qt.CursorShape.CrossCursor if led is not None else Qt.CursorShape.ArrowCursor)
                self.update()
            elif self.click_trigger_enabled:
                self.setCursor(Qt.CursorShape.PointingHandCursor if led is not None else Qt.CursorShape.ArrowCursor)
        if self._dragging and self.paint_enabled and led is not None:
            self.key_painted.emit(led)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered_led = None
        if self.paint_enabled:
            self.update()
        super().leaveEvent(event)

    def _draw_chassis(self, p: QPainter) -> None:
        """Draw the machined sharp-chamfer brushed gunmetal aluminum EVA 7 deck."""
        # Grounded contact shadow beneath chassis
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 125))
        p.drawRoundedRect(QRectF(2.0, 4.0, self.CANVAS_W - 2.0, self.CANVAS_H - 1.5), 6.0, 6.0)

        # Machined anodized gunmetal body (crisp 5px hardware corner radius)
        body_rect = QRectF(1.0, 1.0, self.CANVAS_W - 2.0, self.CANVAS_H - 4.0)
        body_grad = QLinearGradient(0, 0, 0, self.CANVAS_H)
        body_grad.setColorAt(0.0, QColor("#3f434c"))
        body_grad.setColorAt(0.05, QColor("#32363e"))
        body_grad.setColorAt(0.85, QColor("#272a31"))
        body_grad.setColorAt(0.93, QColor("#1e2027"))
        body_grad.setColorAt(1.0, QColor("#15171c"))
        p.setBrush(QBrush(body_grad))
        p.setPen(QPen(QColor(255, 255, 255, 32), 0.9))
        p.drawRoundedRect(body_rect, 5.0, 5.0)

        # Subtle horizontal brushed metal sheen
        sheen = QLinearGradient(0, 0, self.CANVAS_W, 0)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 3))
        sheen.setColorAt(0.30, QColor(255, 255, 255, 11))
        sheen.setColorAt(0.58, QColor(255, 255, 255, 3))
        sheen.setColorAt(0.84, QColor(255, 255, 255, 9))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(sheen))
        p.drawRect(QRectF(3.0, 3.0, self.CANVAS_W - 6.0, self.CANVAS_H - 20.0))

        # Crisp machined front chin bevel line
        chin_y = self.CANVAS_H - 17.5
        p.setPen(QPen(QColor(255, 255, 255, 18), 0.8))
        p.drawLine(QPointF(4.0, chin_y), QPointF(self.CANVAS_W - 4.0, chin_y))
        chin_grad = QLinearGradient(0, chin_y, 0, self.CANVAS_H - 3.5)
        chin_grad.setColorAt(0.0, QColor(0, 0, 0, 15))
        chin_grad.setColorAt(1.0, QColor(0, 0, 0, 72))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(chin_grad))
        p.drawRoundedRect(QRectF(2.5, chin_y + 0.5, self.CANVAS_W - 5.0, 13.5), 3.0, 3.0)

        # Top-left hardware ON/OFF power slide switch + 3 indicator slits between Esc & F1
        p.setBrush(QColor("#14161b"))
        p.setPen(QPen(QColor(255, 255, 255, 24), 0.6))
        p.drawRect(QRectF(52.5, 14.0, 19.0, 5.2))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#555a66"))
        p.drawRect(QRectF(53.5, 14.8, 7.5, 3.6))

        # 3 sharp vertical status LED slits
        for i, lx in enumerate((54.0, 60.5, 67.0)):
            p.setBrush(QColor(110, 175, 255, 195 if i == 2 else 75))
            p.drawRect(QRectF(lx, 26.0, 2.4, 7.5))

        # Clean laser-etched "EVA 7" hairline mark above arrow keys
        mark_f = QFont(self._legend_family)
        mark_f.setPointSizeF(7.2)
        mark_f.setWeight(QFont.Weight.Bold)
        mark_f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.2)
        p.setFont(mark_f)
        p.setPen(QColor(215, 220, 232, 115))
        p.drawText(QRectF(506.0, 124.0, 95.0, 18.0), Qt.AlignmentFlag.AlignCenter, "EVA 7")

    def _draw_vector_glyph(self, p: QPainter, glyph: str, face: QRectF, col: QColor) -> None:
        """Draw razor-sharp geometric vector legends for special keys (no blurry Unicode fallback)."""
        cx = face.center().x()
        cy = face.center().y()
        p.save()
        if glyph == "_bksp":
            p.setPen(QPen(col, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
            p.drawLine(QPointF(cx - 6.5, cy), QPointF(cx + 7.5, cy))
            p.drawLine(QPointF(cx - 6.5, cy), QPointF(cx - 2.5, cy - 3.2))
            p.drawLine(QPointF(cx - 6.5, cy), QPointF(cx - 2.5, cy + 3.2))
        elif glyph == "_win":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            s = 3.2
            g = 1.1
            p.drawRect(QRectF(cx - s - g / 2, cy - s - g / 2, s, s))
            p.drawRect(QRectF(cx + g / 2, cy - s - g / 2, s, s))
            p.drawRect(QRectF(cx - s - g / 2, cy + g / 2, s, s))
            p.drawRect(QRectF(cx + g / 2, cy + g / 2, s, s))
        elif glyph == "_menu":
            p.setPen(QPen(col, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(cx - 4.2, cy - 4.0, 8.4, 8.0))
            for dy in (-1.6, 0.4, 2.4):
                p.drawLine(QPointF(cx - 2.4, cy + dy), QPointF(cx + 2.4, cy + dy))
        elif glyph in ("_up", "_down", "_left", "_right"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            s = 3.1
            if glyph == "_up":
                tri = QPolygonF([QPointF(cx, cy - s), QPointF(cx + s, cy + s * 0.8), QPointF(cx - s, cy + s * 0.8)])
            elif glyph == "_down":
                tri = QPolygonF([QPointF(cx, cy + s), QPointF(cx + s, cy - s * 0.8), QPointF(cx - s, cy - s * 0.8)])
            elif glyph == "_left":
                tri = QPolygonF([QPointF(cx - s, cy), QPointF(cx + s * 0.8, cy - s), QPointF(cx + s * 0.8, cy + s)])
            else:
                tri = QPolygonF([QPointF(cx + s, cy), QPointF(cx - s * 0.8, cy - s), QPointF(cx - s * 0.8, cy + s)])
            p.drawPolygon(tri)
        p.restore()

    def _draw_keycap_legends(
        self, p: QPainter, k, face_rect: QRectF, r: int, g: int, b: int, lit: bool
    ) -> None:
        primary, secondary = EVA7_TR_LEGENDS.get(k.led, (k.name.upper(), ""))
        if not primary and not secondary:
            return

        if lit:
            lr = min(255, int(r * 0.78 + 255 * 0.22))
            lg = min(255, int(g * 0.78 + 255 * 0.22))
            lb = min(255, int(b * 0.78 + 255 * 0.22))
            core_col = QColor(lr, lg, lb, 250)
            sub_col = QColor(
                min(255, int(r * 0.65 + 210 * 0.35)),
                min(255, int(g * 0.65 + 210 * 0.35)),
                min(255, int(b * 0.65 + 210 * 0.35)),
                195,
            )
        else:
            core_col = QColor(120, 124, 136, 175)
            sub_col = QColor(92, 96, 108, 135)

        if primary.startswith("_"):
            self._draw_vector_glyph(p, primary, face_rect, core_col)
            return

        if k.led == 70:
            # ISO Enter label in top wing
            p.setFont(self._fonts[(6.8, True)])
            p.setPen(core_col)
            top_wing = QRectF(face_rect.left(), face_rect.top() + 2.0, face_rect.width(), 20.0)
            p.drawText(top_wing, Qt.AlignmentFlag.AlignCenter, primary)
            return

        if secondary:
            # Dual legend (numbers/symbols): sharp primary top-left, crisp secondary bottom-left
            p.setFont(self._fonts[(7.4, True)])
            p.setPen(core_col)
            p.drawText(
                QRectF(face_rect.left() + 2.5, face_rect.top() + 0.5, face_rect.width() - 4.0, 12.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                primary,
            )
            p.setFont(self._fonts[(5.8, False)])
            p.setPen(sub_col)
            p.drawText(
                QRectF(face_rect.left() + 2.5, face_rect.bottom() - 10.0, face_rect.width() - 4.0, 9.5),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                secondary,
            )
        else:
            plen = len(primary)
            sz = 8.6 if plen == 1 else (7.6 if plen == 2 else (6.8 if plen == 3 else (6.2 if plen == 4 else 5.6)))
            p.setFont(self._fonts[(sz, True)])
            p.setPen(core_col)
            is_left_aligned = (plen == 1) or k.led in (0, 37, 58, 75, 94, 96)
            if is_left_aligned:
                p.drawText(
                    QRectF(face_rect.left() + 3.0, face_rect.top() + 1.2, face_rect.width() - 4.5, 13.5),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    primary,
                )
            else:
                p.drawText(face_rect, Qt.AlignmentFlag.AlignCenter, primary)

    def _draw_sharp_keycap(self, p: QPainter, vr: QRectF, is_space: bool, r: int, g: int, b: int, lit: bool) -> QRectF:
        """Draw a sharp-cornered, 4-facet beveled mechanical OEM keycap (zero pill rounding)."""
        # Asymmetric OEM top-down perspective: thinner top wall, thicker front-facing skirt
        in_l, in_r, in_t, in_b = 2.6, 2.6, 1.8, 4.6
        face = QRectF(vr.left() + in_l, vr.top() + in_t, vr.width() - in_l - in_r, vr.height() - in_t - in_b)

        # Grounded crisp contact shadow
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(5, 6, 9, 225))
        p.drawRect(vr.translated(0.0, 1.4))

        # 4 sculpted flat-shaded trapezoid side walls (real molded ABS/PBT mechanical keycap geometry)
        tl_o, tr_o, br_o, bl_o = vr.topLeft(), vr.topRight(), vr.bottomRight(), vr.bottomLeft()
        tl_i, tr_i, br_i, bl_i = face.topLeft(), face.topRight(), face.bottomRight(), face.bottomLeft()

        # Subtle warm/RGB bounce on top & bottom bevel walls only when lit
        br_r = int(r * 0.14) if lit else 0
        br_g = int(g * 0.14) if lit else 0
        br_b = int(b * 0.14) if lit else 0

        # Top bevel wall (catches overhead studio light)
        p.setBrush(QColor(min(255, 44 + br_r), min(255, 46 + br_g), min(255, 53 + br_b)))
        p.drawPolygon(QPolygonF([tl_o, tr_o, tr_i, tl_i]))

        # Left bevel wall
        p.setBrush(QColor(25, 27, 32))
        p.drawPolygon(QPolygonF([tl_o, tl_i, bl_i, bl_o]))

        # Right bevel wall (slightly darker shadow side)
        p.setBrush(QColor(17, 18, 23))
        p.drawPolygon(QPolygonF([tr_o, br_o, br_i, tr_i]))

        # Bottom front skirt wall (deepest shadow + subtle switch glow bounce)
        p.setBrush(QColor(min(255, 12 + br_r // 2), min(255, 13 + br_g // 2), min(255, 17 + br_b // 2)))
        p.drawPolygon(QPolygonF([bl_i, br_i, br_o, bl_o]))

        # Crisp hairline outer border (dark precision seam)
        p.setPen(QPen(QColor(8, 9, 12, 235), 0.7))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(vr)

        # Sharp sculpted top face
        if is_space:
            face_grad = QLinearGradient(0, face.top(), 0, face.bottom())
            face_grad.setColorAt(0.0, QColor(34, 36, 43))
            face_grad.setColorAt(0.42, QColor(47, 50, 58))
            face_grad.setColorAt(1.0, QColor(24, 26, 32))
        else:
            face_grad = QLinearGradient(0, face.top(), 0, face.bottom())
            face_grad.setColorAt(0.0, QColor(29, 31, 37))
            face_grad.setColorAt(0.55, QColor(23, 25, 30))
            face_grad.setColorAt(1.0, QColor(34, 37, 44))

        p.setBrush(QBrush(face_grad))
        p.setPen(QPen(QColor(255, 255, 255, 20), 0.55))
        p.drawRect(face)
        return face

    def _ensure_static_caches(self) -> None:
        w, h = self.width(), self.height()
        dpr = max(1.0, float(self.devicePixelRatioF()))
        key = (w, h, dpr)
        if key == self._cache_key and self._chassis_pixmap is not None and self._keycaps_pixmap is not None:
            return
        self._cache_key = key
        pw, ph = max(1, int(round(w * dpr))), max(1, int(round(h * dpr)))
        scale, ox, oy = self._transform()

        # 1) Cache brushed gunmetal chassis layer
        chassis = QPixmap(pw, ph)
        chassis.setDevicePixelRatio(dpr)
        chassis.fill(Qt.GlobalColor.transparent)
        cp = QPainter(chassis)
        cp.setRenderHint(QPainter.RenderHint.Antialiasing)
        cp.translate(ox, oy)
        cp.scale(scale, scale)
        self._draw_chassis(cp)
        cp.end()
        self._chassis_pixmap = chassis

        # 2) Cache all 88 opaque 4-facet beveled matte-black keycap bodies onto a transparent overlay
        keycaps = QPixmap(pw, ph)
        keycaps.setDevicePixelRatio(dpr)
        keycaps.fill(Qt.GlobalColor.transparent)
        kp = QPainter(keycaps)
        kp.setRenderHint(QPainter.RenderHint.Antialiasing)
        kp.translate(ox, oy)
        kp.scale(scale, scale)
        for k, vr, _sr, _cr, _sp, _cp, _fr, is_iso in self._key_geoms:
            if is_iso:
                kp.setPen(Qt.PenStyle.NoPen)
                kp.setBrush(QColor(5, 6, 9, 225))
                kp.drawPolygon(self._iso_enter_poly(vr.translated(0.0, 1.4)))

                skirt_grad = QLinearGradient(0, vr.top(), 0, vr.bottom())
                skirt_grad.setColorAt(0.0, QColor(42, 44, 51))
                skirt_grad.setColorAt(0.25, QColor(22, 24, 29))
                skirt_grad.setColorAt(1.0, QColor(12, 13, 17))
                kp.setBrush(QBrush(skirt_grad))
                kp.setPen(QPen(QColor(8, 9, 12, 235), 0.7))
                kp.drawPolygon(self._iso_enter_poly(vr))

                face_grad = QLinearGradient(0, vr.top() + 2.0, 0, vr.bottom() - 4.5)
                face_grad.setColorAt(0.0, QColor(29, 31, 37))
                face_grad.setColorAt(0.55, QColor(23, 25, 30))
                face_grad.setColorAt(1.0, QColor(34, 37, 44))
                kp.setBrush(QBrush(face_grad))
                kp.setPen(QPen(QColor(255, 255, 255, 20), 0.55))
                kp.drawPolygon(self._iso_enter_poly(vr, inset_l=2.6, inset_t=1.8, inset_r=2.6, inset_b=4.6))
            else:
                self._draw_sharp_keycap(kp, vr, k.led == 98, 0, 0, 0, False)
        kp.end()
        self._keycaps_pixmap = keycaps

    def paintEvent(self, _event) -> None:
        self._ensure_static_caches()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1) Blit cached brushed gunmetal aluminum deck (O(1) single pixmap copy!)
        if self._chassis_pixmap is not None:
            p.drawPixmap(0, 0, self._chassis_pixmap)

        scale, ox, oy = self._transform()
        p.save()
        p.translate(ox, oy)
        p.scale(scale, scale)

        br_scale = self.brightness / 255.0
        key_colors = self.key_colors

        # 2) PASS 1 — Crisp floating-key switch-housing LED glow behind keycaps
        p.save()
        p.setClipPath(self._clip_path)
        p.setPen(Qt.PenStyle.NoPen)
        lit_cache = []
        for k, vr, soft_r, core_r, soft_poly, core_poly, face_rect, is_iso in self._key_geoms:
            raw_r, raw_g, raw_b = key_colors.get(k.led, (0, 0, 0))
            if br_scale >= 0.999:
                r, g, b = raw_r, raw_g, raw_b
            else:
                r = int(raw_r * br_scale)
                g = int(raw_g * br_scale)
                b = int(raw_b * br_scale)
            lit = (r + g + b) > 10
            lit_cache.append((k, vr, face_rect, is_iso, r, g, b, lit))
            if not lit:
                continue
            p.setBrush(QColor(r, g, b, 58))
            if is_iso:
                p.drawPolygon(soft_poly)
            else:
                p.drawRect(soft_r)
            p.setBrush(QColor(r, g, b, 175))
            if is_iso:
                p.drawPolygon(core_poly)
            else:
                p.drawRect(core_r)
        p.restore()
        p.restore()

        # 3) PASS 2 — Blit all 88 opaque 4-facet beveled keycaps on top in ONE single blit!
        if self._keycaps_pixmap is not None:
            p.drawPixmap(0, 0, self._keycaps_pixmap)

        # 4) PASS 3 — Crisp shine-through legends & optional painter hover outline
        p.save()
        p.translate(ox, oy)
        p.scale(scale, scale)
        paint_on = self.paint_enabled
        hov = self._hovered_led
        for k, vr, face_rect, is_iso, r, g, b, lit in lit_cache:
            if paint_on and hov == k.led:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(255, 255, 255, 230), 1.4))
                if is_iso:
                    p.drawPolygon(self._iso_enter_poly(vr))
                else:
                    p.drawRect(vr)
            self._draw_keycap_legends(p, k, face_rect, r, g, b, lit)
        p.restore()


class Eva7MaterialWindow(QMainWindow):
    """Main Material Design 3 + Material You PySide6 window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("GamePower EVA 7 — RGB Studio")
        self.resize(1020, 720)
        self.setMinimumSize(900, 640)

        self.kb = Eva7Keyboard()
        self.connected = False
        self.brightness = 255
        self._active_kind = "static"  # "static" | "anim" | "audio" | "hw"
        self._user_stopped = False
        self._last_static_meta: Dict[str, object] = {"kind": "preset", "name": "cyberpunk"}
        self.current_frame: Dict[int, RGB] = STATIC_PRESETS["cyberpunk"]["fn"]()
        self.painter_frame: Dict[int, RGB] = self._load_custom_map()

        self._selected_preset = "cyberpunk"
        self._selected_anim = "wave"
        self._selected_anim_pal = "cyberpunk"
        self._selected_reactive_mode = "ripple"
        self._selected_reactive_pal = "cyberpunk"
        self._selected_audio_mode = "spectrum"
        self._selected_audio_src = "system"
        self._selected_audio_pal = "cyberpunk"
        self._selected_ambi_mode = "full-screen"
        self._selected_hw_mode = "rotating-storm"
        self._selected_hw_dir = 0

        self._anim_stop = threading.Event()
        self._anim_thread: Optional[threading.Thread] = None
        self._anim_engine = AnimationEngine("wave", PALETTES["cyberpunk"], speed=1.0)
        self._anim_lock = threading.Lock()
        self._reactive_engine = ReactiveEngine("ripple", PALETTES["cyberpunk"], speed=1.0, bg_level=0.0)
        self._reactive_listener: Optional[HidKeyListener] = None
        self._audio_engine = AudioVisualizerEngine("spectrum", PALETTES["cyberpunk"], sensitivity=1.0)
        self._audio_lock = threading.Lock()
        self._audio_capture: Optional[PipeWireAudioCapture] = None
        self._ambi_engine = AmbilightEngine("full-screen", saturation=1.5, smoothing=0.45)
        self._ambi_lock = threading.Lock()
        self._ambi_capture: Optional[ScreenAmbilightCapture] = None
        self._hw_lock = threading.Lock()

        self._signals = WorkerSignals()
        self._signals.frame_ready.connect(self._on_worker_frame)
        self._signals.status_text.connect(self._set_message)
        self._signals.notify_received.connect(self._on_desktop_notify_in_gui)

        self._hw_preview_t0 = time.monotonic()
        self._hw_preview_timer = QTimer(self)
        self._hw_preview_timer.setInterval(40)
        self._hw_preview_timer.timeout.connect(self._tick_hw_preview)

        self._m3: M3Palette = build_m3_dark_palette(0.60)
        self._m3_from: M3Palette = self._m3
        self._m3_target: M3Palette = self._m3
        self._m3_anim_t0: float = 0.0
        self._m3_anim_dur: float = 0.38
        self._m3_timer = QTimer(self)
        self._m3_timer.setInterval(30)
        self._m3_timer.timeout.connect(self._tick_theme_transition)
        self._settings = load_settings()
        self._lang: str = self._settings.get("lang", "en")
        self._off_on_lock: bool = bool(self._settings.get("off_on_lock", True))
        self._active_profile: str = str(self._settings.get("active_profile") or "")
        self._minimize_to_tray: bool = bool(self._settings.get("minimize_to_tray", True))
        self._force_quit: bool = False
        self._tray_hint_shown: bool = False
        self._suppress_notify_until: float = 0.0
        self._tray_icon: Optional[QSystemTrayIcon] = None
        self._tray_menu: Optional[QMenu] = None
        self._notify_enabled: bool = bool(self._settings.get("notify_enabled", True))
        self._notify_style: str = str(self._settings.get("notify_style", "edge-pulse"))
        self._notify_app_colors: bool = bool(self._settings.get("notify_app_colors", True))
        try:
            self._notify_color: RGB = parse_hex_color(str(self._settings.get("notify_color", "#00e5ff")))
        except ValueError:
            self._notify_color = (0, 229, 255)
        self._notif_overlay = NotificationOverlay(
            style=self._notify_style,
            default_color=self._notify_color,
            use_app_colors=self._notify_app_colors,
        )
        self._notif_preview_timer = QTimer(self)
        self._notif_preview_timer.setInterval(36)
        self._notif_preview_timer.timeout.connect(self._tick_notify_preview)
        self._notif_watcher = NotificationWatcher(
            on_notify=lambda app, urg: self._signals.notify_received.emit(app, urg)
        )
        self._notif_watcher.start()
        self._stop_btns: List[QPushButton] = []

        self._nav_buttons: List[NavRailButton] = []
        self._preset_cards: Dict[str, SwatchCard] = {}
        self._anim_mode_chips: Dict[str, QPushButton] = {}
        self._anim_pal_chips: Dict[str, PaletteChip] = {}
        self._reactive_mode_chips: Dict[str, QPushButton] = {}
        self._reactive_pal_chips: Dict[str, PaletteChip] = {}
        self._audio_mode_chips: Dict[str, QPushButton] = {}
        self._audio_src_chips: Dict[str, QPushButton] = {}
        self._audio_pal_chips: Dict[str, PaletteChip] = {}
        self._ambi_mode_chips: Dict[str, QPushButton] = {}
        self._hw_mode_chips: Dict[str, QPushButton] = {}
        self._hw_dir_chips: Dict[int, QPushButton] = {}
        self._notify_style_chips: Dict[str, QPushButton] = {}

        self._build_ui()
        self._setup_tray()
        self._retranslate_ui()
        self._refresh_profile_combo(select_name=self._active_profile)
        self._apply_dynamic_theme(PALETTES["cyberpunk"], force=True)
        self._try_connect()
        self._restore_saved_state()

    def _t(self, key: str, **kwargs) -> str:
        return tr_text(self._lang, key, **kwargs)

    def _fmt_pct(self, pct: int) -> str:
        return f"%{pct}" if self._lang == "tr" else f"{pct}%"

    def _load_custom_map(self) -> Dict[int, RGB]:
        try:
            with open(CUSTOM_MAP_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            return {int(k): (int(v[0]), int(v[1]), int(v[2])) for k, v in raw.items()}
        except Exception:
            return dict(STATIC_PRESETS["gamer-fps"]["fn"]())

    def _save_custom_map_local(self) -> None:
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(CUSTOM_MAP_PATH, "w", encoding="utf-8") as f:
                json.dump({str(k): list(v) for k, v in self.painter_frame.items()}, f)
        except OSError:
            pass

    def _commit_m3_palette(self, pal: M3Palette) -> None:
        self._m3 = pal
        self.setStyleSheet(build_qss(pal))
        for btn in self._nav_buttons:
            btn.set_m3_palette(pal)
        for card in self._preset_cards.values():
            card.set_m3_palette(pal)
        for chip in (
            list(self._anim_pal_chips.values())
            + list(self._reactive_pal_chips.values())
            + list(self._audio_pal_chips.values())
        ):
            chip.set_m3_palette(pal)

    def _tick_theme_transition(self) -> None:
        elapsed = time.monotonic() - self._m3_anim_t0
        p = min(1.0, elapsed / self._m3_anim_dur)
        # Smooth cubic ease-out curve (fast initial response, silky settle)
        eased = 1.0 - (1.0 - p) ** 3
        self._commit_m3_palette(lerp_m3_palette(self._m3_from, self._m3_target, eased))
        if p >= 1.0:
            self._m3_timer.stop()

    def _apply_dynamic_theme(self, seed_colors: Sequence[RGB], force: bool = False) -> None:
        ref_hue = self._m3_target.seed_hue
        new_hue = extract_seed_hue(seed_colors, fallback_hue=ref_hue)
        dh = abs(((new_hue - ref_hue + 0.5) % 1.0) - 0.5)
        if not force and dh < 0.012:
            return
        target = build_m3_dark_palette(new_hue)
        self._update_app_icon(target.primary_rgb)
        if force or not self.isVisible():
            self._m3_timer.stop()
            self._m3_from = target
            self._m3_target = target
            self._commit_m3_palette(target)
            return
        # Retarget smoothly from current mid-fade palette so rapid clicks never snap
        self._m3_from = self._m3
        self._m3_target = target
        self._m3_anim_t0 = time.monotonic()
        if not self._m3_timer.isActive():
            self._m3_timer.start()

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Left Material 3 Navigation Rail ---
        rail = QFrame()
        rail.setObjectName("NavRail")
        rail.setFixedWidth(92)
        rail_lay = QVBoxLayout(rail)
        rail_lay.setContentsMargins(4, 14, 4, 12)
        rail_lay.setSpacing(4)

        brand = QLabel("EVA 7")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.setObjectName("AppTitle")
        rail_lay.addWidget(brand)
        rail_lay.addSpacing(8)

        nav_specs = [
            ("presets", "Kombinasyon"),
            ("anim", "Animasyon"),
            ("reactive", "Tepkili"),
            ("audio", "Müzik"),
            ("ambilight", "Ekran"),
            ("paint", "Boyama"),
            ("hw", "Donanım"),
            ("notify", "Bildirim"),
        ]
        for idx, (icon, lbl) in enumerate(nav_specs):
            btn = NavRailButton(icon, lbl)
            btn.clicked.connect(lambda i=idx: self._select_page(i))
            self._nav_buttons.append(btn)
            rail_lay.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        rail_lay.addStretch(1)

        self.lang_btn = QPushButton("EN · TR")
        self.lang_btn.setProperty("variant", "chip")
        self.lang_btn.setToolTip("Switch UI language (English / Türkçe)")
        self.lang_btn.clicked.connect(self._on_toggle_language)
        rail_lay.addWidget(self.lang_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.reconn_btn = QPushButton("Bağlan")
        self.reconn_btn.setProperty("variant", "chip")
        self.reconn_btn.setToolTip("Klavyeyi yeniden tara")
        self.reconn_btn.clicked.connect(self._try_connect)
        rail_lay.addWidget(self.reconn_btn, alignment=Qt.AlignmentFlag.AlignHCenter)

        outer.addWidget(rail)

        # --- Right Main Workspace ---
        main = QWidget()
        main_lay = QVBoxLayout(main)
        main_lay.setContentsMargins(18, 14, 18, 14)
        main_lay.setSpacing(12)

        # Top stage card (Status + Profiles + Brightness + Sculpted Keyboard)
        stage = QFrame()
        stage.setObjectName("StageCard")
        stage_lay = QVBoxLayout(stage)
        stage_lay.setContentsMargins(16, 12, 16, 14)
        stage_lay.setSpacing(8)

        stage_top = QHBoxLayout()
        stage_top.setSpacing(10)
        self.status_lbl = QLabel("Klavye aranıyor...")
        self.status_lbl.setObjectName("StatusWarn")
        stage_top.addWidget(self.status_lbl, stretch=1)

        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(135)
        self.profile_combo.setMaximumWidth(180)
        self.profile_combo.activated.connect(self._on_profile_selected)
        stage_top.addWidget(self.profile_combo)

        self.profile_save_btn = QPushButton("Save")
        self.profile_save_btn.setProperty("variant", "chip")
        self.profile_save_btn.clicked.connect(self._on_profile_save)
        stage_top.addWidget(self.profile_save_btn)

        self.profile_del_btn = QPushButton("×")
        self.profile_del_btn.setProperty("variant", "icon")
        self.profile_del_btn.setFixedSize(32, 32)
        self.profile_del_btn.clicked.connect(self._on_profile_delete)
        stage_top.addWidget(self.profile_del_btn)

        self._lbl_brightness = QLabel("Parlaklık")
        self._lbl_brightness.setObjectName("MutedLabel")
        stage_top.addWidget(self._lbl_brightness)

        self.bright_slider = QSlider(Qt.Orientation.Horizontal)
        self.bright_slider.setRange(0, 255)
        self.bright_slider.setValue(self.brightness)
        self.bright_slider.setFixedWidth(130)
        self.bright_slider.valueChanged.connect(self._on_brightness_changed)
        stage_top.addWidget(self.bright_slider)

        self.bright_val_lbl = QLabel("%100")
        self.bright_val_lbl.setObjectName("MutedLabel")
        self.bright_val_lbl.setFixedWidth(38)
        stage_top.addWidget(self.bright_val_lbl)

        stage_lay.addLayout(stage_top)

        self.canvas = SculptedKeyboardWidget()
        self.canvas.set_frame(self.current_frame)
        self.canvas.key_painted.connect(self._on_canvas_paint)
        self.canvas.key_triggered.connect(self._on_canvas_reactive_trigger)
        stage_lay.addWidget(self.canvas, stretch=1)

        main_lay.addWidget(stage, stretch=4)

        # Middle stacked control panel card
        panel = QFrame()
        panel.setObjectName("PanelCard")
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(14, 12, 14, 12)
        panel_lay.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_presets_page())    # 0
        self.stack.addWidget(self._build_anim_page())       # 1
        self.stack.addWidget(self._build_reactive_page())   # 2
        self.stack.addWidget(self._build_audio_page())      # 3
        self.stack.addWidget(self._build_ambilight_page())  # 4
        self.stack.addWidget(self._build_painter_page())    # 5
        self.stack.addWidget(self._build_hw_page())         # 6
        self.stack.addWidget(self._build_notify_page())     # 7
        panel_lay.addWidget(self.stack)

        main_lay.addWidget(panel, stretch=6)

        # Bottom Material 3 action bar
        bottom = QHBoxLayout()
        bottom.setSpacing(10)

        self.msg_lbl = QLabel("Hazır.")
        self.msg_lbl.setObjectName("MutedLabel")
        bottom.addWidget(self.msg_lbl, stretch=1)

        self.lock_off_chk = QCheckBox("Off on Lock")
        self.lock_off_chk.setChecked(self._off_on_lock)
        self.lock_off_chk.toggled.connect(self._on_lock_off_toggled)
        bottom.addWidget(self.lock_off_chk)

        self.flash_btn = QPushButton("Kalıcı Kaydet (Flash)")
        self.flash_btn.setProperty("variant", "tonal")
        self.flash_btn.clicked.connect(self._on_save_current_flash)
        bottom.addWidget(self.flash_btn)

        self.autostart_btn = QPushButton("Açılışta Başlat")
        self.autostart_btn.setProperty("variant", "filled")
        self.autostart_btn.clicked.connect(self._on_autostart_enable)
        bottom.addWidget(self.autostart_btn)

        self.autostart_off_btn = QPushButton("Servisi Kapat")
        self.autostart_off_btn.setProperty("variant", "chip")
        self.autostart_off_btn.clicked.connect(self._on_autostart_disable)
        bottom.addWidget(self.autostart_off_btn)

        main_lay.addLayout(bottom)
        outer.addWidget(main, stretch=1)

        self._select_page(0)
        self._refresh_autostart_buttons()

    def _build_presets_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        grid_host = QWidget()
        grid_host.setStyleSheet("background: transparent;")
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(2, 2, 6, 2)
        grid.setSpacing(8)

        cols = 4
        for idx, (key, meta) in enumerate(STATIC_PRESETS.items()):
            title = meta["label"].split(" (")[0]
            card = SwatchCard(key, title, _preset_preview_colors(key), tooltip=meta["label"])
            card.clicked.connect(self._on_preset_clicked)
            self._preset_cards[key] = card
            grid.addWidget(card, idx // cols, idx % cols)

        scroll.setWidget(grid_host)
        lay.addWidget(scroll, stretch=1)

        # Inline Custom Multi-Color Gradient card
        gcard = QFrame()
        gcard.setObjectName("SubCard")
        glay = QHBoxLayout(gcard)
        glay.setContentsMargins(12, 8, 12, 8)
        glay.setSpacing(10)

        self._lbl_custom_grad = QLabel("Özel Gradyan")
        self._lbl_custom_grad.setObjectName("SectionTitle")
        glay.addWidget(self._lbl_custom_grad)

        self.grad_c1 = ColorSwatchButton((255, 0, 128), "1")
        self.grad_c2 = ColorSwatchButton((120, 0, 255), "2")
        self.grad_c3 = ColorSwatchButton((0, 240, 255), "3")
        self.grad_use3 = QCheckBox("3. Renk")
        self.grad_use3.setChecked(True)
        for sw in (self.grad_c1, self.grad_c2, self.grad_c3):
            sw.color_changed.connect(lambda _c: self._on_gradient_apply())
        self.grad_use3.toggled.connect(lambda _v: self._on_gradient_apply())

        glay.addWidget(self.grad_c1)
        glay.addWidget(self.grad_c2)
        glay.addWidget(self.grad_use3)
        glay.addWidget(self.grad_c3)

        self._lbl_angle = QLabel("Açı")
        self._lbl_angle.setObjectName("MutedLabel")
        glay.addWidget(self._lbl_angle)

        self.grad_angle = QSlider(Qt.Orientation.Horizontal)
        self.grad_angle.setRange(0, 180)
        self.grad_angle.setValue(25)
        self.grad_angle.setFixedWidth(110)
        self.grad_angle.valueChanged.connect(lambda _v: self._on_gradient_apply())
        glay.addWidget(self.grad_angle)

        self._btn_apply_grad = QPushButton("Uygula")
        self._btn_apply_grad.setProperty("variant", "tonal")
        self._btn_apply_grad.clicked.connect(self._on_gradient_apply)
        glay.addWidget(self._btn_apply_grad)
        glay.addStretch(1)

        lay.addWidget(gcard)
        return page

    def _build_anim_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(8)

        self._lbl_anim_fx = QLabel("Canlı Efekt")
        self._lbl_anim_fx.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_anim_fx)

        eff_grid = QGridLayout()
        eff_grid.setSpacing(5)
        for idx, (key, meta) in enumerate(ANIMATIONS.items()):
            lbl = meta["label"].split(" (")[0].replace("&", "&&")
            btn = QPushButton(lbl)
            btn.setProperty("variant", "chip")
            btn.setToolTip(meta["label"])
            btn.clicked.connect(lambda _checked=False, k=key: self._on_anim_mode_picked(k))
            self._anim_mode_chips[key] = btn
            eff_grid.addWidget(btn, idx // 5, idx % 5)
        lay.addLayout(eff_grid)

        self._lbl_anim_pal = QLabel("Renk Paleti")
        self._lbl_anim_pal.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_anim_pal)

        pal_scroll = QScrollArea()
        pal_scroll.setWidgetResizable(True)
        pal_scroll.setMinimumHeight(78)
        pal_host = QWidget()
        pal_host.setStyleSheet("background: transparent;")
        pal_grid = QGridLayout(pal_host)
        pal_grid.setContentsMargins(0, 0, 4, 0)
        pal_grid.setSpacing(6)
        pal_grid.setAlignment(Qt.AlignmentFlag.AlignTop)

        all_pals = [("__custom__", "Özel Renkler", [])] + [(k, k.capitalize(), v) for k, v in PALETTES.items()]
        for idx, (key, lbl, cols) in enumerate(all_pals):
            chip = PaletteChip(key, lbl, cols)
            chip.clicked.connect(self._on_anim_pal_picked)
            self._anim_pal_chips[key] = chip
            pal_grid.addWidget(chip, idx // 5, idx % 5)
        pal_scroll.setWidget(pal_host)
        lay.addWidget(pal_scroll, stretch=1)

        # Bottom controls row: Custom colors + Speed + Stop
        ctrl = QFrame()
        ctrl.setObjectName("SubCard")
        clay = QHBoxLayout(ctrl)
        clay.setContentsMargins(10, 7, 10, 7)
        clay.setSpacing(7)

        self._lbl_anim_custom = QLabel("Özel")
        self._lbl_anim_custom.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_anim_custom)

        self.anim_c1 = ColorSwatchButton((255, 0, 100), "1")
        self.anim_c2 = ColorSwatchButton((0, 255, 220), "2")
        self.anim_c3 = ColorSwatchButton((255, 210, 0), "3")
        for cb in (self.anim_c1, self.anim_c2, self.anim_c3):
            cb.setFixedWidth(56)
            cb.color_changed.connect(lambda _c: self._on_anim_pal_picked("__custom__"))
            clay.addWidget(cb)

        clay.addSpacing(4)
        self._lbl_anim_speed = QLabel("Hız")
        self._lbl_anim_speed.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_anim_speed)

        self.anim_speed = QSlider(Qt.Orientation.Horizontal)
        self.anim_speed.setRange(2, 50)  # 0.2x .. 5.0x
        self.anim_speed.setValue(10)
        self.anim_speed.setFixedWidth(105)
        self.anim_speed.valueChanged.connect(self._sync_anim_params)
        clay.addWidget(self.anim_speed)

        self.anim_speed_lbl = QLabel("1.0x")
        self.anim_speed_lbl.setObjectName("MutedLabel")
        self.anim_speed_lbl.setFixedWidth(34)
        clay.addWidget(self.anim_speed_lbl)

        self._anim_speed_presets: Dict[int, QPushButton] = {}
        for val, text in ((5, "0.5x"), (10, "1x"), (20, "2x"), (35, "3.5x")):
            sb = QPushButton(text)
            sb.setProperty("variant", "chip")
            sb.clicked.connect(lambda _c=False, v=val: self.anim_speed.setValue(v))
            self._anim_speed_presets[val] = sb
            clay.addWidget(sb)

        clay.addStretch(1)

        stop_btn = QPushButton("Durdur")
        stop_btn.setProperty("variant", "chip")
        stop_btn.clicked.connect(self._on_stop_live_clicked)
        self._stop_btns.append(stop_btn)
        clay.addWidget(stop_btn)

        lay.addWidget(ctrl)
        return page

    def _build_reactive_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        self._lbl_reactive_title = QLabel("Tuş Tepkili Efekt (Bastıkça Aktif)")
        self._lbl_reactive_title.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_reactive_title)

        mode_grid = QGridLayout()
        mode_grid.setSpacing(7)
        for idx, (key, meta) in enumerate(REACTIVE_MODES.items()):
            lbl = meta["label"].split(" (")[0].replace("&", "&&")
            btn = QPushButton(lbl)
            btn.setProperty("variant", "chip")
            btn.setToolTip(meta["desc"])
            btn.clicked.connect(lambda _c=False, k=key: self._on_reactive_mode_picked(k))
            self._reactive_mode_chips[key] = btn
            mode_grid.addWidget(btn, idx // 3, idx % 3)
        lay.addLayout(mode_grid)

        self._lbl_reactive_pal = QLabel("Renk Paleti")
        self._lbl_reactive_pal.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_reactive_pal)

        pal_scroll = QScrollArea()
        pal_scroll.setWidgetResizable(True)
        pal_scroll.setMinimumHeight(86)
        pal_host = QWidget()
        pal_host.setStyleSheet("background: transparent;")
        pal_grid = QGridLayout(pal_host)
        pal_grid.setContentsMargins(0, 0, 4, 0)
        pal_grid.setSpacing(6)
        pal_grid.setAlignment(Qt.AlignmentFlag.AlignTop)

        all_pals = [("__custom__", "Özel Renkler", [])] + [(k, k.capitalize(), v) for k, v in PALETTES.items()]
        for idx, (key, lbl, cols) in enumerate(all_pals):
            chip = PaletteChip(key, lbl, cols)
            chip.clicked.connect(self._on_reactive_pal_picked)
            self._reactive_pal_chips[key] = chip
            pal_grid.addWidget(chip, idx // 5, idx % 5)
        pal_scroll.setWidget(pal_host)
        lay.addWidget(pal_scroll, stretch=1)

        ctrl = QFrame()
        ctrl.setObjectName("SubCard")
        clay = QHBoxLayout(ctrl)
        clay.setContentsMargins(12, 8, 12, 8)
        clay.setSpacing(9)

        self._lbl_reactive_custom = QLabel("Özel")
        self._lbl_reactive_custom.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_reactive_custom)

        self.reactive_c1 = ColorSwatchButton((255, 0, 120), "1")
        self.reactive_c2 = ColorSwatchButton((0, 230, 255), "2")
        self.reactive_c3 = ColorSwatchButton((170, 0, 255), "3")
        for cb in (self.reactive_c1, self.reactive_c2, self.reactive_c3):
            cb.color_changed.connect(lambda _c: self._on_reactive_pal_picked("__custom__"))
            clay.addWidget(cb)

        clay.addSpacing(6)
        self._lbl_reactive_speed = QLabel("Hız")
        self._lbl_reactive_speed.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_reactive_speed)

        self.reactive_speed = QSlider(Qt.Orientation.Horizontal)
        self.reactive_speed.setRange(3, 25)  # 0.3 .. 2.5
        self.reactive_speed.setValue(10)
        self.reactive_speed.setFixedWidth(96)
        self.reactive_speed.valueChanged.connect(self._sync_reactive_params)
        clay.addWidget(self.reactive_speed)

        self.reactive_speed_lbl = QLabel("1.0x")
        self.reactive_speed_lbl.setObjectName("MutedLabel")
        self.reactive_speed_lbl.setFixedWidth(30)
        clay.addWidget(self.reactive_speed_lbl)

        clay.addSpacing(4)
        self._lbl_reactive_bg = QLabel("Taban")
        self._lbl_reactive_bg.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_reactive_bg)

        self.reactive_bg = QSlider(Qt.Orientation.Horizontal)
        self.reactive_bg.setRange(0, 35)  # 0% .. 35%
        self.reactive_bg.setValue(0)
        self.reactive_bg.setFixedWidth(86)
        self.reactive_bg.valueChanged.connect(self._sync_reactive_params)
        clay.addWidget(self.reactive_bg)

        self.reactive_bg_lbl = QLabel("%0")
        self.reactive_bg_lbl.setObjectName("MutedLabel")
        self.reactive_bg_lbl.setFixedWidth(30)
        clay.addWidget(self.reactive_bg_lbl)

        clay.addStretch(1)

        stop_btn = QPushButton("Durdur")
        stop_btn.setProperty("variant", "chip")
        stop_btn.clicked.connect(self._on_stop_live_clicked)
        self._stop_btns.append(stop_btn)
        clay.addWidget(stop_btn)

        lay.addWidget(ctrl)
        return page

    def _build_audio_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        self._lbl_audio_title = QLabel("PipeWire Görselleştirme Modu")
        self._lbl_audio_title.setObjectName("SectionTitle")
        top_row.addWidget(self._lbl_audio_title)
        top_row.addStretch(1)

        for key, short in (("system", "Sistem Sesi / Müzik"), ("mic", "Mikrofon")):
            btn = QPushButton(short)
            btn.setProperty("variant", "chip")
            btn.clicked.connect(lambda _c=False, k=key: self._on_audio_src_picked(k))
            self._audio_src_chips[key] = btn
            top_row.addWidget(btn)
        lay.addLayout(top_row)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(7)
        for key, meta in AUDIO_MODES.items():
            lbl = meta["label"].split(" (")[0].replace("&", "&&")
            btn = QPushButton(lbl)
            btn.setProperty("variant", "chip")
            btn.setToolTip(meta["label"])
            btn.clicked.connect(lambda _c=False, k=key: self._on_audio_mode_picked(k))
            self._audio_mode_chips[key] = btn
            mode_row.addWidget(btn)
        lay.addLayout(mode_row)

        self._lbl_audio_pal = QLabel("Renk Paleti")
        self._lbl_audio_pal.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_audio_pal)

        pal_scroll = QScrollArea()
        pal_scroll.setWidgetResizable(True)
        pal_scroll.setMinimumHeight(86)
        pal_host = QWidget()
        pal_host.setStyleSheet("background: transparent;")
        pal_grid = QGridLayout(pal_host)
        pal_grid.setContentsMargins(0, 0, 4, 0)
        pal_grid.setSpacing(6)
        pal_grid.setAlignment(Qt.AlignmentFlag.AlignTop)

        all_pals = [("__custom__", "Özel Renkler", [])] + [(k, k.capitalize(), v) for k, v in PALETTES.items()]
        for idx, (key, lbl, cols) in enumerate(all_pals):
            chip = PaletteChip(key, lbl, cols)
            chip.clicked.connect(self._on_audio_pal_picked)
            self._audio_pal_chips[key] = chip
            pal_grid.addWidget(chip, idx // 5, idx % 5)
        pal_scroll.setWidget(pal_host)
        lay.addWidget(pal_scroll, stretch=1)

        ctrl = QFrame()
        ctrl.setObjectName("SubCard")
        clay = QHBoxLayout(ctrl)
        clay.setContentsMargins(12, 8, 12, 8)
        clay.setSpacing(10)

        self._lbl_audio_custom = QLabel("Özel")
        self._lbl_audio_custom.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_audio_custom)

        self.audio_c1 = ColorSwatchButton((0, 255, 140), "1")
        self.audio_c2 = ColorSwatchButton((0, 180, 255), "2")
        self.audio_c3 = ColorSwatchButton((255, 0, 140), "3")
        for cb in (self.audio_c1, self.audio_c2, self.audio_c3):
            cb.color_changed.connect(lambda _c: self._on_audio_pal_picked("__custom__"))
            clay.addWidget(cb)

        clay.addSpacing(8)
        self._lbl_audio_sens = QLabel("Hassasiyet")
        self._lbl_audio_sens.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_audio_sens)

        self.audio_sens = QSlider(Qt.Orientation.Horizontal)
        self.audio_sens.setRange(3, 30)  # 0.3 .. 3.0
        self.audio_sens.setValue(10)
        self.audio_sens.setFixedWidth(130)
        self.audio_sens.valueChanged.connect(self._sync_audio_params)
        clay.addWidget(self.audio_sens)

        self.audio_sens_lbl = QLabel("1.0x")
        self.audio_sens_lbl.setObjectName("MutedLabel")
        self.audio_sens_lbl.setFixedWidth(34)
        clay.addWidget(self.audio_sens_lbl)

        clay.addStretch(1)

        stop_btn = QPushButton("Durdur")
        stop_btn.setProperty("variant", "chip")
        stop_btn.clicked.connect(self._on_stop_live_clicked)
        self._stop_btns.append(stop_btn)
        clay.addWidget(stop_btn)

        lay.addWidget(ctrl)
        return page

    def _build_ambilight_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        self._lbl_ambi_title = QLabel("Ekran Ambilight (Screen Sync)")
        self._lbl_ambi_title.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_ambi_title)

        self._lbl_ambi_info = QLabel(
            "Wayland (PipeWire ScreenCast) üzerinden ekran renklerini canlı yakalayıp 88 tuşa yansıtır. "
            "İlk başlatmada KDE ekran paylaşım onayı ister ve izni hatırlar."
        )
        self._lbl_ambi_info.setObjectName("MutedLabel")
        self._lbl_ambi_info.setWordWrap(True)
        lay.addWidget(self._lbl_ambi_info)

        mode_grid = QGridLayout()
        mode_grid.setSpacing(8)
        for idx, (key, meta) in enumerate(AMBILIGHT_MODES.items()):
            lbl = meta["label"].replace("&", "&&")
            btn = QPushButton(lbl)
            btn.setProperty("variant", "chip")
            btn.setMinimumHeight(40)
            btn.setToolTip(meta["desc"])
            btn.clicked.connect(lambda _c=False, k=key: self._on_ambi_mode_picked(k))
            self._ambi_mode_chips[key] = btn
            mode_grid.addWidget(btn, idx // 2, idx % 2)
        lay.addLayout(mode_grid)

        ctrl = QFrame()
        ctrl.setObjectName("SubCard")
        clay = QHBoxLayout(ctrl)
        clay.setContentsMargins(12, 10, 12, 10)
        clay.setSpacing(10)

        self._lbl_ambi_sat = QLabel("Canlılık")
        self._lbl_ambi_sat.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_ambi_sat)

        self.ambi_sat = QSlider(Qt.Orientation.Horizontal)
        self.ambi_sat.setRange(8, 25)  # 0.8x .. 2.5x
        self.ambi_sat.setValue(15)
        self.ambi_sat.setFixedWidth(115)
        self.ambi_sat.valueChanged.connect(self._sync_ambi_params)
        clay.addWidget(self.ambi_sat)

        self.ambi_sat_lbl = QLabel("1.5x")
        self.ambi_sat_lbl.setObjectName("MutedLabel")
        self.ambi_sat_lbl.setFixedWidth(34)
        clay.addWidget(self.ambi_sat_lbl)

        clay.addSpacing(8)
        self._lbl_ambi_smooth = QLabel("Yumuşatma")
        self._lbl_ambi_smooth.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_ambi_smooth)

        self.ambi_smooth = QSlider(Qt.Orientation.Horizontal)
        self.ambi_smooth.setRange(0, 85)  # 0% .. 85%
        self.ambi_smooth.setValue(45)
        self.ambi_smooth.setFixedWidth(115)
        self.ambi_smooth.valueChanged.connect(self._sync_ambi_params)
        clay.addWidget(self.ambi_smooth)

        self.ambi_smooth_lbl = QLabel("%45")
        self.ambi_smooth_lbl.setObjectName("MutedLabel")
        self.ambi_smooth_lbl.setFixedWidth(34)
        clay.addWidget(self.ambi_smooth_lbl)

        clay.addStretch(1)

        self._btn_ambi_repick = QPushButton("Ekran Seç")
        self._btn_ambi_repick.setProperty("variant", "chip")
        self._btn_ambi_repick.clicked.connect(self._on_ambi_repick_screen)
        clay.addWidget(self._btn_ambi_repick)

        stop_btn = QPushButton("Durdur")
        stop_btn.setProperty("variant", "chip")
        stop_btn.clicked.connect(self._on_stop_live_clicked)
        self._stop_btns.append(stop_btn)
        clay.addWidget(stop_btn)

        lay.addStretch(1)
        lay.addWidget(ctrl)
        return page

    def _build_painter_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        self._lbl_paint_hint = QLabel("Üstteki klavye tuşlarına tıklayarak veya sürükleyerek her tuşu ayrı boyayın.")
        self._lbl_paint_hint.setObjectName("MutedLabel")
        lay.addWidget(self._lbl_paint_hint)

        brush_card = QFrame()
        brush_card.setObjectName("SubCard")
        blay = QHBoxLayout(brush_card)
        blay.setContentsMargins(12, 8, 12, 8)
        blay.setSpacing(8)

        self._lbl_paint_brush = QLabel("Fırça")
        self._lbl_paint_brush.setObjectName("SectionTitle")
        blay.addWidget(self._lbl_paint_brush)

        self.brush_btn = ColorSwatchButton((0, 240, 255), "Renk Seç")
        self.brush_btn.color_changed.connect(lambda c: self._apply_dynamic_theme([c]))
        blay.addWidget(self.brush_btn)

        quick_cols = [
            (255, 45, 70),
            (255, 165, 0),
            (255, 235, 0),
            (0, 255, 130),
            (0, 225, 255),
            (130, 80, 255),
            (255, 60, 200),
            (255, 255, 255),
            (0, 0, 0),
        ]
        for qc in quick_cols:
            qb = QPushButton()
            qb.setFixedSize(24, 24)
            qb.setCursor(Qt.CursorShape.PointingHandCursor)
            qb.setStyleSheet(
                f"background-color: {rgb_to_hex(qc)}; border-radius: 12px; border: 1.5px solid rgba(255,255,255,80); padding: 0;"
            )
            qb.clicked.connect(lambda _c=False, col=qc: self._pick_quick_brush(col))
            blay.addWidget(qb)

        blay.addStretch(1)

        self._btn_paint_fill = QPushButton("Tümünü Boya")
        self._btn_paint_fill.setProperty("variant", "tonal")
        self._btn_paint_fill.clicked.connect(self._on_paint_all)
        blay.addWidget(self._btn_paint_fill)

        self._btn_paint_clear = QPushButton("Temizle")
        self._btn_paint_clear.setProperty("variant", "chip")
        self._btn_paint_clear.clicked.connect(self._on_paint_clear)
        blay.addWidget(self._btn_paint_clear)

        lay.addWidget(brush_card)

        self._lbl_paint_zones = QLabel("Hızlı Bölge Boyama")
        self._lbl_paint_zones.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_paint_zones)

        zrow = QHBoxLayout()
        zrow.setSpacing(7)
        self._zone_arrows_btn: Optional[QPushButton] = None
        for z_key, z_lbl in [
            ("wasd", "WASD"),
            ("qwer", "QWER"),
            ("arrows", "Oklar"),
            ("fkeys", "F1–F12"),
            ("numbers", "1–0"),
            ("modifiers", "Modifiers"),
            ("space", "Space"),
            ("esc", "Esc"),
        ]:
            b = QPushButton(z_lbl)
            b.setProperty("variant", "chip")
            b.clicked.connect(lambda _c=False, zk=z_key: self._on_paint_zone(zk))
            if z_key == "arrows":
                self._zone_arrows_btn = b
            zrow.addWidget(b)
        zrow.addStretch(1)
        lay.addLayout(zrow)

        lay.addStretch(1)
        return page

    def _build_hw_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        self._lbl_hw_title = QLabel("Klavye Dahili Donanım Modları (0x88 / 0x89)")
        self._lbl_hw_title.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_hw_title)

        grid = QGridLayout()
        grid.setSpacing(7)
        for idx, (key, meta) in enumerate(HW_MODES.items()):
            lbl = meta["label"].split(" (")[0].replace("&", "&&")
            btn = QPushButton(lbl)
            btn.setProperty("variant", "chip")
            btn.setToolTip(meta["label"])
            btn.clicked.connect(lambda _c=False, k=key: self._on_hw_mode_picked(k))
            self._hw_mode_chips[key] = btn
            grid.addWidget(btn, idx // 4, idx % 4)
        lay.addLayout(grid)

        ctrl = QFrame()
        ctrl.setObjectName("SubCard")
        clay = QHBoxLayout(ctrl)
        clay.setContentsMargins(12, 8, 12, 8)
        clay.setSpacing(10)

        self.hw_color = ColorSwatchButton((0, 212, 255), "Renk")
        self.hw_color.color_changed.connect(lambda _c: self._apply_hw_mode())
        clay.addWidget(self.hw_color)

        self.hw_colorful = QCheckBox("Çok Renkli")
        self.hw_colorful.toggled.connect(lambda _v: self._apply_hw_mode())
        clay.addWidget(self.hw_colorful)

        self._lbl_hw_speed = QLabel("Hız")
        self._lbl_hw_speed.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_hw_speed)

        self.hw_speed = QSlider(Qt.Orientation.Horizontal)
        self.hw_speed.setRange(0, 5)
        self.hw_speed.setValue(4)
        self.hw_speed.setFixedWidth(95)
        self.hw_speed.valueChanged.connect(lambda _v: self._apply_hw_mode())
        clay.addWidget(self.hw_speed)

        self._lbl_hw_dir = QLabel("Yön")
        self._lbl_hw_dir.setObjectName("MutedLabel")
        clay.addWidget(self._lbl_hw_dir)

        for idx, sym in enumerate(("→", "←", "↑", "↓")):
            db = QPushButton(sym)
            db.setProperty("variant", "chip")
            db.setFixedWidth(36)
            db.clicked.connect(lambda _c=False, d=idx: self._on_hw_dir_picked(d))
            self._hw_dir_chips[idx] = db
            clay.addWidget(db)

        clay.addStretch(1)

        self._btn_hw_reset = QPushButton("Fabrika Sıfırla")
        self._btn_hw_reset.setProperty("variant", "danger")
        self._btn_hw_reset.clicked.connect(self._on_hw_reset)
        clay.addWidget(self._btn_hw_reset)

        lay.addStretch(1)
        lay.addWidget(ctrl)
        return page

    def _build_notify_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(12)

        self._lbl_notify_title = QLabel("Desktop Notification Flash (D-Bus Overlay)")
        self._lbl_notify_title.setObjectName("SectionTitle")
        lay.addWidget(self._lbl_notify_title)

        self._lbl_notify_info = QLabel("")
        self._lbl_notify_info.setObjectName("MutedLabel")
        self._lbl_notify_info.setWordWrap(True)
        lay.addWidget(self._lbl_notify_info)

        style_grid = QGridLayout()
        style_grid.setSpacing(8)
        for idx, (key, meta) in enumerate(NOTIFY_STYLES.items()):
            btn = QPushButton(meta["label"].split(" (")[0])
            btn.setProperty("variant", "chip")
            btn.setMinimumHeight(38)
            btn.setToolTip(meta["desc"])
            btn.clicked.connect(lambda _c=False, k=key: self._on_notify_style_picked(k))
            self._notify_style_chips[key] = btn
            style_grid.addWidget(btn, idx // 2, idx % 2)
        lay.addLayout(style_grid)

        opts = QFrame()
        opts.setObjectName("SubCard")
        olay = QHBoxLayout(opts)
        olay.setContentsMargins(12, 9, 12, 9)
        olay.setSpacing(12)

        self.notify_enable_chk = QCheckBox("Enable Notification Flash")
        self.notify_enable_chk.setChecked(self._notify_enabled)
        self.notify_enable_chk.toggled.connect(self._on_notify_enable_toggled)
        olay.addWidget(self.notify_enable_chk)

        self.notify_app_colors_chk = QCheckBox("Auto-color by App")
        self.notify_app_colors_chk.setChecked(self._notify_app_colors)
        self.notify_app_colors_chk.toggled.connect(self._on_notify_app_colors_toggled)
        olay.addWidget(self.notify_app_colors_chk)

        olay.addStretch(1)

        self._lbl_notify_default_color = QLabel("Default")
        self._lbl_notify_default_color.setObjectName("MutedLabel")
        olay.addWidget(self._lbl_notify_default_color)

        self.notify_color_btn = ColorSwatchButton(self._notify_color, "")
        self.notify_color_btn.setFixedWidth(56)
        self.notify_color_btn.color_changed.connect(self._on_notify_color_changed)
        olay.addWidget(self.notify_color_btn)

        lay.addWidget(opts)

        # Live Test Preview strip
        tcard = QFrame()
        tcard.setObjectName("SubCard")
        tlay = QHBoxLayout(tcard)
        tlay.setContentsMargins(12, 8, 12, 8)
        tlay.setSpacing(7)

        self._lbl_notify_test = QLabel("Live Test Preview")
        self._lbl_notify_test.setObjectName("SectionTitle")
        tlay.addWidget(self._lbl_notify_test)

        self._btn_test_default = QPushButton("Default")
        self._btn_test_default.setProperty("variant", "tonal")
        self._btn_test_default.clicked.connect(lambda: self._trigger_notify_preview("", 1, self._t("btn_test_default")))
        tlay.addWidget(self._btn_test_default)

        for app_label, app_key, urg in (
            ("Discord", "discord", 1),
            ("Telegram", "telegram", 1),
            ("WhatsApp", "whatsapp", 1),
            ("Steam", "steam", 1),
        ):
            tb = QPushButton(app_label)
            tb.setProperty("variant", "chip")
            tb.clicked.connect(lambda _c=False, ak=app_key, al=app_label, u=urg: self._trigger_notify_preview(ak, u, al))
            tlay.addWidget(tb)

        self._btn_test_critical = QPushButton("Critical")
        self._btn_test_critical.setProperty("variant", "danger")
        self._btn_test_critical.clicked.connect(lambda: self._trigger_notify_preview("system", 2, self._t("btn_test_critical")))
        tlay.addWidget(self._btn_test_critical)

        tlay.addStretch(1)

        lay.addStretch(1)
        lay.addWidget(tcard)
        return page

    # --- System Tray Icon & Quick Context Menu ---

    def _update_app_icon(self, accent: RGB) -> None:
        icon = make_eva7_icon(accent)
        self.setWindowIcon(icon)
        if self._tray_icon is not None:
            self._tray_icon.setIcon(icon)

    def _setup_tray(self) -> None:
        icon = make_eva7_icon(self._m3.primary_rgb)
        self.setWindowIcon(icon)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("GamePower EVA 7 — RGB Studio")
        menu = QMenu(self)
        menu.aboutToShow.connect(self._populate_tray_menu)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray_icon = tray
        self._tray_menu = menu

    def _on_tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._toggle_window_visibility()

    def _toggle_window_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def _on_tray_brightness(self, val: int) -> None:
        self.bright_slider.setValue(val)

    def _on_tray_close_to_tray_toggled(self, checked: bool) -> None:
        self._minimize_to_tray = bool(checked)
        save_settings({"minimize_to_tray": self._minimize_to_tray})

    def _on_tray_profile_triggered(self, name: str) -> None:
        profiles = load_profiles()
        cfg = profiles.get(name)
        if not cfg:
            return
        self._active_profile = name
        save_settings({"active_profile": name})
        self._refresh_profile_combo(select_name=name)
        self._apply_config(cfg, activate=True)
        self._set_message(self._t("msg_prof_applied", name=name))

    def _on_tray_quit(self) -> None:
        self._force_quit = True
        if self._tray_icon is not None:
            self._tray_icon.hide()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _populate_tray_menu(self) -> None:
        menu = self._tray_menu
        if menu is None:
            return
        menu.clear()

        # 1) Show / Hide main window
        is_shown = self.isVisible() and not self.isMinimized()
        act_toggle = QAction(self._t("tray_hide" if is_shown else "tray_open"), menu)
        f = act_toggle.font()
        f.setBold(True)
        act_toggle.setFont(f)
        act_toggle.triggered.connect(self._toggle_window_visibility)
        menu.addAction(act_toggle)
        menu.addSeparator()

        # 2) Profiles submenu
        prof_menu = menu.addMenu(self._t("tray_profiles"))
        profiles = load_profiles()
        if not profiles:
            empty_act = QAction(self._t("tray_no_profiles"), prof_menu)
            empty_act.setEnabled(False)
            prof_menu.addAction(empty_act)
        else:
            for pname in profiles.keys():
                pa = QAction(pname, prof_menu)
                pa.setCheckable(True)
                pa.setChecked(pname == self._active_profile)
                pa.triggered.connect(lambda _c=False, n=pname: self._on_tray_profile_triggered(n))
                prof_menu.addAction(pa)

        # 3) Brightness submenu
        br_menu = menu.addMenu(self._t("tray_brightness"))
        cur_pct = int(round(self.brightness * 100 / 255))
        for pct, raw in ((0, 0), (25, 64), (50, 128), (75, 191), (100, 255)):
            lbl = self._t("tray_br_off") if pct == 0 else self._fmt_pct(pct)
            ba = QAction(lbl, br_menu)
            ba.setCheckable(True)
            ba.setChecked(abs(cur_pct - pct) <= 12)
            ba.triggered.connect(lambda _c=False, v=raw: self._on_tray_brightness(v))
            br_menu.addAction(ba)

        # 4) Quick Modes submenu
        qm = menu.addMenu(self._t("tray_quick_modes"))
        quick_items = [
            (tr_mode_label(self._lang, "preset", "cyberpunk", STATIC_PRESETS["cyberpunk"]["label"]),
             lambda: (self._select_page(0), self._on_preset_clicked("cyberpunk"))),
            (tr_mode_label(self._lang, "anim", "lava-lamp", ANIMATIONS["lava-lamp"]["label"]),
             lambda: (self._select_page(1), self._on_anim_mode_picked("lava-lamp"))),
            (tr_mode_label(self._lang, "reactive", "ripple", REACTIVE_MODES["ripple"]["label"]),
             lambda: (self._select_page(2), self._on_reactive_mode_picked("ripple"))),
            (tr_mode_label(self._lang, "audio", "spectrum", AUDIO_MODES["spectrum"]["label"]),
             lambda: (self._select_page(3), self._on_audio_mode_picked("spectrum"))),
            (tr_mode_label(self._lang, "ambilight", "full-screen", AMBILIGHT_MODES["full-screen"]["label"]),
             lambda: (self._select_page(4), self._on_ambi_mode_picked("full-screen"))),
        ]
        for qlbl, qfn in quick_items:
            qa = QAction(qlbl, qm)
            qa.triggered.connect(lambda _c=False, fn=qfn: fn())
            qm.addAction(qa)
        qm.addSeparator()
        qstop = QAction(self._t("btn_stop"), qm)
        qstop.triggered.connect(self._on_stop_live_clicked)
        qm.addAction(qstop)

        menu.addSeparator()

        # 5) Live feature toggles
        act_notif = QAction(self._t("tray_notify"), menu)
        act_notif.setCheckable(True)
        act_notif.setChecked(self._notify_enabled)
        act_notif.triggered.connect(lambda checked: self.notify_enable_chk.setChecked(checked))
        menu.addAction(act_notif)

        act_lock = QAction(self._t("tray_lock_off"), menu)
        act_lock.setCheckable(True)
        act_lock.setChecked(self._off_on_lock)
        act_lock.triggered.connect(lambda checked: self.lock_off_chk.setChecked(checked))
        menu.addAction(act_lock)

        act_min = QAction(self._t("tray_close_to_tray"), menu)
        act_min.setCheckable(True)
        act_min.setChecked(self._minimize_to_tray)
        act_min.triggered.connect(self._on_tray_close_to_tray_toggled)
        menu.addAction(act_min)

        menu.addSeparator()

        # 6) Quit
        act_quit = QAction(self._t("tray_quit"), menu)
        act_quit.triggered.connect(self._on_tray_quit)
        menu.addAction(act_quit)

    # --- Live i18n (EN / TR), Lock-Screen Toggle & Named Profiles ---

    def _on_toggle_language(self) -> None:
        self._lang = "tr" if self._lang == "en" else "en"
        save_settings({"lang": self._lang})
        self._retranslate_ui()

    def _on_lock_off_toggled(self, checked: bool) -> None:
        self._off_on_lock = bool(checked)
        save_settings({"off_on_lock": self._off_on_lock})
        reload_service_if_active()
        self._set_message(self._t("msg_lock_on" if self._off_on_lock else "msg_lock_off"))

    def _on_notify_enable_toggled(self, checked: bool) -> None:
        self._notify_enabled = bool(checked)
        save_settings({"notify_enabled": self._notify_enabled})
        reload_service_if_active()
        self._set_message(self._t("msg_notify_on" if self._notify_enabled else "msg_notify_off"))

    def _on_notify_style_picked(self, key: str) -> None:
        self._notify_style = key
        self._notif_overlay.style = key
        self._refresh_chip_group(self._notify_style_chips, key)
        save_settings({"notify_style": key})
        reload_service_if_active()
        lbl = tr_mode_label(self._lang, "notify", key, NOTIFY_STYLES[key]["label"])
        self._trigger_notify_preview("", 1, lbl)

    def _on_notify_app_colors_toggled(self, checked: bool) -> None:
        self._notify_app_colors = bool(checked)
        self._notif_overlay.use_app_colors = self._notify_app_colors
        save_settings({"notify_app_colors": self._notify_app_colors})
        reload_service_if_active()

    def _on_notify_color_changed(self, color: RGB) -> None:
        self._notify_color = color
        self._notif_overlay.default_color = color
        save_settings({"notify_color": rgb_to_hex(color)})
        reload_service_if_active()
        self._trigger_notify_preview("", 1, rgb_to_hex(color))

    def _on_desktop_notify_in_gui(self, app_name: str, urgency: int) -> None:
        if not self._notify_enabled or time.monotonic() < self._suppress_notify_until:
            return
        self._notif_overlay.style = self._notify_style
        self._notif_overlay.default_color = self._notify_color
        self._notif_overlay.use_app_colors = self._notify_app_colors
        self._notif_overlay.trigger(app_name=app_name, urgency=urgency)
        if not self._notif_preview_timer.isActive():
            self._notif_preview_timer.start()

    def _trigger_notify_preview(self, app_name: str, urgency: int, label: str) -> None:
        self._notif_overlay.style = self._notify_style
        self._notif_overlay.default_color = self._notify_color
        self._notif_overlay.use_app_colors = self._notify_app_colors
        col = self._notif_overlay.trigger(app_name=app_name, urgency=urgency)
        self._apply_dynamic_theme([col])
        self._set_message(self._t("msg_notify_test", label=label))
        if not self._notif_preview_timer.isActive():
            self._notif_preview_timer.start()

    def _tick_notify_preview(self) -> None:
        live_running = self._anim_thread is not None and self._anim_thread.is_alive()
        now = time.monotonic()
        if not self._notif_overlay.is_active(now):
            self._notif_preview_timer.stop()
            if not live_running:
                self.canvas.set_frame(self.current_frame)
                if self.connected and self._active_kind == "static":
                    try:
                        with self._hw_lock:
                            self.kb.stream_frame(self.current_frame, brightness=self.brightness)
                    except Eva7Error:
                        pass
            return

        blended = self._notif_overlay.composite(self.current_frame, now)
        self.canvas.set_frame(blended)
        if self.connected and not live_running:
            try:
                with self._hw_lock:
                    self.kb.stream_frame(blended, brightness=self.brightness)
            except Eva7Error:
                pass

    def _retranslate_ui(self) -> None:
        nav_keys = ("nav_presets", "nav_anim", "nav_reactive", "nav_audio", "nav_ambilight", "nav_paint", "nav_hw", "nav_notify")
        for btn, key in zip(self._nav_buttons, nav_keys):
            btn.set_label(self._t(key))

        self.lang_btn.setText("EN · TR" if self._lang == "en" else "TR · EN")
        self.reconn_btn.setText(self._t("btn_reconnect"))
        self.reconn_btn.setToolTip(self._t("btn_reconnect_tip"))

        self._lbl_brightness.setText(self._t("lbl_brightness"))
        self.bright_val_lbl.setText(self._fmt_pct(int(round(self.brightness * 100 / 255))))

        self.profile_save_btn.setText(self._t("btn_prof_save"))
        self.profile_save_btn.setToolTip(self._t("btn_prof_save_tip"))
        self.profile_del_btn.setToolTip(self._t("btn_prof_del_tip"))
        if self.profile_combo.count() > 0:
            self.profile_combo.setItemText(0, self._t("profile_none"))

        self.lock_off_chk.setText(self._t("chk_lock_off"))
        self.lock_off_chk.setToolTip(self._t("chk_lock_off_tip"))
        self.flash_btn.setText(self._t("btn_flash"))
        self.flash_btn.setToolTip(self._t("btn_flash_tip"))
        self.autostart_btn.setToolTip(self._t("btn_autostart_tip"))
        self.autostart_off_btn.setText(self._t("btn_stop_svc"))
        self._refresh_autostart_buttons()

        # Presets page
        for key, card in self._preset_cards.items():
            title = tr_mode_label(self._lang, "preset", key, STATIC_PRESETS[key]["label"])
            card.set_title(title, tooltip=title)
        self._lbl_custom_grad.setText(self._t("lbl_custom_grad"))
        self.grad_use3.setText(self._t("chk_color3"))
        self._lbl_angle.setText(self._t("lbl_angle"))
        self._btn_apply_grad.setText(self._t("btn_apply"))

        # Animations page
        self._lbl_anim_fx.setText(self._t("lbl_live_fx"))
        self._lbl_anim_pal.setText(self._t("lbl_palette"))
        self._lbl_anim_custom.setText(self._t("lbl_custom"))
        self._lbl_anim_speed.setText(self._t("lbl_speed"))
        for key, btn in self._anim_mode_chips.items():
            lbl = tr_mode_label(self._lang, "anim", key, ANIMATIONS[key]["label"])
            btn.setText(lbl.replace("&", "&&"))
            btn.setToolTip(lbl)
        if "__custom__" in self._anim_pal_chips:
            self._anim_pal_chips["__custom__"].set_label(self._t("pal_custom"))

        # Reactive page
        self._lbl_reactive_title.setText(self._t("lbl_reactive_title"))
        self._lbl_reactive_pal.setText(self._t("lbl_palette"))
        self._lbl_reactive_custom.setText(self._t("lbl_custom"))
        self._lbl_reactive_speed.setText(self._t("lbl_speed"))
        self._lbl_reactive_bg.setText(self._t("lbl_base_glow"))
        self._lbl_reactive_bg.setToolTip(self._t("lbl_base_glow_tip"))
        self.reactive_bg_lbl.setText(self._fmt_pct(self.reactive_bg.value()))
        for key, btn in self._reactive_mode_chips.items():
            lbl = tr_mode_label(self._lang, "reactive", key, REACTIVE_MODES[key]["label"])
            btn.setText(lbl.replace("&", "&&"))
        if "__custom__" in self._reactive_pal_chips:
            self._reactive_pal_chips["__custom__"].set_label(self._t("pal_custom"))

        # Audio page
        self._lbl_audio_title.setText(self._t("lbl_audio_title"))
        self._lbl_audio_pal.setText(self._t("lbl_palette"))
        self._lbl_audio_custom.setText(self._t("lbl_custom"))
        self._lbl_audio_sens.setText(self._t("lbl_sens"))
        if "system" in self._audio_src_chips:
            self._audio_src_chips["system"].setText(self._t("src_system"))
        if "mic" in self._audio_src_chips:
            self._audio_src_chips["mic"].setText(self._t("src_mic"))
        for key, btn in self._audio_mode_chips.items():
            lbl = tr_mode_label(self._lang, "audio", key, AUDIO_MODES[key]["label"])
            btn.setText(lbl.replace("&", "&&"))
            btn.setToolTip(lbl)
        if "__custom__" in self._audio_pal_chips:
            self._audio_pal_chips["__custom__"].set_label(self._t("pal_custom"))

        # Ambilight page
        self._lbl_ambi_title.setText(self._t("lbl_ambi_title"))
        self._lbl_ambi_info.setText(self._t("lbl_ambi_info"))
        self._lbl_ambi_sat.setText(self._t("lbl_sat"))
        self._lbl_ambi_sat.setToolTip(self._t("lbl_sat_tip"))
        self._lbl_ambi_smooth.setText(self._t("lbl_smooth"))
        self._lbl_ambi_smooth.setToolTip(self._t("lbl_smooth_tip"))
        self.ambi_smooth_lbl.setText(self._fmt_pct(self.ambi_smooth.value()))
        self._btn_ambi_repick.setText(self._t("btn_repick"))
        self._btn_ambi_repick.setToolTip(self._t("btn_repick_tip"))
        for key, btn in self._ambi_mode_chips.items():
            lbl = tr_mode_label(self._lang, "ambilight", key, AMBILIGHT_MODES[key]["label"])
            btn.setText(lbl.replace("&", "&&"))

        # Painter page
        self._lbl_paint_hint.setText(self._t("lbl_paint_hint"))
        self._lbl_paint_brush.setText(self._t("lbl_brush"))
        self.brush_btn.set_label(self._t("btn_pick_color"))
        self._btn_paint_fill.setText(self._t("btn_fill_all"))
        self._btn_paint_clear.setText(self._t("btn_clear"))
        self._lbl_paint_zones.setText(self._t("lbl_quick_zones"))
        if self._zone_arrows_btn is not None:
            self._zone_arrows_btn.setText(self._t("zone_arrows"))

        # Hardware page
        self._lbl_hw_title.setText(self._t("lbl_hw_title"))
        for key, btn in self._hw_mode_chips.items():
            lbl = tr_mode_label(self._lang, "hw", key, HW_MODES[key]["label"])
            btn.setText(lbl.replace("&", "&&"))
            btn.setToolTip(lbl)
        self.hw_color.set_label(self._t("btn_color"))
        self.hw_colorful.setText(self._t("chk_colorful"))
        self._lbl_hw_speed.setText(self._t("lbl_speed"))
        self._lbl_hw_dir.setText(self._t("lbl_dir"))
        self._btn_hw_reset.setText(self._t("btn_reset"))

        # Alerts / Notifications page
        self._lbl_notify_title.setText(self._t("lbl_notify_title"))
        self._lbl_notify_info.setText(self._t("lbl_notify_info"))
        self.notify_enable_chk.setText(self._t("chk_notify_enable"))
        self.notify_app_colors_chk.setText(self._t("chk_notify_app_colors"))
        self._lbl_notify_default_color.setText(self._t("lbl_notify_default_color"))
        self._lbl_notify_test.setText(self._t("lbl_notify_test"))
        self._btn_test_default.setText(self._t("btn_test_default"))
        self._btn_test_critical.setText(self._t("btn_test_critical"))
        for key, btn in self._notify_style_chips.items():
            lbl = tr_mode_label(self._lang, "notify", key, NOTIFY_STYLES[key]["label"])
            btn.setText(lbl.replace("&", "&&"))

        # Shared Stop buttons
        for sb in self._stop_btns:
            sb.setText(self._t("btn_stop"))

        self._update_connection_status_label()

    def _update_connection_status_label(self) -> None:
        if self.connected:
            self.status_lbl.setText(
                self._t("status_connected", mi02=self.kb.nodes.mi02, mi03=self.kb.nodes.mi03 or "-")
            )
            self.status_lbl.setObjectName("StatusOk")
        else:
            nodes = discover_nodes()
            hint = nodes.mi02 or self._t("status_no_usb")
            self.status_lbl.setText(self._t("status_preview", hint=hint))
            self.status_lbl.setObjectName("StatusWarn")
        self.status_lbl.style().unpolish(self.status_lbl)
        self.status_lbl.style().polish(self.status_lbl)

    def _refresh_profile_combo(self, select_name: str = "") -> None:
        profiles = load_profiles()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem(self._t("profile_none"), "")
        target_idx = 0
        for idx, name in enumerate(profiles.keys(), start=1):
            self.profile_combo.addItem(name, name)
            if name == select_name:
                target_idx = idx
        self.profile_combo.setCurrentIndex(target_idx)
        self.profile_combo.blockSignals(False)
        self.profile_del_btn.setEnabled(target_idx > 0)

    def _on_profile_selected(self, idx: int) -> None:
        name = self.profile_combo.itemData(idx)
        self.profile_del_btn.setEnabled(bool(name))
        if not name:
            return
        profiles = load_profiles()
        cfg = profiles.get(name)
        if not cfg:
            return
        self._active_profile = name
        save_settings({"active_profile": name})
        self._apply_config(cfg, activate=True)
        self._set_message(self._t("msg_prof_applied", name=name))

    def _on_profile_save(self) -> None:
        current = self.profile_combo.currentData() or ""
        name, ok = QInputDialog.getText(
            self,
            self._t("dlg_prof_title"),
            self._t("dlg_prof_prompt"),
            text=str(current),
        )
        if not ok or not name.strip():
            return
        cfg = self._build_current_autostart_config()
        clean = upsert_profile(name, cfg)
        self._active_profile = clean
        save_settings({"active_profile": clean})
        self._refresh_profile_combo(select_name=clean)
        self._set_message(self._t("msg_prof_saved", name=clean))

    def _on_profile_delete(self) -> None:
        name = self.profile_combo.currentData()
        if not name:
            return
        if delete_profile(str(name)):
            if self._active_profile == name:
                self._active_profile = ""
                save_settings({"active_profile": ""})
            self._refresh_profile_combo(select_name="")
            self._set_message(self._t("msg_prof_deleted", name=name))

    # --- Helpers to refresh chip selected states ---

    def _refresh_chip_group(self, group: dict, selected_key) -> None:
        for k, w in group.items():
            if isinstance(w, (SwatchCard, PaletteChip)):
                w.set_selected(k == selected_key)
            else:
                w.setProperty("selected", "true" if k == selected_key else "false")
                w.style().unpolish(w)
                w.style().polish(w)

    def _select_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, btn in enumerate(self._nav_buttons):
            btn.set_selected(i == idx)
        self.canvas.paint_enabled = (idx == 5)
        self.canvas.click_trigger_enabled = (idx == 2)
        if idx not in (2, 5):
            self.canvas.setCursor(Qt.CursorShape.ArrowCursor)
        self.flash_btn.setVisible(idx in (0, 5))
        if idx == 5:
            self._stop_live_worker()
            self.canvas.set_frame(self.painter_frame)

    def _set_message(self, text: str) -> None:
        self.msg_lbl.setText(text)

    def _on_worker_frame(self, frame: object) -> None:
        if not isinstance(frame, dict):
            return
        if self._active_kind not in ("anim", "reactive", "audio", "ambilight") or self._anim_stop.is_set():
            return
        self.current_frame = frame
        if self.isMinimized() or not self.isVisible():
            return
        if self._notif_overlay.is_active():
            self.canvas.set_frame(self._notif_overlay.composite(frame))
        else:
            self.canvas.set_frame(frame)

    # --- Device connection ---

    def _try_connect(self) -> None:
        self._stop_live_worker()
        with self._hw_lock:
            self.kb.close()
            self.kb = Eva7Keyboard()
            try:
                self.kb.open()
                self.connected = True
                self._update_connection_status_label()
                self._set_message(self._t("msg_ready"))
            except Eva7Error as exc:
                self.connected = False
                self._update_connection_status_label()
                self._set_message(str(exc).splitlines()[0])

    # --- Brightness & Live Workers ---

    def _on_brightness_changed(self, value: int) -> None:
        self.brightness = int(value)
        self.bright_val_lbl.setText(self._fmt_pct(int(round(value * 100 / 255))))
        self.canvas.set_brightness(self.brightness)
        if not self.connected:
            return
        if self._active_kind in ("anim", "reactive", "audio", "ambilight"):
            if self._anim_thread and self._anim_thread.is_alive():
                return
            if is_service_active():
                reload_service(self._build_current_autostart_config())
            return
        if self._active_kind == "hw":
            try:
                with self._hw_lock:
                    self.kb.set_hw_params(
                        color=self.hw_color.rgb,
                        brightness=self.brightness,
                        speed=self.hw_speed.value(),
                        direction=self._selected_hw_dir,
                        colorful=self.hw_colorful.isChecked(),
                    )
            except Eva7Error:
                pass
            return
        self._send_static_frame(self.current_frame, save=False, quiet=True)

    def _stop_live_worker(self) -> None:
        if self._hw_preview_timer.isActive():
            self._hw_preview_timer.stop()
        if self._anim_thread and self._anim_thread.is_alive():
            self._anim_stop.set()
            self._anim_thread.join(timeout=0.7)
        if self._audio_capture is not None:
            self._audio_capture.stop()
            self._audio_capture = None
        if self._reactive_listener is not None:
            self._reactive_listener.stop()
            self._reactive_listener = None
        if self._ambi_capture is not None:
            self._ambi_capture.stop()
            self._ambi_capture = None

    def _on_stop_live_clicked(self) -> None:
        self._stop_live_worker()
        self._user_stopped = True
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "static"
        self._set_message(self._t("msg_stopped"))

    def _send_static_frame(self, frame: Dict[int, RGB], save: bool = False, quiet: bool = False) -> None:
        self._stop_live_worker()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "hw" if save else "static"
        self.current_frame = dict(frame)
        self.canvas.set_frame(self.current_frame)
        if not self.connected:
            if not quiet:
                self._set_message(self._t("msg_preview_only"))
            return
        try:
            with self._hw_lock:
                if save:
                    self.kb.save_per_key(self.current_frame, brightness=self.brightness, activate_custom_mode=True)
                else:
                    self.kb.stream_frame(self.current_frame, brightness=self.brightness)
            if not quiet:
                self._set_message(self._t("msg_flash_ok" if save else "msg_applied"))
        except Eva7Error as exc:
            self._set_message(f"Error: {exc}")

    # --- Presets & Gradient ---

    def _on_preset_clicked(self, key: str) -> None:
        self._selected_preset = key
        self._refresh_chip_group(self._preset_cards, key)
        self._last_static_meta = {"kind": "preset", "name": key}
        self._apply_dynamic_theme(_preset_preview_colors(key))
        frame = STATIC_PRESETS[key]["fn"]()
        self._send_static_frame(frame, save=False)
        lbl = tr_mode_label(self._lang, "preset", key, STATIC_PRESETS[key]["label"])
        self._set_message(f"{self._t('nav_presets')}: {lbl}")

    def _on_gradient_apply(self) -> None:
        cols = [self.grad_c1.rgb, self.grad_c2.rgb]
        if self.grad_use3.isChecked():
            cols.append(self.grad_c3.rgb)
        angle = float(self.grad_angle.value())
        self._refresh_chip_group(self._preset_cards, "")
        self._last_static_meta = {
            "kind": "gradient",
            "colors": [rgb_to_hex(c) for c in cols],
            "angle": angle,
        }
        self._apply_dynamic_theme(cols)
        frame = generate_gradient(cols, angle_deg=angle)
        self._send_static_frame(frame, save=False)
        self._set_message(f"Özel gradyan uygulandı ({', '.join(rgb_to_hex(c) for c in cols)} · {int(angle)}°)")

    def _on_save_current_flash(self) -> None:
        target = self.painter_frame if self.stack.currentIndex() == 5 else self.current_frame
        self._send_static_frame(target, save=True)

    # --- Live Animations (Instant Apply) ---

    def _current_anim_palette(self) -> List[RGB]:
        if self._selected_anim_pal == "__custom__":
            return [self.anim_c1.rgb, self.anim_c2.rgb, self.anim_c3.rgb]
        return list(PALETTES.get(self._selected_anim_pal, PALETTES["cyberpunk"]))

    def _on_anim_mode_picked(self, key: str) -> None:
        self._selected_anim = key
        self._refresh_chip_group(self._anim_mode_chips, key)
        self._start_animation()

    def _on_anim_pal_picked(self, key: str) -> None:
        self._selected_anim_pal = key
        self._refresh_chip_group(self._anim_pal_chips, key)
        self._apply_dynamic_theme(self._current_anim_palette())
        if self._active_kind == "anim" and self._anim_thread and self._anim_thread.is_alive():
            self._sync_anim_params()
        else:
            self._start_animation()

    def _sync_anim_params(self, *_args) -> None:
        raw_val = self.anim_speed.value()
        spd = raw_val / 10.0
        self.anim_speed_lbl.setText(f"{spd:.1f}x")
        if hasattr(self, "_anim_speed_presets"):
            self._refresh_chip_group(self._anim_speed_presets, raw_val)
        pal = self._current_anim_palette()
        with self._anim_lock:
            self._anim_engine.effect = self._selected_anim
            self._anim_engine.palette = pal
            self._anim_engine.speed = spd
        if self._active_kind == "anim" and is_service_active() and not (self._anim_thread and self._anim_thread.is_alive()):
            reload_service(self._build_current_autostart_config())

    def _start_animation(self) -> None:
        self._stop_live_worker()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "anim"
        self._sync_anim_params()
        self._apply_dynamic_theme(self._current_anim_palette())
        self._anim_stop.clear()

        def worker() -> None:
            t0 = time.monotonic()
            if self.connected:
                try:
                    with self._hw_lock:
                        self.kb.enter_streaming_mode()
                except Eva7Error as exc:
                    self._signals.status_text.emit(f"Streaming başlatılamadı: {exc}")
                    return
            while not self._anim_stop.is_set():
                tick = time.monotonic()
                with self._anim_lock:
                    frame = self._anim_engine.render(tick - t0)
                self._signals.frame_ready.emit(frame)
                if self.connected:
                    try:
                        out_f = self._notif_overlay.composite(frame, tick) if self._notif_overlay.is_active(tick) else frame
                        with self._hw_lock:
                            self.kb.stream_frame(out_f, brightness=self.brightness)
                    except Eva7Error as exc:
                        self._signals.status_text.emit(f"Akış kesildi: {exc}")
                        break
                dt = time.monotonic() - tick
                if dt < 0.036:
                    self._anim_stop.wait(0.036 - dt)

        self._anim_thread = threading.Thread(target=worker, daemon=True)
        self._anim_thread.start()
        lbl = tr_mode_label(self._lang, "anim", self._selected_anim, ANIMATIONS[self._selected_anim]["label"])
        self._set_message(self._t("msg_anim_active", label=lbl))

    # --- PipeWire Audio Visualizer (Instant Apply) ---

    def _current_audio_palette(self) -> List[RGB]:
        if self._selected_audio_pal == "__custom__":
            return [self.audio_c1.rgb, self.audio_c2.rgb, self.audio_c3.rgb]
        return list(PALETTES.get(self._selected_audio_pal, PALETTES["cyberpunk"]))

    def _on_audio_mode_picked(self, key: str) -> None:
        self._selected_audio_mode = key
        self._refresh_chip_group(self._audio_mode_chips, key)
        if self._active_kind == "audio" and self._anim_thread and self._anim_thread.is_alive():
            self._sync_audio_params()
        else:
            self._start_audio()

    def _on_audio_src_picked(self, key: str) -> None:
        self._selected_audio_src = key
        self._refresh_chip_group(self._audio_src_chips, key)
        self._start_audio()

    def _on_audio_pal_picked(self, key: str) -> None:
        self._selected_audio_pal = key
        self._refresh_chip_group(self._audio_pal_chips, key)
        self._apply_dynamic_theme(self._current_audio_palette())
        if self._active_kind == "audio" and self._anim_thread and self._anim_thread.is_alive():
            self._sync_audio_params()
        else:
            self._start_audio()

    def _sync_audio_params(self, *_args) -> None:
        sens = self.audio_sens.value() / 10.0
        self.audio_sens_lbl.setText(f"{sens:.1f}x")
        pal = self._current_audio_palette()
        with self._audio_lock:
            self._audio_engine.mode = self._selected_audio_mode
            self._audio_engine.palette = pal
            self._audio_engine.sensitivity = sens
        if self._active_kind == "audio" and is_service_active() and not (self._anim_thread and self._anim_thread.is_alive()):
            reload_service(self._build_current_autostart_config())

    def _start_audio(self) -> None:
        self._stop_live_worker()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "audio"
        self._sync_audio_params()
        self._apply_dynamic_theme(self._current_audio_palette())
        self._anim_stop.clear()

        cap = PipeWireAudioCapture(source=self._selected_audio_src)
        try:
            cap.start()
        except AudioCaptureError as exc:
            self._set_message(f"Ses hatası: {exc}")
            return
        self._audio_capture = cap

        def worker() -> None:
            t0 = time.monotonic()
            if self.connected:
                try:
                    with self._hw_lock:
                        self.kb.enter_streaming_mode()
                except Eva7Error as exc:
                    self._signals.status_text.emit(f"Streaming başlatılamadı: {exc}")
                    cap.stop()
                    return
            try:
                while not self._anim_stop.is_set():
                    if cap.error:
                        self._signals.status_text.emit(f"PipeWire hatası: {cap.error}")
                        break
                    tick = time.monotonic()
                    samples = cap.get_samples()
                    with self._audio_lock:
                        frame = self._audio_engine.render(samples, tick - t0)
                    self._signals.frame_ready.emit(frame)
                    if self.connected:
                        try:
                            out_f = self._notif_overlay.composite(frame, tick) if self._notif_overlay.is_active(tick) else frame
                            with self._hw_lock:
                                self.kb.stream_frame(out_f, brightness=self.brightness)
                        except Eva7Error as exc:
                            self._signals.status_text.emit(f"Akış kesildi: {exc}")
                            break
                    dt = time.monotonic() - tick
                    if dt < 0.033:
                        self._anim_stop.wait(0.033 - dt)
            finally:
                cap.stop()

        self._anim_thread = threading.Thread(target=worker, daemon=True)
        self._anim_thread.start()
        lbl = tr_mode_label(self._lang, "audio", self._selected_audio_mode, AUDIO_MODES[self._selected_audio_mode]["label"])
        src_lbl = self._t("src_system" if self._selected_audio_src == "system" else "src_mic")
        self._set_message(self._t("msg_audio_active", label=lbl, src=src_lbl))

    # --- Reactive Typing Animations (Instant Apply) ---

    def _current_reactive_palette(self) -> List[RGB]:
        if self._selected_reactive_pal == "__custom__":
            return [self.reactive_c1.rgb, self.reactive_c2.rgb, self.reactive_c3.rgb]
        return list(PALETTES.get(self._selected_reactive_pal, PALETTES["cyberpunk"]))

    def _on_reactive_mode_picked(self, key: str) -> None:
        self._selected_reactive_mode = key
        self._refresh_chip_group(self._reactive_mode_chips, key)
        if self._active_kind == "reactive" and self._anim_thread and self._anim_thread.is_alive():
            self._sync_reactive_params()
            self._reactive_engine.trigger(60)  # Gentle visual feedback burst at 'S' key
            self._set_message(f"Tuş tepkili mod: {REACTIVE_MODES[key]['label']} — yazmaya başla veya tuşlara tıkla")
        else:
            self._start_reactive()

    def _on_reactive_pal_picked(self, key: str) -> None:
        self._selected_reactive_pal = key
        self._refresh_chip_group(self._reactive_pal_chips, key)
        self._apply_dynamic_theme(self._current_reactive_palette())
        if self._active_kind == "reactive" and self._anim_thread and self._anim_thread.is_alive():
            self._sync_reactive_params()
            self._reactive_engine.trigger(64)  # Preview burst in new palette at 'H'
        else:
            self._start_reactive()

    def _sync_reactive_params(self, *_args) -> None:
        spd = self.reactive_speed.value() / 10.0
        bg_pct = self.reactive_bg.value()
        self.reactive_speed_lbl.setText(f"{spd:.1f}x")
        self.reactive_bg_lbl.setText(self._fmt_pct(bg_pct))
        pal = self._current_reactive_palette()
        self._reactive_engine.mode = self._selected_reactive_mode
        self._reactive_engine.palette = pal
        self._reactive_engine.speed = spd
        self._reactive_engine.bg_level = bg_pct / 100.0
        if self._active_kind == "reactive" and is_service_active() and not (self._anim_thread and self._anim_thread.is_alive()):
            reload_service(self._build_current_autostart_config())

    def _on_canvas_reactive_trigger(self, led: int) -> None:
        if self._active_kind != "reactive" or not (self._anim_thread and self._anim_thread.is_alive()):
            self._start_reactive(initial_led=led)
        else:
            self._reactive_engine.trigger(led)

    def _start_reactive(self, initial_led: Optional[int] = 64) -> None:
        self._stop_live_worker()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "reactive"
        self._reactive_engine.reset_state()
        self._sync_reactive_params()
        self._apply_dynamic_theme(self._current_reactive_palette())
        self._anim_stop.clear()

        listener: Optional[HidKeyListener] = HidKeyListener(on_key_down=self._reactive_engine.trigger)
        listen_note = ""
        try:
            listener.start()
        except ReactiveInputError as exc:
            listener = None
            listen_note = f" (sadece ekran tıklama önizlemesi: {exc})"
        self._reactive_listener = listener

        if initial_led is not None:
            self._reactive_engine.trigger(initial_led)

        def worker() -> None:
            if self.connected:
                try:
                    with self._hw_lock:
                        self.kb.enter_streaming_mode()
                except Eva7Error as exc:
                    self._signals.status_text.emit(f"Streaming başlatılamadı: {exc}")
                    if listener is not None:
                        listener.stop()
                    return
            try:
                while not self._anim_stop.is_set():
                    tick = time.monotonic()
                    held = listener.held_leds if listener is not None else set()
                    frame = self._reactive_engine.render(tick, held_leds=held)
                    self._signals.frame_ready.emit(frame)
                    if self.connected:
                        try:
                            out_f = self._notif_overlay.composite(frame, tick) if self._notif_overlay.is_active(tick) else frame
                            with self._hw_lock:
                                self.kb.stream_frame(out_f, brightness=self.brightness)
                        except Eva7Error as exc:
                            self._signals.status_text.emit(f"Akış kesildi: {exc}")
                            break
                    dt = time.monotonic() - tick
                    if dt < 0.030:
                        self._anim_stop.wait(0.030 - dt)
            finally:
                if listener is not None:
                    listener.stop()

        self._anim_thread = threading.Thread(target=worker, daemon=True)
        self._anim_thread.start()
        lbl = tr_mode_label(self._lang, "reactive", self._selected_reactive_mode, REACTIVE_MODES[self._selected_reactive_mode]["label"])
        self._set_message(self._t("msg_reactive_active", label=lbl, note=listen_note))

    # --- Screen Ambilight (Screen Sync) ---

    def _on_ambi_mode_picked(self, key: str) -> None:
        self._selected_ambi_mode = key
        self._refresh_chip_group(self._ambi_mode_chips, key)
        if self._active_kind == "ambilight" and self._anim_thread and self._anim_thread.is_alive():
            self._sync_ambi_params()
            self._set_message(f"Ekran Ambilight: {AMBILIGHT_MODES[key]['label']}")
        else:
            self._start_ambilight(force_prompt=False)

    def _on_ambi_repick_screen(self) -> None:
        clear_restore_token()
        self._start_ambilight(force_prompt=True)

    def _sync_ambi_params(self, *_args) -> None:
        sat = self.ambi_sat.value() / 10.0
        sm_pct = self.ambi_smooth.value()
        self.ambi_sat_lbl.setText(f"{sat:.1f}x")
        self.ambi_smooth_lbl.setText(self._fmt_pct(sm_pct))
        with self._ambi_lock:
            self._ambi_engine.mode = self._selected_ambi_mode
            self._ambi_engine.saturation = sat
            self._ambi_engine.smoothing = sm_pct / 100.0
        if self._active_kind == "ambilight" and is_service_active() and not (self._anim_thread and self._anim_thread.is_alive()):
            reload_service(self._build_current_autostart_config())

    def _start_ambilight(self, force_prompt: bool = False) -> None:
        self._stop_live_worker()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "ambilight"
        self._sync_ambi_params()
        self._anim_stop.clear()

        cap = ScreenAmbilightCapture(fps=24, force_prompt=force_prompt)
        cap.start()
        self._ambi_capture = cap

        def worker() -> None:
            announced = False
            try:
                while not self._anim_stop.is_set():
                    if cap.error:
                        self._signals.status_text.emit(f"Ekran yakalama hatası: {cap.error}")
                        break
                    tick = time.monotonic()
                    grid, has_frame = cap.get_grid()
                    if has_frame:
                        if not announced:
                            announced = True
                            if self.connected:
                                try:
                                    with self._hw_lock:
                                        self.kb.enter_streaming_mode()
                                except Eva7Error as exc:
                                    self._signals.status_text.emit(f"Streaming başlatılamadı: {exc}")
                                    break
                            lbl = tr_mode_label(
                                self._lang, "ambilight", self._selected_ambi_mode, AMBILIGHT_MODES[self._selected_ambi_mode]["label"]
                            )
                            self._signals.status_text.emit(
                                self._t("msg_ambi_active", backend=cap.backend_name, label=lbl)
                            )
                        with self._ambi_lock:
                            frame = self._ambi_engine.render(grid, has_frame=True)
                        self._signals.frame_ready.emit(frame)
                        if self.connected:
                            try:
                                out_f = self._notif_overlay.composite(frame, tick) if self._notif_overlay.is_active(tick) else frame
                                with self._hw_lock:
                                    self.kb.stream_frame(out_f, brightness=self.brightness)
                            except Eva7Error as exc:
                                self._signals.status_text.emit(f"Akış kesildi: {exc}")
                                break
                    dt = time.monotonic() - tick
                    if dt < 0.042:
                        self._anim_stop.wait(0.042 - dt)
            finally:
                cap.stop()

        self._anim_thread = threading.Thread(target=worker, daemon=True)
        self._anim_thread.start()
        self._set_message(self._t("msg_ambi_starting"))

    # --- Per-Key Painter ---

    def _pick_quick_brush(self, col: RGB) -> None:
        self.brush_btn.set_rgb(col)
        if sum(col) > 20:
            self._apply_dynamic_theme([col])

    def _on_canvas_paint(self, led: int) -> None:
        col = self.brush_btn.rgb
        self.painter_frame[led] = col
        self._last_static_meta = {"kind": "painter"}
        self.current_frame = dict(self.painter_frame)
        self.canvas.set_frame(self.painter_frame)
        self._save_custom_map_local()
        if self.connected:
            try:
                with self._hw_lock:
                    self.kb.stream_frame(self.painter_frame, brightness=self.brightness)
            except Eva7Error:
                pass

    def _on_paint_all(self) -> None:
        col = self.brush_btn.rgb
        self.painter_frame = {k.led: col for k in KEYS}
        self._last_static_meta = {"kind": "painter"}
        self._save_custom_map_local()
        self._send_static_frame(self.painter_frame, save=False)

    def _on_paint_clear(self) -> None:
        self.painter_frame = {k.led: (0, 0, 0) for k in KEYS}
        self._last_static_meta = {"kind": "painter"}
        self._save_custom_map_local()
        self._send_static_frame(self.painter_frame, save=False)

    def _on_paint_zone(self, zone_key: str) -> None:
        col = self.brush_btn.rgb
        for led in ZONES.get(zone_key, set()):
            self.painter_frame[led] = col
        self._last_static_meta = {"kind": "painter"}
        self._save_custom_map_local()
        self._send_static_frame(self.painter_frame, save=False)

    # --- Hardware Modes (Instant Apply) ---

    def _on_hw_mode_picked(self, key: str) -> None:
        self._selected_hw_mode = key
        self._refresh_chip_group(self._hw_mode_chips, key)
        self._apply_hw_mode()

    def _on_hw_dir_picked(self, d: int) -> None:
        self._selected_hw_dir = d
        self._refresh_chip_group(self._hw_dir_chips, d)
        self._apply_hw_mode()

    def _render_hw_preview_frame(self, t: float) -> Dict[int, RGB]:
        mode = self._selected_hw_mode
        base = self.hw_color.rgb
        speed = 0.45 + (self.hw_speed.value() * 0.35)
        colorful = self.hw_colorful.isChecked()
        direction = -1.0 if self._selected_hw_dir else 1.0
        frame: Dict[int, RGB] = {}

        if mode == "custom":
            return dict(self.painter_frame)
        if mode == "always-on":
            return {k.led: base for k in KEYS}

        for k in KEYS:
            nx = (k.x + k.w * 0.5) / 600.0
            ny = (k.y - 38.0 + k.h * 0.5) / 230.0
            if mode == "heartbeat":
                pulse = 0.12 + 0.88 * (0.5 + 0.5 * math.sin(t * speed * 2.2)) ** 1.6
                if colorful:
                    r, g, b = colorsys.hsv_to_rgb((t * speed * 0.12) % 1.0, 0.92, pulse)
                    frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
                else:
                    frame[k.led] = (int(base[0] * pulse), int(base[1] * pulse), int(base[2] * pulse))
            elif mode == "spectrum":
                r, g, b = colorsys.hsv_to_rgb((t * speed * 0.14) % 1.0, 0.95, 1.0)
                frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
            elif mode == "rotating-storm":
                ang = math.atan2(ny - 0.5, nx - 0.5) / (2.0 * math.pi)
                hue = (ang * direction + t * speed * 0.28) % 1.0
                r, g, b = colorsys.hsv_to_rgb(hue, 0.95, 1.0)
                frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
            elif mode == "horse-running":
                hue = (nx * 0.9 - direction * t * speed * 0.35) % 1.0
                r, g, b = colorsys.hsv_to_rgb(hue, 0.95, 1.0)
                frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
            elif mode == "starry-dots":
                tw = 0.5 + 0.5 * math.sin(t * speed * 3.0 + k.led * 1.73)
                v = tw ** 4.0
                if colorful:
                    r, g, b = colorsys.hsv_to_rgb(((k.led * 0.07) + t * 0.08) % 1.0, 0.9, v)
                    frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
                else:
                    frame[k.led] = (int(base[0] * v), int(base[1] * v), int(base[2] * v))
            elif mode == "shock-wave":
                dist = math.hypot(nx - 0.5, (ny - 0.5) * 0.6)
                ring = max(0.0, 1.0 - abs(((t * speed * 0.45) % 1.0) - dist) * 5.0)
                if colorful:
                    r, g, b = colorsys.hsv_to_rgb((dist + t * 0.2) % 1.0, 0.92, ring)
                    frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
                else:
                    frame[k.led] = (int(base[0] * ring), int(base[1] * ring), int(base[2] * ring))
            else:
                # Reactive / sweep modes (lightning, no-trace, almost-triggered)
                wave = 0.5 + 0.5 * math.sin(nx * 6.0 - t * speed * 3.2 + ny * 2.0)
                v = 0.15 + 0.85 * (wave ** 2.5)
                if colorful:
                    r, g, b = colorsys.hsv_to_rgb((nx * 0.7 + t * 0.2) % 1.0, 0.9, v)
                    frame[k.led] = (int(r * 255), int(g * 255), int(b * 255))
                else:
                    frame[k.led] = (int(base[0] * v), int(base[1] * v), int(base[2] * v))
        return frame

    def _tick_hw_preview(self) -> None:
        if self._active_kind != "hw":
            self._hw_preview_timer.stop()
            return
        frame = self._render_hw_preview_frame(time.monotonic() - self._hw_preview_t0)
        self.current_frame = frame
        self.canvas.set_frame(frame)

    def _start_hw_preview(self) -> None:
        self._hw_preview_t0 = time.monotonic()
        self._tick_hw_preview()
        if self._selected_hw_mode not in ("always-on", "custom"):
            self._hw_preview_timer.start()

    def _apply_hw_mode(self) -> None:
        self._stop_live_worker()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "hw"
        self._apply_dynamic_theme([self.hw_color.rgb])
        self._start_hw_preview()
        meta = HW_MODES[self._selected_hw_mode]
        if not self.connected:
            self._set_message(f"Önizleme: {meta['label']} (donanım modu için USB gerekli)")
            return
        try:
            with self._hw_lock:
                self.kb.set_hw_mode(
                    mode_id=meta["id"],
                    color=self.hw_color.rgb,
                    brightness=self.brightness,
                    speed=self.hw_speed.value(),
                    direction=self._selected_hw_dir,
                    colorful=self.hw_colorful.isChecked(),
                )
            lbl = tr_mode_label(self._lang, "hw", self._selected_hw_mode, meta["label"])
            self._set_message(self._t("msg_hw_active", label=lbl))
        except Eva7Error as exc:
            self._set_message(f"Error: {exc}")

    def _on_hw_reset(self) -> None:
        self._stop_live_worker()
        if not self.connected:
            return
        try:
            with self._hw_lock:
                self.kb.factory_reset()
            self._set_message(self._t("msg_reset_ok"))
        except Eva7Error as exc:
            self._set_message(f"Error: {exc}")

    # --- Autostart / systemd integration ---

    def _refresh_autostart_buttons(self) -> None:
        enabled = is_service_enabled()
        active = is_service_active()
        self.autostart_off_btn.setEnabled(enabled or active)
        if active:
            self.autostart_btn.setText(self._t("btn_autostart_active"))
        elif enabled:
            self.autostart_btn.setText(self._t("btn_autostart_saved"))
        else:
            self.autostart_btn.setText(self._t("btn_autostart"))

    def _build_current_autostart_config(self) -> Dict[str, object]:
        page = self.stack.currentIndex()
        if self._active_kind == "reactive" or page == 2:
            cfg: Dict[str, object] = {
                "kind": "reactive",
                "mode": self._selected_reactive_mode,
                "speed": round(self.reactive_speed.value() / 10.0, 2),
                "bg_level": round(self.reactive_bg.value() / 100.0, 3),
                "brightness": self.brightness,
                "fps": 30,
            }
            if self._selected_reactive_pal == "__custom__":
                cfg["colors"] = [
                    rgb_to_hex(self.reactive_c1.rgb),
                    rgb_to_hex(self.reactive_c2.rgb),
                    rgb_to_hex(self.reactive_c3.rgb),
                ]
            else:
                cfg["palette"] = self._selected_reactive_pal
            return cfg

        if self._active_kind == "audio" or page == 3:
            cfg = {
                "kind": "audio",
                "mode": self._selected_audio_mode,
                "source": self._selected_audio_src,
                "sensitivity": round(self.audio_sens.value() / 10.0, 2),
                "brightness": self.brightness,
                "fps": 30,
            }
            if self._selected_audio_pal == "__custom__":
                cfg["colors"] = [rgb_to_hex(self.audio_c1.rgb), rgb_to_hex(self.audio_c2.rgb), rgb_to_hex(self.audio_c3.rgb)]
            else:
                cfg["palette"] = self._selected_audio_pal
            return cfg

        if self._active_kind == "ambilight" or page == 4:
            return {
                "kind": "ambilight",
                "mode": self._selected_ambi_mode,
                "saturation": round(self.ambi_sat.value() / 10.0, 2),
                "smoothing": round(self.ambi_smooth.value() / 100.0, 2),
                "brightness": self.brightness,
                "fps": 24,
            }

        if self._active_kind == "anim" or page == 1:
            cfg = {
                "kind": "animate",
                "effect": self._selected_anim,
                "speed": round(self.anim_speed.value() / 10.0, 2),
                "brightness": self.brightness,
                "fps": 28,
            }
            if self._selected_anim_pal == "__custom__":
                cfg["colors"] = [rgb_to_hex(self.anim_c1.rgb), rgb_to_hex(self.anim_c2.rgb), rgb_to_hex(self.anim_c3.rgb)]
            else:
                cfg["palette"] = self._selected_anim_pal
            return cfg

        if self._active_kind == "hw" or page == 6:
            return {
                "kind": "hw",
                "mode": self._selected_hw_mode,
                "color": rgb_to_hex(self.hw_color.rgb),
                "speed": self.hw_speed.value(),
                "direction": self._selected_hw_dir,
                "colorful": self.hw_colorful.isChecked(),
                "brightness": self.brightness,
            }

        if page == 5 or self._last_static_meta.get("kind") == "painter":
            return {
                "kind": "painter",
                "keys": {str(k): list(v) for k, v in self.painter_frame.items()},
                "brightness": self.brightness,
            }

        cfg = dict(self._last_static_meta)
        cfg["brightness"] = self.brightness
        return cfg

    def _on_autostart_enable(self) -> None:
        self._user_stopped = False
        cfg = self._build_current_autostart_config()
        self._stop_live_worker()
        with self._hw_lock:
            self.kb.close()
        try:
            enable_autostart(cfg)
            self._refresh_autostart_buttons()
            self._set_message(self._t("msg_svc_started", summary=format_autostart_summary(cfg)))
        except Exception as exc:
            self._set_message(f"Error: {exc}")
            self._try_connect()

    def _on_autostart_disable(self) -> None:
        self._user_stopped = True
        disable_autostart()
        self._refresh_autostart_buttons()
        self._try_connect()
        self._set_message(self._t("msg_svc_stopped"))

    def _restore_saved_state(self) -> None:
        self._refresh_chip_group(self._preset_cards, self._selected_preset)
        self._refresh_chip_group(self._anim_mode_chips, self._selected_anim)
        self._refresh_chip_group(self._anim_pal_chips, self._selected_anim_pal)
        self._refresh_chip_group(self._anim_speed_presets, self.anim_speed.value())
        self._refresh_chip_group(self._reactive_mode_chips, self._selected_reactive_mode)
        self._refresh_chip_group(self._reactive_pal_chips, self._selected_reactive_pal)
        self._refresh_chip_group(self._audio_mode_chips, self._selected_audio_mode)
        self._refresh_chip_group(self._audio_src_chips, self._selected_audio_src)
        self._refresh_chip_group(self._audio_pal_chips, self._selected_audio_pal)
        self._refresh_chip_group(self._ambi_mode_chips, self._selected_ambi_mode)
        self._refresh_chip_group(self._hw_mode_chips, self._selected_hw_mode)
        self._refresh_chip_group(self._hw_dir_chips, self._selected_hw_dir)
        self._refresh_chip_group(self._notify_style_chips, self._notify_style)

        cfg = load_autostart_config()
        if not cfg:
            return
        self._apply_config(cfg, activate=is_service_active(), force_theme=True)

    def _apply_config(self, cfg: Dict[str, object], activate: bool = True, force_theme: bool = False) -> None:
        self.brightness = max(0, min(255, int(cfg.get("brightness", 255))))
        self.bright_slider.blockSignals(True)
        self.bright_slider.setValue(self.brightness)
        self.bright_slider.blockSignals(False)
        self.bright_val_lbl.setText(self._fmt_pct(int(round(self.brightness * 100 / 255))))
        self.canvas.set_brightness(self.brightness)

        kind = cfg.get("kind")
        if kind == "animate":
            self._active_kind = "anim"
            eff = str(cfg.get("effect", "wave"))
            if eff in ANIMATIONS:
                self._selected_anim = eff
            if cfg.get("colors"):
                self._selected_anim_pal = "__custom__"
                for idx, btn in enumerate((self.anim_c1, self.anim_c2, self.anim_c3)):
                    if idx < len(cfg["colors"]):
                        try:
                            btn.set_rgb(parse_hex_color(cfg["colors"][idx]))
                        except ValueError:
                            pass
            elif cfg.get("palette") in PALETTES:
                self._selected_anim_pal = str(cfg["palette"])
            self.anim_speed.blockSignals(True)
            self.anim_speed.setValue(int(round(float(cfg.get("speed", 1.0)) * 10)))
            self.anim_speed.blockSignals(False)
            self._sync_anim_params()
            self._refresh_chip_group(self._anim_mode_chips, self._selected_anim)
            self._refresh_chip_group(self._anim_pal_chips, self._selected_anim_pal)
            self._apply_dynamic_theme(self._current_anim_palette(), force=force_theme)
            self._select_page(1)
            if activate:
                self._start_animation()
            else:
                self.current_frame = self._anim_engine.render(0.0)
                self.canvas.set_frame(self.current_frame)
        elif kind == "reactive":
            self._active_kind = "reactive"
            mode = str(cfg.get("mode", "ripple"))
            if mode in REACTIVE_MODES:
                self._selected_reactive_mode = mode
            if cfg.get("colors"):
                self._selected_reactive_pal = "__custom__"
                for idx, btn in enumerate((self.reactive_c1, self.reactive_c2, self.reactive_c3)):
                    if idx < len(cfg["colors"]):
                        try:
                            btn.set_rgb(parse_hex_color(cfg["colors"][idx]))
                        except ValueError:
                            pass
            elif cfg.get("palette") in PALETTES:
                self._selected_reactive_pal = str(cfg["palette"])
            self.reactive_speed.blockSignals(True)
            self.reactive_speed.setValue(int(round(float(cfg.get("speed", 1.0)) * 10)))
            self.reactive_speed.blockSignals(False)
            self.reactive_bg.blockSignals(True)
            self.reactive_bg.setValue(int(round(float(cfg.get("bg_level", 0.0)) * 100)))
            self.reactive_bg.blockSignals(False)
            self._sync_reactive_params()
            self._refresh_chip_group(self._reactive_mode_chips, self._selected_reactive_mode)
            self._refresh_chip_group(self._reactive_pal_chips, self._selected_reactive_pal)
            self._apply_dynamic_theme(self._current_reactive_palette(), force=force_theme)
            self._select_page(2)
            if activate:
                self._start_reactive(initial_led=64 if not force_theme else None)
        elif kind == "audio":
            self._active_kind = "audio"
            mode = str(cfg.get("mode", "spectrum"))
            if mode in AUDIO_MODES:
                self._selected_audio_mode = mode
            src = str(cfg.get("source", "system"))
            if src in AUDIO_SOURCES:
                self._selected_audio_src = src
            if cfg.get("colors"):
                self._selected_audio_pal = "__custom__"
                for idx, btn in enumerate((self.audio_c1, self.audio_c2, self.audio_c3)):
                    if idx < len(cfg["colors"]):
                        try:
                            btn.set_rgb(parse_hex_color(cfg["colors"][idx]))
                        except ValueError:
                            pass
            elif cfg.get("palette") in PALETTES:
                self._selected_audio_pal = str(cfg["palette"])
            self.audio_sens.blockSignals(True)
            self.audio_sens.setValue(int(round(float(cfg.get("sensitivity", 1.0)) * 10)))
            self.audio_sens.blockSignals(False)
            self._sync_audio_params()
            self._refresh_chip_group(self._audio_mode_chips, self._selected_audio_mode)
            self._refresh_chip_group(self._audio_src_chips, self._selected_audio_src)
            self._refresh_chip_group(self._audio_pal_chips, self._selected_audio_pal)
            self._apply_dynamic_theme(self._current_audio_palette(), force=force_theme)
            self._select_page(3)
            if activate:
                self._start_audio()
        elif kind == "ambilight":
            self._active_kind = "ambilight"
            mode = str(cfg.get("mode", "full-screen"))
            if mode in AMBILIGHT_MODES:
                self._selected_ambi_mode = mode
            self.ambi_sat.blockSignals(True)
            self.ambi_sat.setValue(int(round(float(cfg.get("saturation", 1.5)) * 10)))
            self.ambi_sat.blockSignals(False)
            self.ambi_smooth.blockSignals(True)
            self.ambi_smooth.setValue(int(round(float(cfg.get("smoothing", 0.45)) * 100)))
            self.ambi_smooth.blockSignals(False)
            self._sync_ambi_params()
            self._refresh_chip_group(self._ambi_mode_chips, self._selected_ambi_mode)
            self._select_page(4)
            if activate:
                self._start_ambilight(force_prompt=False)
        elif kind == "hw":
            self._active_kind = "hw"
            mode = str(cfg.get("mode", "rotating-storm"))
            if mode in HW_MODES:
                self._selected_hw_mode = mode
            try:
                self.hw_color.set_rgb(parse_hex_color(str(cfg.get("color", "#00d4ff"))))
            except ValueError:
                pass
            self.hw_speed.blockSignals(True)
            self.hw_speed.setValue(int(cfg.get("speed", 4)))
            self.hw_speed.blockSignals(False)
            self._selected_hw_dir = int(cfg.get("direction", 0))
            self.hw_colorful.blockSignals(True)
            self.hw_colorful.setChecked(bool(cfg.get("colorful", False)))
            self.hw_colorful.blockSignals(False)
            self._refresh_chip_group(self._hw_mode_chips, self._selected_hw_mode)
            self._refresh_chip_group(self._hw_dir_chips, self._selected_hw_dir)
            self._apply_dynamic_theme([self.hw_color.rgb], force=force_theme)
            self._select_page(6)
            if activate and not force_theme:
                self._apply_hw_mode()
            else:
                self._start_hw_preview()
        elif kind == "gradient":
            raw_cols = cfg.get("colors", ["#ff0080", "#7800ff", "#00f0ff"])
            parsed = []
            for c in raw_cols:
                try:
                    parsed.append(parse_hex_color(str(c)))
                except ValueError:
                    pass
            if len(parsed) >= 2:
                self.grad_c1.set_rgb(parsed[0])
                self.grad_c2.set_rgb(parsed[1])
                self.grad_use3.blockSignals(True)
                if len(parsed) >= 3:
                    self.grad_use3.setChecked(True)
                    self.grad_c3.set_rgb(parsed[2])
                else:
                    self.grad_use3.setChecked(False)
                self.grad_use3.blockSignals(False)
                self.grad_angle.blockSignals(True)
                self.grad_angle.setValue(int(round(float(cfg.get("angle", 25.0)))))
                self.grad_angle.blockSignals(False)
                self._select_page(0)
                if activate:
                    self._on_gradient_apply()
                else:
                    self._last_static_meta = dict(cfg)
                    self.current_frame = generate_gradient(parsed, angle_deg=float(cfg.get("angle", 25.0)))
                    self.canvas.set_frame(self.current_frame)
                    self._apply_dynamic_theme(parsed, force=force_theme)
        elif kind == "painter":
            raw_map = cfg.get("keys", {})
            if isinstance(raw_map, dict) and raw_map:
                self.painter_frame = {int(k): (int(v[0]), int(v[1]), int(v[2])) for k, v in raw_map.items()}
                self._last_static_meta = {"kind": "painter"}
                self._select_page(5)
                if activate:
                    self._send_static_frame(self.painter_frame, save=False)
                else:
                    self.current_frame = dict(self.painter_frame)
                    self.canvas.set_frame(self.painter_frame)
        elif kind == "preset":
            name = str(cfg.get("name", "cyberpunk"))
            if name in STATIC_PRESETS:
                self._selected_preset = name
                self._last_static_meta = {"kind": "preset", "name": name}
                self._refresh_chip_group(self._preset_cards, name)
                self._select_page(0)
                self._apply_dynamic_theme(_preset_preview_colors(name), force=force_theme)
                frame = STATIC_PRESETS[name]["fn"]()
                if activate and not force_theme:
                    self._send_static_frame(frame, save=False)
                else:
                    self.current_frame = frame
                    self.canvas.set_frame(self.current_frame)

    def closeEvent(self, event) -> None:
        if (
            not self._force_quit
            and self._minimize_to_tray
            and self._tray_icon is not None
            and self._tray_icon.isVisible()
        ):
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self._suppress_notify_until = time.monotonic() + 2.0
                self._tray_icon.showMessage(
                    self._t("tray_minimized_title"),
                    self._t("tray_minimized_body"),
                    QSystemTrayIcon.MessageIcon.NoIcon,
                    3000,
                )
            return

        was_live = (
            self._active_kind in ("anim", "reactive", "audio", "ambilight")
            and self._anim_thread is not None
            and self._anim_thread.is_alive()
        )
        autostart_on = is_service_enabled()

        self._stop_live_worker()
        if hasattr(self, "_notif_watcher"):
            self._notif_watcher.stop()
        if self._tray_icon is not None:
            self._tray_icon.hide()
        with self._hw_lock:
            self.kb.close()

        if not self._user_stopped and (was_live or (autostart_on and not is_service_active())):
            try:
                start_service(self._build_current_autostart_config())
            except Exception:
                pass

        super().closeEvent(event)


def run_gui(start_minimized: bool = False) -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("GamePower EVA 7 RGB Studio")
    win = Eva7MaterialWindow()
    if win._tray_icon is not None:
        app.setQuitOnLastWindowClosed(False)
    if start_minimized and win._tray_icon is not None:
        win.hide()
    else:
        win.show()
    app.exec()
