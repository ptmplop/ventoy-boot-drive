#!/bin/bash
# Copy build/ventoy/ (theme + ventoy.json) onto a Ventoy drive's data partition.
#   deploy.sh /Volumes/Ventoy        macOS
#   deploy.sh /media/you/Ventoy      Linux, or wherever the drive is mounted
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:?usage: $0 <where the Ventoy drive is mounted>}
DEST=${DEST%/}
SRC=$ROOT/build/ventoy

[ -f "$SRC/ventoy.json" ] || { echo "error: $SRC is empty; run theme/build.sh first" >&2; exit 1; }
[ -d "$DEST" ] || { echo "error: $DEST is not mounted" >&2; exit 1; }
if [ "$(uname)" = Darwin ]; then
    fs=$(diskutil info "$DEST" 2>/dev/null | sed -n 's/^ *File System Personality: *//p')
    copy=(cp -RX)
else
    # lsblk, because a FUSE driver mounts exFAT as "fuseblk".
    dev=$(findmnt -no SOURCE -M "$DEST" || true)
    fs=$([ -z "$dev" ] || lsblk -no FSTYPE "$dev" 2>/dev/null || true)
    copy=(cp -R)
fi
case $fs in
    ExFAT|exfat) ;;
    *) echo "error: $DEST is not a mounted exFAT volume (got '$fs')" >&2; exit 1 ;;
esac

# Replace only the folder Ventoy reads its config from; ISOs are never touched.
# macOS still leaves ._ AppleDouble files on exFAT even with cp -X, so sweep them.
rm -rf "${DEST:?}/ventoy"
"${copy[@]}" "$SRC" "$DEST/ventoy"
find "$DEST/ventoy" -name '._*' -type f -delete
echo "deployed $(find "$DEST/ventoy" -type f | wc -l | tr -d ' ') files to $DEST/ventoy"
