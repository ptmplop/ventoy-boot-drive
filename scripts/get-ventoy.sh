#!/bin/bash
# Download the Ventoy Linux release pinned in catalog.json, verify its SHA-256,
# unpack it under .cache/ and print the unpacked directory. For macOS and Linux;
# install-ventoy-windows.ps1 fetches the Windows release itself.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
read -r VERSION SHA < <(/usr/bin/python3 -I -c '
import json, sys
v = json.load(open(sys.argv[1], encoding="utf-8"))["ventoy"]
print(v["version"], v["sha256"])' "$ROOT/catalog.json")

CACHE=$ROOT/.cache
DIR=$CACHE/ventoy-$VERSION
TARBALL=$CACHE/ventoy-$VERSION-linux.tar.gz

# macOS has shasum, most Linux systems only sha256sum.
sha256() { if command -v sha256sum >/dev/null; then sha256sum; else shasum -a 256; fi | cut -d' ' -f1; }

if [ ! -f "$DIR/boot/boot.img" ]; then
    mkdir -p "$CACHE"
    curl -fsSL -o "$TARBALL" \
        "https://github.com/ventoy/Ventoy/releases/download/v$VERSION/ventoy-$VERSION-linux.tar.gz"
    got=$(sha256 < "$TARBALL")
    if [ "$got" != "$SHA" ]; then
        rm -f "$TARBALL"
        echo "error: ventoy-$VERSION-linux.tar.gz SHA-256 $got does not match catalog.json ($SHA)" >&2
        exit 1
    fi
    # Unpack aside and rename, so an interrupted run never leaves half a release behind.
    rm -rf "$DIR" "$DIR.part"
    mkdir "$DIR.part"
    tar -xzf "$TARBALL" -C "$DIR.part"
    mv "$DIR.part/ventoy-$VERSION" "$DIR"
    rmdir "$DIR.part"
fi
echo "$DIR"
