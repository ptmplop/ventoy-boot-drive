#!/bin/bash
# Install Ventoy to a whole disk from macOS.
#
# Mirrors Ventoy2Disk.sh -i with its defaults (MBR style, secure boot support
# on, exFAT data partition labelled "Ventoy"), using only macOS tools:
#   sector 0          boot.img code + disk UUID (384) + signature (440) + MBR table
#   sectors 1-2047    core.img
#   partition 1       2048 .. end-of-disk minus 32 MiB (4K aligned), type 07, active, exFAT
#   partition 2       last 65536 sectors, type EF, raw copy of ventoy.disk.img (VTOYEFI)
#
# Usage: sudo scripts/install-ventoy-macos.sh "$(scripts/get-ventoy.sh)" /dev/diskN
# ERASES the whole disk. Set VENTOY_YES=1 to skip the typed confirmation.

set -euo pipefail

VDIR=${1:?usage: $0 <ventoy-linux-dir> /dev/diskN}
DISK=${2:?usage: $0 <ventoy-linux-dir> /dev/diskN}
DISK=${DISK%/}
ID=${DISK#/dev/}
RAW=/dev/r$ID
VENTOY_SECTOR_NUM=65536

die() { echo "error: $*" >&2; exit 1; }

for f in boot/boot.img boot/core.img.xz ventoy/ventoy.disk.img.xz ventoy/version; do
    [ -f "$VDIR/$f" ] || die "$VDIR/$f not found"
done
command -v xz >/dev/null || PATH=$PATH:/opt/homebrew/bin:/usr/local/bin
command -v xz >/dev/null || die "xz not found (brew install xz)"

info=$(diskutil info "$ID") || die "$DISK is not a disk"
field() { printf '%s\n' "$info" | sed -n "s|^ *$1: *||p" | head -1; }
[ "$(field Whole)" = "Yes" ] || die "$DISK is a partition; give the whole disk"
[ "$(field 'Device Block Size')" = "512 Bytes" ] || die "only 512-byte-sector disks are supported"
bytes=$(field 'Disk Size' | sed -n 's/.*(\([0-9]*\) Bytes).*/\1/p')
[ -n "$bytes" ] || die "could not read disk size"
sectors=$((bytes / 512))
[ "$sectors" -le 4294967296 ] || die "disk is over 2 TiB; MBR style cannot address it"
[ "$sectors" -gt $((VENTOY_SECTOR_NUM * 2)) ] || die "disk too small"

part1_start=2048
part1_end=$((sectors - VENTOY_SECTOR_NUM - 1))
part2_start=$((part1_end + 1))
mod=$((part2_start % 8))
part1_end=$((part1_end - mod))
part2_start=$((part1_end + 1))
part1_size=$((part1_end - part1_start + 1))

# 4K-aligned partition start lets partition 2 go down in 4 KiB writes.
[ $((part2_start % 8)) -eq 0 ] || die "alignment bug"

echo "Ventoy $(cat "$VDIR/ventoy/version") -> $DISK"
echo "  device : $(field 'Device / Media Name')"
echo "  size   : $(field 'Disk Size')"
echo "  part1  : $part1_start..$part1_end ($part1_size sectors, exFAT 'Ventoy')"
echo "  part2  : $part2_start..$((part2_start + VENTOY_SECTOR_NUM - 1)) (VTOYEFI)"
if [ "${VENTOY_YES:-}" != 1 ]; then
    echo
    echo "ALL DATA ON $DISK WILL BE LOST."
    printf 'Type the disk identifier (%s) to continue: ' "$ID"
    read -r answer
    [ "$answer" = "$ID" ] || die "aborted"
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

xz -dc "$VDIR/boot/core.img.xz" > "$work/core.img"
xz -dc "$VDIR/ventoy/ventoy.disk.img.xz" > "$work/ventoy.disk.img"
[ "$(wc -c < "$work/core.img")" -eq $((2047 * 512)) ] || die "unexpected core.img size"
[ "$(wc -c < "$work/ventoy.disk.img")" -eq $((VENTOY_SECTOR_NUM * 512)) ] || die "unexpected ventoy.disk.img size"

# Sector 0: boot code, random disk UUID and signature, two-entry partition table.
/usr/bin/python3 -I - "$VDIR/boot/boot.img" "$work/mbr.bin" \
    "$part1_start" "$part1_size" "$part2_start" "$VENTOY_SECTOR_NUM" <<'EOF'
import os, struct, sys
boot, out = sys.argv[1], sys.argv[2]
p1s, p1n, p2s, p2n = map(int, sys.argv[3:7])
mbr = bytearray(open(boot, "rb").read()[:446])
mbr[384:400] = os.urandom(16)                    # Ventoy disk UUID
mbr[440:444] = os.urandom(4)                     # MBR disk signature
def entry(active, ptype, start, count):
    # CHS fields saturated; every firmware Ventoy targets boots via LBA.
    return struct.pack("<B3sB3sII", active, b"\xfe\xff\xff", ptype, b"\xfe\xff\xff", start, count)
mbr += entry(0x80, 0x07, p1s, p1n)
mbr += entry(0x00, 0xEF, p2s, p2n)
mbr += bytes(32)
mbr += b"\x55\xaa"
assert len(mbr) == 512
open(out, "wb").write(mbr)
EOF

echo "Unmounting $DISK ..."
diskutil unmountDisk force "$ID" >/dev/null

echo "Writing boot sectors ..."
dd if=/dev/zero of="$RAW" bs=32768 count=1 2>/dev/null
dd if="$work/core.img" of="$RAW" bs=512 seek=1 count=2047 conv=notrunc 2>/dev/null
echo "Writing VTOYEFI partition ..."
dd if="$work/ventoy.disk.img" of="$RAW" bs=4096 seek=$((part2_start / 8)) conv=notrunc 2>/dev/null
# The partition table goes last, so macOS only reprobes a complete layout.
echo "Writing partition table ..."
dd if="$work/mbr.bin" of="$RAW" bs=512 count=1 conv=notrunc 2>/dev/null
sync

echo "Waiting for macOS to see the new partitions ..."
for _ in 1 2 3 4 5 6 7 8 9 10; do
    [ -e "/dev/${ID}s1" ] && [ -e "/dev/${ID}s2" ] && break
    sleep 1
done
[ -e "/dev/${ID}s1" ] || die "/dev/${ID}s1 did not appear; unplug and replug, then format it exFAT with: newfs_exfat -b 131072 -v Ventoy /dev/r${ID}s1"
offset=$(diskutil info "${ID}s1" | sed -n 's/^ *Partition Offset: *\([0-9]*\) Bytes.*/\1/p')
[ "$offset" = 1048576 ] || die "${ID}s1 is at offset '$offset', expected 1048576"

diskutil unmountDisk force "$ID" >/dev/null 2>&1 || true
echo "Formatting partition 1 as exFAT ..."
# 128 KiB clusters, as Ventoy2Disk.sh uses for disks over 32 GB.
if [ "$sectors" -gt $((32 * 2097152)) ]; then cluster=131072; else cluster=32768; fi
newfs_exfat -b "$cluster" -v Ventoy "/dev/r${ID}s1"

diskutil mount "${ID}s1" >/dev/null 2>&1 || true
echo
echo "Ventoy $(cat "$VDIR/ventoy/version") installed to $DISK."
diskutil list "$ID"
