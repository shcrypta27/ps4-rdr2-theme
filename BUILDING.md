# RDR2 Campfire Theme — Build Notes

## GitHub Actions

Run **Build PS4 RDR2 Theme PKG** from the repository's Actions tab using
`workflow_dispatch`.

The workflow uses two jobs:

1. `encode-audio` runs on `windows-latest` because Sony's `at9tool.exe` is a
   Windows executable. It downloads the pinned ATRACTool release, prepares
   `sound/fireplace_soft_loop.wav` as 48 kHz stereo 16-bit PCM, encodes it as
   144 kbps ATRAC9 with whole-file looping, validates the resulting RIFF/ATRAC9
   container and uploads `sound/bgm_home.at9` as a short-lived artifact.
2. `build` runs on `ubuntu-latest`. It downloads the encoded `.at9`, generates
   the RAF scene, DDS textures, menu VAG files, `theme.xml`, GP4 and PARAM.SFO,
   then builds and validates the theme PKG.

No WAV file is renamed to `.at9`. The encoder performs a real ATRAC9 encode.
The workflow intentionally fails if the source WAV, the encoder, the loop
metadata, or the generated `.at9` file is missing or invalid.

## Animation limits and timing

The supplied source contains 89 PNG frames at 1280×720, each marked
`0.06s` (about 16.67 source FPS). The PS4 RAF scene is kept within 48 actors:
47 animated frame actors plus one static background actor. The build selects
the contiguous 47-frame window with the smallest visual difference between
its first and last animated crops, and uses the original 0.06-second frame
interval. The resulting animation is about 2.82 seconds per loop.

A 25–30 FPS full-length 89-frame loop cannot be represented by this RAF scene
under the 48-actor cap. Increasing the number of frames beyond 47 would break
the actor budget; increasing the playback rate without new source frames would
not create genuine additional motion detail.

The animated region remains 384×576 within the 1280×720 scene. The still
background remains 1280×720. The workflow checks both the 48-actor limit and
the 6 MiB DDS payload limit before packaging.

## Image assets

- `texture/preview.png`: 740×416.
- `sce_sys/icon0.png`: 512×512 RGB.
- `scene/background.raf/bg.dds`: 1280×720 static background.
- Animated DDS textures: cropped 384×576 frames.

Lanczos resampling is used for fitted PNG outputs. DXT1 remains the texture
encoding used by the existing RAF toolchain; it is a lossy PS4-compatible
format, so some compression is inherent.

## Audio

The provided WAV was inspected as 60 seconds of uncompressed 48 kHz, stereo,
16-bit PCM. Its first/last sample boundary differs by only 29 PCM units. The
preparation script checks that boundary, preserves the waveform's loop shape,
and applies peak normalization to -3 dBFS to provide headroom. The ATRAC9 encoder uses
144 kbps and `-wholeloop`.

The generated `theme.xml` enables `<homebgm-enable>True</homebgm-enable>` only
after the `.at9` file exists and passes validation. The final package checks
that the file is present and below 2 MiB.

## What still requires a real PS4

A successful GitHub Actions build and PKG validation do not prove playback on
every console/firmware. Install and apply the generated theme on the target
PS4 to verify the visual loop, music playback/looping, menu effects, and
stability. The project keeps the existing Content ID and TITLE_ID unchanged.
