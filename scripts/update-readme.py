#!/usr/bin/env python3
"""Regenerate the ISO table in README.md from catalog.json.

The table sits between <!-- isos:start --> and <!-- isos:end --> markers.
Run after editing the catalog: scripts/update-readme.py
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def table(catalog):
    rows = ["| Folder | Menu entry | What it is for | Source |", "|---|---|---|---|"]
    for iso in sorted(catalog["isos"], key=lambda i: i["path"].lower()):
        folder = iso["path"].rsplit("/", 1)[0]
        source = "download, SHA-256 verified" if iso["url"] else "manual, SHA-256 recorded"
        name = re.sub(r" {2,}", " ", iso["name"])
        rows.append(f"| `{folder}` | {name} | {iso['tip']} | {source} |")
    return "\n".join(rows)


def main():
    with open(os.path.join(ROOT, "catalog.json"), encoding="utf-8") as f:
        catalog = json.load(f)
    path = os.path.join(ROOT, "README.md")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new, n = re.subn(r"(<!-- isos:start -->\n).*?(\n<!-- isos:end -->)",
                     lambda m: m.group(1) + table(catalog) + m.group(2), text, flags=re.S)
    if n != 1:
        sys.exit("README.md: isos:start / isos:end markers not found")
    if new != text:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        print("README.md table updated")


if __name__ == "__main__":
    main()
