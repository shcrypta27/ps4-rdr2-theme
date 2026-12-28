#!/usr/bin/env python3
"""Red system tiles and custom menu sounds. Run after build_assets.py."""

import os
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.environ.get("THEME_LIB", "/tmp/themelib"))
from app import vag

THEME = Path("theme")
RED = (164, 18, 14)        # change this for another shade of red
WHITE = (255, 255, 255)
S = 4                      # draw 4x larger, then shrink for smooth edges


def icon(name):
    img = Image.new("RGB", (512 * S, 512 * S), RED)
    d = ImageDraw.Draw(img)

    def p(values):
        return [v * S for v in values]

    def rect(*box, fill=None, width=18, r=12):
        d.rounded_rectangle(p(box), r * S, fill=fill,
                            outline=None if fill else WHITE, width=width * S)

    def oval(*box, fill=None, width=18):
        d.ellipse(p(box), fill=fill, outline=None if fill else WHITE, width=width * S)

    def line(*points, width=18):
        d.line(p(points), fill=WHITE, width=width * S, joint="curve")

    def poly(*points, fill=WHITE):
        d.polygon(p(points), fill=fill)

    if name == "gallery":
        rect(120, 140, 392, 340)
        oval(160, 175, 205, 220, fill=WHITE)
        poly(140, 320, 225, 235, 275, 285, 310, 250, 372, 320)
    elif name == "tvvideo":
        rect(105, 135, 407, 325)
        line(195, 365, 317, 365)
    elif name == "library":
        for x in (130, 221, 312):
            for y in (130, 221, 312):
                rect(x, y - 15, x + 70, y + 55, fill=WHITE, r=6)
    elif name == "folder":
        rect(120, 150, 250, 210, fill=WHITE)
        rect(120, 180, 392, 345, fill=WHITE)
    elif name == "browser":
        oval(136, 120, 376, 360)
        oval(202, 120, 310, 360, width=12)
        line(140, 240, 372, 240, width=12)
    elif name == "disc":
        oval(136, 120, 376, 360)
        oval(226, 210, 286, 270)
    elif name == "usbmusic":
        oval(150, 295, 230, 355, fill=WHITE)
        oval(285, 270, 365, 330, fill=WHITE)
        line(220, 325, 220, 160, 355, 130, 355, 300)
    elif name == "shareplay":
        line(165, 240, 345, 150)
        line(165, 240, 345, 330)
        for x, y in ((165, 240), (345, 150), (345, 330)):
            oval(x - 40, y - 40, x + 40, y + 40, fill=WHITE)
    elif name == "livefromps":
        rect(105, 135, 407, 325)
        poly(225, 185, 225, 275, 305, 230)
    return img.resize((512, 512), Image.Resampling.LANCZOS)


NAMES = ["browser", "disc", "folder", "gallery", "library",
         "livefromps", "shareplay", "tvvideo", "usbmusic"]

icon_dir = THEME / "texture/content_icon"
icon_dir.mkdir(parents=True, exist_ok=True)
for name in NAMES:
    icon(name).save(icon_dir / f"{name}.png", optimize=True)

# Menu sounds from your own MP3 files.
SOUNDS = {"se_cursor": "ps5_scroll", "se_decide": "ps5_select", "se_cancel": "ps5_back"}
for name, source in SOUNDS.items():
    mp3 = Path(f"sound/{source}.mp3")
    if not mp3.is_file():
        raise SystemExit(f"Missing {mp3}")
    raw = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(mp3),
         "-f", "s16le", "-ac", "1", "-ar", "48000", "-"],
        check=True, capture_output=True).stdout
    pcm = np.frombuffer(raw, dtype="<i2")
    loud = np.flatnonzero(np.abs(pcm.astype(np.int32)) > 300)
    if loud.size == 0:
        raise SystemExit(f"{mp3} is silent")
    # Cut silence at both ends, so the sound starts right away (max 1.5 s).
    pcm = pcm[loud[0]:loud[-1] + 1][:72000].copy()
    fade = min(480, len(pcm))
    pcm[-fade:] = (pcm[-fade:] * np.linspace(1, 0, fade)).astype(np.int16)
    (THEME / f"sound/{name}.vag").write_bytes(vag.encode(pcm, 48000, name))
    print(f"{name}: {len(pcm) / 48000:.2f}s from {mp3}")

# Add the icons to the package list.
gp4 = THEME / "theme.gp4"
text = gp4.read_text(encoding="utf-8")
entries = "".join(
    f'    <file targ_path="texture/content_icon/{n}.png" '
    f'orig_path="texture/content_icon/{n}.png"/>\n' for n in NAMES)
old_dir = '<dir targ_name="texture"/>'
if old_dir not in text or "</files>" not in text:
    raise SystemExit("theme.gp4 layout changed; cannot add the icons")
text = text.replace("  </files>", entries + "  </files>")
text = text.replace(old_dir,
                    '<dir targ_name="texture">\n      <dir targ_name="content_icon"/>\n    </dir>')
gp4.write_text(text, encoding="utf-8", newline="\n")
print(f"Added {len(NAMES)} red tiles and {len(SOUNDS)} menu sounds")
