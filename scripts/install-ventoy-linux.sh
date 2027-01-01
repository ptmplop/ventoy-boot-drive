#!/bin/bash
# Install Ventoy to a whole disk from Linux.
#
# Runs Ventoy's own Ventoy2Disk.sh with its defaults (MBR style, Secure Boot
# support on, exFAT data partition labelled "Ventoy") behind a typed confirmation,
# and makes up for what that script leaves out:
#   - It looks only at mounts, so it would erase a disk that LVM, LUKS, RAID, ZFS
#     or swap is using, such as the system's own. This refuses those.
#   - udev re-reads the partition table after every write to the disk, and while it
#     does, /dev/sdX1 is briefly gone. Ventoy2Disk.sh then skips formatting it and
#     still reports success. A lock on the disk keeps udev away until it is done.
#   - It doesn't notice failed writes. The result is compared with the release.
#
# Usage: sudo scripts/install-ventoy-linux.sh "$(scripts/get-ventoy.sh)" /dev/sdX
# ERASES the whole disk. Set VENTOY_YES=1 to skip the typed confirmation, and
# VENTOY_ANY_DISK=1 to allow a disk that is not a USB drive or memory card.

set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
VDIR=${1:?usage: $0 <ventoy-linux-dir> /dev/sdX}
DISK=${2:?usage: $0 <ventoy-linux-dir> /dev/sdX}

die() { echo "error: $*" >&2; exit 1; }

for f in Ventoy2Disk.sh boot/boot.img boot/core.img.xz ventoy/ventoy.disk.img.xz ventoy/version; do
    [ -f "$VDIR/$f" ] || die "$VDIR/$f not found"
done
VDIR=$(cd "$VDIR" && pwd)

[ -b "$DISK" ] || die "$DISK is not a disk"
DISK=$(readlink -f "$DISK")    # so /dev/disk/by-id/... names work too
NAME=${DISK#/dev/}
field() { lsblk -dno "$1" "$DISK" | sed 's/^ *//; s/ *$//'; }
case $(field TYPE) in
    disk|loop) ;;
    part) die "$DISK is a partition; give the whole disk" ;;
    *) die "$DISK is not a whole disk" ;;
esac
[ "$(id -u)" = 0 ] || die "writing to a disk needs root; run this with sudo"
[ "$(field RO)" = 0 ] || die "$DISK is write-protected"
[ "$(field LOG-SEC)" = 512 ] || die "only 512-byte-sector disks are supported"
sectors=$(blockdev --getsz "$DISK")
[ "$sectors" -le 4294967296 ] || die "disk is over 2 TiB; MBR style cannot address it"
[ "$sectors" -gt $((65536 * 2)) ] || die "disk too small"

# Refuse a disk this system is using, before anything is unmounted.
while read -r dev type; do
    case $type in
        disk|loop|part) ;;
        *) die "$DISK is in use: $dev ($type) is on it" ;;
    esac
done < <(lsblk -lnpo NAME,TYPE "$DISK")
mounts() {
    lsblk -lnpo NAME "$DISK" | while read -r dev; do findmnt -no TARGET -S "$dev" || true; done
}
while read -r target; do
    case $target in
        /|/boot|/boot/*|/efi|/usr|/var|/home) die "$DISK is the disk this system runs from ($target is on it)" ;;
    esac
done < <(mounts)
tran=$(field TRAN)
case $tran,$(field RM),$NAME in
    usb,*|*,1,*|*,mmcblk*) ;;
    *) [ "${VENTOY_ANY_DISK:-}" = 1 ] || die "$DISK is not a USB drive or memory card${tran:+ (it is $tran)}; set VENTOY_ANY_DISK=1 if you are sure" ;;
esac

echo "Ventoy $(cat "$VDIR/ventoy/version") -> $DISK"
echo "  device : $(field MODEL) ${tran:+($tran)}"
echo "  size   : $(field SIZE)"
echo "  holds  :"
lsblk -no NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT "$DISK" | sed 's/^/    /'
if [ "${VENTOY_YES:-}" != 1 ]; then
    echo
    echo "ALL DATA ON $DISK WILL BE LOST."
    printf 'Type the disk name (%s) to continue: ' "$NAME"
    read -r answer || true
    [ "$answer" = "$NAME" ] || die "aborted"
fi

# Ventoy2Disk.sh can't unmount a path with a space in it, such as a stick's label.
while read -r target; do
    [ -z "$target" ] || umount "$target" || die "could not unmount $target; close what is using it and try again"
done < <(mounts)
# An exclusive open fails while anything in the kernel still holds the disk.
/usr/bin/python3 -I -c 'import os, sys; os.open(sys.argv[1], os.O_RDONLY | os.O_EXCL)' "$DISK" 2>/dev/null \
    || die "$DISK is still in use, by swap, ZFS or another program"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
log=$work/log
echo "Installing (a minute or two on a slow drive) ..."
exec 9<"$DISK"
flock 9    # https://systemd.io/BLOCK_DEVICE_LOCKING
# parted and partprobe wait for udev, which now waits for us: give them a no-op.
printf '#!/bin/sh\n' > "$work/udevadm"
chmod +x "$work/udevadm"
# Clear the old partition table and the start of the old data partition, so that
# a Ventoy already on the drive can't pass the check below for the new one.
dd if=/dev/zero of="$DISK" bs=1M count=2 conv=fsync status=none
blockdev --rereadpt "$DISK" 2>/dev/null || true
# -I: also over an earlier Ventoy. The typed name above answers its two questions.
if ! (cd "$VDIR" && printf 'y\ny\n' | PATH=$work:$PATH bash ./Ventoy2Disk.sh -I "$DISK") >"$log" 2>&1; then
    tail -n 20 "$log" >&2
    die "Ventoy2Disk.sh failed"
fi
echo "Checking the drive against the release ..."
if ! /usr/bin/python3 -I "$HERE/check-drive.py" "$VDIR" "$DISK"; then
    tail -n 20 "$log" >&2
    die "$DISK does not match the release; try again, and if it repeats, try another drive"
fi
exec 9<&-
blockdev --rereadpt "$DISK" 2>/dev/null || true    # let udev and the desktop see the result
udevadm settle 2>/dev/null || true

part1=$(lsblk -lnpo NAME "$DISK" | sed -n 2p)
echo
echo "Ventoy $(cat "$VDIR/ventoy/version") installed to $DISK."
echo "Open the Ventoy drive in your file manager to mount it, or run: udisksctl mount -b $part1"
