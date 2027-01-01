#!/usr/bin/env python3
"""Download the ISOs (and extras, such as driver discs) listed in catalog.json onto a Ventoy drive.

Each file is downloaded (resumably) to <name>.part next to its final path,
checked against the catalog's SHA-256, and only then renamed into place, so a
file with its final name is always a verified one. Entries without a URL
(licensed media) are copied by hand; they are reported as present or missing,
and --verify hashes them too when the catalog records a SHA-256.

Downloading never deletes anything. When an entry moves to a new version its
path changes, so the old file stays on the drive (and in the boot menu); each
run lists such files at the end, and --prune deletes exactly that list.

    fetch-isos.py /Volumes/Ventoy            # download what is missing
    fetch-isos.py /Volumes/Ventoy --verify   # also re-hash files already there
    fetch-isos.py /Volumes/Ventoy --only ubuntu --jobs 2
    fetch-isos.py /Volumes/Ventoy --prune    # delete files the catalog no longer lists

Runs on macOS, Linux and Windows. The drive is /Volumes/Ventoy on macOS, usually
/media/<you>/Ventoy or /run/media/<you>/Ventoy on Linux, and E: or so on Windows.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def on_drive(dest, path):
    """Where a catalog path such as /Linux/Ubuntu/x.iso is on the drive.

    Built with the platform's own separators: stale() compares these with what
    os.walk() finds, and on Windows a stray "/" would make every ISO look stale.
    """
    return os.path.join(dest, *path.strip("/").split("/"))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(iso, dest, verify):
    path = iso["path"]
    final = on_drive(dest, path)
    if not iso.get("url"):
        if not os.path.exists(final):
            return path, f"MISSING (manual: {iso['source']})"
        if verify and iso.get("sha256"):
            return path, "verified" if sha256(final) == iso["sha256"] else "CHECKSUM MISMATCH"
        return path, "present"
    if os.path.exists(final):
        if not verify or iso.get("unzip"):
            # Extracted ISOs have no published hash of their own; the zip was checked.
            return path, "present"
        return path, "verified" if sha256(final) == iso["sha256"] else "CHECKSUM MISMATCH"

    os.makedirs(os.path.dirname(final), exist_ok=True)
    part = os.path.join(os.path.dirname(final), iso["url"].rsplit("/", 1)[1] + ".part")
    r = subprocess.run(["curl", "-fsSL", "--retry", "5", "--retry-delay", "5", "-C", "-",
                        "-o", part, iso["url"]])
    if r.returncode != 0:
        return path, f"FAILED (curl exit {r.returncode}; rerun to resume)"
    got = sha256(part)
    if got != iso["sha256"]:
        os.remove(part)
        return path, f"FAILED (SHA-256 {got} != catalog)"
    if iso.get("unzip"):
        with zipfile.ZipFile(part) as z:
            member = next(n for n in z.namelist() if n.lower().endswith(".iso"))
            with z.open(member) as src, open(final + ".part", "wb") as out:
                while block := src.read(1 << 20):
                    out.write(block)
        os.replace(final + ".part", final)
        os.remove(part)
    else:
        os.replace(part, final)
    return path, "downloaded + verified"


def iso_tar():
    """The tar that can read an ISO, libarchive's bsdtar, or None.

    macOS and Windows ship it as plain tar. On Linux tar is GNU tar, which can't,
    and bsdtar is a package of its own. Full paths, because a GNU tar can come
    first in PATH on the other two as well (Homebrew, Git Bash).
    """
    if sys.platform == "darwin":
        return "/usr/bin/tar"
    if os.name == "nt":
        return shutil.which(os.path.join(os.environ["SystemRoot"], "System32", "tar.exe"))
    return shutil.which("bsdtar")


def finish_extra(extra, dest):
    """Hide an extra's folder from Ventoy's menu and unpack it if asked.

    Ventoy skips any directory containing a file named .ventoyignore, so a
    driver ISO stored there never shows up as a (non-bootable) menu entry.
    """
    top = on_drive(dest, extra["path"].lstrip("/").split("/")[0])
    open(os.path.join(top, ".ventoyignore"), "a").close()
    target = extra.get("extract_to")
    if not target:
        return None
    target = on_drive(dest, target)
    if os.path.isdir(target):
        return None
    tar = iso_tar()
    if not tar:
        return ("FAILED (unpacking needs bsdtar: install libarchive-tools on Debian and Ubuntu, "
                "bsdtar on Fedora, then rerun)")
    # bsdtar reads ISO 9660, but driver discs hard-link one file into several
    # folders and exFAT has no hard links. Unpack on the local disk first, then
    # copy the tree across (each link becomes a plain file) and rename into place.
    shutil.rmtree(target + ".part", ignore_errors=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([tar, "-xf", on_drive(dest, extra["path"]), "-C", tmp], check=True)
        shutil.copytree(tmp, target + ".part")
    for root, _, files in os.walk(target + ".part"):
        for name in files:
            if name.startswith("._"):
                os.remove(os.path.join(root, name))
    os.replace(target + ".part", target)
    return f"extracted to {extra['extract_to']}"


# Files Ventoy can boot, plus fetch's own partial downloads.
IMAGE_EXTS = (".iso", ".img", ".wim", ".vhd", ".vhdx", ".efi", ".vtoy", ".part")


def stale(catalog, dest):
    """Disk images in the catalog's top-level folders that the catalog does not list.

    These are older versions left behind by a version bump (or anything else
    copied into those folders by hand). An old extra's unpacked folder, named
    like its ISO without the extension, counts with it. Folders the catalog does
    not use are never looked at.
    """
    entries = catalog["isos"] + catalog.get("extras", [])
    # exFAT ignores case, and so does fetch() when it finds a file "present":
    # a hand-copied ISO named in another case is the catalog's file, not a stale one.
    key = lambda p: p.casefold()
    keep = set()
    for e in entries:
        final = on_drive(dest, e["path"])
        keep |= {key(final), key(final + ".part")}
        if e.get("url"):
            keep.add(key(os.path.join(os.path.dirname(final), e["url"].rsplit("/", 1)[1] + ".part")))
        if e.get("extract_to"):
            keep |= {key(on_drive(dest, e["extract_to"])), key(on_drive(dest, e["extract_to"]) + ".part")}
    found = []
    for top in sorted({e["path"].lstrip("/").split("/")[0] for e in entries}):
        for root, dirs, files in os.walk(os.path.join(dest, top)):
            old = [os.path.join(root, f) for f in sorted(files)
                   if f.lower().endswith(IMAGE_EXTS) and not f.startswith("._")
                   and key(os.path.join(root, f)) not in keep]
            found += old
            for f in old:
                unpacked = os.path.join(root, os.path.splitext(os.path.basename(f))[0])
                if os.path.isdir(unpacked) and key(unpacked) not in keep:
                    found.append(unpacked)
            # Never look inside unpacked folders, current or old: they hold drivers, not images.
            skip = keep | {key(p) for p in found}
            dirs[:] = sorted(d for d in dirs if key(os.path.join(root, d)) not in skip)
    return found


def waiting_for(catalog, dest, paths):
    """Which of these stale paths sit in a folder where a catalog entry is still missing.

    That file is most likely the version the missing entry replaces (a manual
    download not made yet, or a download that failed), so prune keeps it until
    its replacement is on the drive. Returns {path: [missing catalog paths]}.
    """
    folder = lambda p: os.path.dirname(p).casefold()    # exFAT ignores case here too
    missing = {}
    for e in catalog["isos"] + catalog.get("extras", []):
        final = on_drive(dest, e["path"])
        if not os.path.exists(final):
            missing.setdefault(folder(final), []).append(e["path"])
    return {p: missing[folder(p)] for p in paths if folder(p) in missing}


def prune(paths):
    for p in paths:
        if os.path.isdir(p):
            shutil.rmtree(p)
        else:
            os.remove(p)
        # macOS's AppleDouble twin, if it wrote one on exFAT.
        twin = os.path.join(os.path.dirname(p), "._" + os.path.basename(p))
        if os.path.isfile(twin):
            os.remove(twin)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dest", help="the Ventoy data partition: /Volumes/Ventoy, /media/you/Ventoy, E: ...")
    ap.add_argument("--verify", action="store_true", help="re-hash files that are already present")
    ap.add_argument("--only", help="only entries whose path contains this text (case-insensitive)")
    ap.add_argument("--jobs", type=int, default=4, help="parallel downloads (default 4)")
    ap.add_argument("--prune", action="store_true",
                    help="only delete the files a normal run lists as not in the catalog; downloads nothing")
    args = ap.parse_args()

    # Windows reads a bare "E:" as the current folder on that drive, not its root.
    if re.fullmatch(r"[A-Za-z]:", args.dest):
        args.dest += "\\"
    if not os.path.isdir(args.dest):
        sys.exit(f"error: {args.dest} is not a directory")
    args.dest = os.path.abspath(args.dest)
    if not os.path.ismount(args.dest):
        print(f"warning: {args.dest} is an ordinary folder, not a mounted drive", file=sys.stderr)
    with open(os.path.join(ROOT, "catalog.json"), encoding="utf-8") as f:
        catalog = json.load(f)
    show = lambda p: "/" + os.path.relpath(p, args.dest).replace(os.sep, "/") + ("/" if os.path.isdir(p) else "")

    if args.prune:
        old = stale(catalog, args.dest)
        held = waiting_for(catalog, args.dest, old)
        for p in old:
            if p in held:
                print(f"{'keeping':<24} {show(p)} until {', '.join(held[p])} is on the drive")
            else:
                print(f"{'deleting':<24} {show(p)}")
        prune([p for p in old if p not in held])
        gone = len(old) - len(held)
        print(f"deleted {gone}" + (f", kept {len(held)}" if held else "") if old
              else "nothing to delete: every image in the catalog's folders is listed")
        return
    # Extras (driver discs and other non-bootable files) download the same way.
    entries = catalog["isos"] + catalog.get("extras", [])
    if args.only:
        entries = [e for e in entries if args.only.lower() in e["path"].lower()]
    extras = {e["path"]: e for e in catalog.get("extras", [])}

    failed = False
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for path, status in pool.map(lambda e: fetch(e, args.dest, args.verify), entries):
            print(f"{status:<24} {path}")
            bad = status.startswith(("FAILED", "CHECKSUM", "MISSING"))
            failed |= bad
            if path in extras and not bad:
                note = finish_extra(extras[path], args.dest)
                if note:
                    print(f"{note:<24} {path}")
                    failed |= note.startswith("FAILED")
    old = stale(catalog, args.dest)
    held = waiting_for(catalog, args.dest, old)
    for p in old:
        print(f"{'not in catalog':<24} {show(p)}"
              + (f" (--prune keeps it until {', '.join(held[p])} is on the drive)" if p in held else ""))
    if old:
        print(f"{len(old)} not in catalog.json, such as versions an update replaced; "
              f"rerun with --prune to delete them")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
