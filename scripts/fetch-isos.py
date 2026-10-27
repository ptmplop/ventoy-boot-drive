#!/usr/bin/env python3
"""Download the ISOs listed in catalog.json onto a Ventoy drive.

Each file is downloaded (resumably) to <name>.part next to its final path,
checked against the catalog's SHA-256, and only then renamed into place, so a
file with its final name is always a verified one. Entries without a URL
(licensed media) are only reported as present or missing.

    fetch-isos.py /Volumes/Ventoy            # download what is missing
    fetch-isos.py /Volumes/Ventoy --verify   # also re-hash files already there
    fetch-isos.py /Volumes/Ventoy --only ubuntu --jobs 2
"""
import argparse, hashlib, json, os, subprocess, sys, zipfile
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
        state = "present" if os.path.exists(final) else "MISSING"
        return path, f"{state} (manual: {iso['source']})"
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
        isos = json.load(f)["isos"]
    if args.only:
        isos = [i for i in isos if args.only.lower() in i["path"].lower()]

    failed = False
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for path, status in pool.map(lambda i: fetch(i, args.dest, args.verify), isos):
            print(f"{status:<24} {path}")
            failed |= status.startswith(("FAILED", "CHECKSUM", "MISSING"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
