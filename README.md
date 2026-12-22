<div align="center">

# GamePower EVA 7 — Linux RGB Studio (`eva7-rgb4linux`)

**Native Linux RGB driver, Material Design 3 + Material You GUI, real-time animation streamer, passive reactive typing engine, PipeWire FFT music visualizer, Wayland Screen Ambilight, named profiles, and lock-screen LED power management for the GamePower EVA 7 (TR ISO) mechanical keyboard (`USB 1a2c:2002`).**

[![Linux](https://img.shields.io/badge/Platform-Linux-1793D1?logo=linux&logoColor=white)](https://github.com/PASTRAWA/eva7-rgb4linux)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![GUI: PySide6 Material 3](https://img.shields.io/badge/GUI-PySide6%20%C2%B7%20Material%203-41CD52?logo=qt&logoColor=white)](#screenshots)
[![Wayland & PipeWire](https://img.shields.io/badge/Wayland-PipeWire%20Ready-F5C2E7)](#features)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

<br />

<img src="docs/screenshots/hero-presets.png" alt="GamePower EVA 7 Linux RGB Studio — Material Design 3 GUI" width="94%" />

</div>

---

## Screenshots

| Live Animations (15 Effects + Speed Presets) | Reactive Typing (Zero-evdev Passive HID) | PipeWire FFT Music Equalizer |
| :---: | :---: | :---: |
| <img src="docs/screenshots/animations-lava.png" alt="Live Animations — Lava Lamp & Dracula" width="100%" /> | <img src="docs/screenshots/reactive-ripple.png" alt="Reactive Typing — Ripple & Miami" width="100%" /> | <img src="docs/screenshots/music-eq.png" alt="PipeWire 17-Band Audio EQ — Aurora" width="100%" /> |

---

## Why `eva7-rgb4linux`? (vs. Official Windows Driver)

| Feature | Official Windows Driver | **`eva7-rgb4linux`** |
| :--- | :---: | :---: |
| Native Linux (`hidraw`, no Wine/VM) | ❌ | ✅ |
| 11 Built-in Hardware Modes (`0x88` / `0x89`) & Flash Save (`0x8B`) | ✅ | ✅ |
| 27 Multi-Color Presets, 25 Palettes & Custom Angle Gradients | ❌ | ✅ |
| 15 Live 30 FPS Animations with Phase-Continuous `0.2x–5.0x` Speed | ❌ | ✅ |
| 6 Reactive Typing Modes (`ripple`, `fade`, `cross`, `splash`, `spark`, `heatmap`) | Basic | ✅ *(Wayland/X11, zero `input` group)* |
| PipeWire Real-Time FFT Music & Mic Visualizer (5 Modes) | ❌ | ✅ |
| Wayland Screen Ambilight (`XDG Portal` + `PipeWire`, 4 Modes) | ❌ | ✅ |
| Named Profiles & Desktop-Shortcut Profile Cycling (`next` / `prev`) | ❌ | ✅ |
| Desktop Notification Flash (`org.freedesktop.Notifications` Overlay, App-Colored) | ❌ | ✅ |
| System Tray Quick Menu (Profiles, Brightness, Quick Modes, Close-to-Tray) | ❌ | ✅ |
| Lock-Screen & Suspend Auto-Off (`ScreenSaver` + `login1`) | ❌ | ✅ |
| Material Design 3 + Smooth Dynamic Material You GUI (`EN / TR`, PySide6 + GTK3) | ❌ | ✅ |
| Seamless `systemd --user` Hotplug Autostart Daemon | ❌ | ✅ |

---

## Features

- **Zero external Python dependencies for core driver & CLI** — talks directly to Linux `/dev/hidraw*` (`MI_02` + `MI_03`).
- **Photo-Accurate ISO Keyboard Visualizer** — Material Design 3 Dark + smooth 380ms cubic ease-out Material You dynamic theme, HiDPI cached 4-facet beveled mechanical keycaps, L-shaped ISO Enter, responsive fullscreen layout, live **`EN / TR`** language toggle, and automatic GTK 3 fallback if PySide6 is absent.
- **27 Built-in Presets & 25 Curated Palettes** — `cyberpunk`, `miami`, `vaporwave`, `sunset`, `aurora`, `galaxy`, `dracula`, `catppuccin`, `nord`, `gruvbox`, `amber-retro`, `blood-moon`, `emerald-gold`, `ice-fire`, `gamer-fps`, `gamer-moba`, `retro-synth`, `lava`, `ocean`, `toxic`, `cyber-lime`, `arctic-mint`, `pastel`, `sakura`, `matrix`, `stealth-red`, `turkish`.
- **15 Live Streaming Animations (`MI_03` `0xF1`)** — `wave`, `diagonal-wave`, `plasma`, `radar`, `breathing`, `gradient-shift`, `fire`, `matrix-rain`, `twinkle`, `dual-clash`, `knight-rider`, `lightning`, `lava-lamp`, `heartbeat-ring`, `aurora-curtain`.
- **6 Real-Time Reactive Typing Modes (`reactive`)** — passive `hidraw` key listener (`input0` 6KRO + `input1` NKRO 256-bit bitmap, zero `evdev` or `input` group needed!) powering `ripple`, `fade`, `cross`, `splash`, `spark`, and `heatmap` with optional dim ambient base glow.
- **PipeWire Sound & Music Visualizer (`audio`)** — 5 FFT modes (`spectrum` 17-band EQ, `center-bars`, `bass-pulse`, `vu-meter`, `beat-wave`) capturing system audio (`@DEFAULT_MONITOR@`) or microphone (`@DEFAULT_SOURCE@`).
- **Wayland Screen Ambilight (`ambilight`)** — native XDG Desktop Portal ScreenCast (`PipeWire` + GStreamer `24×12` stream with persistent `restore_token`; X11 `ffmpeg` & KDE `spectacle` fallbacks) in 4 modes (`full-screen`, `bottom-edge`, `edge-glow`, `dominant`).
- **Named Profiles & Shortcut Cycling (`profile`)** — save any lighting setup (presets, gradients, custom per-key paint maps, animations, reactive, audio, ambilight, or hardware modes) under a name and switch instantly from the GUI or bind `eva7-rgb profile next` to a KDE / GNOME / Hyprland shortcut.
- **Desktop Notification Flash (`notify`)** — passively monitors `org.freedesktop.Notifications` over D-Bus (`BecomeMonitor`, zero interference with KDE/GNOME/dunst) and smoothly blends a 2.6-second glow (`edge-pulse`, `top-bar`, `full-pulse`, or `ripple`) with background ducking over your active animation or static theme, featuring smart app-aware colors (Discord, Telegram, WhatsApp, Steam, Spotify, Mail, Critical red) while filtering out volume/brightness OSD popups.
- **System Tray Icon & Quick Menu (`--tray`)** — dynamic RGB-accented EVA 7 tray icon for KDE Plasma / GNOME / Waybar; left-click toggles the window, right-click switches profiles, brightness (`0–100%`), quick modes, notification flash, and lock-screen auto-off without opening the main window.
- **Lock-Screen & Suspend Auto-Off (`off_on_lock`)** — the `systemd --user` daemon listens to `org.freedesktop.ScreenSaver` and `systemd-logind` (`PrepareForSleep`), turning keyboard LEDs off while locked or sleeping and restoring hardware brightness + lighting automatically upon unlock/resume.
- **Persistent Onboard Flash (`--save`)** — writes static per-key layouts to keyboard onboard flash (`0x8B` + Mode 11) so they persist across reboots and 2.4 GHz / Bluetooth use.
- **Hotplug-Resilient `systemd --user` Daemon** — closing the GUI seamlessly hands off any running live mode to `eva7-rgb.service`, and auto-resumes when replugging USB.

---

## Installation

### Option 1: Arch Linux / CachyOS / Manjaro (`PKGBUILD`)

```bash
git clone https://github.com/PASTRAWA/eva7-rgb4linux.git
cd eva7-rgb4linux/packaging/arch
makepkg -si
```

Install optional GUI / PipeWire / Wayland Ambilight dependencies on Arch/CachyOS:
```bash
sudo pacman -S pyside6 python-numpy python-gobject gstreamer gst-plugins-base gst-plugin-pipewire
```

### Option 2: Universal Linux Installer (Debian / Ubuntu / Fedora / Any Distro)

```bash
git clone https://github.com/PASTRAWA/eva7-rgb4linux.git
cd eva7-rgb4linux
sudo ./install.sh
```

What `install.sh` sets up:
1. Installs [`udev/70-gamepower-eva7.rules`](udev/70-gamepower-eva7.rules) to `/etc/udev/rules.d/` (no `sudo` needed for regular use).
2. Links `~/.local/bin/eva7-rgb` CLI command.
3. Adds a **GamePower EVA 7 RGB** desktop launcher and `systemd --user` service template.

Verify permissions (`RW OK` / `READ OK`):
```bash
eva7-rgb status
```
*(If permissions still show denied, unplug and replug the USB cable once.)*

### Optional Dependencies (Debian / Fedora)
- **Debian / Ubuntu:** `sudo apt install python3-pyside6.qtwidgets python3-numpy python3-gi gstreamer1.0-tools gstreamer1.0-pipewire`
- **Fedora:** `sudo dnf install python3-pyside6 python3-numpy python3-gobject gstreamer1-plugin-pipewire`

### Uninstall
```bash
sudo ./uninstall.sh   # if installed via install.sh
# or: sudo pacman -R eva7-rgb-git
```

---

## Usage

### Launch the Material 3 GUI
```bash
eva7-rgb gui
# Start minimized directly in the system tray:
eva7-rgb gui --tray
# Force specific backend if needed:
eva7-rgb gui --backend qt   # PySide6 Material Design 3
eva7-rgb gui --backend gtk  # GTK 3 fallback
```

### CLI Examples
```bash
# Inspect device nodes & permissions
eva7-rgb status

# List all presets, animations, reactive modes, audio modes, ambilight & palettes
eva7-rgb list

# Static presets & onboard flash save (Mode 11 — survives wireless & reboots!)
eva7-rgb preset cyberpunk --save
eva7-rgb preset miami --save
eva7-rgb preset blood-moon --brightness 255 --save

# Custom multi-color directional gradient & zone coloring
eva7-rgb gradient "#ff0066,#8800ff,#00ffff" --angle 35 --save
eva7-rgb zones --base "#101030" --wasd "#00ffdd" --arrows "#ff0066" --fkeys "#ffaa00" --save

# Real-time live animations (MI_03 streaming)
eva7-rgb animate lava-lamp --palette dracula --speed 1.2
eva7-rgb animate knight-rider --palette blood-moon --speed 1.5
eva7-rgb animate aurora-curtain --palette nord

# Reactive typing animations (activates on every physical keypress!)
eva7-rgb reactive ripple --palette miami --speed 1.1
eva7-rgb reactive fade --palette aurora --bg 10
eva7-rgb reactive cross --colors "#ff0066,#00ffff"
eva7-rgb reactive heatmap --palette fire

# PipeWire Sound & Music Visualizer
eva7-rgb audio spectrum --palette aurora
eva7-rgb audio center-bars --palette cyberpunk --sensitivity 1.3
eva7-rgb audio bass-pulse --source system --palette fire
eva7-rgb audio vu-meter --source mic --sensitivity 1.5

# Wayland / X11 Screen Ambilight (Screen Sync)
eva7-rgb ambilight full-screen --saturation 1.5 --smoothing 0.45
eva7-rgb ambilight bottom-edge --saturation 1.7
eva7-rgb ambilight dominant

# Named profiles & shortcut cycling (great for KDE / GNOME / Hyprland keybindings!)
eva7-rgb profile save Gaming --preset gamer-fps
eva7-rgb profile save Night --animate aurora-curtain --palette nord --brightness 140
eva7-rgb profile save Music --audio spectrum --palette cyberpunk
eva7-rgb profile list
eva7-rgb profile apply Gaming
eva7-rgb profile next
eva7-rgb profile prev
eva7-rgb profile delete Night

# Persistent user settings (UI language, lock-screen off & desktop notification flash)
eva7-rgb config --lang en --lock-off on --notify on --notify-style edge-pulse
eva7-rgb config

# Trigger a test notification flash (end-to-end via daemon, or --direct over USB)
eva7-rgb notify --app Discord
eva7-rgb notify --app Telegram --urgency 2

# Built-in hardware modes (0x88 / 0x89) & factory reset
eva7-rgb hw rotating-storm --brightness 255 --speed 4
eva7-rgb hw always-on --color "#00ffcc" --brightness 255
eva7-rgb reset
```

### Autostart on Boot (`systemd --user`)
Live animations, reactive typing, PipeWire music EQ, and Screen Ambilight can run automatically in the background, pause on screen lock, and survive USB unplug/replug:
```bash
eva7-rgb autostart enable --animate lava-lamp --palette dracula --speed 1.0 --brightness 255
eva7-rgb autostart enable --reactive ripple --palette miami --bg 8 --brightness 255
eva7-rgb autostart enable --audio spectrum --source system --palette aurora
eva7-rgb autostart enable --ambilight full-screen --saturation 1.5 --smoothing 0.45

eva7-rgb autostart status
eva7-rgb autostart disable
```
You can also toggle autostart and lock-screen auto-off with one click inside `eva7-rgb gui`.

---

## Hardware & Protocol Notes

- Full reverse-engineered HID protocol documentation (`MI_02` `0x88`/`0x89`/`0x8B`/`0xF0`, `MI_03` `0xF1`, 88-key LED map, 2.4 GHz dongle findings): see **[`PROTOCOL.md`](PROTOCOL.md)**.
- **2.4 GHz Wireless Dongle (`1a2c:7fff`) & Bluetooth 3.0:** The keyboard's wireless firmware does not forward live RGB control packets over RF/BT. To use your custom theme wirelessly, save any static preset, gradient, or custom per-key paint job to onboard flash over USB (`--save` / **Save to Flash**), then switch to 2.4 GHz or Bluetooth.

---

## Running Unit Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT License — see [`LICENSE`](LICENSE). Independent clean-room Linux implementation; no proprietary GamePower binaries or assets are included.
