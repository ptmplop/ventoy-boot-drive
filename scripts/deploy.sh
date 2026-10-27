#!/bin/bash
# Copy build/ventoy/ (theme + ventoy.json) onto a Ventoy drive's data partition.
#   deploy.sh /Volumes/Ventoy
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:?usage: $0 /Volumes/Ventoy}
DEST=${DEST%/}
SRC=$ROOT/build/ventoy

[ -f "$SRC/ventoy.json" ] || { echo "error: $SRC is empty; run theme/build.sh first" >&2; exit 1; }
[ -d "$DEST" ] || { echo "error: $DEST is not mounted" >&2; exit 1; }
fs=$(diskutil info "$DEST" 2>/dev/null | sed -n 's/^ *File System Personality: *//p')
[ "$fs" = "ExFAT" ] || { echo "error: $DEST is not an exFAT volume (got '$fs')" >&2; exit 1; }

# Replace only the folder Ventoy reads its config from; ISOs are never touched.
# macOS still leaves ._ AppleDouble files on exFAT even with cp -X, so sweep them.
rm -rf "${DEST:?}/ventoy"
cp -RX "$SRC" "$DEST/ventoy"
find "$DEST/ventoy" -name '._*' -type f -delete
echo "deployed $(find "$DEST/ventoy" -type f | wc -l | tr -d ' ') files to $DEST/ventoy"
