#!/usr/bin/env python3
"""Build PS4 RDR2 Campfire theme assets from the original frame set."""

from __future__ import annotations

import glob
import os
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps


ROOT = Path.cwd()
THEME = ROOT / "theme"
MAX_ACTORS = 48
MAX_RAF_DDS_BYTES = 6 * 1024 * 1024
MAX_ANIMATION_FRAMES = MAX_ACTORS - 1  # one actor is reserved for the static background
SOURCE_FRAME_DELAY = 0.06
WIDTH, HEIGHT = 1280, 720
X0, Y0, X1, Y1 = 496, 0, 880, 576


def count_declared_actors(scene_root: ET.Element) -> int:
    """Count only top-level RAF actor declarations, not sequence references."""
    return len(scene_root.findall("./actor"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def frame_number(path: str) -> int:
    match = re.search(r"frame_(\d+)", Path(path).name)
    if not match:
        raise ValueError(f"Unexpected frame filename: {path}")
    return int(match.group(1))


def choose_loop_window(full: np.ndarray, count: int) -> int:
    """Choose a contiguous source window whose first/last animated crops match best."""
    max_start = len(full) - count
    if max_start <= 0:
        return 0
    best_start = 0
    best_score = float("inf")
    for start in range(max_start + 1):
        first = full[start, Y0:Y1, X0:X1].astype(np.int16)
        last = full[start + count - 1, Y0:Y1, X0:X1].astype(np.int16)
        score = float(np.mean(np.abs(first - last)))
        if score < best_score:
            best_score = score
            best_start = start
    return best_start


def main() -> None:
    theme_lib = os.environ.get("THEME_LIB", "/tmp/themelib")
    sys.path.insert(0, theme_lib)

    from app import dxt1, mdx, raf, vag

    frame_paths = sorted(
        glob.glob("[1-4]/frame_*.png"),
        key=frame_number,
    )
    require(bool(frame_paths), "No frame_*.png images found in folders 1-4")

    for path in frame_paths:
        with Image.open(path) as image:
            require(image.size == (WIDTH, HEIGHT),
                    f"{path}: expected {WIDTH}x{HEIGHT}, got {image.size}")

    count = min(
        int(os.environ.get("ANIM_FRAMES", str(MAX_ANIMATION_FRAMES))),
        len(frame_paths),
        MAX_ANIMATION_FRAMES,
    )
    require(count >= 2, "At least two animation frames are required")

    # The source files are 16.67 fps (0.06 s per frame). Keep native timing.
    # A full 89-frame loop cannot fit the 48-actor RAF limit, so use the
    # smoothest contiguous 47-frame segment and loop it at the source rate.
    wait = SOURCE_FRAME_DELAY

    source_frames = []
    for path in frame_paths:
        with Image.open(path) as image:
            rgb = ImageOps.fit(
                image.convert("RGB"),
                (WIDTH, HEIGHT),
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
            source_frames.append(np.asarray(rgb, dtype=np.uint8))
    full = np.stack(source_frames)
    del source_frames

    start = choose_loop_window(full, count)
    selected = full[start:start + count]
    still = np.median(full, axis=0).astype(np.uint8)

    # Keep the original framing and resolution. Lanczos is used only when
    # a resize is needed; DXT1 is the PS4 RAF texture format used by this project.
    source = Image.open(frame_paths[len(frame_paths) // 2]).convert("RGBA")
    source = Image.alpha_composite(Image.new("RGBA", source.size, "black"), source)

    def render(path: str, size: tuple[int, int], mode: str = "RGBA") -> None:
        output = THEME / path
        output.parent.mkdir(parents=True, exist_ok=True)
        fitted = ImageOps.fit(
            source,
            size,
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        if mode == "RGB":
            fitted = Image.alpha_composite(
                Image.new("RGBA", fitted.size, "black"), fitted
            ).convert("RGB")
        else:
            fitted = fitted.convert(mode)
        fitted.save(output, format="PNG", optimize=True)

    render("texture/preview.png", (740, 416))
    render("sce_sys/icon0.png", (512, 512), "RGB")

    raf_dir = THEME / "scene/background.raf"
    raf_dir.mkdir(parents=True, exist_ok=True)

    def write_dds(rgb: np.ndarray, name: str) -> int:
        rgba = np.asarray(Image.fromarray(rgb).convert("RGBA"))
        payload = dxt1.encode_dds(rgba)
        require(payload[:4] == b"DDS ", f"{name}: encoder did not produce a DDS file")
        require(len(payload) >= 128, f"{name}: DDS header is truncated")
        dds_height, dds_width = struct.unpack_from("<II", payload, 12)
        require(payload[84:88] == b"DXT1", f"{name}: expected DXT1 texture encoding")
        require((dds_width, dds_height) == (rgb.shape[1], rgb.shape[0]),
                f"{name}: DDS dimensions do not match source pixels")
        output = raf_dir / name
        output.write_bytes(payload)
        return len(payload)

    total_dds_bytes = write_dds(still, "bg.dds")

    # Feather only the moving overlay boundary to avoid a visible rectangle.
    yy, xx = np.mgrid[0:Y1 - Y0, 0:X1 - X0]
    edge = np.minimum(
        np.minimum(xx, X1 - X0 - 1 - xx),
        Y1 - Y0 - 1 - yy,
    )
    mask = np.clip(edge / 32.0, 0.0, 1.0)[..., None]

    material_names: list[str] = []
    for index, frame in enumerate(selected):
        part = frame[Y0:Y1, X0:X1].astype(np.float32)
        background = still[Y0:Y1, X0:X1].astype(np.float32)
        composite = part * mask + background * (1.0 - mask)
        name = f"{index:02d}.dds"
        material_names.append(name)
        total_dds_bytes += write_dds(np.rint(composite).clip(0, 255).astype(np.uint8), name)

    require(
        total_dds_bytes <= MAX_RAF_DDS_BYTES,
        f"RAF DDS payload exceeds 6 MiB: {total_dds_bytes} bytes",
    )

    half_w, half_h = raf.plane_half_size()
    (raf_dir / "plane.mdx").write_bytes(
        mdx.quad_model(node_name="plane", half_w=half_w, half_h=half_h)
    )

    def region_arrays(hw, hh, depth, uv):
        left, right = (-hw + 2 * hw * x / WIDTH for x in (X0, X1))
        top, bottom = (hh - 2 * hh * y / HEIGHT for y in (Y0, Y1))
        vertices = b"".join([
            mdx.vertex(left, depth, top, 0, 0),
            mdx.vertex(left, depth, bottom, 0, 1),
            mdx.vertex(right, depth, bottom, 1, 1),
            mdx.vertex(right, depth, top, 1, 0),
        ])
        return mdx.Record(
            mdx.TAG_ARRAYS,
            "arrays-0",
            payload=struct.pack("<HHII", 0x23, 0x490, 14, 4) + vertices,
        )

    mdx.quad_arrays = region_arrays
    (raf_dir / "fire.mdx").write_bytes(
        mdx.quad_model(node_name="fire", half_w=half_w, half_h=half_h)
    )

    scene = raf.build_scene(material_names, wait)
    for index in range(count):
        old = f'model="plane" material="f{index:02d}"'
        alpha = 1 if index == 0 else 0
        line = f'{old} color="1 1 1 {alpha}" position="0 0 9"'
        require(line in scene, f"RAF template changed: expected actor material {index:02d}")
        replacement = (
            line.replace(old, f'model="fire" material="f{index:02d}"')
                .replace('"0 0 9"', '"0 0 9.05"')
        )
        scene = scene.replace(line, replacement)

    scene = scene.replace(
        '<model id="plane" file="plane.fbx"/>',
        '<model id="plane" file="plane.fbx"/>\n'
        '\t<model id="fire" file="fire.fbx"/>\n'
        '\t<material id="bg" effect="pure_texture">\n'
        '\t\t<texture file="bg.dds"/>\n'
        '\t</material>',
    )
    scene = scene.replace(
        '<actor id="f00" model=',
        '<actor id="bg" model="plane" material="bg" color="1 1 1 1" '
        'position="0 0 9" zsort="back_to_front"/>\n\t<actor id="f00" model=',
        1,
    )
    (raf_dir / "index.xml").write_text(scene, encoding="utf-8", newline="\n")

    root = ET.fromstring(scene)
    # Sequence playback commands can also contain <actor> elements. Count
    # only scene-level actor declarations for the console's actor budget.
    actor_count = count_declared_actors(root)
    require(actor_count <= MAX_ACTORS,
            f"RAF declared actor limit exceeded: {actor_count}/{MAX_ACTORS}")
    dds_files = list(raf_dir.glob("*.dds"))
    actual_dds_bytes = sum(path.stat().st_size for path in dds_files)
    require(actual_dds_bytes <= MAX_RAF_DDS_BYTES,
            f"RAF directory DDS payload exceeds 6 MiB: {actual_dds_bytes} bytes")
    require(len(dds_files) == count + 1,
            f"Expected {count + 1} DDS files, found {len(dds_files)}")

    print(
        f"Animation: source frames {start}-{start + count - 1}, "
        f"{count} frames, {1 / wait:.2f} FPS, loop {count * wait:.2f}s, "
        f"{actor_count} actors, {actual_dds_bytes} DDS bytes"
    )

    # Generate subtle menu effects as 48 kHz mono PCM before HE-VAG encoding.
    rate = 48000
    rng = np.random.default_rng(7)

    def tone(freqs, duration, decay, noise=0.0):
        samples = np.arange(int(rate * duration)) / rate
        wave_data = sum(np.sin(2 * np.pi * freq * samples) for freq in freqs) / len(freqs)
        wave_data += noise * rng.uniform(-1, 1, samples.size) * np.exp(-samples * decay * 3)
        envelope = np.minimum(samples / 0.002, 1) * np.exp(-samples * decay)
        envelope *= np.minimum((duration - samples) / 0.005, 1)
        return (np.clip(wave_data * envelope, -1, 1) * 18000).astype(np.int16)

    sounds = {
        "se_cursor": tone([420, 1130], 0.07, 60, noise=0.6),
        "se_decide": np.concatenate([
            tone([523, 1046], 0.07, 25),
            tone([784, 1568], 0.22, 14),
        ]),
        "se_cancel": np.concatenate([
            tone([440, 880], 0.07, 25),
            tone([294, 588], 0.20, 16),
        ]),
    }
    sound_dir = THEME / "sound"
    sound_dir.mkdir(parents=True, exist_ok=True)
    for name, pcm in sounds.items():
        data = bytearray(vag.encode(pcm, rate, name))
        require(len(data) >= 0x20, f"VAG encoder returned invalid data for {name}")
        # HE-VAG header used by PS4 theme sound effects.
        data[4:8] = struct.pack(">I", 0x00020001)
        data[0x1E] = 1
        require(data[:4] == b"VAGp", f"{name}: invalid VAG magic")
        require(len(data) >= 0x30 and len(data) % 16 == 0,
                f"{name}: invalid VAG data alignment/length")
        (sound_dir / f"{name}.vag").write_bytes(data)

    bgm = sound_dir / "bgm_home.at9"
    has_bgm = bgm.is_file() and bgm.stat().st_size > 0
    if has_bgm:
        require(bgm.stat().st_size <= 2 * 1024 * 1024,
                f"PS4 theme BGM exceeds 2 MiB: {bgm.stat().st_size} bytes")
        from validate_at9 import validate_at9
        validate_at9(bgm)
        print(f"Background music: {bgm.stat().st_size} bytes (validated ATRAC9)")
    else:
        print("::error::Missing sound/bgm_home.at9; background music is required")
        raise SystemExit(1)

    xml = """<?xml version="1.0" encoding="utf-8"?>
<theme>
    <format-version>4.0</format-version>
    <themecolor>2</themecolor>
    <label>RDR2-Campfire</label>
    <fontcolor>#FFFFFFFF</fontcolor>
    <fontshadowcolor>#FF000000</fontshadowcolor>
    <focuscolor>#FFFF5A36</focuscolor>
    <homescreen-dimmer>#00FFFFFF</homescreen-dimmer>
    <functionscreen-dimmer>#00FFFFFF</functionscreen-dimmer>
    <titlename-dimmer>#00FFFFFF</titlename-dimmer>
    <homebgm-enable>True</homebgm-enable>
</theme>
"""
    (THEME / "theme.xml").write_text(xml, encoding="utf-8", newline="\n")

    files = sorted(
        path.relative_to(THEME).as_posix()
        for path in THEME.rglob("*")
        if path.is_file()
    )
    files.append("sce_sys/param.sfo")
    entries = "\n".join(
        f'    <file targ_path="{path}" orig_path="{path}"/>'
        for path in files
    )
    gp4 = f"""<?xml version="1.0" encoding="utf-8"?>
<psproject fmt="gp4" version="1000">
  <volume>
    <volume_type>pkg_ps4_theme</volume_type>
    <volume_ts>{time.strftime("%Y-%m-%d %H:%M:%S")}</volume_ts>
    <package content_id="{os.environ['CONTENT_ID']}" passcode="{'0' * 32}" entitlement_key="{'0' * 32}"/>
  </volume>
  <files img_no="0">
{entries}
  </files>
  <rootdir>
    <dir targ_name="sce_sys"/>
    <dir targ_name="scene">
      <dir targ_name="background.raf"/>
    </dir>
    <dir targ_name="sound"/>
    <dir targ_name="texture"/>
  </rootdir>
</psproject>
"""
    (THEME / "theme.gp4").write_text(gp4, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
