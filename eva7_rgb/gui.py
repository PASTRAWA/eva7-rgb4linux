"""Sleek dark-mode GTK3 visual RGB controller for GamePower EVA 7."""

import json
import os
import threading
import time
from typing import Dict, List, Optional, Tuple

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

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
from .protocol import (
    HW_MODES,
    Eva7Error,
    Eva7Keyboard,
    RGB,
    discover_nodes,
)
from .service import (
    disable_autostart,
    enable_autostart,
    format_autostart_summary,
    is_service_active,
    is_service_enabled,
    load_autostart_config,
    reload_service,
    start_service,
    stop_service_if_running,
)

CONFIG_DIR = os.path.expanduser("~/.config/eva7-rgb")
CUSTOM_MAP_PATH = os.path.join(CONFIG_DIR, "custom_keys.json")

DARK_CSS = b"""
window, notebook, stack, box, grid {
    background-color: #14161e;
    color: #e6e9f2;
}
headerbar {
    background-color: #10121a;
    border-bottom: 1px solid #262a38;
}
notebook > header {
    background-color: #10121a;
    border-bottom: 1px solid #262a38;
}
notebook > header tab {
    padding: 8px 16px;
    color: #9aa3b8;
    border-radius: 6px 6px 0 0;
}
notebook > header tab:checked {
    color: #ffffff;
    background-color: #1c2030;
    border-bottom: 2px solid #00d4ff;
}
button {
    background-image: none;
    background-color: #202436;
    color: #e6e9f2;
    border: 1px solid #303750;
    border-radius: 6px;
    padding: 6px 12px;
}
button:hover {
    background-color: #2a3048;
    border-color: #00d4ff;
}
button.suggested-action {
    background-color: #0088cc;
    border-color: #00b4ff;
    color: #ffffff;
    font-weight: bold;
}
button.suggested-action:hover {
    background-color: #009ee6;
}
button.destructive-action {
    background-color: #a82438;
    border-color: #d6364f;
    color: #ffffff;
}
.status-ok {
    color: #38e898;
    font-weight: bold;
}
.status-warn {
    color: #ffb84d;
    font-weight: bold;
}
.card {
    background-color: #1a1d29;
    border: 1px solid #282d40;
    border-radius: 10px;
    padding: 12px;
}
"""


def _rgb_to_rgba(color: RGB) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    rgba.red = color[0] / 255.0
    rgba.green = color[1] / 255.0
    rgba.blue = color[2] / 255.0
    rgba.alpha = 1.0
    return rgba


def _rgba_to_rgb(rgba: Gdk.RGBA) -> RGB:
    return (
        max(0, min(255, int(round(rgba.red * 255)))),
        max(0, min(255, int(round(rgba.green * 255)))),
        max(0, min(255, int(round(rgba.blue * 255)))),
    )


class KeyboardCanvas(Gtk.DrawingArea):
    """Interactive Cairo 88-key keyboard visualizer & per-key click/drag painter."""

    CANVAS_W = 606.0
    CANVAS_H = 252.0

    def __init__(self, on_key_paint):
        super().__init__()
        self.on_key_paint = on_key_paint
        self.key_colors: Dict[int, RGB] = STATIC_PRESETS["cyberpunk"]["fn"]()
        self.paint_enabled = False
        self._dragging = False
        self.set_size_request(760, 290)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_press)
        self.connect("button-release-event", self._on_release)
        self.connect("motion-notify-event", self._on_motion)

    def set_frame(self, colors: Dict[int, RGB]) -> None:
        self.key_colors = dict(colors)
        self.queue_draw()

    def _transform(self):
        alloc = self.get_allocation()
        scale = min((alloc.width - 24) / self.CANVAS_W, (alloc.height - 20) / self.CANVAS_H)
        ox = (alloc.width - self.CANVAS_W * scale) / 2.0
        oy = (alloc.height - self.CANVAS_H * scale) / 2.0
        return scale, ox, oy

    def _hit_test(self, px: float, py: float) -> Optional[int]:
        scale, ox, oy = self._transform()
        kx = (px - ox) / scale
        ky = (py - oy) / scale + 28.0
        for k in KEYS:
            if k.x <= kx <= k.x + k.w and k.y <= ky <= k.y + k.h:
                return k.led
        return None

    def _on_press(self, _w, ev):
        if ev.button == 1 and self.paint_enabled:
            self._dragging = True
            led = self._hit_test(ev.x, ev.y)
            if led is not None:
                self.on_key_paint(led)

    def _on_release(self, _w, _ev):
        self._dragging = False

    def _on_motion(self, _w, ev):
        if self._dragging and self.paint_enabled:
            led = self._hit_test(ev.x, ev.y)
            if led is not None:
                self.on_key_paint(led)

    def _rounded_rect(self, cr, x, y, w, h, r):
        import math
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _on_draw(self, _widget, cr):
        alloc = self.get_allocation()
        cr.set_source_rgb(0.08, 0.09, 0.12)
        cr.paint()

        scale, ox, oy = self._transform()
        cr.save()
        cr.translate(ox, oy)
        cr.scale(scale, scale)

        # Keyboard chassis
        self._rounded_rect(cr, 0, 0, self.CANVAS_W, self.CANVAS_H, 12)
        cr.set_source_rgb(0.11, 0.125, 0.175)
        cr.fill_preserve()
        cr.set_source_rgb(0.22, 0.25, 0.34)
        cr.set_line_width(1.5)
        cr.stroke()

        # Draw each keycap with LED backlight glow
        cr.select_font_face("Sans", 0, 1)
        for k in KEYS:
            r, g, b = self.key_colors.get(k.led, (30, 34, 46))
            ky = k.y - 28.0
            # Outer LED halo
            self._rounded_rect(cr, k.x - 1.5, ky - 1.5, k.w + 3, k.h + 3, 5)
            cr.set_source_rgba(r / 255.0, g / 255.0, b / 255.0, 0.42)
            cr.fill()

            # Keycap body tinted by RGB
            self._rounded_rect(cr, k.x, ky, k.w, k.h, 4)
            cr.set_source_rgb(
                0.10 + 0.65 * (r / 255.0),
                0.11 + 0.65 * (g / 255.0),
                0.15 + 0.65 * (b / 255.0),
            )
            cr.fill_preserve()
            cr.set_source_rgba(r / 255.0, g / 255.0, b / 255.0, 0.95)
            cr.set_line_width(1.1)
            cr.stroke()

            # Label with contrast-aware text color
            luma = 0.299 * r + 0.587 * g + 0.114 * b
            if luma > 165:
                cr.set_source_rgb(0.06, 0.07, 0.10)
            else:
                cr.set_source_rgb(0.95, 0.96, 0.99)
            font_sz = 7.5 if len(k.name) > 3 else 9.0
            cr.set_font_size(font_sz)
            ext = cr.text_extents(k.name)
            tx = k.x + (k.w - ext.width) / 2.0 - ext.x_bearing
            ty = ky + (k.h - ext.height) / 2.0 - ext.y_bearing
            cr.move_to(tx, ty)
            cr.show_text(k.name)

        cr.restore()
        return False


