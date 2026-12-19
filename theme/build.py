#!/usr/bin/env python3
"""Build the "Paul's Boot Drive" Ventoy theme and ventoy.json from catalog.json.

Runs inside the ventoy-theme-builder container (rsvg-convert, ImageMagick,
grub-mkfont, Inter); use theme/build.sh. Writes build/ventoy/, which
scripts/deploy.sh copies to the root of the Ventoy data partition.

GRUB can only draw a static background, nine-slice pixmaps, bitmap fonts and
icons, so every effect (the frosted-glass panel, glows, grain) is baked into
background.png at the exact pixels where the menu is placed.

With --docs it writes build/ventoy-docs/ instead: the same theme, but menu names
carry no version numbers, so the README screenshots taken from it (theme/preview.sh
docs) never go stale when an ISO is updated. Never deploy that one to a drive.
"""
import json, os, re, shutil, subprocess, sys

DOCS = "--docs" in sys.argv[1:]
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(ROOT, "build", "work")
OUT = os.path.join(ROOT, "build", "ventoy-docs" if DOCS else "ventoy")
THEME_REL = "theme/pauls"
THEME = os.path.join(OUT, THEME_REL)
LOGO = os.path.join(HERE, "logo.png")          # optional; placeholder drawn if absent

W, H = 1024, 768
BLUE = "#1c99fd"          # sampled from the logo's avatar circle
BLUE_HI = "#6cc0ff"
INK = "#04060b"
TEXT = "#f1f5f9"
MUTED = "#8b9bb4"
DIM = "#4b5b73"
SANS = "Inter"
DISPLAY = "Inter Display"

# Glass panel and brand column geometry (pixels at 1024x768).
PX, PY, PW, PH, PR = 352, 40, 632, 688, 22
MENU_X, MENU_Y, MENU_W, MENU_H = PX + 16, PY + 76, PW - 32, 524
TIP_Y = PY + PH - 54
BRAND_X, BRAND_W = 44, 284
LOGO_X, LOGO_Y, LOGO_SIZE = BRAND_X + 6, 34, BRAND_W - 12
# Centre of the avatar circle; measured from the logo in cut_logo() when one is supplied.
AVATAR_CX, AVATAR_CY = BRAND_X + BRAND_W // 2, 160
TAGLINE_Y = LOGO_Y + LOGO_SIZE + 30
LEGEND_Y = TAGLINE_Y + 58

with open(os.path.join(ROOT, "catalog.json")) as f:
    CATALOG = json.load(f)
FOLDERS = CATALOG["folders"]
IMAGES = CATALOG["isos"]

FONTS = [
    # source font, pixel size
    ("/usr/share/fonts/opentype/inter/Inter-Regular.otf", 16),
    ("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", 16),
    ("/usr/share/fonts/opentype/inter/Inter-Regular.otf", 14),
    ("/usr/share/fonts/opentype/inter/Inter-Medium.otf", 12),
    ("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", 12),
    ("/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf", 14),
]


