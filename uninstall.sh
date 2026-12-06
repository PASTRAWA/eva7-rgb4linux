#!/usr/bin/env bash
set -euo pipefail

TARGET_USER="${SUDO_USER:-$USER}"
TARGET_HOME="$(eval echo "~${TARGET_USER}")"

if [[ $EUID -ne 0 ]]; then
    echo "Bu betiği root olarak çalıştırın: sudo ./uninstall.sh"
    exit 1
fi

echo "[1/4] udev kuralı kaldırılıyor..."
rm -f /etc/udev/rules.d/70-gamepower-eva7.rules /etc/udev/rules.d/99-gamepower-eva7.rules
udevadm control --reload-rules
udevadm trigger --action=add --subsystem-match=hidraw

echo "[2/4] CLI kısayolu kaldırılıyor..."
rm -f "${TARGET_HOME}/.local/bin/eva7-rgb"

echo "[3/4] Masaüstü başlatıcı kaldırılıyor..."
rm -f "${TARGET_HOME}/.local/share/applications/eva7-rgb.desktop"

echo "[4/4] systemd --user servisi kaldırılıyor..."
su - "${TARGET_USER}" -c "systemctl --user disable --now eva7-rgb.service" 2>/dev/null || true
rm -f "${TARGET_HOME}/.config/systemd/user/eva7-rgb.service"

echo "Kaldırma tamamlandı."
