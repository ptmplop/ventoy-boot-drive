#!/bin/bash
# Build the theme and ventoy.json into build/ventoy/ inside the builder container,
# so nothing (rsvg, ImageMagick, grub-mkfont, Inter) needs installing on the host.
# theme/build.sh --docs builds the version-free variant for screenshots instead.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(dirname "$HERE")
IMAGE=ventoy-theme-builder

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    docker build -q -t "$IMAGE" "$HERE" >/dev/null
fi
in_container() { docker run --rm -v "$ROOT:$ROOT" -w "$ROOT" "$IMAGE" "$@"; }

status=0
in_container python3 theme/build.py "$@" || status=$?
# The container runs as root, so on Linux root would own build/. Hand it to the repo's owner.
[ "$(uname)" != Linux ] || in_container chown -R --reference=. build
exit $status
