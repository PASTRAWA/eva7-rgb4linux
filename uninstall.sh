#!/usr/bin/env bash
set -euo pipefail

TARGET_USER="${SUDO_USER:-$USER}"
TARGET_HOME="$(eval echo "~${TARGET_USER}")"

if [[ $EUID -ne 0 ]]; then
    echo "Bu betiği root olarak çalıştırın: sudo ./uninstall.sh"
    exit 1
fi

echo "[1/3] udev kuralı kaldırılıyor..."
rm -f /etc/udev/rules.d/70-gamepower-eva7.rules /etc/udev/rules.d/99-gamepower-eva7.rules
udevadm control --reload-rules
udevadm trigger --action=add --subsystem-match=hidraw

echo "[2/3] CLI kısayolu kaldırılıyor..."
rm -f "${TARGET_HOME}/.local/bin/eva7-rgb"

echo "[3/3] Masaüstü başlatıcı kaldırılıyor..."
rm -f "${TARGET_HOME}/.local/share/applications/eva7-rgb.desktop"

echo "Kaldırma tamamlandı."
