# GamePower EVA 7 — Linux Custom RGB Driver (`eva7-rgb4linux`)

Native Linux userspace RGB driver, custom color-combination engine, real-time animation streamer, PipeWire music visualizer, and **Material Design 3 (Material You)** PySide6 GUI for the **GamePower EVA 7** mechanical keyboard (`USB VID:PID 1a2c:2002`).

> **Türkçe özet:** GamePower EVA 7 klavye için tersine mühendislik ile geliştirilmiş. Windows sürücüsü veya Wine gerekmeden; **17 hazır çoklu renk kombinasyonu**, **özel gradyanlar**, **klavye hafızasına kalıcı tuş bazlı (per-key) boyama**, **10 canlı özel animasyon** ve **GTK3 grafik arayüz** sunar.

---

## Features / Özellikler

- **Zero external Python dependencies** for the core driver & CLI — talks directly to Linux `/dev/hidraw*` (`MI_02` + `MI_03`).
- **27 Built-in Multi-Color Presets & 25 Curated Palettes** (`cyberpunk`, `miami`, `vaporwave`, `sunset`, `aurora`, `galaxy`, `dracula`, `catppuccin`, `nord`, `gruvbox`, `amber-retro`, `blood-moon`, `emerald-gold`, `ice-fire`, `gamer-fps`, `gamer-moba`, `retro-synth`, `lava`, `ocean`, `toxic`, `cyber-lime`, `arctic-mint`, `pastel`, `sakura`, `matrix`, `stealth-red`, `turkish`).
- **Custom Multi-Color Gradients & Zone Coloring** — blend any 2, 3, or more hex colors at any angle, or color logical zones (`wasd`, `qwer`, `arrows`, `fkeys`, `numbers`, `modifiers`, `space`, `esc`).
- **Persistent Onboard Flash Storage (`--save`)** — writes your per-key RGB design directly into keyboard flash memory (`0x8B` + Mode 11), so it persists across reboots and unplugging.
- **15 Real-Time Custom Animations (`MI_03` `0xF1` streaming)** — `wave`, `diagonal-wave`, `plasma`, `radar`, `breathing`, `gradient-shift`, `fire`, `matrix-rain`, `twinkle`, `dual-clash`, `knight-rider`, `lightning`, `lava-lamp`, `heartbeat-ring`, `aurora-curtain` with customizable palettes, speed, and full `0–100%` brightness control.
- **6 Real-Time Reactive Typing Modes (`reactive`)** — passive hidraw key-listener (`input0` 6KRO + `input1` NKRO, zero `evdev`/`input` group needed, works on Wayland/X11/systemd!) powering `ripple`, `fade`, `cross` (laser crosshair), `splash`, `spark`, and `heatmap` with customizable palettes, speed, and optional dim ambient base glow.
- **PipeWire Sound & Music Visualizer (`audio`)** — 5 real-time FFT reactive modes (`spectrum` 17-band EQ, `center-bars` symmetric mirror EQ, `bass-pulse` beat flash, `vu-meter`, `beat-wave`) capturing system audio (`@DEFAULT_MONITOR@`) or microphone (`@DEFAULT_SOURCE@`) with adaptive auto-gain and sensitivity control.
- **Screen Ambilight / Screen Sync (`ambilight`)** — captures live screen colors via native Wayland XDG Desktop Portal ScreenCast (`PipeWire` + GStreamer `24x12` ultra-low-CPU stream with persistent permission token; automatic X11 `ffmpeg` / KDE `spectacle` fallback) in 4 modes (`full-screen`, `bottom-edge`, `edge-glow`, `dominant`) with color saturation & smoothing controls.
- **Material Design 3 + Dynamic Material You GUI (PySide6 / Qt 6)** — Left Navigation Rail, realistic sculpted matte 88-key keyboard visualizer with under-key RGB glow, live color-swatch preset cards, instant apply, dynamic tonal accents matching your active palette, and automatic GTK 3 fallback if PySide6 is not installed.
- **All 11 Hardware Built-in Modes (`0x88` / `0x89`)** — full brightness, speed, direction, color, colorful toggle, and factory reset support.
- **Autostart Background Service (`systemd --user`)** — automatically starts your favorite live animation or color theme on login and seamlessly reconnects whenever you plug the keyboard USB cable back in.

---

## Requirements / Gereksinimler

- Linux kernel with `hidraw` (standard on all Linux distributions)
- Python 3.8+
- **Optional (for GUI):** PySide6 / Qt 6 (recommended, Material Design 3 UI) or PyGObject + GTK 3 (automatic fallback)
  - Arch / CachyOS / Manjaro: `sudo pacman -S pyside6` *(or `python-gobject gtk3`)*
  - Debian / Ubuntu: `sudo apt install python3-pyside6.qtwidgets` *(or `python3-gi gir1.2-gtk-3.0`)*
  - Fedora: `sudo dnf install python3-pyside6` *(or `python3-gobject gtk3`)*
