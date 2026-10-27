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

| Folder | Menu entry | What it is for | Source |
|---|---|---|---|
| `/Diagnostics` | Memtest86+ 9.00 | Memory tester: let it complete at least one full pass; any error means bad RAM | download, SHA-256 verified |
| `/Disk` | Clonezilla Live 3.3.3-37 | Disk / partition imaging and cloning to local disk, SSH, SMB or NFS | download, SHA-256 verified |
| `/Disk` | GParted Live 1.8.1-6 | Graphical partition editor: resize, move, copy, check and rescue partitions | download, SHA-256 verified |
| `/Disk` | ShredOS 0.43.1 · nwipe | DESTRUCTIVE: boots straight into nwipe to securely erase whole disks | download, SHA-256 verified |
| `/Linux/AlmaLinux` | AlmaLinux 10.2 minimal | Minimal offline installer | download, SHA-256 verified |
| `/Linux/AlmaLinux` | AlmaLinux 9.8 minimal | Minimal offline installer; supported by cPanel | download, SHA-256 verified |
| `/Linux/Alpine` | Alpine Linux 3.24.3 extended | Log in as root (no password); run setup-alpine to install | download, SHA-256 verified |
| `/Linux/Debian` | Debian 13.7 trixie netinst | Network installer: base system from the ISO, everything else downloaded | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 24.04.5 LTS Server | Subiquity server installer | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 24.04.5 LTS Desktop | Try Ubuntu live without installing, or install it | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 26.04.1 LTS Desktop | Try Ubuntu live without installing, or install it | download, SHA-256 verified |
| `/Linux/Ubuntu` | Ubuntu 26.04.1 LTS Server | Subiquity server installer | download, SHA-256 verified |
| `/Network` | netboot.xyz 3.0.3 | iPXE menu that network-boots dozens of installers and tools (needs DHCP + internet) | download, SHA-256 verified |
| `/pfSense` | Netgate Installer 1.1.1 · pfSense | Online installer for pfSense CE / Plus; needs internet access during install | manual |
| `/Proxmox` | Proxmox Backup Server 4.2 | Proxmox Backup Server installer | download, SHA-256 verified |
| `/Proxmox` | Proxmox VE 9.2 | Proxmox Virtual Environment installer (Debian 13 based) | download, SHA-256 verified |
| `/Rescue` | Hiren's BootCD PE | Windows PE rescue desktop: password reset, malware removal, data recovery | download, SHA-256 verified |
| `/Rescue` | Super Grub2 Disk 2.06s4 | Finds and boots installed operating systems whose bootloader is broken | download, SHA-256 verified |
| `/Rescue` | SystemRescue 13.02 | GParted, TestDisk, PhotoRec, ddrescue, chroot tools; type startx for a desktop | download, SHA-256 verified |
| `/Windows` | Windows Server 2025 · Standard / Datacenter | Volume-licensing media, 24H2; Standard and Datacenter editions | manual |

The two **manual** entries are licensed media with no public download: Windows
Server comes from the Microsoft 365 admin center (volume licensing), and the
Netgate installer from the Netgate store. Copy them to the paths above by hand.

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
```

Each ISO downloads to a `.part` file next to its final path (re-running resumes
it), is checked against the SHA-256 in `catalog.json`, and is renamed only once it
matches. A file with its final name has always been verified. Memtest86+ ships as
a zip; the zip is verified, then the ISO is extracted from it.

### 3. Build and deploy the boot menu

```bash
theme/build.sh                      # renders build/ventoy/ (theme + ventoy.json)
scripts/deploy.sh /Volumes/Ventoy   # replaces /ventoy on the drive; ISOs untouched
```

### 4. Preview without rebooting

```bash
theme/preview.sh          # legacy BIOS
theme/preview.sh uefi     # UEFI (edk2 firmware from Homebrew's QEMU)
```

This builds the theme, installs Ventoy onto an 8 GB sparse test disk, fills it
with stub ISOs at the catalog's paths, boots it in QEMU, steps through the menu and
saves screenshots to `.cache/preview/`. No root is needed, and it refuses to run
if the test volume would mount over a real drive at `/Volumes/Ventoy`.

## Adding or updating an ISO

Edit `catalog.json`; it is the only place an ISO is described. One entry:

```json
{
  "path": "/Rescue/systemrescue-13.02-amd64.iso",
  "name": "SystemRescue 13.02",
  "tip": "GParted, TestDisk, PhotoRec, ddrescue, chroot tools; type startx for a desktop",
  "icon": "sysrescue",
  "badge": "SR",
  "colour": "#ef4444",
  "url": "https://fastly-cdn.system-rescue.org/releases/13.02/systemrescue-13.02-amd64.iso",
  "sha256": "ad4d670b72859d887c7960142a9a9d36a3e50446694a035e254442f65d6e7572"
}
```

| Field | Meaning |
|---|---|
| `path` | Where the file lives on the drive. The menu name, tip and icon match on this exact path, so change it when the version in the filename changes. |
| `name` | Menu entry text. Avoid `(` `)` (they render as braces); use ` · `. |
| `tip` | One line shown at the bottom of the panel. Keep it under about 85 characters. |
| `icon`, `badge`, `colour` | Icon class, its 1–3 letter label and tile colour. Entries can share an icon. |
| `url`, `sha256` | Download source and its published SHA-256. Use `null` for both, plus a `source` note, for manual media. |
| `unzip` | `true` when `url` is a zip that contains the ISO. |

Folders (`folders` in the catalog) have a name, tip, colour and one of the built-in
glyphs: `pulse`, `disk`, `term`, `globe`, `stack`, `cross`, `win`, `shield`,
`folder`.

Then run `fetch-isos.py`, `theme/build.sh` and `deploy.sh`.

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

All found on Ventoy 1.1.18 by booting the theme in QEMU:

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
- **GRUB decodes only 8-bit RGB/RGBA PNGs.** ImageMagick saves small flat crops as
  palette PNGs unless told otherwise (`PNG32:`).

## Repo layout

```
catalog.json                    every folder and ISO: menu text, icon, source, checksum
scripts/get-ventoy.sh           fetch + verify the pinned Ventoy release into .cache/
scripts/install-ventoy-macos.sh install Ventoy onto a whole disk from macOS (sudo)
scripts/fetch-isos.py           download + verify the catalog's ISOs onto the drive
scripts/deploy.sh               copy build/ventoy/ to the drive
theme/build.sh                  build the theme in the ventoy-theme-builder container
theme/build.py                  theme artwork, fonts, theme.txt and ventoy.json
theme/preview.sh                boot a test disk in QEMU and screenshot the menu
theme/Dockerfile                builder image (rsvg, ImageMagick, grub-mkfont, fonts)
theme/logo.png                  the Paul's Boot Drive logo
docs/screenshots/               menu screenshots from QEMU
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

Ventoy is GPLv3 and is downloaded at build time, not vendored. Inter and JetBrains
Mono are under the SIL Open Font License; they are converted into PF2 files in the
build output, which is not committed. The logo is © Paul, all rights reserved. Each
ISO is under its own publisher's terms and none are redistributed here.
