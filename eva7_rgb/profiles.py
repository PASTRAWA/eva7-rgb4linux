"""Lightweight persistent user settings, named RGB profiles, and TR/EN localization."""

import json
import locale
import os
from typing import Any, Dict, List, Optional

CONFIG_DIR = os.path.expanduser("~/.config/eva7-rgb")
SETTINGS_PATH = os.path.join(CONFIG_DIR, "settings.json")
PROFILES_PATH = os.path.join(CONFIG_DIR, "profiles.json")


# --- User Settings (language, lock-screen off) ---

def _detect_default_lang() -> str:
    env_lang = (os.environ.get("LC_ALL") or os.environ.get("LANG") or "").lower()
    if env_lang.startswith("tr"):
        return "tr"
    try:
        loc = locale.getlocale()[0] or ""
        if loc.lower().startswith("tr"):
            return "tr"
    except Exception:
        pass
    return "en"


def load_settings() -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "lang": _detect_default_lang(),
        "off_on_lock": True,
        "active_profile": "",
        "notify_enabled": True,
        "notify_style": "edge-pulse",
        "notify_color": "#00e5ff",
        "notify_app_colors": True,
        "minimize_to_tray": True,
    }
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            if raw.get("lang") in ("en", "tr"):
                defaults["lang"] = raw["lang"]
            if "off_on_lock" in raw:
                defaults["off_on_lock"] = bool(raw["off_on_lock"])
            if isinstance(raw.get("active_profile"), str):
                defaults["active_profile"] = raw["active_profile"]
            if "notify_enabled" in raw:
                defaults["notify_enabled"] = bool(raw["notify_enabled"])
            if raw.get("notify_style") in ("edge-pulse", "top-bar", "full-pulse", "ripple"):
                defaults["notify_style"] = raw["notify_style"]
            if isinstance(raw.get("notify_color"), str) and raw["notify_color"].startswith("#") and len(raw["notify_color"]) == 7:
                defaults["notify_color"] = raw["notify_color"].lower()
            if "notify_app_colors" in raw:
                defaults["notify_app_colors"] = bool(raw["notify_app_colors"])
            if "minimize_to_tray" in raw:
                defaults["minimize_to_tray"] = bool(raw["minimize_to_tray"])
    except (OSError, json.JSONDecodeError):
        pass
    return defaults


def save_settings(settings: Dict[str, Any]) -> str:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    current = load_settings()
    merged = dict(current)
    merged.update(settings)
    style = merged.get("notify_style", "edge-pulse")
    if style not in ("edge-pulse", "top-bar", "full-pulse", "ripple"):
        style = "edge-pulse"
    color = str(merged.get("notify_color") or "#00e5ff").lower()
    if not (color.startswith("#") and len(color) == 7):
        color = "#00e5ff"
    clean = {
        "lang": "tr" if merged.get("lang") == "tr" else "en",
        "off_on_lock": bool(merged.get("off_on_lock", True)),
        "active_profile": str(merged.get("active_profile") or ""),
        "notify_enabled": bool(merged.get("notify_enabled", True)),
        "notify_style": style,
        "notify_color": color,
        "notify_app_colors": bool(merged.get("notify_app_colors", True)),
        "minimize_to_tray": bool(merged.get("minimize_to_tray", True)),
    }
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2, ensure_ascii=False)
    return SETTINGS_PATH


# --- Named Profiles Store ---

