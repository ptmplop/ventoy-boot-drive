# Paul's Boot Drive

A sysadmin toolkit on a [Ventoy](https://www.ventoy.net) USB drive: rescue,
diagnostics, disk imaging/wiping and OS installers on one stick, behind a custom
boot menu. Everything here is driven from macOS. Ventoy's own installer only runs
on Linux and Windows.

![Boot menu](docs/screenshots/root.png)

This repo holds the scripts, the ISO catalog and the theme sources. The ISOs
themselves are never committed; `scripts/fetch-isos.py` downloads them straight
onto the drive.

## What's on the drive

<!-- isos:start -->
| Folder | Menu entry | What it is for | Source |
|---|---|---|---|
| `/Diagnostics` | Memtest86+ 9.20 | Memory tester: let it complete at least one full pass; any error means bad RAM | download, SHA-256 verified |
| `/Disk` | Clonezilla Live 3.3.5-11 | Disk / partition imaging and cloning to local disk, SSH, SMB or NFS | download, SHA-256 verified |
| `/Disk` | GParted Live 1.8.1-6 | Graphical partition editor: resize, move, copy, check and rescue partitions | download, SHA-256 verified |
| `/Disk` | ShredOS 0.43.1 · nwipe | DESTRUCTIVE: boots straight into nwipe to securely erase whole disks | download, SHA-256 verified |
| `/Linux/AlmaLinux` | AlmaLinux 10.3 minimal | Minimal offline installer | download, SHA-256 verified |
| `/Linux/AlmaLinux` | AlmaLinux 9.9 minimal | Minimal offline installer; supported by cPanel | download, SHA-256 verified |
| `/Linux/Alpine` | Alpine Linux 3.25.1 extended | Log in as root with no password; run setup-alpine to install | download, SHA-256 verified |
| `/Linux/Debian` | Debian 13.8 trixie netinst | Network installer: base system from the ISO, everything else downloaded | download, SHA-256 verified |
| `/Linux/Slackware` | Slackware 15.0 · 64-bit DVD | Full installer: log in as root, run fdisk/cfdisk, then setup | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 24.04.5 LTS Server | Subiquity server installer | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 26.04.1 LTS Desktop | Try Ubuntu live without installing, or install it | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 26.04.1 LTS Server | Subiquity server installer | download, SHA-256 verified |
| `/Network` | netboot.xyz 3.0.3 | iPXE menu that network-boots dozens of installers and tools; needs DHCP + internet | download, SHA-256 verified |
| `/pfSense` | Netgate Installer 1.2 · pfSense | Online installer for pfSense CE / Plus; needs internet access during install | manual, SHA-256 recorded |
| `/Proxmox` | Proxmox Backup Server 4.2 | Proxmox Backup Server installer | download, SHA-256 verified |
| `/Proxmox` | Proxmox VE 9.3 | Proxmox Virtual Environment installer, based on Debian 13 | download, SHA-256 verified |
| `/Rescue` | Hiren's BootCD PE 2.0.2 | Windows PE rescue desktop: password reset, malware removal, data recovery | download, SHA-256 verified |
| `/Rescue` | Super Grub2 Disk 2.06s4 | Finds and boots installed operating systems whose bootloader is broken | download, SHA-256 verified |
| `/Rescue` | SystemRescue 13.04 | GParted, TestDisk, PhotoRec, ddrescue, chroot tools; type startx for a desktop | download, SHA-256 verified |
| `/Windows` | Windows Server 2025 · Standard / Datacenter | Volume-licensing media, 24H2; Standard and Datacenter editions | manual, SHA-256 recorded |
| `/Windows` | Windows 11 26H2 · English x64 | TPM / Secure Boot / CPU / RAM checks skipped; unplug network for a local account | manual, SHA-256 recorded |
<!-- isos:end -->

The **manual** entries have no stable public download:

- **Windows Server** comes from the Microsoft 365 admin center (volume licensing).
- **Windows 11** comes from Microsoft's download page, whose ISO links expire after 24 hours.
- **The Netgate installer** comes from the Netgate store. It ships as `.iso.gz`; decompress it (`gzip -dc`) onto the drive.

Copy them to the paths above by hand. For Windows 11 the catalog records
Microsoft's own SHA-256 (from the table on the download page, English 64-bit); for
the other two it records the SHA-256 of the copy on the drive. Either way
`fetch-isos.py --verify` checks them.

### Drivers (not in the boot menu)

`/Drivers` holds the **virtio-win 0.1.302** driver disc, for Windows guests on
KVM/Proxmox. It sits there as an ISO, ready to attach to a VM as a second CD. An
extracted copy sits next to it in `/Drivers/virtio-win-0.1.302/`: in Windows Setup
choose *Load driver* and browse there (`viostor` or `vioscsi` for disks, `NetKVM`
for networking). The folder contains a `.ventoyignore` file, so Ventoy never lists
the driver disc as a boot entry.

The version follows the one the Proxmox wiki recommends
([Windows VirtIO Drivers](https://pve.proxmox.com/wiki/Windows_VirtIO_Drivers);
0.1.302 since 2026-12-02), not simply the newest. Its one known issue is in the
QEMU guest agent: VSS snapshot lookups return a malformed result, which mainly
affects third-party backup tools. The wiki's workaround is the guest agent from an
older disc, such as 0.1.271.

## Requirements

- macOS with `python3`, `curl` and `xz` (`brew install xz`)
- Docker, to build the theme (the build runs in a container; nothing else is installed on the Mac)
- QEMU, only for previews (`brew install qemu`)
- A drive of 2 TiB or less; the install uses an MBR partition table, as Ventoy does by default

## Setting up a drive

### 1. Install Ventoy (erases the drive)

```bash
scripts/get-ventoy.sh                 # downloads + verifies Ventoy, prints its folder
diskutil list external                # find the drive, e.g. /dev/disk4
sudo scripts/install-ventoy-macos.sh "$(scripts/get-ventoy.sh)" /dev/disk4
```

The installer shows the drive's name and size and asks you to type its identifier
before writing anything. It reproduces `Ventoy2Disk.sh -i` with the defaults (MBR,
Secure Boot support on):

| Region | Contents |
|---|---|
| Sector 0 | Ventoy boot code, random disk UUID and signature, MBR partition table |
| Sectors 1–2047 | `core.img` |
| Partition 1 | exFAT data partition labelled `Ventoy`, from 1 MiB to 32 MiB before the end, 128 KiB clusters |
| Partition 2 | `VTOYEFI` (32 MiB, type EF): a raw copy of `ventoy.disk.img` |

It was checked byte for byte against the release files, and boots under both
legacy BIOS and UEFI.

The script only does fresh installs. To move to a newer Ventoy, bump
`ventoy.version` and `ventoy.sha256` in `catalog.json`, reinstall, then re-run
`fetch-isos.py` and `deploy.sh`. Ventoy's own `-u` update keeps the ISOs by
rewriting only sectors 1–2047 and partition 2, but that path isn't implemented
here yet.

### 2. Download the ISOs

```bash
scripts/fetch-isos.py /Volumes/Ventoy            # download everything missing
scripts/fetch-isos.py /Volumes/Ventoy --verify   # re-hash what's already there
scripts/fetch-isos.py /Volumes/Ventoy --only ubuntu
scripts/fetch-isos.py /Volumes/Ventoy --prune    # delete versions the catalog no longer lists
```

Each ISO downloads to a `.part` file next to its final path (re-running resumes
it), is checked against the SHA-256 in `catalog.json`, and is renamed only once it
matches. A file with its final name has always been verified. Memtest86+ ships as
a zip; the zip is verified, then the ISO is extracted from it.

Downloading never deletes anything. When a catalog entry moves to a new version,
its path changes and the old file stays on the drive, where Ventoy still lists it
under its bare file name. Every run ends by listing such files as `not in catalog`
(older versions, or anything else copied into the catalog's folders by hand), and
`--prune` deletes exactly that list, with macOS's `._` twins and an old driver
disc's unpacked folder. It keeps a listed file while any catalog entry in the same
folder is still missing, such as a manual Windows download not made yet or a
failed download, so the old version stays until its replacement is on the drive.
Names are matched without regard to case, as exFAT does. Folders the catalog
doesn't use are never touched.

Because every file is checked against the catalog's SHA-256, it doesn't matter
which mirror serves it. If an official server is slow from where you are, fetch
the same path from a nearby mirror into the `.part` file (curl `-C -` resumes;
parallel `-r` byte ranges across mirrors help when each connection is capped),
then re-run `fetch-isos.py --verify`. From Thailand, `mirror.kku.ac.th` and
`mirror1.ku.ac.th` (Ubuntu) and `mirror.freedif.org` in Singapore (Ubuntu,
Slackware) were 5 to 70 times faster than the defaults.

### 3. Build and deploy the boot menu

```bash
theme/build.sh                      # renders build/ventoy/ (theme + ventoy.json)
scripts/deploy.sh /Volumes/Ventoy   # replaces /ventoy on the drive; ISOs untouched
```

### 4. Preview without rebooting

```bash
theme/preview.sh          # legacy BIOS
theme/preview.sh uefi     # UEFI (edk2 firmware from Homebrew's QEMU)
theme/preview.sh docs     # retake the screenshots in docs/screenshots/
```

This builds the theme, installs Ventoy onto an 8 GB sparse test disk, fills it
with stub ISOs at the catalog's paths, boots it in QEMU, steps through the menu and
saves screenshots to `.cache/preview/`. No root is needed, and it refuses to run
if the test volume would mount over a real drive at `/Volumes/Ventoy`.

The screenshots in this README carry no version numbers, so updating an ISO or
Ventoy never makes them stale. `docs` boots a variant of the build
(`theme/build.sh --docs`, written to `build/ventoy-docs/`, never deployed) whose
menu names leave out version words, and paints Ventoy's own version label out of
each shot with the strip of `background.png` it sits on, which is pixel-exact.
They only need retaking when the theme or the folders change.

## Adding or updating an ISO

Edit `catalog.json`; it is the only place an ISO is described. One entry:

```json
{
  "path": "/Rescue/systemrescue-13.04-amd64.iso",
  "name": "SystemRescue 13.04",
  "tip": "GParted, TestDisk, PhotoRec, ddrescue, chroot tools; type startx for a desktop",
  "icon": "sysrescue",
  "badge": "SR",
  "colour": "#ef4444",
  "url": "https://fastly-cdn.system-rescue.org/releases/13.04/systemrescue-13.04-amd64.iso",
  "sha256": "0bceef177de6a39b7088a2625ab9100b953470d02948a03fe81f5ee9dba68938"
}
```

| Field | Meaning |
|---|---|
| `path` | Where the file lives on the drive. The menu name, tip and icon match on this exact path, so change it when the version in the filename changes. |
| `name` | Menu entry text. No parentheses: the menu font draws `(` `)` as `{` `}`, so the build rejects them. Use ` · ` instead. |
| `tip` | One line shown at the bottom of the panel. GRUB neither wraps nor clips it, so the build measures every tip and name in the menu's own fonts and stops if one would run past the panel; tips get about 560 px, roughly 80 characters. Same rule: no parentheses. |
| `icon`, `badge`, `colour` | Icon class, its 1–3 letter label and tile colour. Entries can share an icon. |
| `url`, `sha256` | Download source and SHA-256. Prefer the publisher's own SHA-256. If they only publish MD5 or a GPG signature, check that, then record the SHA-256 of the verified file. For manual media, set `url` to `null`, add a `source` note, and record the publisher's SHA-256 if they publish one, otherwise that of your copy. |
| `unzip` | `true` when `url` is a zip that contains the ISO. |

Folders (`folders` in the catalog) have a name, tip, colour and one of the built-in
glyphs: `pulse`, `disk`, `term`, `globe`, `stack`, `cross`, `win`, `shield`,
`folder`.

Files that should be on the drive but not in the boot menu, such as driver discs,
go in `extras`. They take `path`, `description`, `url`, `sha256` and an optional
`extract_to` folder. `fetch-isos.py` downloads and verifies them like ISOs,
unpacks them if asked, and drops a `.ventoyignore` into their top-level folder so
Ventoy skips it.

Then run `scripts/update-readme.py` (regenerates the table above from the catalog),
`fetch-isos.py`, `fetch-isos.py --prune` (deletes the version it replaced),
`theme/build.sh` and `deploy.sh`.

## The theme

GRUB can draw only a static background, stretchable PNG pieces, bitmap fonts and
icons: no blur, transparency effects or animation. So the look is baked into
`background.png` at the exact pixels where the menu sits:

- a frosted-glass panel (the backdrop blurred, tinted and grained inside the
  panel's outline, with a rim light and drop shadow) behind the menu
- the logo with its black background removed, over a blue glow with halo rings
  centred on the avatar
- a keycap legend of the menu controls

Everything is generated by `theme/build.py` from SVG (`rsvg-convert`), cut with
ImageMagick and rendered at a fixed 1024×768, which works on server consoles
(iDRAC/iLO/IPMI) as well as monitors. Layout constants are at the top of the file;
fonts are Inter and JetBrains Mono, converted to GRUB's PF2 format at build time.

`theme/logo.png` is optional. Without it the build draws a placeholder in the same
spot. It needs a black background: the avatar half is flood-filled from the
corners, which keeps the black hoodie inside the white ring. The wordmark half is
keyed by brightness, which also clears the insides of letters like P, a, O and D.
The split row (`split = 633`) is specific to this logo.

## Ventoy quirks this works around

All found on Ventoy 1.1.18 by booting the theme in QEMU. The theme has since been
booted on 1.1.19, under BIOS and UEFI, and renders the same:

- **Decimal percentages crash GRUB.** A `menu_tip` position like `"38.67%"`
  corrupts GRUB's heap; legacy-BIOS boot dies with `alloc magic is broken`.
  `build.py` writes whole percentages only.
- **`menu_class` keys must be shorter than the filename.** Ventoy's match is
  `patlen < namelen`, so a key equal to the whole filename never matches and the
  entry gets the generic icon. Keys are the filename without `.iso`.
- **Tips and the version label use a font named "Unknown Regular 16".** They set no
  font of their own, so GRUB falls back to Ventoy's monospace font. The build ships
  Inter 14 under that name (`zz-default.pf2`, with the size digits patched in its
  PF2 header).
- **`grub-mkfont` names every Inter weight "Inter Regular N"**, so each weight gets
  its own family name (`-n "Inter SemiBold"`).
- **Inter's PF2 fonts draw `(` `)` as `{` `}`**, in menu names and tips alike.
  `build.py` refuses catalog text containing parentheses.
- **GRUB decodes only 8-bit RGB/RGBA PNGs.** ImageMagick saves small flat crops as
  palette PNGs unless told otherwise (`PNG32:`).

## Repo layout

```
catalog.json                    every folder, ISO and extra: menu text, icon, source, checksum
scripts/get-ventoy.sh           fetch + verify the pinned Ventoy release into .cache/
scripts/install-ventoy-macos.sh install Ventoy onto a whole disk from macOS (sudo)
scripts/fetch-isos.py           download + verify the catalog's ISOs and extras onto the drive
scripts/deploy.sh               copy build/ventoy/ to the drive
scripts/update-readme.py        regenerate the README's ISO table from the catalog
theme/build.sh                  build the theme in the ventoy-theme-builder container
theme/build.py                  theme artwork, fonts, theme.txt and ventoy.json
theme/preview.sh                boot a test disk in QEMU and screenshot the menu
theme/Dockerfile                builder image (rsvg, ImageMagick, grub-mkfont, fonts)
theme/logo.png                  the Paul's Boot Drive logo
docs/screenshots/               version-free menu screenshots (theme/preview.sh docs)
```

## Notes

- **Secure Boot:** the first time an ISO boots on a PC with Secure Boot on, Ventoy
  shows a one-time blue key-enrolment screen (MokManager). Enrol the key, then it
  boots normally.
- **ShredOS wipes disks** as soon as you confirm in nwipe. Unplug anything you
  care about first.
- **`._` files:** macOS writes AppleDouble `._*` files onto exFAT. The config hides
  them from the menu (`VTOY_FILT_DOT_UNDERSCORE_FILE`), and `deploy.sh` removes
  them from `/ventoy`.

## Licences

The scripts and theme code are under the MIT License (see `LICENSE`). The logo,
`theme/logo.png`, is not: it is © Paul, all rights reserved. Without it the build
draws a placeholder, so a fork can drop it and add its own.

Ventoy is GPLv3 and is downloaded at build time, not vendored. Inter and JetBrains
Mono are under the SIL Open Font License (Debian's JetBrains Mono package still
lists Apache 2.0). They are converted into PF2 files in the build output, which is
not committed but does ship in the release zips, so the build copies their licence
texts, as Debian packages them, into `theme/pauls/licences/` beside the fonts.
Each ISO is under its own publisher's terms and none are redistributed here.
