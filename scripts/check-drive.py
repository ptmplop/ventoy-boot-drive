#!/usr/bin/env python3
"""Check that a drive carries a complete Ventoy install.

Compares it with the Ventoy release it was made from: the boot code, the core
image (sectors 1-2047) and the VTOYEFI partition byte for byte, and the partition
table and exFAT volume against the layout every Ventoy installer creates. Only
reads. Works for drives set up by any of the three installers.

    sudo scripts/check-drive.py "$(scripts/get-ventoy.sh)" /dev/sdX       # Linux
    sudo scripts/check-drive.py "$(scripts/get-ventoy.sh)" /dev/rdiskN    # macOS
    py scripts\\check-drive.py .cache\\windows\\ventoy-X.Y.Z \\\\.\\PhysicalDriveN    # Windows, as administrator
"""
import lzma, os, struct, sys

SECTOR = 512
PART1_START = 2048
VTOYEFI_SECTORS = 65536


def read(disk, sector, count):
    """Read whole sectors: raw devices on macOS and Windows refuse anything else."""
    disk.seek(sector * SECTOR)
    data = b""
    while len(data) < count * SECTOR:
        block = disk.read(min(1 << 20, count * SECTOR - len(data)))
        if not block:
            break
        data += block
    return data


def exfat(disk, start):
    """(label, cluster size in bytes) of the exFAT volume at a sector, or None."""
    boot = read(disk, start, 1)
    if boot[3:11] != b"EXFAT   " or boot[108] != 9:
        return None
    heap, _, root = struct.unpack_from("<III", boot, 88)
    cluster = 1 << boot[109]                      # in sectors
    entries = read(disk, start + heap + (root - 2) * cluster, cluster)
    for i in range(0, len(entries), 32):
        if entries[i] == 0x83:                    # volume label entry
            return entries[i + 2:i + 2 + 2 * entries[i + 1]].decode("utf-16-le"), cluster * SECTOR
    return "", cluster * SECTOR


def contains(part, image):
    """Whether a FAT16 partition still holds everything its image came with.

    Windows adds a System Volume Information folder to every FAT volume it mounts, so
    a drive that has been in a Windows PC differs where the image has free space.
    """
    per_cluster, reserved, fats, root_entries, _, _, fat_sectors = struct.unpack_from("<BHBHHBH", image, 13)
    table, root = reserved * SECTOR, (reserved + fats * fat_sectors) * SECTOR
    data, cluster = root + root_entries * 32, per_cluster * SECTOR
    part = bytearray(part)
    def ignore(start, size):
        part[start:start + size] = image[start:start + size]
    ignore(0x25, 1)                               # "not cleanly unmounted" flag, here and
    for i in range(fats):                         # in the second entry of each table
        ignore(table + i * fat_sectors * SECTOR + 2, 2)
    for entry in range(table, root, 2):
        if image[entry:entry + 2] == b"\0\0":     # a free cluster
            ignore(entry, 2)
            if entry < table + fat_sectors * SECTOR:
                ignore(data + ((entry - table) // 2 - 2) * cluster, cluster)
    for entry in range(root, data, 32):
        if not image[entry]:                      # an unused place in the root folder
            ignore(entry, 32)
    return part == image


def check(release, disk):
    """Yield (ok, what) for every part of the install."""
    def unpacked(name):
        with lzma.open(os.path.join(release, *name.split("/"))) as f:
            return f.read()
    with open(os.path.join(release, "boot", "boot.img"), "rb") as f:
        boot = f.read()
    mbr = read(disk, 0, 1)
    if mbr[510:] != b"\x55\xaa":
        yield False, "no boot record in sector 0"
        return
    # Every drive gets its own UUID (384-399) and disk signature (440-443).
    blank = lambda b: b[:384] + bytes(16) + b[400:440] + bytes(4) + b[444:446]
    yield blank(mbr) == blank(boot), "boot code"
    yield any(mbr[384:400]) and any(mbr[440:444]), "disk UUID and signature are set"
    yield read(disk, 1, 2047) == unpacked("boot/core.img.xz"), "core image in sectors 1-2047"

    (active1, type1, start1, size1), (active2, type2, start2, size2) = (
        struct.unpack_from("<B3xB3xII", mbr, 446 + 16 * i) for i in (0, 1))
    yield (active1, type1, start1) == (0x80, 0x07, PART1_START), f"partition 1 is bootable, type 07, from sector {PART1_START}"
    yield ((active2, type2, start2, size2) == (0, 0xEF, start1 + size1, VTOYEFI_SECTORS) and start2 % 8 == 0,
           f"partition 2 is type EF, {VTOYEFI_SECTORS} sectors, straight after partition 1")
    yield mbr[478:510] == bytes(32), "no other partitions"
    part, image = read(disk, start2, VTOYEFI_SECTORS), unpacked("ventoy/ventoy.disk.img.xz")
    if part == image:
        yield True, "VTOYEFI partition"
    else:
        yield len(part) == len(image) and contains(part, image), "VTOYEFI partition, apart from files added to it"
    volume = exfat(disk, start1)
    yield volume is not None and volume[0] == "Ventoy", (
        f"data partition is exFAT, labelled Ventoy, {size1 * SECTOR / 2 ** 30:.1f} GiB"
        + (f", {volume[1] // 1024} KiB clusters" if volume else ""))


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    release, device = sys.argv[1:]
    with open(device, "rb", buffering=0) as disk:
        if hasattr(os, "posix_fadvise"):          # Linux: read the drive itself, not the page cache
            os.posix_fadvise(disk.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        bad = 0
        for ok, what in check(release, disk):
            print(f"  {'ok ' if ok else 'BAD'}  {what}")
            bad += not ok
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
