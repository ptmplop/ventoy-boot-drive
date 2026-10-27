#!/bin/bash
# Download the Ventoy Linux release pinned in catalog.json, verify its SHA-256,
# unpack it under .cache/ and print the unpacked directory.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
read -r VERSION SHA < <(/usr/bin/python3 -I -c '
import json, sys
v = json.load(open(sys.argv[1]))["ventoy"]
print(v["version"], v["sha256"])' "$ROOT/catalog.json")

CACHE=$ROOT/.cache
DIR=$CACHE/ventoy-$VERSION
TARBALL=$CACHE/ventoy-$VERSION-linux.tar.gz

if [ ! -f "$DIR/boot/boot.img" ]; then
    mkdir -p "$CACHE"
    curl -fsSL -o "$TARBALL" \
        "https://github.com/ventoy/Ventoy/releases/download/v$VERSION/ventoy-$VERSION-linux.tar.gz"
    got=$(shasum -a 256 "$TARBALL" | cut -d' ' -f1)
    if [ "$got" != "$SHA" ]; then
        rm -f "$TARBALL"
        echo "error: ventoy-$VERSION-linux.tar.gz SHA-256 $got does not match catalog.json ($SHA)" >&2
        exit 1
    fi
    tar -xzf "$TARBALL" -C "$CACHE"
fi
echo "$DIR"
