#!/bin/bash
# Build the theme, put it on a throwaway 8 GB Ventoy test disk with stub ISOs at
# the catalog's paths, boot it in QEMU and save screenshots of the menu.
#   theme/preview.sh [bios|uefi] [docs]
# Screenshots land in .cache/preview/shot-*.png. Needs qemu (brew install qemu);
# no root: the test disk is a sparse file attached with hdiutil.
#
# docs: boot the version-free build (theme/build.sh --docs), paint Ventoy's own
# version label out with the background it sits on, and write the result to
# docs/screenshots/. Nothing in those shots changes when an ISO or Ventoy is
# updated, so they only need retaking when the theme or the folders change.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
P=$ROOT/.cache/preview
MODE=bios DOCS=
for a in "$@"; do
    case "$a" in
        bios|uefi) MODE=$a ;;
        docs) DOCS=1 ;;
        *) echo "usage: $0 [bios|uefi] [docs]" >&2; exit 2 ;;
    esac
done
SRC=$ROOT/build/ventoy${DOCS:+-docs}
QEMU_SHARE=$(dirname "$(command -v qemu-system-x86_64)")/../share/qemu
mkdir -p "$P"

delay() { perl -e "select(undef,undef,undef,$1)"; }

"$ROOT/theme/build.sh" ${DOCS:+--docs} | grep -v '^fonts'
VDIR=$("$ROOT/scripts/get-ventoy.sh")

cd "$P"
[ -f disk.img ] || mkfile -n 8g disk.img
dev=$(hdiutil attach -imagekey diskimage-class=CRawDiskImage -nomount disk.img 2>/dev/null | head -1 | awk '{print $1}')
trap 'hdiutil detach "$dev" >/dev/null 2>&1 || true' EXIT
if [ ! -e "${dev}s2" ]; then
    VENTOY_YES=1 "$ROOT/scripts/install-ventoy-macos.sh" "$VDIR" "$dev" >/dev/null
fi
diskutil mount "${dev}s1" >/dev/null
mp=$(diskutil info "${dev}s1" | sed -n 's/^ *Mount Point: *//p')
case "$mp" in
    /Volumes/*) ;;
    *) echo "test volume not mounted" >&2; exit 1 ;;
esac
# A real Ventoy drive also mounts as "Ventoy"; never write to that one.
[ "$mp" != /Volumes/Ventoy ] || { echo "refusing: $mp may be a real drive" >&2; exit 1; }

# Start the stub tree from scratch so entries dropped from the catalog disappear.
find "$mp" -mindepth 1 -maxdepth 1 ! -name '.*' -exec rm -rf {} +
if [ ! -f stub.iso ]; then
    mkdir -p stubsrc && echo stub > stubsrc/readme.txt
    hdiutil makehybrid -quiet -iso -joliet -o stub.iso stubsrc
fi
/usr/bin/python3 -I -c 'import json,sys; c=json.load(open(sys.argv[1])); [print(i["path"]) for i in c["isos"] + c.get("extras", [])]' \
    "$ROOT/catalog.json" | while read -r iso; do
    mkdir -p "$mp$(dirname "$iso")"
    [ -f "$mp$iso" ] || cp -X stub.iso "$mp$iso"
done
# Extras sit in folders Ventoy must skip, exactly as fetch-isos.py leaves them.
/usr/bin/python3 -I -c 'import json,sys; [print(e["path"].split("/")[1]) for e in json.load(open(sys.argv[1])).get("extras", [])]' \
    "$ROOT/catalog.json" | sort -u | while read -r top; do
    touch "$mp/$top/.ventoyignore"
done
rm -rf "${mp:?}/ventoy"
cp -RX "$SRC" "$mp/ventoy"
hdiutil detach "$dev" >/dev/null
trap - EXIT

if [ -f qemu.pid ]; then kill "$(cat qemu.pid)" 2>/dev/null || true; fi
rm -f mon.sock shot-*.png
fw=()
if [ "$MODE" = uefi ]; then
    cp "$QEMU_SHARE/edk2-i386-vars.fd" vars.fd
    fw=(-machine q35
        -drive "if=pflash,format=raw,readonly=on,file=$QEMU_SHARE/edk2-x86_64-code.fd"
        -drive "if=pflash,format=raw,file=vars.fd")
fi
# Relative socket path: macOS caps unix socket paths at 104 bytes.
qemu-system-x86_64 -m 1024 ${fw[@]+"${fw[@]}"} -drive file=disk.img,format=raw,if=ide,snapshot=on \
    -display none -monitor unix:mon.sock,server,nowait -daemonize -pidfile "$P/qemu.pid"

mon() { (printf '%s\n' "$1"; delay 0.4) | nc -U mon.sock >/dev/null; }
keys() { for k in "$@"; do mon "sendkey $k"; delay 0.35; done; }
# -daemonize chdirs QEMU to /, so screendump needs an absolute path.
shot() { delay "${2:-1.5}"; mon "screendump $P/shot-$1.png -f png"; }

# Root folders sort as: Diagnostics, Disk, Linux, Network, pfSense, Proxmox, Rescue, Windows;
# /Linux as: .., AlmaLinux, Alpine, Debian, Slackware, Ubuntu. Each shot highlights
# an entry whose tip has no version in it.
delay 14
shot 1-root 0
keys down ret
delay 2
keys down down down
shot 2-disk-tools
keys esc
delay 2
keys home down down ret
delay 2
keys down
shot 3-linux
keys esc
delay 2
keys home down down down down down down down ret
delay 2
keys down down
shot 4-windows

kill "$(cat qemu.pid)" 2>/dev/null || true

if [ -n "$DOCS" ]; then
    # Ventoy draws "<version> BIOS|UEFI  www.ventoy.net" at ventoy_left/ventoy_top
    # (build.py), over nothing but background.png, which GRUB shows unscaled at
    # 1024x768. Pasting that strip of background.png back is pixel-exact.
    LX=30 LY=720 LABEL=260x40
    for s in 1-root 2-disk-tools 3-linux 4-windows; do
        docker run --rm -v "$ROOT:$ROOT" -w "$P" ventoy-theme-builder magick "shot-$s.png" \
            \( "$SRC/theme/pauls/background.png" -crop "$LABEL+$LX+$LY" +repage \) \
            -geometry "+$LX+$LY" -composite -strip "PNG24:$ROOT/docs/screenshots/${s#*-}.png"
    done
    ls -1 "$ROOT"/docs/screenshots/*.png
else
    ls -1 "$P"/shot-*.png
fi
