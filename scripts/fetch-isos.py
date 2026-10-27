#!/usr/bin/env python3
"""Download the ISOs (and extras, such as driver discs) listed in catalog.json onto a Ventoy drive.

Each file is downloaded (resumably) to <name>.part next to its final path,
checked against the catalog's SHA-256, and only then renamed into place, so a
file with its final name is always a verified one. Entries without a URL
(licensed media) are copied by hand; they are reported as present or missing,
and --verify hashes them too when the catalog records a SHA-256.

    fetch-isos.py /Volumes/Ventoy            # download what is missing
    fetch-isos.py /Volumes/Ventoy --verify   # also re-hash files already there
    fetch-isos.py /Volumes/Ventoy --only ubuntu --jobs 2
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile, zipfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(iso, dest, verify):
    path = iso["path"]
    final = os.path.join(dest, path.lstrip("/"))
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


def finish_extra(extra, dest):
    """Hide an extra's folder from Ventoy's menu and unpack it if asked.

    Ventoy skips any directory containing a file named .ventoyignore, so a
    driver ISO stored there never shows up as a (non-bootable) menu entry.
    """
    top = os.path.join(dest, extra["path"].lstrip("/").split("/")[0])
    open(os.path.join(top, ".ventoyignore"), "a").close()
    target = extra.get("extract_to")
    if not target:
        return None
    target = os.path.join(dest, target.lstrip("/"))
    if os.path.isdir(target):
        return None
    # bsdtar reads ISO 9660, but driver discs hard-link one file into several
    # folders and exFAT has no hard links. Unpack on the local disk first, then
    # copy the tree across (each link becomes a plain file) and rename into place.
    shutil.rmtree(target + ".part", ignore_errors=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["tar", "-xf", os.path.join(dest, extra["path"].lstrip("/")), "-C", tmp], check=True)
        shutil.copytree(tmp, target + ".part")
    for root, _, files in os.walk(target + ".part"):
        for name in files:
            if name.startswith("._"):
                os.remove(os.path.join(root, name))
    os.replace(target + ".part", target)
    return f"extracted to {extra['extract_to']}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dest", help="mount point of the Ventoy data partition, e.g. /Volumes/Ventoy")
    ap.add_argument("--verify", action="store_true", help="re-hash files that are already present")
    ap.add_argument("--only", help="only entries whose path contains this text (case-insensitive)")
    ap.add_argument("--jobs", type=int, default=4, help="parallel downloads (default 4)")
    args = ap.parse_args()

    if not os.path.isdir(args.dest):
        sys.exit(f"error: {args.dest} is not a directory")
    with open(os.path.join(ROOT, "catalog.json")) as f:
        catalog = json.load(f)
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
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