def PCT(v, total):
    # Whole percentages only: Ventoy 1.1.18 corrupts GRUB's heap (BIOS boot dies with
    # "alloc magic is broken") when a menu_tip position is a decimal like "38.67%".
    return f"{round(v * 100 / total)}%"


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def render(svg, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    run("rsvg-convert", "-o", path, input=svg.encode())


def svg(w, h, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}"><defs>{defs}</defs>{body}</svg>')


# --- fonts ----------------------------------------------------------------------

def build_fonts():
    os.makedirs(os.path.join(THEME, "fonts"), exist_ok=True)
    names = {}
    for src, size in FONTS:
        base = os.path.splitext(os.path.basename(src))[0].lower()
        out = os.path.join(THEME, "fonts", f"{base}-{size}.pf2")
        family = {"inter-regular": "Inter", "inter-medium": "Inter Medium",
                  "inter-semibold": "Inter SemiBold"}.get(base)
        run("grub-mkfont", "-s", str(size), *(["-n", family] if family else []), "-o", out, src,
            stderr=subprocess.DEVNULL)
        with open(out, "rb") as f:
            data = f.read(200)
        # PF2: "FILE" 4 "PFF2" "NAME" <len32be> <name\0>
        n = int.from_bytes(data[16:20], "big")
        names[(base, size)] = data[20:20 + n].rstrip(b"\0").decode()

    # Labels that set no font (Ventoy's tip line and version text) ask GRUB for
    # "Unknown Regular 16" and otherwise get Ventoy's own monospace font. Ship
    # Inter 14 under that name: build it as "Unknown Regular 14", then patch the
    # size digits in the NAME header (same length, so section offsets still hold).
    out = os.path.join(THEME, "fonts", "zz-default.pf2")
    run("grub-mkfont", "-s", "14", "-n", "Unknown", "-o", out,
        "/usr/share/fonts/opentype/inter/Inter-Regular.otf", stderr=subprocess.DEVNULL)
    blob = bytearray(open(out, "rb").read())
    i = blob.index(b"Unknown Regular 14\0")
    blob[i:i + 18] = b"Unknown Regular 16"
    open(out, "wb").write(blob)
    font_licences()
    return names


def font_licences():
    # The PF2 files are converted fonts, so wherever the build output goes (the
    # drive, a release zip) their licences go with it, as Debian ships them.
    d = os.path.join(THEME, "licences")
    os.makedirs(d, exist_ok=True)
    for src, name in (("/usr/share/doc/fonts-inter/copyright", "Inter.txt"),
                      ("/usr/share/doc/fonts-jetbrains-mono/copyright", "JetBrainsMono.txt"),
                      ("/usr/share/common-licenses/Apache-2.0", "Apache-2.0.txt")):
        shutil.copyfile(src, os.path.join(d, name))


# --- logo -----------------------------------------------------------------------

def logo_layers():
    """Return SVG for the brand block: the logo if supplied, else a placeholder."""
    cut = os.path.join(WORK, "logo-cut.png")
    if os.path.exists(cut):
        import base64
        data = base64.b64encode(open(cut, "rb").read()).decode()
        return (f'<image x="{LOGO_X}" y="{LOGO_Y}" width="{LOGO_SIZE}" height="{LOGO_SIZE}" '
                f'xlink:href="data:image/png;base64,{data}" preserveAspectRatio="xMidYMin meet"/>')
    # Placeholder: avatar ring + wordmark in the logo's style.
    cx, cy = AVATAR_CX, AVATAR_CY
    return f"""
      <circle cx="{cx}" cy="{cy}" r="92" fill="{BLUE}"/>
      <circle cx="{cx}" cy="{cy}" r="92" fill="none" stroke="#ffffff" stroke-width="6"/>
      <text x="{cx}" y="{cy + 8}" text-anchor="middle" font-family="{SANS}" font-size="13"
            font-weight="600" fill="#ffffff" fill-opacity="0.85">LOGO</text>
      <text x="{cx}" y="{cy + 152}" text-anchor="middle" font-family="{DISPLAY}" font-size="58"
            font-weight="800" fill="#ffffff" letter-spacing="-1">Paul’s</text>
      <rect x="{cx - 128}" y="{cy + 177}" width="22" height="3" rx="1.5" fill="{BLUE}"/>
      <rect x="{cx + 106}" y="{cy + 177}" width="22" height="3" rx="1.5" fill="{BLUE}"/>
      <text x="{cx + 6}" y="{cy + 185}" text-anchor="middle" font-family="{SANS}" font-size="17"
            font-weight="700" letter-spacing="3.5" fill="#ffffff">BOOT DRIVE</text>"""


def cut_logo():
    """Make the supplied logo's black background transparent.

    The avatar is flood-filled from the outside so the black hoodie (enclosed by
    the white ring) survives; the wordmark has no black artwork, so it is keyed
    by brightness, which also clears the counters of P/a/O/D.
    """
    global AVATAR_CX, AVATAR_CY
    if not os.path.exists(LOGO):
        return
    tmp = WORK
    src = os.path.join(tmp, "logo-src.png")
    run("magick", LOGO, "-resize", "1024x1024", "-alpha", "set", src)
    split = 633   # first row below the avatar ring; "Paul's" starts on the next row
    run("magick", src, "-crop", f"1024x{split}+0+0", "+repage", "-fuzz", "9%",
        "-fill", "none", "-draw", "alpha 0,0 floodfill", "-draw", "alpha 1023,0 floodfill",
        "-draw", f"alpha 0,{split - 1} floodfill", "-draw", f"alpha 1023,{split - 1} floodfill",
        os.path.join(tmp, "logo-top.png"))
    run("magick", src, "-crop", f"1024x{1024 - split}+0+{split}", "+repage",
        "(", "+clone", "-colorspace", "gray", "-fx", "max(max(u.r,u.g),u.b)", "-level", "4%,60%", ")",
        "-compose", "CopyOpacity", "-composite", os.path.join(tmp, "logo-bottom.png"))
    run("magick", os.path.join(tmp, "logo-top.png"), os.path.join(tmp, "logo-bottom.png"),
        "-append", "-trim", "+repage", "-gravity", "north", "-background", "none",
        "-extent", "%[fx:max(w,h)]x%[fx:max(w,h)]", os.path.join(tmp, "logo-cut.png"))
    # Locate the blue avatar disc so the halo rings centre on it.
    cut = os.path.join(tmp, "logo-cut.png")
    side = int(subprocess.run(["magick", "identify", "-format", "%w", cut],
                              capture_output=True, text=True, check=True).stdout)
    # Only the top 60% holds the avatar; the USB stick under it is blue too.
    geo = subprocess.run(["magick", cut, "-crop", f"{side}x{int(side * 0.6)}+0+0", "+repage",
                          "-alpha", "off", "-fuzz", "14%", "-fill", "white",
                          "-opaque", BLUE, "-fill", "black", "+opaque", "white", "-trim",
                          "-format", "%w %h %X %Y", "info:"],
                         capture_output=True, text=True, check=True).stdout.split()
    w, h, x, y = (int(v) for v in geo)
    k = LOGO_SIZE / side
    AVATAR_CX = round(LOGO_X + (x + w / 2) * k)
    AVATAR_CY = round(LOGO_Y + (y + h / 2) * k)
    print("avatar centre", AVATAR_CX, AVATAR_CY, "radius", round(w / 2 * k))


# --- background -------------------------------------------------------------------

def keycap(x, y, label, w=None):
    w = w or max(26, 9 + 7 * len(label))
    return (f'<rect x="{x}" y="{y}" width="{w}" height="22" rx="5" fill="#ffffff" fill-opacity="0.06" '
            f'stroke="#ffffff" stroke-opacity="0.16"/>'
            f'<rect x="{x + 1}" y="{y + 19}" width="{w - 2}" height="2" rx="1" fill="#000" fill-opacity="0.35"/>'
            f'<text x="{x + w / 2}" y="{y + 15}" text-anchor="middle" font-family="{SANS}" font-size="11" '
            f'font-weight="600" fill="#dbe4f0">{label}</text>'), w


def legend():
    rows = [(["↑", "↓"], "Select"), (["Enter"], "Boot"), (["Esc"], "Back"),
            (["F2"], "Browse disks"), (["F3"], "List / tree view"), (["F5"], "Tools"),
            (["F1"], "Help")]
    out, y = [], LEGEND_Y
    out.append(f'<text x="{BRAND_X + 8}" y="{y - 14}" font-family="{SANS}" font-size="10.5" '
               f'font-weight="700" letter-spacing="2.2" fill="{BLUE_HI}">CONTROLS</text>')
    for keys, label in rows:
        x = BRAND_X + 8
        for k in keys:
            s, w = keycap(x, y, k)
            out.append(s)
            x += w + 6
        out.append(f'<text x="{BRAND_X + 96}" y="{y + 15}" font-family="{SANS}" font-size="12.5" '
                   f'fill="{MUTED}">{label}</text>')
        y += 30
    return "".join(out)


def background():
    rings = "".join(
        f'<circle cx="{AVATAR_CX}" cy="{AVATAR_CY}" r="{r}" fill="none" stroke="{BLUE_HI}" '
        f'stroke-opacity="{max(0.015, 0.10 - i * 0.008):.3f}" stroke-width="1"/>'
        for i, r in enumerate(range(130, 1100, 48)))
    defs = f"""
      <linearGradient id="base" x1="0" y1="0" x2="0.4" y2="1">
        <stop offset="0" stop-color="#060a14"/><stop offset="1" stop-color="{INK}"/>
      </linearGradient>
      <radialGradient id="vignette" cx="0.5" cy="0.5" r="0.75">
        <stop offset="0.55" stop-color="#000" stop-opacity="0"/>
        <stop offset="1" stop-color="#000" stop-opacity="0.65"/>
      </radialGradient>
      <filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="90"/></filter>
      <filter id="glass" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="26"/></filter>
      <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="22"/></filter>
      <filter id="grain" x="0" y="0" width="100%" height="100%">
        <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="7" stitchTiles="stitch"/>
        <feColorMatrix type="saturate" values="0"/>
        <feComponentTransfer><feFuncA type="table" tableValues="0 0.07"/></feComponentTransfer>
      </filter>
      <linearGradient id="rim" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stop-color="#ffffff" stop-opacity="0.34"/>
        <stop offset="0.35" stop-color="#ffffff" stop-opacity="0.10"/>
        <stop offset="1" stop-color="#ffffff" stop-opacity="0.05"/>
      </linearGradient>
      <linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#ffffff" stop-opacity="0.075"/>
        <stop offset="1" stop-color="#ffffff" stop-opacity="0.025"/>
      </linearGradient>
      <linearGradient id="hair" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="{BLUE_HI}" stop-opacity="0"/>
        <stop offset="0.5" stop-color="{BLUE_HI}" stop-opacity="0.55"/>
        <stop offset="1" stop-color="{BLUE_HI}" stop-opacity="0"/>
      </linearGradient>
      <clipPath id="panel"><rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" rx="{PR}"/></clipPath>
      <g id="scene">
        <rect width="{W}" height="{H}" fill="url(#base)"/>
        <g filter="url(#soft)">
          <circle cx="{AVATAR_CX}" cy="{AVATAR_CY + 10}" r="230" fill="{BLUE}" fill-opacity="0.42"/>
          <circle cx="930" cy="720" r="300" fill="#4338ca" fill-opacity="0.38"/>
          <circle cx="760" cy="60" r="220" fill="#0ea5e9" fill-opacity="0.22"/>
          <circle cx="560" cy="470" r="170" fill="#1d4ed8" fill-opacity="0.20"/>
        </g>
        {rings}
        <rect x="0" y="{H - 2}" width="{W}" height="2" fill="url(#hair)"/>
      </g>"""
    body = f"""
      <use xlink:href="#scene"/>
      <rect x="{PX + 6}" y="{PY + 18}" width="{PW - 12}" height="{PH}" rx="{PR}" fill="#000" fill-opacity="0.65" filter="url(#shadow)"/>
      <g clip-path="url(#panel)">
        <use xlink:href="#scene" filter="url(#glass)"/>
        <rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" fill="#0b1324" fill-opacity="0.58"/>
        <rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" fill="url(#sheen)"/>
      </g>
      <rect x="{PX + 0.5}" y="{PY + 0.5}" width="{PW - 1}" height="{PH - 1}" rx="{PR}" fill="none" stroke="url(#rim)"/>
      <rect x="{PX + 40}" y="{PY + 0.5}" width="{PW - 80}" height="1" fill="url(#hair)" fill-opacity="0.8"/>

      <text x="{PX + 26}" y="{PY + 42}" font-family="{SANS}" font-size="11" font-weight="700"
            letter-spacing="2.4" fill="{BLUE_HI}">BOOT MENU</text>
      <text x="{PX + PW - 26}" y="{PY + 42}" text-anchor="end" font-family="{SANS}" font-size="11.5"
            font-weight="500" fill="{DIM}">Samsung T7  ·  1 TB  ·  Ventoy</text>
      <rect x="{PX + 24}" y="{PY + 60}" width="{PW - 48}" height="1" fill="#ffffff" fill-opacity="0.08"/>
      <rect x="{PX + 24}" y="{TIP_Y - 14}" width="{PW - 48}" height="1" fill="#ffffff" fill-opacity="0.08"/>
      <circle cx="{PX + 30}" cy="{TIP_Y + 11}" r="3" fill="{BLUE_HI}"/>

      {logo_layers()}
      <text x="{BRAND_X + BRAND_W // 2}" y="{TAGLINE_Y}" text-anchor="middle" font-family="{SANS}" font-size="12.5"
            font-weight="500" fill="{MUTED}" letter-spacing="0.4">Diagnose · Recover · Image · Wipe · Install</text>
      {legend()}

      <rect width="{W}" height="{H}" filter="url(#grain)"/>
      <rect width="{W}" height="{H}" fill="url(#vignette)"/>"""
    render(svg(W, H, body, defs), os.path.join(THEME, "background.png"))


# --- pixmaps --------------------------------------------------------------------------

def selection(height=36):
    defs = f"""<linearGradient id="g" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="{BLUE}" stop-opacity="0.42"/>
        <stop offset="0.7" stop-color="{BLUE}" stop-opacity="0.14"/>
        <stop offset="1" stop-color="{BLUE}" stop-opacity="0.06"/></linearGradient>
      <linearGradient id="top" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="#ffffff" stop-opacity="0.22"/>
        <stop offset="1" stop-color="#ffffff" stop-opacity="0.02"/></linearGradient>"""
    full_w = 600
    body = (f'<rect x="0" y="0" width="{full_w}" height="{height}" rx="9" fill="url(#g)"/>'
            f'<rect x="9" y="0" width="{full_w - 18}" height="1" fill="url(#top)"/>'
            f'<rect x="0" y="8" width="3" height="{height - 16}" rx="1.5" fill="{BLUE_HI}"/>')
    full = os.path.join(WORK, "select-full.png")
    render(svg(full_w, height, body, defs), full)
    cap = 12
    for name, (x, w) in {"w": (0, cap), "c": (cap, full_w - 2 * cap), "e": (full_w - cap, cap)}.items():
        run("magick", full, "-crop", f"{w}x{height}+{x}+0", "+repage",
            # GRUB only decodes 8-bit RGB(A); stop ImageMagick picking a palette.
            # -strip drops the timestamp chunks so rebuilds are byte-identical.
            "-strip", "PNG32:" + os.path.join(THEME, f"select_{name}.png"))
    os.remove(full)


def nine_slice(prefix, body_fn, r, edge=4):
    size = 2 * r + edge
    full = os.path.join(WORK, f"{prefix}full.png")
    render(svg(size, size, body_fn(size)), full)
    cuts = {"nw": (0, 0, r, r), "n": (r, 0, edge, r), "ne": (r + edge, 0, r, r),
            "w": (0, r, r, edge), "c": (r, r, edge, edge), "e": (r + edge, r, r, edge),
            "sw": (0, r + edge, r, r), "s": (r, r + edge, edge, r), "se": (r + edge, r + edge, r, r)}
    for name, (x, y, w, h) in cuts.items():
        run("magick", full, "-crop", f"{w}x{h}+{x}+{y}", "+repage", "-strip",
            "PNG32:" + os.path.join(THEME, f"{prefix}{name}.png"))
    os.remove(full)


def scrollbar():
    for name, h, y in (("n", 6, 0), ("c", 4, -4), ("s", 6, -6)):
        render(svg(4, h, f'<rect y="{y}" width="4" height="12" rx="2" fill="{BLUE_HI}" fill-opacity="0.6"/>'),
               os.path.join(THEME, f"slider_{name}.png"))


# --- icons ----------------------------------------------------------------------------

def tile(colour, inner):
    defs = f"""<linearGradient id="t" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#ffffff" stop-opacity="0.28"/>
        <stop offset="0.5" stop-color="#ffffff" stop-opacity="0.06"/>
        <stop offset="1" stop-color="#000000" stop-opacity="0.18"/></linearGradient>"""
    body = (f'<rect x="2" y="2.5" width="28" height="28" rx="8" fill="#000" fill-opacity="0.35"/>'
            f'<rect x="2" y="1.5" width="28" height="28" rx="8" fill="{colour}"/>'
            f'<rect x="2" y="1.5" width="28" height="28" rx="8" fill="url(#t)"/>'
            f'<rect x="2.5" y="2" width="27" height="27" rx="7.5" fill="none" stroke="#ffffff" stroke-opacity="0.22"/>'
            + inner)
    return svg(32, 32, body, defs)


def badge(text):
    fs = {1: 15, 2: 12.5, 3: 9.5}.get(len(text), 8.5)
    return (f'<text x="16" y="{15.5 + fs * 0.36:.1f}" text-anchor="middle" font-family="{SANS}" '
            f'font-size="{fs}" font-weight="800" fill="#ffffff" letter-spacing="0.2">{text}</text>')


GLYPHS = {
    "folder": '<path d="M8.5 11.5a1.5 1.5 0 0 1 1.5-1.5h4l2 2h6a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5H10a1.5 1.5 0 0 1-1.5-1.5z" fill="#fff"/>',
    "pulse": '<path d="M8 16.5h4l2-5 3.5 9 2-4h4.5" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    "disk": '<ellipse cx="16" cy="11.5" rx="7" ry="2.6" fill="#fff"/><path d="M9 11.5v8c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6v-8" fill="none" stroke="#fff" stroke-width="2"/><path d="M9 15.5c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6" fill="none" stroke="#fff" stroke-width="1.6" stroke-opacity="0.8"/>',
    "term": '<path d="M9.5 11.5l4 4-4 4" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><rect x="15.5" y="18.5" width="7" height="2.2" rx="1.1" fill="#fff"/>',
    "globe": '<circle cx="16" cy="16" r="7" fill="none" stroke="#fff" stroke-width="2"/><ellipse cx="16" cy="16" rx="3" ry="7" fill="none" stroke="#fff" stroke-width="1.6"/><path d="M9 16h14" stroke="#fff" stroke-width="1.6"/>',
    "stack": '<path d="M16 8.5l7.5 3.8-7.5 3.8-7.5-3.8z" fill="#fff"/><path d="M8.5 16l7.5 3.8 7.5-3.8M8.5 19.6l7.5 3.8 7.5-3.8" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/>',
    "cross": '<rect x="13.8" y="8.5" width="4.4" height="15" rx="1.2" fill="#fff"/><rect x="8.5" y="13.8" width="15" height="4.4" rx="1.2" fill="#fff"/>',
    "win": '<rect x="9" y="9" width="6.5" height="6.5" rx="0.8" fill="#fff"/><rect x="16.5" y="9" width="6.5" height="6.5" rx="0.8" fill="#fff"/><rect x="9" y="16.5" width="6.5" height="6.5" rx="0.8" fill="#fff"/><rect x="16.5" y="16.5" width="6.5" height="6.5" rx="0.8" fill="#fff"/>',
    "shield": '<path d="M16 8l6.5 2.5v4.8c0 4-2.8 6.8-6.5 8.2-3.7-1.4-6.5-4.2-6.5-8.2v-4.8z" fill="#fff"/>',
    "back": '<path d="M18.5 10l-6 6 6 6" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
    "disc": '<circle cx="16" cy="16" r="7.5" fill="none" stroke="#fff" stroke-width="2"/><circle cx="16" cy="16" r="2.2" fill="#fff"/>',
}


def dir_class(path):
    return "dir" + path.replace("/", "-").lower()


def icons():
    d = os.path.join(THEME, "icons")
    os.makedirs(d, exist_ok=True)
    for folder in FOLDERS:
        render(tile(folder["colour"], GLYPHS[folder["glyph"]]),
               os.path.join(d, dir_class(folder["path"]) + ".png"))
    seen = set()
    for iso in IMAGES:
        if iso["icon"] not in seen:
            seen.add(iso["icon"])
            render(tile(iso["colour"], badge(iso["badge"])), os.path.join(d, iso["icon"] + ".png"))
    render(tile("#334155", GLYPHS["back"]), os.path.join(d, "vtoyret.png"))
    render(tile("#475569", GLYPHS["folder"]), os.path.join(d, "vtoydir.png"))
    render(tile("#475569", GLYPHS["disc"]), os.path.join(d, "vtoyiso.png"))


# --- theme.txt + ventoy.json -----------------------------------------------------------

def theme_txt(f):
    pct = PCT
    return f"""# Paul's Boot Drive - Ventoy GRUB theme, designed for 1024x768.
# Glass panel, glows and legend are baked into background.png; the menu below
# is positioned to sit exactly inside the panel.
desktop-image: "background.png"
desktop-color: "{INK}"
title-text: ""
message-font: "{f['inter-regular', 14]}"
message-color: "{TEXT}"
terminal-font: "{f['jetbrainsmono-regular', 14]}"
terminal-box: "terminal_box_*.png"

menu-tip-left: "{pct(PX + 44, W)}"
menu-tip-top: "{pct(TIP_Y - 1, H)}"
menu-tip-color: "{MUTED}"

+ boot_menu {{
  left = {MENU_X}
  top = {MENU_Y}
  width = {MENU_W}
  height = {MENU_H}

  item_font = "{f['inter-regular', 16]}"
  selected_item_font = "{f['inter-semibold', 16]}"
  item_color = "#c3cfdf"
  selected_item_color = "#ffffff"
  selected_item_pixmap_style = "select_*.png"

  item_height = 36
  item_spacing = 4
  item_padding = 4
  icon_width = 32
  icon_height = 32
  item_icon_space = 14

  scrollbar = true
  scrollbar_width = 4
  scrollbar_thumb = "slider_*.png"
}}

+ progress_bar {{
  id = "__timeout__"
  text = "@TIMEOUT_NOTIFICATION_SHORT@"
  font = "{f['inter-medium', 12]}"
  left = {PX + 24}
  top = {PY + PH - 26}
  width = {PW - 48}
  height = 16
  text_color = "#fbbf24"
  bar_style = "*"
  highlight_style = "*"
}}

+ hbox {{
  left = {PX + 26}
  top = {PY + PH - 26}
  width = 150
  height = 16
  + label {{ text = "@VTOY_MEM_DISK@" color = "#fbbf24" font = "{f['inter-semibold', 12]}" align = "left" }}
}}
+ hbox {{
  left = {PX + 176}
  top = {PY + PH - 26}
  width = 150
  height = 16
  + label {{ text = "@VTOY_ISO_RAW@" color = "#fbbf24" font = "{f['inter-semibold', 12]}" align = "left" }}
}}
+ hbox {{
  left = {PX + 326}
  top = {PY + PH - 26}
  width = 150
  height = 16
  + label {{ text = "@VTOY_GRUB2_MODE@" color = "#fbbf24" font = "{f['inter-semibold', 12]}" align = "left" }}
}}
+ hbox {{
  left = {PX + 476}
  top = {PY + PH - 26}
  width = 150
  height = 16
  + label {{ text = "@VTOY_WIMBOOT_MODE@" color = "#fbbf24" font = "{f['inter-semibold', 12]}" align = "left" }}
}}
+ hbox {{
  left = {PX + PW - 190}
  top = {PY + 30}
  width = 80
  height = 16
  + label {{ text = "@VTOY_ISO_UEFI_DRV@" color = "#fbbf24" font = "{f['inter-semibold', 12]}" align = "left" }}
}}
"""


def check_text():
    # The Inter PF2 fonts draw ( and ) as { and }, in menu names and tips alike.
    for e in FOLDERS + IMAGES:
        for field in ("name", "tip"):
            if "(" in e[field] or ")" in e[field]:
                sys.exit(f"catalog.json: {e['path']} {field} contains a parenthesis, "
                         f"which the boot menu font draws as a brace; use ' · ' instead")


def pf2_widths(path):
    """Advance width in pixels of every glyph in a PF2 font, read from its CHIX index."""
    data = open(path, "rb").read()
    i, widths = 12, {}                     # sections follow "FILE" <4> "PFF2"
    while i < len(data):
        tag, n = data[i:i + 4], int.from_bytes(data[i + 4:i + 8], "big")
        if tag == b"CHIX":                 # entries: code point u32, flags u8, glyph offset u32
            for j in range(i + 8, i + 8 + n, 9):
                off = int.from_bytes(data[j + 5:j + 9], "big")
                widths[int.from_bytes(data[j:j + 4], "big")] = int.from_bytes(data[off + 8:off + 10], "big", signed=True)
            break
        i += 8 + n
    return widths


def check_widths():
    # GRUB neither wraps nor clips: a tip wider than the panel runs out over the
    # background, so measure the text in the very fonts the menu draws it with.
    fonts = os.path.join(THEME, "fonts")
    tip_font = pf2_widths(os.path.join(fonts, "zz-default.pf2"))       # tips: "Unknown Regular 16"
    name_font = pf2_widths(os.path.join(fonts, "inter-semibold-16.pf2"))  # selected item, the wider one
    tip_x = round(W * int(PCT(PX + 44, W).rstrip("%")) / 100)
    room = {"tip": PX + PW - 24 - tip_x,                             # to the panel's inner rule
            "name": MENU_W - 2 * 4 - 32 - 14 - 4}                    # padding, icon, gap, scrollbar
    errors = []
    for e in FOLDERS + IMAGES:
        for field, font in (("tip", tip_font), ("name", name_font)):
            width = sum(font.get(ord(ch), 0) for ch in e[field])
            if width > room[field]:
                errors.append(f"catalog.json: {e['path']} {field} is {width} px wide, "
                              f"{width - room[field]} px more than the menu has room for")
    if errors:
        sys.exit("\n".join(errors))


# A version-looking word: 9.20, 3.3.5-11, 2.06s4, v2.0.2, 26H2. Not 11, 2025,
# 64-bit or Memtest86+, which name the product rather than its release.
VERSION_WORD = re.compile(r"v?\d+(?:[.-]\d+)+[a-z]?\d*|\d+H\d")


def menu_name(e):
    """The entry's menu text; without version words in a --docs build."""
    if not DOCS:
        return e["name"]
    # Split on single spaces so the catalog's double-spaced separators survive.
    return " ".join(w for w in e["name"].split(" ") if not VERSION_WORD.fullmatch(w)).strip()


def ventoy_json(fonts):
    tdir = "/ventoy/" + THEME_REL
    cfg = {
        "control": [
            {"VTOY_DEFAULT_MENU_MODE": "1"},
            {"VTOY_TREE_VIEW_MENU_STYLE": "1"},
            {"VTOY_FILT_DOT_UNDERSCORE_FILE": "1"},
        ],
        "theme": {
            "file": f"{tdir}/theme.txt",
            "gfxmode": "1024x768",
            "display_mode": "GUI",
            "ventoy_left": PCT(BRAND_X + 8, W),
            "ventoy_top": PCT(H - 40, H),
            "ventoy_color": DIM,
            "fonts": [f"{tdir}/fonts/{n}" for n in sorted(os.listdir(os.path.join(THEME, "fonts")))
                      if n.endswith(".pf2")],
        },
        "menu_alias": [{"dir": e["path"], "alias": e["name"]} for e in FOLDERS]
                    + [{"image": e["path"], "alias": menu_name(e)} for e in IMAGES],
        "menu_tip": {
            "left": PCT(PX + 44, W),
            "top": PCT(TIP_Y - 1, H),
            "color": MUTED,
            "tips": [{"dir": e["path"], "tip": e["tip"]} for e in FOLDERS]
                  + [{"image": e["path"], "tip": e["tip"]} for e in IMAGES],
        },
        "menu_class": [{"dir": e["path"], "class": dir_class(e["path"])} for e in FOLDERS]
                    # Ventoy matches a key only if it is strictly shorter than the file name.
                    + [{"key": os.path.splitext(os.path.basename(e["path"]))[0], "class": e["icon"]}
                       for e in IMAGES],
    }
    with open(os.path.join(OUT, "ventoy.json"), "w") as f:
        json.dump(cfg, f, indent=4, ensure_ascii=False)
        f.write("\n")


def main():
    check_text()
    # Only this build's own output: a --docs build leaves build/ventoy/ alone.
    for d in (OUT, WORK):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(THEME)
    os.makedirs(WORK)
    fonts = build_fonts()
    check_widths()
    cut_logo()
    background()
    selection()
    scrollbar()
    nine_slice("terminal_box_", lambda s: (
        f'<rect x="0.5" y="0.5" width="{s - 1}" height="{s - 1}" rx="10" fill="#050912" '
        f'fill-opacity="0.94" stroke="{BLUE_HI}" stroke-opacity="0.35"/>'), r=10)
    icons()
    with open(os.path.join(THEME, "theme.txt"), "w") as f:
        f.write(theme_txt(fonts))
    ventoy_json(fonts)
    print("fonts:", sorted(set(fonts.values())))
    print("built", OUT)


if __name__ == "__main__":
    sys.exit(main())
