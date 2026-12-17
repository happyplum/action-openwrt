#!/usr/bin/env bash
set -euo pipefail

# Keep the board's bootloader, partition table and fwtool metadata generation.
image=include/image.mk
anchor='^TARGET_FILESYSTEMS := $(fs-types-y)$'
grep -qx 'CONFIG_TARGET_rockchip_armv8=y' .config
grep -q "$anchor" "$image"
cp "$(dirname "$0")/rockchip-f2fs.mk" include/rockchip-f2fs.mk
sed -i "/$anchor/i include \$(INCLUDE_DIR)/rockchip-f2fs.mk" "$image"