class Eva7Window(Gtk.Window):
    def __init__(self):
        super().__init__(title="GamePower EVA 7 — Linux Custom RGB Sürücüsü")
        self.set_default_size(920, 680)
        self.set_border_width(10)

        self.kb = Eva7Keyboard()
        self.connected = False
        self.brightness = 255
        self._active_kind = "static"  # "static" | "anim" | "hw"
        self._user_stopped = False
        self._last_static_meta: Dict[str, object] = {"kind": "preset", "name": "cyberpunk"}
        self._syncing_brightness = False
        self._brightness_scales: List[Gtk.Scale] = []
        self.current_frame: Dict[int, RGB] = STATIC_PRESETS["cyberpunk"]["fn"]()
        self.painter_frame: Dict[int, RGB] = self._load_custom_map()

        self._anim_stop = threading.Event()
        self._anim_thread: Optional[threading.Thread] = None
        self._anim_engine = AnimationEngine("wave", PALETTES["cyberpunk"], speed=1.0)
        self._anim_lock = threading.Lock()
        self._audio_engine = AudioVisualizerEngine("spectrum", PALETTES["cyberpunk"], sensitivity=1.0)
        self._audio_lock = threading.Lock()
        self._audio_capture: Optional[PipeWireAudioCapture] = None
        self._hw_lock = threading.Lock()

        self._apply_css()
        self._build_ui()
        self._restore_saved_state()
        self._try_connect()
        self.connect("destroy", self._on_destroy)

    def _apply_css(self):
        prov = Gtk.CssProvider()
        prov.load_from_data(DARK_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _load_custom_map(self) -> Dict[int, RGB]:
        try:
            with open(CUSTOM_MAP_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            return {int(k): tuple(v) for k, v in raw.items()}
        except Exception:
            return dict(STATIC_PRESETS["gamer-fps"]["fn"]())

    def _save_custom_map_local(self) -> None:
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(CUSTOM_MAP_PATH, "w", encoding="utf-8") as f:
                json.dump({str(k): list(v) for k, v in self.painter_frame.items()}, f)
        except OSError:
            pass

    def _build_ui(self):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(root)

        # Top bar: connection status + global brightness + reconnect
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.status_lbl = Gtk.Label(label="Klavye aranıyor...")
        self.status_lbl.set_xalign(0)
        top.pack_start(self.status_lbl, True, True, 0)

        top.pack_start(Gtk.Label(label="Parlaklık:"), False, False, 0)
        self.bright_scale = self._make_brightness_scale(150)
        top.pack_start(self.bright_scale, False, False, 0)

        reconn_btn = Gtk.Button(label="Yeniden Bağlan")
        reconn_btn.connect("clicked", lambda _b: self._try_connect())
        top.pack_start(reconn_btn, False, False, 0)
        root.pack_start(top, False, False, 0)

        # Live interactive 88-key canvas
        self.canvas = KeyboardCanvas(self._on_canvas_paint)
        self.canvas.set_frame(self.current_frame)
        root.pack_start(self.canvas, False, False, 0)

        # Notebook tabs
        self.notebook = Gtk.Notebook()
        self.notebook.connect("switch-page", self._on_tab_switch)
        self.notebook.append_page(self._build_presets_tab(), Gtk.Label(label="Renk Kombinasyonları"))
        self.notebook.append_page(self._build_anim_tab(), Gtk.Label(label="Canlı Animasyonlar"))
        self.notebook.append_page(self._build_painter_tab(), Gtk.Label(label="Tuş Bazlı Boyama"))
        self.notebook.append_page(self._build_hw_tab(), Gtk.Label(label="Donanım Modları"))
        self.notebook.append_page(self._build_audio_tab(), Gtk.Label(label="Müzik / Ses (PipeWire)"))
        root.pack_start(self.notebook, True, True, 0)

        # Bottom bar: message + systemd autostart controls
        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.msg_lbl = Gtk.Label(label="Hazır. Bir renk kombinasyonu veya canlı animasyon seçin.")
        self.msg_lbl.set_xalign(0)
        self.msg_lbl.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        bottom.pack_start(self.msg_lbl, True, True, 0)

        self.autostart_btn = Gtk.Button(label="Açılışta Otomatik Başlat (systemd)")
        self.autostart_btn.set_tooltip_text("Aktif efekt/kombinasyonu kaydeder ve PC açılışında otomatik çalıştırır")
        self.autostart_btn.connect("clicked", self._on_autostart_enable)
        bottom.pack_start(self.autostart_btn, False, False, 0)

        self.autostart_off_btn = Gtk.Button(label="Servisi Kapat")
        self.autostart_off_btn.connect("clicked", self._on_autostart_disable)
        bottom.pack_start(self.autostart_off_btn, False, False, 0)

        root.pack_start(bottom, False, False, 0)
        self._refresh_autostart_buttons()

    def _build_presets_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(10)

        # Preset grid inside scrolled window
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(150)

        flow = Gtk.FlowBox()
        flow.set_valign(Gtk.Align.START)
        flow.set_max_children_per_line(4)
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_row_spacing(6)
        flow.set_column_spacing(6)

        for key, meta in STATIC_PRESETS.items():
            btn = Gtk.Button(label=meta["label"].split(" (")[0])
            btn.set_tooltip_text(meta["label"])
            btn.connect("clicked", self._on_preset_clicked, key)
            flow.add(btn)

        sw.add(flow)
        box.pack_start(sw, True, True, 0)

        # Custom multi-color gradient builder
        gbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        gbox.get_style_context().add_class("card")
        gbox.pack_start(Gtk.Label(label="Özel Gradyan:"), False, False, 0)

        self.grad_c1 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((255, 0, 128)))
        self.grad_c2 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((120, 0, 255)))
        self.grad_c3 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((0, 240, 255)))
        self.grad_use3 = Gtk.CheckButton(label="3. Renk")
        self.grad_use3.set_active(True)
        for w in (self.grad_c1, self.grad_c2, self.grad_use3, self.grad_c3):
            gbox.pack_start(w, False, False, 0)

        gbox.pack_start(Gtk.Label(label="Açı:"), False, False, 0)
        self.grad_angle = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 180, 5)
        self.grad_angle.set_value(25)
        self.grad_angle.set_size_request(110, -1)
        gbox.pack_start(self.grad_angle, False, False, 0)

        apply_g = Gtk.Button(label="Gradyanı Uygula")
        apply_g.connect("clicked", self._on_gradient_apply)
        gbox.pack_start(apply_g, False, False, 0)

        save_btn = Gtk.Button(label="Kalıcı Kaydet (Flash)")
        save_btn.get_style_context().add_class("suggested-action")
        save_btn.connect("clicked", self._on_save_current_flash)
        gbox.pack_end(save_btn, False, False, 0)

        box.pack_start(gbox, False, False, 0)
        return box

    def _build_anim_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(12)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        box.pack_start(grid, False, False, 0)

        grid.attach(Gtk.Label(label="Efekt:", xalign=0), 0, 0, 1, 1)
        self.anim_combo = Gtk.ComboBoxText()
        for key, meta in ANIMATIONS.items():
            self.anim_combo.append(key, meta["label"])
        self.anim_combo.set_active_id("wave")
        self.anim_combo.connect("changed", self._sync_anim_params)
        grid.attach(self.anim_combo, 1, 0, 2, 1)

        grid.attach(Gtk.Label(label="Renk Paleti:", xalign=0), 0, 1, 1, 1)
        self.pal_combo = Gtk.ComboBoxText()
        self.pal_combo.append("__custom__", "Özel Seçtiğim Renkler (Aşağıdaki 3 Renk)")
        for name in PALETTES:
            self.pal_combo.append(name, name.capitalize())
        self.pal_combo.set_active_id("cyberpunk")
        self.pal_combo.connect("changed", self._sync_anim_params)
        grid.attach(self.pal_combo, 1, 1, 2, 1)

        grid.attach(Gtk.Label(label="Özel Palet Renkleri:", xalign=0), 0, 2, 1, 1)
        cbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.anim_c1 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((255, 0, 100)))
        self.anim_c2 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((0, 255, 220)))
        self.anim_c3 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((255, 210, 0)))
        for cb in (self.anim_c1, self.anim_c2, self.anim_c3):
            cb.connect("color-set", self._on_custom_anim_color)
            cbox.pack_start(cb, False, False, 0)
        grid.attach(cbox, 1, 2, 2, 1)

        grid.attach(Gtk.Label(label="Hız:", xalign=0), 0, 3, 1, 1)
        self.anim_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.2, 3.0, 0.1)
        self.anim_speed.set_value(1.0)
        self.anim_speed.set_hexpand(True)
        self.anim_speed.connect("value-changed", self._sync_anim_params)
        grid.attach(self.anim_speed, 1, 3, 2, 1)

        grid.attach(Gtk.Label(label="Parlaklık:", xalign=0), 0, 4, 1, 1)
        self.anim_bright = self._make_brightness_scale()
        self.anim_bright.set_hexpand(True)
        grid.attach(self.anim_bright, 1, 4, 2, 1)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.start_anim_btn = Gtk.Button(label="Canlı Animasyonu Başlat")
        self.start_anim_btn.get_style_context().add_class("suggested-action")
        self.start_anim_btn.connect("clicked", lambda _b: self._start_animation())
        btn_row.pack_start(self.start_anim_btn, False, False, 0)

        self.stop_anim_btn = Gtk.Button(label="Durdur")
        self.stop_anim_btn.connect("clicked", self._on_stop_anim_clicked)
        btn_row.pack_start(self.stop_anim_btn, False, False, 0)
        box.pack_start(btn_row, False, False, 0)

        return box

    def _build_painter_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(10)

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row1.pack_start(Gtk.Label(label="Fırça Rengi (üstteki tuşlara tıklayıp/sürükleyip boyayın):"), False, False, 0)
        self.brush_btn = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((0, 240, 255)))
        row1.pack_start(self.brush_btn, False, False, 0)

        fill_all = Gtk.Button(label="Tümünü Boya")
        fill_all.connect("clicked", self._on_paint_all)
        row1.pack_start(fill_all, False, False, 0)

        clear_btn = Gtk.Button(label="Sıfırla (Siyah)")
        clear_btn.connect("clicked", self._on_paint_clear)
        row1.pack_start(clear_btn, False, False, 0)
        box.pack_start(row1, False, False, 0)

        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row2.pack_start(Gtk.Label(label="Hızlı Bölgeler:"), False, False, 0)
        for z_key, z_lbl in [
            ("wasd", "WASD"),
            ("qwer", "QWER"),
            ("arrows", "Oklar"),
            ("fkeys", "F1-F12"),
            ("numbers", "1-0"),
            ("modifiers", "Modifiers"),
            ("space", "Space"),
            ("esc", "Esc"),
        ]:
            b = Gtk.Button(label=z_lbl)
            b.connect("clicked", self._on_paint_zone, z_key)
            row2.pack_start(b, False, False, 0)
        box.pack_start(row2, False, False, 0)

        row3 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        live_btn = Gtk.Button(label="Canlı Göster (MI_03)")
        live_btn.connect("clicked", lambda _b: self._send_static_frame(self.painter_frame, save=False))
        row3.pack_start(live_btn, False, False, 0)

        flash_btn = Gtk.Button(label="Klavye Hafızasına Kaydet (Kalıcı Mod 11)")
        flash_btn.get_style_context().add_class("suggested-action")
        flash_btn.connect("clicked", lambda _b: self._send_static_frame(self.painter_frame, save=True))
        row3.pack_start(flash_btn, False, False, 0)
        box.pack_start(row3, False, False, 0)

        return box

    def _build_hw_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(12)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        box.pack_start(grid, False, False, 0)

        grid.attach(Gtk.Label(label="Donanım Modu:", xalign=0), 0, 0, 1, 1)
        self.hw_combo = Gtk.ComboBoxText()
        for key, meta in HW_MODES.items():
            self.hw_combo.append(key, meta["label"])
        self.hw_combo.set_active_id("rotating-storm")
        grid.attach(self.hw_combo, 1, 0, 2, 1)

        grid.attach(Gtk.Label(label="Renk:", xalign=0), 0, 1, 1, 1)
        self.hw_color = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((0, 212, 255)))
        grid.attach(self.hw_color, 1, 1, 1, 1)

        self.hw_colorful = Gtk.CheckButton(label="Çok Renkli (Colorful)")
        grid.attach(self.hw_colorful, 2, 1, 1, 1)

        grid.attach(Gtk.Label(label="Hız (0-5):", xalign=0), 0, 2, 1, 1)
        self.hw_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 5, 1)
        self.hw_speed.set_value(4)
        self.hw_speed.set_hexpand(True)
        grid.attach(self.hw_speed, 1, 2, 2, 1)

        grid.attach(Gtk.Label(label="Parlaklık:", xalign=0), 0, 3, 1, 1)
        self.hw_bright = self._make_brightness_scale()
        self.hw_bright.set_hexpand(True)
        grid.attach(self.hw_bright, 1, 3, 2, 1)

        grid.attach(Gtk.Label(label="Yön (0-3):", xalign=0), 0, 4, 1, 1)
        self.hw_dir = Gtk.ComboBoxText()
        for idx, lbl in enumerate(["0 (Sağ / Varsayılan)", "1 (Sol)", "2 (Yukarı)", "3 (Aşağı)"]):
            self.hw_dir.append(str(idx), lbl)
        self.hw_dir.set_active(0)
        grid.attach(self.hw_dir, 1, 4, 2, 1)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        apply_hw = Gtk.Button(label="Donanım Modunu Uygula")
        apply_hw.get_style_context().add_class("suggested-action")
        apply_hw.connect("clicked", self._on_hw_apply)
        row.pack_start(apply_hw, False, False, 0)

        reset_hw = Gtk.Button(label="Fabrika Ayarlarına Sıfırla")
        reset_hw.get_style_context().add_class("destructive-action")
        reset_hw.connect("clicked", self._on_hw_reset)
        row.pack_end(reset_hw, False, False, 0)
        box.pack_start(row, False, False, 0)

        return box

    def _build_audio_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(12)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        box.pack_start(grid, False, False, 0)

        grid.attach(Gtk.Label(label="Görselleştirme:", xalign=0), 0, 0, 1, 1)
        self.audio_mode_combo = Gtk.ComboBoxText()
        for key, meta in AUDIO_MODES.items():
            self.audio_mode_combo.append(key, meta["label"])
        self.audio_mode_combo.set_active_id("spectrum")
        self.audio_mode_combo.connect("changed", self._sync_audio_params)
        grid.attach(self.audio_mode_combo, 1, 0, 2, 1)

        grid.attach(Gtk.Label(label="Ses Kaynağı:", xalign=0), 0, 1, 1, 1)
        self.audio_src_combo = Gtk.ComboBoxText()
        for key, meta in AUDIO_SOURCES.items():
            self.audio_src_combo.append(key, meta["label"])
        self.audio_src_combo.set_active_id("system")
        self.audio_src_combo.connect("changed", self._on_audio_source_changed)
        grid.attach(self.audio_src_combo, 1, 1, 2, 1)

        grid.attach(Gtk.Label(label="Renk Paleti:", xalign=0), 0, 2, 1, 1)
        self.audio_pal_combo = Gtk.ComboBoxText()
        self.audio_pal_combo.append("__custom__", "Özel Seçtiğim Renkler (Aşağıdaki 3 Renk)")
        for name in PALETTES:
            self.audio_pal_combo.append(name, name.capitalize())
        self.audio_pal_combo.set_active_id("cyberpunk")
        self.audio_pal_combo.connect("changed", self._sync_audio_params)
        grid.attach(self.audio_pal_combo, 1, 2, 2, 1)

        grid.attach(Gtk.Label(label="Özel Renkler:", xalign=0), 0, 3, 1, 1)
        cbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.audio_c1 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((0, 255, 140)))
        self.audio_c2 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((0, 180, 255)))
        self.audio_c3 = Gtk.ColorButton.new_with_rgba(_rgb_to_rgba((255, 0, 140)))
        for cb in (self.audio_c1, self.audio_c2, self.audio_c3):
            cb.connect("color-set", self._on_custom_audio_color)
            cbox.pack_start(cb, False, False, 0)
        grid.attach(cbox, 1, 3, 2, 1)

        grid.attach(Gtk.Label(label="Hassasiyet:", xalign=0), 0, 4, 1, 1)
        self.audio_sens = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.3, 3.0, 0.1)
        self.audio_sens.set_value(1.0)
        self.audio_sens.set_hexpand(True)
        self.audio_sens.connect("value-changed", self._sync_audio_params)
        grid.attach(self.audio_sens, 1, 4, 2, 1)

        grid.attach(Gtk.Label(label="Parlaklık:", xalign=0), 0, 5, 1, 1)
        self.audio_bright = self._make_brightness_scale()
        self.audio_bright.set_hexpand(True)
        grid.attach(self.audio_bright, 1, 5, 2, 1)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.start_audio_btn = Gtk.Button(label="Müzik / Ses Modunu Başlat")
        self.start_audio_btn.get_style_context().add_class("suggested-action")
        self.start_audio_btn.connect("clicked", lambda _b: self._start_audio())
        btn_row.pack_start(self.start_audio_btn, False, False, 0)

        self.stop_audio_btn = Gtk.Button(label="Durdur")
        self.stop_audio_btn.connect("clicked", self._on_stop_anim_clicked)
        btn_row.pack_start(self.stop_audio_btn, False, False, 0)
        box.pack_start(btn_row, False, False, 0)

        return box

    # --- Device management ---

    def _try_connect(self):
        self._stop_animation()
        with self._hw_lock:
            self.kb.close()
            self.kb = Eva7Keyboard()
            try:
                self.kb.open()
                self.connected = True
                self.status_lbl.set_text(
                    f"Bağlı: EVA 7 ({self.kb.nodes.mi02} / {self.kb.nodes.mi03 or 'MI_03 yok'})"
                )
                self.status_lbl.get_style_context().remove_class("status-warn")
                self.status_lbl.get_style_context().add_class("status-ok")
                self.msg_lbl.set_text("Klavye hazır! İstediğiniz renk kombinasyonunu seçebilirsiniz.")
            except Eva7Error as exc:
                self.connected = False
                nodes = discover_nodes()
                self.status_lbl.set_text(
                    f"Bağlı Değil (Önizleme Modu) — {nodes.mi02 or 'Cihaz bulunamadı'}"
                )
                self.status_lbl.get_style_context().remove_class("status-ok")
                self.status_lbl.get_style_context().add_class("status-warn")
                self.msg_lbl.set_text(str(exc).splitlines()[0])

    # --- Callbacks ---

    def _on_tab_switch(self, _nb, _page, page_num):
        self.canvas.paint_enabled = (page_num == 2)
        if page_num == 2:
            self._stop_animation()
            self.canvas.set_frame(self.painter_frame)

    def _make_brightness_scale(self, width: int = -1) -> Gtk.Scale:
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 255, 5)
        scale.set_value(self.brightness)
        if width > 0:
            scale.set_size_request(width, -1)
        scale.set_draw_value(True)
        scale.set_value_pos(Gtk.PositionType.RIGHT)
        scale.connect("format-value", lambda _s, val: f"%{int(round(val * 100 / 255))}")
        scale.connect("value-changed", self._on_brightness_changed)
        self._brightness_scales.append(scale)
        return scale

    def _on_brightness_changed(self, scale):
        if self._syncing_brightness:
            return
        self.brightness = int(scale.get_value())
        self._syncing_brightness = True
        try:
            for other in self._brightness_scales:
                if other is not scale:
                    other.set_value(self.brightness)
        finally:
            self._syncing_brightness = False

        if not self.connected:
            return

        if self._active_kind in ("anim", "audio"):
            if self._anim_thread and self._anim_thread.is_alive():
                # Running GUI worker thread reads self.brightness on every frame
                return
            if is_service_active():
                reload_service(self._build_current_autostart_config())
            return
        if self._active_kind == "hw":
            try:
                with self._hw_lock:
                    self.kb.set_hw_params(
                        color=_rgba_to_rgb(self.hw_color.get_rgba()),
                        brightness=self.brightness,
                        speed=int(self.hw_speed.get_value()),
                        direction=int(self.hw_dir.get_active_id() or "0"),
                        colorful=self.hw_colorful.get_active(),
                    )
            except Eva7Error:
                pass
            return

        self._send_static_frame(self.current_frame, save=False, quiet=True)

    def _send_static_frame(self, frame: Dict[int, RGB], save: bool = False, quiet: bool = False):
        self._stop_animation()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "hw" if save else "static"
        self.current_frame = dict(frame)
        self.canvas.set_frame(self.current_frame)
        if not self.connected:
            if not quiet:
                self.msg_lbl.set_text("Önizleme güncellendi (klavyeye yazmak için udev iznini kurun).")
            return
        try:
            with self._hw_lock:
                if save:
                    self.kb.save_per_key(self.current_frame, brightness=self.brightness, activate_custom_mode=True)
                else:
                    self.kb.stream_frame(self.current_frame, brightness=self.brightness)
            if not quiet:
                self.msg_lbl.set_text(
                    "Klavye dahili hafızasına kalıcı kaydedildi (Mod 11)!" if save else "Renk kombinasyonu uygulandı."
                )
        except Eva7Error as exc:
            self.msg_lbl.set_text(f"Gönderim hatası: {exc}")

    def _on_preset_clicked(self, _btn, preset_key: str):
        frame = STATIC_PRESETS[preset_key]["fn"]()
        self._last_static_meta = {"kind": "preset", "name": preset_key}
        self._send_static_frame(frame, save=False)
        self.msg_lbl.set_text(f"Kombinasyon uygulandı: {STATIC_PRESETS[preset_key]['label']}")

    def _on_gradient_apply(self, _btn):
        cols = [_rgba_to_rgb(self.grad_c1.get_rgba()), _rgba_to_rgb(self.grad_c2.get_rgba())]
        if self.grad_use3.get_active():
            cols.append(_rgba_to_rgb(self.grad_c3.get_rgba()))
        angle = self.grad_angle.get_value()
        self._last_static_meta = {
            "kind": "gradient",
            "colors": [rgb_to_hex(c) for c in cols],
            "angle": angle,
        }
        frame = generate_gradient(cols, angle_deg=angle)
        self._send_static_frame(frame, save=False)
        self.msg_lbl.set_text(f"Özel gradyan uygulandı ({', '.join(rgb_to_hex(c) for c in cols)})")

    def _on_save_current_flash(self, _btn):
        self._send_static_frame(self.current_frame, save=True)

    def _on_custom_anim_color(self, _btn):
        self.pal_combo.set_active_id("__custom__")
        self._sync_anim_params()

    def _sync_anim_params(self, *_args):
        eff = self.anim_combo.get_active_id() or "wave"
        pal_id = self.pal_combo.get_active_id() or "cyberpunk"
        if pal_id == "__custom__":
            pal = [
                _rgba_to_rgb(self.anim_c1.get_rgba()),
                _rgba_to_rgb(self.anim_c2.get_rgba()),
                _rgba_to_rgb(self.anim_c3.get_rgba()),
            ]
        else:
            pal = list(PALETTES.get(pal_id, PALETTES["cyberpunk"]))
        spd = self.anim_speed.get_value()
        with self._anim_lock:
            self._anim_engine.effect = eff
            self._anim_engine.palette = pal
            self._anim_engine.speed = spd
        if self._active_kind == "anim" and is_service_active() and not (self._anim_thread and self._anim_thread.is_alive()):
            reload_service(self._build_current_autostart_config())

    def _start_animation(self):
        self._stop_animation()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "anim"
        self._sync_anim_params()
        self._anim_stop.clear()

        def worker():
            t0 = time.monotonic()
            if self.connected:
                try:
                    with self._hw_lock:
                        self.kb.enter_streaming_mode()
                except Eva7Error as exc:
                    GLib.idle_add(self.msg_lbl.set_text, f"Streaming başlatılamadı: {exc}")
                    return

            while not self._anim_stop.is_set():
                tick = time.monotonic()
                with self._anim_lock:
                    frame = self._anim_engine.render(tick - t0)
                self.current_frame = frame
                GLib.idle_add(self.canvas.set_frame, frame)
                if self.connected:
                    try:
                        with self._hw_lock:
                            self.kb.stream_frame(frame, brightness=self.brightness)
                    except Eva7Error as exc:
                        GLib.idle_add(self.msg_lbl.set_text, f"Akış kesildi: {exc}")
                        break
                dt = time.monotonic() - tick
                if dt < 0.036:
                    self._anim_stop.wait(0.036 - dt)

        self._anim_thread = threading.Thread(target=worker, daemon=True)
        self._anim_thread.start()
        self.msg_lbl.set_text(f"Canlı animasyon çalışıyor: {ANIMATIONS[self._anim_engine.effect]['label']}")

    def _stop_animation(self):
        if self._anim_thread and self._anim_thread.is_alive():
            self._anim_stop.set()
            self._anim_thread.join(timeout=0.7)
        if self._audio_capture is not None:
            self._audio_capture.stop()
            self._audio_capture = None

    def _on_custom_audio_color(self, _btn):
        self.audio_pal_combo.set_active_id("__custom__")
        self._sync_audio_params()

    def _on_audio_source_changed(self, *_args):
        if self._active_kind == "audio" and self._anim_thread and self._anim_thread.is_alive():
            self._start_audio()
        elif self._active_kind == "audio" and is_service_active():
            reload_service(self._build_current_autostart_config())

    def _sync_audio_params(self, *_args):
        mode = self.audio_mode_combo.get_active_id() or "spectrum"
        pal_id = self.audio_pal_combo.get_active_id() or "cyberpunk"
        if pal_id == "__custom__":
            pal = [
                _rgba_to_rgb(self.audio_c1.get_rgba()),
                _rgba_to_rgb(self.audio_c2.get_rgba()),
                _rgba_to_rgb(self.audio_c3.get_rgba()),
            ]
        else:
            pal = list(PALETTES.get(pal_id, PALETTES["cyberpunk"]))
        sens = self.audio_sens.get_value()
        with self._audio_lock:
            self._audio_engine.mode = mode
            self._audio_engine.palette = pal
            self._audio_engine.sensitivity = sens
        if self._active_kind == "audio" and is_service_active() and not (self._anim_thread and self._anim_thread.is_alive()):
            reload_service(self._build_current_autostart_config())

    def _start_audio(self):
        self._stop_animation()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "audio"
        self._sync_audio_params()
        self._anim_stop.clear()

        src = self.audio_src_combo.get_active_id() or "system"
        cap = PipeWireAudioCapture(source=src)
        try:
            cap.start()
        except AudioCaptureError as exc:
            self.msg_lbl.set_text(f"Ses hatası: {exc}")
            return
        self._audio_capture = cap

        def worker():
            t0 = time.monotonic()
            if self.connected:
                try:
                    with self._hw_lock:
                        self.kb.enter_streaming_mode()
                except Eva7Error as exc:
                    GLib.idle_add(self.msg_lbl.set_text, f"Streaming başlatılamadı: {exc}")
                    cap.stop()
                    return

            try:
                while not self._anim_stop.is_set():
                    if cap.error:
                        GLib.idle_add(self.msg_lbl.set_text, f"PipeWire hatası: {cap.error}")
                        break
                    tick = time.monotonic()
                    samples = cap.get_samples()
                    with self._audio_lock:
                        frame = self._audio_engine.render(samples, tick - t0)
                    self.current_frame = frame
                    GLib.idle_add(self.canvas.set_frame, frame)
                    if self.connected:
                        try:
                            with self._hw_lock:
                                self.kb.stream_frame(frame, brightness=self.brightness)
                        except Eva7Error as exc:
                            GLib.idle_add(self.msg_lbl.set_text, f"Akış kesildi: {exc}")
                            break
                    dt = time.monotonic() - tick
                    if dt < 0.033:
                        self._anim_stop.wait(0.033 - dt)
            finally:
                cap.stop()

        self._anim_thread = threading.Thread(target=worker, daemon=True)
        self._anim_thread.start()
        self.msg_lbl.set_text(
            f"PipeWire ses modu aktif: {AUDIO_MODES[self._audio_engine.mode]['label']} ({AUDIO_SOURCES[src]['label']})"
        )

    def _on_stop_anim_clicked(self, _btn):
        self._stop_animation()
        self._user_stopped = True
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "static"
        self.msg_lbl.set_text("Animasyon durduruldu.")

    def _on_canvas_paint(self, led: int):
        col = _rgba_to_rgb(self.brush_btn.get_rgba())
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

    def _on_paint_all(self, _btn):
        col = _rgba_to_rgb(self.brush_btn.get_rgba())
        self.painter_frame = {k.led: col for k in KEYS}
        self._last_static_meta = {"kind": "painter"}
        self._save_custom_map_local()
        self._send_static_frame(self.painter_frame, save=False)

    def _on_paint_clear(self, _btn):
        self.painter_frame = {k.led: (0, 0, 0) for k in KEYS}
        self._last_static_meta = {"kind": "painter"}
        self._save_custom_map_local()
        self._send_static_frame(self.painter_frame, save=False)

    def _on_paint_zone(self, _btn, zone_key: str):
        col = _rgba_to_rgb(self.brush_btn.get_rgba())
        for led in ZONES.get(zone_key, set()):
            self.painter_frame[led] = col
        self._last_static_meta = {"kind": "painter"}
        self._save_custom_map_local()
        self._send_static_frame(self.painter_frame, save=False)

    def _on_hw_apply(self, _btn):
        self._stop_animation()
        self._user_stopped = False
        if stop_service_if_running():
            self._refresh_autostart_buttons()
        self._active_kind = "hw"
        key = self.hw_combo.get_active_id() or "rotating-storm"
        mode_id = HW_MODES[key]["id"]
        color = _rgba_to_rgb(self.hw_color.get_rgba())
        speed = int(self.hw_speed.get_value())
        direction = int(self.hw_dir.get_active_id() or "0")
        colorful = self.hw_colorful.get_active()
        if not self.connected:
            self.msg_lbl.set_text("Donanım modu için klavyeye bağlanmanız gerekiyor.")
            return
        try:
            with self._hw_lock:
                self.kb.set_hw_mode(
                    mode_id=mode_id,
                    color=color,
                    brightness=self.brightness,
                    speed=speed,
                    direction=direction,
                    colorful=colorful,
                )
            self.msg_lbl.set_text(f"Donanım modu uygulandı: {HW_MODES[key]['label']}")
        except Eva7Error as exc:
            self.msg_lbl.set_text(f"Hata: {exc}")

    def _on_hw_reset(self, _btn):
        self._stop_animation()
        if not self.connected:
            return
        try:
            with self._hw_lock:
                self.kb.factory_reset()
            self.msg_lbl.set_text("Klavye fabrika ayarlarına sıfırlandı.")
        except Eva7Error as exc:
            self.msg_lbl.set_text(f"Sıfırlama hatası: {exc}")

    def _refresh_autostart_buttons(self):
        enabled = is_service_enabled()
        active = is_service_active()
        self.autostart_off_btn.set_sensitive(enabled or active)
        if active:
            self.autostart_btn.set_label("Açılışta Başlat (Aktif ●)")
        elif enabled:
            self.autostart_btn.set_label("Açılışta Başlat (Kayıtlı)")
        else:
            self.autostart_btn.set_label("Açılışta Otomatik Başlat (systemd)")

    def _build_current_autostart_config(self) -> Dict[str, object]:
        page = self.notebook.get_current_page()
        if self._active_kind == "audio" or page == 4:
            pal_id = self.audio_pal_combo.get_active_id() or "cyberpunk"
            cfg: Dict[str, object] = {
                "kind": "audio",
                "mode": self.audio_mode_combo.get_active_id() or "spectrum",
                "source": self.audio_src_combo.get_active_id() or "system",
                "sensitivity": round(self.audio_sens.get_value(), 2),
                "brightness": self.brightness,
                "fps": 30,
            }
            if pal_id == "__custom__":
                cfg["colors"] = [
                    rgb_to_hex(_rgba_to_rgb(self.audio_c1.get_rgba())),
                    rgb_to_hex(_rgba_to_rgb(self.audio_c2.get_rgba())),
                    rgb_to_hex(_rgba_to_rgb(self.audio_c3.get_rgba())),
                ]
            else:
                cfg["palette"] = pal_id
            return cfg

        if self._active_kind == "anim" or page == 1:
            pal_id = self.pal_combo.get_active_id() or "cyberpunk"
            cfg: Dict[str, object] = {
                "kind": "animate",
                "effect": self.anim_combo.get_active_id() or "wave",
                "speed": round(self.anim_speed.get_value(), 2),
                "brightness": self.brightness,
                "fps": 28,
            }
            if pal_id == "__custom__":
                cfg["colors"] = [
                    rgb_to_hex(_rgba_to_rgb(self.anim_c1.get_rgba())),
                    rgb_to_hex(_rgba_to_rgb(self.anim_c2.get_rgba())),
                    rgb_to_hex(_rgba_to_rgb(self.anim_c3.get_rgba())),
                ]
            else:
                cfg["palette"] = pal_id
            return cfg

        if self._active_kind == "hw" or page == 3:
            return {
                "kind": "hw",
                "mode": self.hw_combo.get_active_id() or "rotating-storm",
                "color": rgb_to_hex(_rgba_to_rgb(self.hw_color.get_rgba())),
                "speed": int(self.hw_speed.get_value()),
                "direction": int(self.hw_dir.get_active_id() or "0"),
                "colorful": self.hw_colorful.get_active(),
                "brightness": self.brightness,
            }

        if page == 2 or self._last_static_meta.get("kind") == "painter":
            return {
                "kind": "painter",
                "keys": {str(k): list(v) for k, v in self.painter_frame.items()},
                "brightness": self.brightness,
            }

        cfg = dict(self._last_static_meta)
        cfg["brightness"] = self.brightness
        return cfg

    def _on_autostart_enable(self, _btn):
        self._user_stopped = False
        cfg = self._build_current_autostart_config()
        # Release our hidraw handles so the systemd daemon owns the device cleanly
        self._stop_animation()
        with self._hw_lock:
            self.kb.close()
        try:
            enable_autostart(cfg)
            self._refresh_autostart_buttons()
            self.msg_lbl.set_text(f"systemd servisi başlatıldı: {format_autostart_summary(cfg)}")
        except Exception as exc:
            self.msg_lbl.set_text(f"Servis hatası: {exc}")
            self._try_connect()

    def _on_autostart_disable(self, _btn):
        self._user_stopped = True
        disable_autostart()
        self._refresh_autostart_buttons()
        self._try_connect()
        self.msg_lbl.set_text("Otomatik başlatma servisi kapatıldı.")

    def _restore_saved_state(self):
        """Restore previously saved autostart config into GUI controls on startup."""
        cfg = load_autostart_config()
        if not cfg:
            return
        self._syncing_brightness = True
        try:
            self.brightness = int(cfg.get("brightness", 255))
            for sc in self._brightness_scales:
                sc.set_value(self.brightness)
        finally:
            self._syncing_brightness = False

        kind = cfg.get("kind")
        if kind == "animate":
            self._active_kind = "anim"
            eff = str(cfg.get("effect", "wave"))
            if eff in ANIMATIONS:
                self.anim_combo.set_active_id(eff)
            if cfg.get("colors"):
                cols = cfg["colors"]
                self.pal_combo.set_active_id("__custom__")
                for idx, btn in enumerate((self.anim_c1, self.anim_c2, self.anim_c3)):
                    if idx < len(cols):
                        try:
                            btn.set_rgba(_rgb_to_rgba(parse_hex_color(cols[idx])))
                        except ValueError:
                            pass
            elif cfg.get("palette") in PALETTES:
                self.pal_combo.set_active_id(str(cfg["palette"]))
            self.anim_speed.set_value(float(cfg.get("speed", 1.0)))
            self._sync_anim_params()
            self.notebook.set_current_page(1)
        elif kind == "audio":
            self._active_kind = "audio"
            mode = str(cfg.get("mode", "spectrum"))
            if mode in AUDIO_MODES:
                self.audio_mode_combo.set_active_id(mode)
            src = str(cfg.get("source", "system"))
            if src in AUDIO_SOURCES:
                self.audio_src_combo.set_active_id(src)
            if cfg.get("colors"):
                cols = cfg["colors"]
                self.audio_pal_combo.set_active_id("__custom__")
                for idx, btn in enumerate((self.audio_c1, self.audio_c2, self.audio_c3)):
                    if idx < len(cols):
                        try:
                            btn.set_rgba(_rgb_to_rgba(parse_hex_color(cols[idx])))
                        except ValueError:
                            pass
            elif cfg.get("palette") in PALETTES:
                self.audio_pal_combo.set_active_id(str(cfg["palette"]))
            self.audio_sens.set_value(float(cfg.get("sensitivity", 1.0)))
            self._sync_audio_params()
            self.notebook.set_current_page(4)
        elif kind == "hw":
            self._active_kind = "hw"
            if str(cfg.get("mode", "")) in HW_MODES:
                self.hw_combo.set_active_id(str(cfg["mode"]))
            try:
                self.hw_color.set_rgba(_rgb_to_rgba(parse_hex_color(str(cfg.get("color", "#00d4ff")))))
            except ValueError:
                pass
            self.hw_speed.set_value(int(cfg.get("speed", 4)))
            self.hw_dir.set_active_id(str(cfg.get("direction", 0)))
            self.hw_colorful.set_active(bool(cfg.get("colorful", False)))
        elif kind == "preset":
            self._active_kind = "static"
            name = str(cfg.get("name", "cyberpunk"))
            if name in STATIC_PRESETS:
                self._last_static_meta = {"kind": "preset", "name": name}
                self.current_frame = STATIC_PRESETS[name]["fn"]()
                self.canvas.set_frame(self.current_frame)
        elif kind == "gradient":
            self._active_kind = "static"
            self._last_static_meta = {
                "kind": "gradient",
                "colors": list(cfg.get("colors", ["#ff0066", "#00ffff"])),
                "angle": float(cfg.get("angle", 0.0)),
            }

    def _on_destroy(self, _w):
        was_live_running = (
            self._active_kind in ("anim", "audio")
            and self._anim_thread is not None
            and self._anim_thread.is_alive()
        )
        autostart_on = is_service_enabled()

        # Always stop GUI's own thread and release hidraw handles FIRST
        self._stop_animation()
        with self._hw_lock:
            self.kb.close()

        # Seamlessly hand off to systemd daemon so chosen animations/audio modes keep running after closing GUI!
        if not self._user_stopped and (was_live_running or (autostart_on and not is_service_active())):
            try:
                cfg = self._build_current_autostart_config()
                start_service(cfg)
            except Exception:
                pass

        Gtk.main_quit()


def run_gui() -> None:
    win = Eva7Window()
    win.show_all()
    Gtk.main()