def load_profiles() -> Dict[str, Dict[str, Any]]:
    """Return {profile_name: autostart_cfg_dict} preserving insertion order."""
    try:
        with open(PROFILES_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_profiles(profiles: Dict[str, Dict[str, Any]]) -> str:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(PROFILES_PATH, "w", encoding="utf-8") as f:
        json.dump(profiles, f, indent=2, ensure_ascii=False)
    return PROFILES_PATH


def upsert_profile(name: str, cfg: Dict[str, Any]) -> str:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Profile name cannot be empty.")
    profiles = load_profiles()
    profiles[clean_name] = dict(cfg)
    save_profiles(profiles)
    return clean_name


def delete_profile(name: str) -> bool:
    profiles = load_profiles()
    if name in profiles:
        del profiles[name]
        save_profiles(profiles)
        return True
    return False


def get_next_profile_name(current_name: Optional[str], step: int = 1) -> Optional[str]:
    names = list(load_profiles().keys())
    if not names:
        return None
    if current_name in names:
        idx = (names.index(current_name) + step) % len(names)
        return names[idx]
    return names[0] if step >= 0 else names[-1]


# --- TR / EN UI Translation Tables ---

UI_STRINGS: Dict[str, Dict[str, str]] = {
    "en": {
        "nav_presets": "Presets",
        "nav_anim": "Animate",
        "nav_reactive": "Reactive",
        "nav_audio": "Audio EQ",
        "nav_ambilight": "Screen",
        "nav_paint": "Painter",
        "nav_hw": "Hardware",
        "nav_notify": "Alerts",
        "btn_reconnect": "Connect",
        "btn_reconnect_tip": "Rescan USB keyboard interfaces",
        "lbl_brightness": "Brightness",
        "status_searching": "Searching for keyboard...",
        "status_connected": "● Connected — EVA 7 ({mi02} / {mi03})",
        "status_preview": "○ Preview Mode — {hint}",
        "status_no_usb": "USB keyboard not found",
        "msg_ready": "Keyboard ready — click any preset or live mode to apply instantly.",
        "btn_flash": "Save to Flash",
        "btn_flash_tip": "Write current static layout to keyboard onboard flash (Mode 11)",
        "btn_autostart": "Autostart",
        "btn_autostart_active": "Autostart · Active",
        "btn_autostart_saved": "Autostart · Saved",
        "btn_autostart_tip": "Save current mode and start automatically on login via systemd --user",
        "btn_stop_svc": "Stop Service",
        "chk_lock_off": "Off on Lock",
        "chk_lock_off_tip": "Turn off keyboard LEDs automatically while the screen is locked",
        "lbl_profile": "Profile",
        "profile_none": "Select profile…",
        "btn_prof_save": "Save",
        "btn_prof_save_tip": "Save current lighting setup as a named profile",
        "btn_prof_del": "Delete",
        "btn_prof_del_tip": "Delete selected profile",
        "dlg_prof_title": "Save Profile",
        "dlg_prof_prompt": "Profile name (e.g. Gaming, Night, Music):",
        "msg_prof_saved": "Profile saved: {name}",
        "msg_prof_applied": "Profile applied: {name}",
        "msg_prof_deleted": "Profile deleted: {name}",
        "lbl_custom_grad": "Custom Gradient",
        "chk_color3": "3rd Color",
        "lbl_angle": "Angle",
        "btn_apply": "Apply",
        "lbl_live_fx": "Live Effect",
        "lbl_palette": "Color Palette",
        "pal_custom": "Custom Colors",
        "lbl_custom": "Custom",
        "lbl_speed": "Speed",
        "btn_stop": "Stop",
        "lbl_reactive_title": "Reactive Typing Effect (Triggers on Keypress)",
        "lbl_base_glow": "Base",
        "lbl_base_glow_tip": "Subtle ambient glow when idle (0% = pitch black)",
        "lbl_audio_title": "PipeWire Visualizer Mode",
        "src_system": "System Audio / Music",
        "src_mic": "Microphone",
        "lbl_sens": "Sensitivity",
        "lbl_ambi_title": "Screen Ambilight (Screen Sync)",
        "lbl_ambi_info": (
            "Captures live screen colors over Wayland (PipeWire ScreenCast) and maps them onto all 88 keys. "
            "On first start, approve monitor sharing once in KDE/GNOME and permission is remembered."
        ),
        "lbl_sat": "Vibrance",
        "lbl_sat_tip": "Boosts desaturated screen tones for punchier keyboard LEDs",
        "lbl_smooth": "Smoothing",
        "lbl_smooth_tip": "Reduces scene-cut flicker (0% = instant, 85% = cinematic glide)",
        "btn_repick": "Pick Screen",
        "btn_repick_tip": "Clear saved monitor permission and re-open screen picker",
        "lbl_paint_hint": "Click or drag across the keyboard above to paint individual keys live.",
        "lbl_brush": "Brush",
        "btn_pick_color": "Pick Color",
        "btn_fill_all": "Fill All",
        "btn_clear": "Clear",
        "lbl_quick_zones": "Quick Zone Paint",
        "zone_arrows": "Arrows",
        "lbl_hw_title": "Built-in Hardware Modes (0x88 / 0x89)",
        "btn_color": "Color",
        "chk_colorful": "Colorful",
        "lbl_dir": "Dir",
        "btn_reset": "Factory Reset",
        "msg_stopped": "Live mode stopped.",
        "msg_flash_ok": "Saved permanently to keyboard onboard memory (Mode 11)!",
        "msg_applied": "Color combination applied.",
        "msg_preview_only": "Preview updated (connect USB cable to write to keyboard).",
        "msg_svc_started": "systemd service started · {summary}",
        "msg_svc_stopped": "Autostart background service disabled.",
        "msg_lock_on": "Lock-screen auto-off enabled (applies to background service).",
        "msg_lock_off": "Lock-screen auto-off disabled.",
        "msg_ambi_starting": "Starting screen capture (approve monitor sharing on first launch)...",
        "msg_ambi_active": "Screen Ambilight active ({backend}): {label}",
        "msg_reactive_active": "Reactive typing active: {label} — start typing or click keys{note}",
        "msg_audio_active": "PipeWire active: {label} ({src})",
        "msg_anim_active": "Live animation: {label}",
        "msg_hw_active": "Hardware mode: {label}",
        "msg_reset_ok": "Keyboard lighting reset to factory defaults.",
        "lbl_notify_title": "Desktop Notification Flash (D-Bus Overlay)",
        "lbl_notify_info": (
            "Passively listens to desktop notifications (Discord, Telegram, WhatsApp, Steam, Mail, Critical alerts) "
            "and smoothly blends a 2-second glow over your active lighting — volume/brightness OSDs are ignored."
        ),
        "chk_notify_enable": "Enable Notification Flash",
        "chk_notify_app_colors": "Auto-color by App (Discord, Telegram, Steam, Critical)",
        "lbl_notify_default_color": "Default",
        "lbl_notify_test": "Live Test Preview",
        "btn_test_default": "Default",
        "btn_test_critical": "Critical",
        "msg_notify_on": "Desktop notification flash enabled.",
        "msg_notify_off": "Desktop notification flash disabled.",
        "msg_notify_test": "Previewing notification flash ({label})...",
        "tray_open": "Open RGB Studio",
        "tray_hide": "Hide to Tray",
        "tray_profiles": "Profiles",
        "tray_no_profiles": "(No saved profiles)",
        "tray_brightness": "Brightness",
        "tray_br_off": "Off (0%)",
        "tray_quick_modes": "Quick Modes",
        "tray_notify": "Notification Flash",
        "tray_lock_off": "Off on Lock",
        "tray_close_to_tray": "Minimize to Tray on Close",
        "tray_quit": "Quit",
        "tray_minimized_title": "EVA 7 RGB Studio",
        "tray_minimized_body": "Still running in the system tray. Right-click the icon for quick controls.",
    },
    "tr": {
        "nav_presets": "Kombinasyon",
        "nav_anim": "Animasyon",
        "nav_reactive": "Tepkili",
        "nav_audio": "Müzik",
        "nav_ambilight": "Ekran",
        "nav_paint": "Boyama",
        "nav_hw": "Donanım",
        "nav_notify": "Bildirim",
        "btn_reconnect": "Bağlan",
        "btn_reconnect_tip": "USB klavye arayüzlerini yeniden tara",
        "lbl_brightness": "Parlaklık",
        "status_searching": "Klavye aranıyor...",
        "status_connected": "● Bağlı — EVA 7 ({mi02} / {mi03})",
        "status_preview": "○ Önizleme Modu — {hint}",
        "status_no_usb": "USB klavye bulunamadı",
        "msg_ready": "Klavye hazır — tıkladığın her kombinasyon anında uygulanır.",
        "btn_flash": "Kalıcı Kaydet (Flash)",
        "btn_flash_tip": "Mevcut statik renk düzenini klavye dahili hafızasına (Mod 11) yazar",
        "btn_autostart": "Açılışta Başlat",
        "btn_autostart_active": "Açılışta Başlat · Aktif",
        "btn_autostart_saved": "Açılışta Başlat · Kayıtlı",
        "btn_autostart_tip": "Aktif modu kaydeder ve sistem açılışında systemd servisiyle çalıştırır",
        "btn_stop_svc": "Servisi Kapat",
        "chk_lock_off": "Kilitte Kapat",
        "chk_lock_off_tip": "Ekran kilitlendiğinde klavye ışıklarını otomatik kapatır, açılınca devam ettirir",
        "lbl_profile": "Profil",
        "profile_none": "Profil seç…",
        "btn_prof_save": "Kaydet",
        "btn_prof_save_tip": "Aktif aydınlatma düzenini isimli profil olarak kaydet",
        "btn_prof_del": "Sil",
        "btn_prof_del_tip": "Seçili profili sil",
        "dlg_prof_title": "Profil Kaydet",
        "dlg_prof_prompt": "Profil adı (örn: Oyun, Gece, Müzik):",
        "msg_prof_saved": "Profil kaydedildi: {name}",
        "msg_prof_applied": "Profil uygulandı: {name}",
        "msg_prof_deleted": "Profil silindi: {name}",
        "lbl_custom_grad": "Özel Gradyan",
        "chk_color3": "3. Renk",
        "lbl_angle": "Açı",
        "btn_apply": "Uygula",
        "lbl_live_fx": "Canlı Efekt",
        "lbl_palette": "Renk Paleti",
        "pal_custom": "Özel Renkler",
        "lbl_custom": "Özel",
        "lbl_speed": "Hız",
        "btn_stop": "Durdur",
        "lbl_reactive_title": "Tuş Tepkili Efekt (Bastıkça Aktif)",
        "lbl_base_glow": "Taban",
        "lbl_base_glow_tip": "Tuşa basılmadığında hafif arka plan ışığı (%0 = tamamen karanlık)",
        "lbl_audio_title": "PipeWire Görselleştirme Modu",
        "src_system": "Sistem Sesi / Müzik",
        "src_mic": "Mikrofon",
        "lbl_sens": "Hassasiyet",
        "lbl_ambi_title": "Ekran Ambilight (Screen Sync)",
        "lbl_ambi_info": (
            "Wayland (PipeWire ScreenCast) üzerinden ekran renklerini canlı yakalayıp 88 tuşa yansıtır. "
            "İlk başlatmada KDE ekran paylaşım onayı ister ve izni hatırlar."
        ),
        "lbl_sat": "Canlılık",
        "lbl_sat_tip": "Ekrandaki soluk tonları LED'lerde daha canlı gösterir",
        "lbl_smooth": "Yumuşatma",
        "lbl_smooth_tip": "Sahne geçişlerinde titreşimi azaltır (%0 = anlık, %85 = sinema akışı)",
        "btn_repick": "Ekran Seç",
        "btn_repick_tip": "Kayıtlı ekran paylaşım iznini sıfırlayıp monitör seçim penceresini açar",
        "lbl_paint_hint": "Üstteki klavye tuşlarına tıklayarak veya sürükleyerek her tuşu ayrı boyayın.",
        "lbl_brush": "Fırça",
        "btn_pick_color": "Renk Seç",
        "btn_fill_all": "Tümünü Boya",
        "btn_clear": "Temizle",
        "lbl_quick_zones": "Hızlı Bölge Boyama",
        "zone_arrows": "Oklar",
        "lbl_hw_title": "Klavye Dahili Donanım Modları (0x88 / 0x89)",
        "btn_color": "Renk",
        "chk_colorful": "Çok Renkli",
        "lbl_dir": "Yön",
        "btn_reset": "Fabrika Sıfırla",
        "msg_stopped": "Canlı mod durduruldu.",
        "msg_flash_ok": "Klavye dahili hafızasına kalıcı kaydedildi (Mod 11)!",
        "msg_applied": "Renk kombinasyonu uygulandı.",
        "msg_preview_only": "Önizleme güncellendi (klavyeye yazmak için USB bağlantısını kontrol edin).",
        "msg_svc_started": "systemd servisi başlatıldı · {summary}",
        "msg_svc_stopped": "Otomatik başlatma servisi kapatıldı.",
        "msg_lock_on": "Kilit ekranında otomatik kapatma açıldı (arka plan servisi için aktif).",
        "msg_lock_off": "Kilit ekranında otomatik kapatma kapatıldı.",
        "msg_ambi_starting": "Ekran paylaşım akışı başlatılıyor (ilk açılışta monitörü onaylayın)...",
        "msg_ambi_active": "Ekran Ambilight aktif ({backend}): {label}",
        "msg_reactive_active": "Tuş tepkili aktif: {label} — yazmaya başla veya tuşa tıkla{note}",
        "msg_audio_active": "PipeWire aktif: {label} ({src})",
        "msg_anim_active": "Canlı animasyon: {label}",
        "msg_hw_active": "Donanım modu: {label}",
        "msg_reset_ok": "Klavye fabrika ayarlarına sıfırlandı.",
        "lbl_notify_title": "Masaüstü Bildirim Işığı (D-Bus Katmanı)",
        "lbl_notify_info": (
            "Masaüstü bildirimlerini (Discord, Telegram, WhatsApp, Steam, Mail, Kritik uyarılar) pasif dinler "
            "ve aktif animasyonun/temanın üstünde 2 saniyelik yumuşak parıltı oynatır — ses/parlaklık OSD'leri yok sayılır."
        ),
        "chk_notify_enable": "Bildirim Işığını Etkinleştir",
        "chk_notify_app_colors": "Uygulamaya Göre Renk (Discord, Telegram, Steam, Kritik)",
        "lbl_notify_default_color": "Varsayılan",
        "lbl_notify_test": "Canlı Test Önizlemesi",
        "btn_test_default": "Varsayılan",
        "btn_test_critical": "Kritik",
        "msg_notify_on": "Masaüstü bildirim ışığı etkinleştirildi.",
        "msg_notify_off": "Masaüstü bildirim ışığı kapatıldı.",
        "msg_notify_test": "Bildirim ışığı test ediliyor ({label})...",
        "tray_open": "RGB Studio'yu Aç",
        "tray_hide": "Tepsiye Gizle",
        "tray_profiles": "Profiller",
        "tray_no_profiles": "(Kayıtlı profil yok)",
        "tray_brightness": "Parlaklık",
        "tray_br_off": "Kapalı (%0)",
        "tray_quick_modes": "Hızlı Modlar",
        "tray_notify": "Bildirim Işığı",
        "tray_lock_off": "Kilitte Kapat",
        "tray_close_to_tray": "Kapatınca Tepsiye Küçült",
        "tray_quit": "Çıkış",
        "tray_minimized_title": "EVA 7 RGB Studio",
        "tray_minimized_body": "Sistem tepsisinde çalışmaya devam ediyor. Hızlı menü için ikona sağ tıkla.",
    },
}

# English labels for presets, animations, reactive, audio, ambilight & hardware modes
EN_MODE_LABELS: Dict[str, str] = {
    # Static presets
    "preset:cyberpunk": "Cyberpunk 2077",
    "preset:miami": "Miami Vice",
    "preset:vaporwave": "Vaporwave",
    "preset:sunset": "Sunset",
    "preset:aurora": "Aurora",
    "preset:galaxy": "Galaxy Nebula",
    "preset:dracula": "Dracula",
    "preset:catppuccin": "Catppuccin Mocha",
    "preset:nord": "Nordic Frost",
    "preset:gruvbox": "Gruvbox Retro",
    "preset:amber-retro": "Warm Amber",
    "preset:blood-moon": "Blood Moon",
    "preset:emerald-gold": "Emerald & Gold",
    "preset:ice-fire": "Ice & Fire",
    "preset:gamer-fps": "FPS Gamer",
    "preset:gamer-moba": "MOBA Gamer",
    "preset:retro-synth": "Synthwave",
    "preset:lava": "Lava & Ember",
    "preset:ocean": "Deep Ocean",
    "preset:toxic": "Toxic Neon",
    "preset:cyber-lime": "Hyper Lime",
    "preset:arctic-mint": "Arctic Mint",
    "preset:pastel": "Pastel Rainbow",
    "preset:sakura": "Sakura",
    "preset:matrix": "Matrix Code",
    "preset:stealth-red": "Stealth Red",
    "preset:turkish": "Crescent & Star",
    # Live animations
    "anim:wave": "Palette Wave",
    "anim:diagonal-wave": "Diagonal Wave",
    "anim:plasma": "2D Plasma",
    "anim:radar": "Color Radar",
    "anim:breathing": "Multi-Color Breath",
    "anim:gradient-shift": "Drifting Gradient",
    "anim:fire": "Live Fire",
    "anim:matrix-rain": "Matrix Rain",
    "anim:twinkle": "Starlight Twinkle",
    "anim:dual-clash": "Dual Clash",
    "anim:knight-rider": "KITT Scanner",
    "anim:lightning": "Electric Storm",
    "anim:lava-lamp": "Lava Lamp",
    "anim:heartbeat-ring": "Heartbeat Ring",
    "anim:aurora-curtain": "Aurora Veil",
    # Reactive modes
    "reactive:ripple": "Ripple Wave",
    "reactive:fade": "Fade Trail",
    "reactive:cross": "Laser Crosshair",
    "reactive:splash": "Key Splash",
    "reactive:spark": "Spark Burst",
    "reactive:heatmap": "Typing Heatmap",
    # Audio modes
    "audio:spectrum": "17-Band EQ",
    "audio:center-bars": "Mirror Center EQ",
    "audio:bass-pulse": "Bass Pulse & Beat",
    "audio:vu-meter": "Horizontal VU",
    "audio:beat-wave": "Beat Wave",
    # Ambilight modes
    "ambilight:full-screen": "Full Screen 2D",
    "ambilight:bottom-edge": "Bottom Edge (Gaming)",
    "ambilight:edge-glow": "Edge Aura (TV Style)",
    "ambilight:dominant": "Dominant Mood (Cinema)",
    # Hardware modes
    "hw:always-on": "Always On",
    "hw:heartbeat": "Heartbeat Breath",
    "hw:lightning": "Lightning",
    "hw:no-trace": "No Trace on Snow",
    "hw:rotating-storm": "Rotating Storm",
    "hw:starry-dots": "Starry Dots",
    "hw:spectrum": "Spectrum Cycle",
    "hw:shock-wave": "Shock Wave",
    "hw:almost-triggered": "Reactive Trigger",
    "hw:horse-running": "Horse Running",
    "hw:custom": "Onboard Flash Map",
    # Notification flash styles
    "notify:edge-pulse": "Edge Halo",
    "notify:top-bar": "Top F-Row",
    "notify:full-pulse": "Full Breath",
    "notify:ripple": "Center Wave",
}


def tr_text(lang: str, key: str, **kwargs) -> str:
    table = UI_STRINGS.get(lang, UI_STRINGS["en"])
    raw = table.get(key, UI_STRINGS["en"].get(key, key))
    if kwargs:
        try:
            return raw.format(**kwargs)
        except Exception:
            return raw
    return raw


def tr_mode_label(lang: str, category: str, key: str, fallback_tr: str) -> str:
    if lang == "en":
        return EN_MODE_LABELS.get(f"{category}:{key}", fallback_tr.split(" (")[0])
    return fallback_tr.split(" (")[0]
