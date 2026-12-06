#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_USER="${SUDO_USER:-$USER}"
TARGET_HOME="$(eval echo "~${TARGET_USER}")"

echo "[1/4] udev kuralı kuruluyor (/etc/udev/rules.d/70-gamepower-eva7.rules)..."
if [[ $EUID -ne 0 ]]; then
    echo "Bu betiği root olarak çalıştırın: sudo ./install.sh"
    exit 1
fi

rm -f /etc/udev/rules.d/99-gamepower-eva7.rules
install -m 644 "${SCRIPT_DIR}/udev/70-gamepower-eva7.rules" /etc/udev/rules.d/70-gamepower-eva7.rules
udevadm control --reload-rules
udevadm trigger --action=add --subsystem-match=hidraw

echo "[2/4] CLI kısayolu oluşturuluyor (${TARGET_HOME}/.local/bin/eva7-rgb)..."
chmod +x "${SCRIPT_DIR}/eva7-rgb"
install -d -o "${TARGET_USER}" -g "${TARGET_USER}" "${TARGET_HOME}/.local/bin"
ln -sf "${SCRIPT_DIR}/eva7-rgb" "${TARGET_HOME}/.local/bin/eva7-rgb"
chown -h "${TARGET_USER}:${TARGET_USER}" "${TARGET_HOME}/.local/bin/eva7-rgb"

echo "[3/4] Masaüstü başlatıcı kuruluyor..."
APP_DIR="${TARGET_HOME}/.local/share/applications"
install -d -o "${TARGET_USER}" -g "${TARGET_USER}" "${APP_DIR}"
cat > "${APP_DIR}/eva7-rgb.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=GamePower EVA 7 RGB
Comment=GamePower EVA 7 Linux Custom RGB Driver
Exec=${TARGET_HOME}/.local/bin/eva7-rgb gui
Icon=input-keyboard
Terminal=false
Categories=Utility;Settings;HardwareSettings;
EOF
chown "${TARGET_USER}:${TARGET_USER}" "${APP_DIR}/eva7-rgb.desktop"

echo "[4/4] systemd --user servis şablonu kuruluyor..."
SYSTEMD_DIR="${TARGET_HOME}/.config/systemd/user"
install -d -o "${TARGET_USER}" -g "${TARGET_USER}" "${SYSTEMD_DIR}"
install -m 644 -o "${TARGET_USER}" -g "${TARGET_USER}" "${SCRIPT_DIR}/systemd/eva7-rgb.service" "${SYSTEMD_DIR}/eva7-rgb.service"

echo ""
echo "Kurulum tamamlandı! Artık sudo olmadan kullanabilirsiniz:"
echo "  eva7-rgb status"
echo "  eva7-rgb preset cyberpunk --save"
echo "  eva7-rgb animate plasma --palette aurora"
echo "  eva7-rgb autostart enable --animate plasma --palette aurora"
echo "  eva7-rgb gui"
