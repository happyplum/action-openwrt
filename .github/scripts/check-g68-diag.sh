#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C

board="$(cd "$(dirname "$0")/../../NSY-G68-PLUS" && pwd)"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
disk="$work/disk.img"

# OpenWrt appends fwtool metadata after the gzip stream.
gzip -dc -- "$1" > "$disk" 2>"$work/gzip.log" || {
    if [[ $? != 2 ]] || ! grep -Fq 'decompression OK, trailing garbage ignored' "$work/gzip.log"; then
        cat "$work/gzip.log" >&2
        exit 1
    fi
}

# Read the second MBR entry and let debugfs open ext4 at its byte offset.
read -r magic < <(od -An --endian=little -tx2 -j510 -N2 "$disk")
read -r start count < <(od -An --endian=little -tu4 -j470 -N8 "$disk")
if [[ $magic != aa55 ]] || (( start == 0 || count == 0 || (start + count) * 512 > $(stat -c%s "$disk") )); then
    echo "Invalid G68-PLUS root partition" >&2
    exit 1
fi
root="$disk?offset=$((start * 512))"
debugfs -R stats "$root" | awk -v sectors="$count" '
    /^Block count:/ { blocks=$3 }
    /^Block size:/ { size=$3 }
    END { exit !(blocks > 0 && size > 0 && blocks * size <= sectors * 512) }
'

check_program() {
    debugfs -R "stat $1" "$root" | grep -E 'Type: regular +Mode: +0755' >/dev/null
    debugfs -R "cat $1" "$root" | cmp - "$board/diagnostics/$2"
}
check_program /etc/init.d/g68-dsa-diag g68-dsa-diag.init
check_program /usr/sbin/g68-dsa-diag g68-dsa-diag.sh
debugfs -R 'stat /etc/rc.d/S19g68-dsa-diag' "$root" | grep -Fx 'Fast link dest: "../init.d/g68-dsa-diag"' >/dev/null
debugfs -R 'cat /etc/board.d/02_network' "$root" | cmp - \
    "$board/userpatches/target/linux/rockchip/armv8/base-files/etc/board.d/02_network.dsa"

hash=$(sha256sum < "$1")
printf 'partition=2\nsector_size_bytes=512\n'
printf 'start_lba=%d (0x%X)\nsector_count=%d (0x%X)\n' "$start" "$start" "$count" "$count"
printf 'image=%s\nsha256=%s\ncommit=%s\n' "${1##*/}" "${hash%% *}" "${GITHUB_SHA:-local}"