- Keyboard connected via **USB cable** (`1a2c:2002`)

---

## Installation / Kurulum

```bash
git clone https://github.com/PASTRAWA/eva7-rgb4linux.git
cd eva7-rgb4linux
sudo ./install.sh
```

What `install.sh` does:
1. Installs [`udev/70-gamepower-eva7.rules`](udev/70-gamepower-eva7.rules) to `/etc/udev/rules.d/` so you never need `sudo` to control your keyboard.
2. Creates `~/.local/bin/eva7-rgb` CLI command.
3. Adds a **GamePower EVA 7 RGB** desktop launcher entry.

Verify permissions (`RW OK`):
```bash
eva7-rgb status
```
*(If permissions still show denied, unplug and replug the keyboard USB cable once.)*

### Uninstall / Kaldırma
```bash
sudo ./uninstall.sh
```

---

## Usage / Kullanım

### Launch the GUI / Grafik Arayüzü Aç
```bash
eva7-rgb gui
```

### CLI Examples / Komut Satırı Örnekleri
```bash
# List all presets, animations, palettes, and hardware modes
eva7-rgb list

# Apply a color combination & save permanently to keyboard flash (Mode 11)
eva7-rgb preset cyberpunk --save
eva7-rgb preset ice-fire --save
eva7-rgb preset gamer-fps --brightness 255 --save

# Custom multi-color directional gradient
eva7-rgb gradient "#ff0066,#8800ff,#00ffff" --angle 35 --save

# Zone-based custom theme
eva7-rgb zones --base "#101030" --wasd "#00ffdd" --arrows "#ff0066" --fkeys "#ffaa00" --save

# Real-time live animations (MI_03 streaming)
eva7-rgb animate plasma --palette aurora --speed 1.2 --brightness 255
eva7-rgb animate wave --colors "#ff0077,#00eeff,#ffee00" --speed 1.0
eva7-rgb animate fire
eva7-rgb animate matrix-rain

# Real-time reactive typing modes (activates on every keypress!)
eva7-rgb reactive ripple --palette cyberpunk --speed 1.1
eva7-rgb reactive fade --palette aurora --bg 10
eva7-rgb reactive cross --colors "#ff0066,#00ffff"
eva7-rgb reactive heatmap --palette fire

# Screen Ambilight / Screen Sync (Wayland Portal PipeWire or X11)
eva7-rgb ambilight full-screen --saturation 1.5 --smoothing 0.45
eva7-rgb ambilight bottom-edge --saturation 1.7
eva7-rgb ambilight dominant

# PipeWire Sound & Music Visualizer (system audio or microphone)
eva7-rgb audio spectrum --palette cyberpunk
eva7-rgb audio center-bars --palette aurora --sensitivity 1.3
eva7-rgb audio bass-pulse --source system --palette fire
eva7-rgb audio vu-meter --source mic --sensitivity 1.5

# Built-in hardware modes (0x88 / 0x89)
eva7-rgb hw rotating-storm --brightness 255 --speed 4
eva7-rgb hw always-on --color "#00ffcc" --brightness 255
eva7-rgb hw heartbeat --color "#ff0066" --speed 3 --brightness 220

# Factory reset lighting
eva7-rgb reset
```

### Autostart on Boot / Açılışta Otomatik Başlatma (`systemd --user`)
Live animations can run automatically in the background as a user service (even surviving USB unplug/replug!):
```bash
# Enable autostart with a live animation, reactive typing, or PipeWire music visualizer
eva7-rgb autostart enable --animate plasma --palette aurora --speed 1.2 --brightness 255
eva7-rgb autostart enable --reactive ripple --palette cyberpunk --bg 8 --brightness 255
eva7-rgb autostart enable --ambilight full-screen --saturation 1.5 --smoothing 0.45 --brightness 255
eva7-rgb autostart enable --audio spectrum --source system --palette cyberpunk

# Or autostart with a custom color gradient / preset
eva7-rgb autostart enable --preset cyberpunk --brightness 255
eva7-rgb autostart enable --gradient "#ff0066,#00ffff" --angle 35

# Check status or disable
eva7-rgb autostart status
eva7-rgb autostart disable
```
You can also enable/disable autostart directly with one click inside `eva7-rgb gui`.

---

## Protocol Documentation

Full USB HID protocol notes (interface layout, `0x88`, `0x89`, `0x8B`, `0xF0 0xF4 0x01`, and `0xF1` frame formats) are documented in [`PROTOCOL.md`](PROTOCOL.md).

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Legal & Credits

- Independent interoperability project built for hardware owned by the author. Not affiliated with or endorsed by GamePower.
- Contains **no proprietary vendor binaries, firmware, or assets** — 100% original code and factual protocol documentation.
- Prior hardware research reference: [abdirisaqosman/gamepower-eva7-linux](https://github.com/abdirisaqosman/gamepower-eva7-linux).

## License

MIT — see [`LICENSE`](LICENSE).
