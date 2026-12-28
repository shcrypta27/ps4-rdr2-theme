#!/usr/bin/env python3
"""Prepare the supplied fireplace loop for Sony's ATRAC9 encoder."""

from __future__ import annotations

import argparse
import math
import wave
from pathlib import Path

import numpy as np


def prepare(source: Path, destination: Path) -> None:
    with wave.open(str(source), "rb") as wav:
        if wav.getcomptype() != "NONE":
            raise ValueError("Input WAV must be uncompressed PCM")
        if wav.getnchannels() != 2:
            raise ValueError("Input WAV must be stereo")
        if wav.getsampwidth() != 2:
            raise ValueError("Input WAV must be signed 16-bit PCM")
        if wav.getframerate() != 48000:
            raise ValueError("Input WAV must be 48,000 Hz")
        pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").copy()
        pcm = pcm.reshape(-1, 2)

    if len(pcm) == 0:
        raise ValueError("Input WAV is empty")

    boundary_delta = int(np.max(np.abs(
        pcm[0].astype(np.int32) - pcm[-1].astype(np.int32)
    )))
    if boundary_delta > 1024:
        raise ValueError(
            f"Loop boundary is discontinuous (max first/last sample delta {boundary_delta}); "
            "repair the WAV loop before encoding"
        )

    peak = int(np.max(np.abs(pcm.astype(np.int32))))
    if peak == 0:
        raise ValueError("Input WAV is silent")

    # Normalize peaks to -3 dBFS, retaining enough headroom to avoid clipping.
    target_peak = int(32767 * (10 ** (-3.0 / 20.0)))
    gain = min(target_peak / peak, 4.0)
    normalized = np.rint(pcm.astype(np.float64) * gain)
    normalized = np.clip(normalized, -32768, 32767).astype("<i2")

    # The source loop already has a near-zero boundary discontinuity. Do not
    # add a fade that would alter its original ambient texture.
    with wave.open(str(destination), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(normalized.tobytes())

    print(
        f"Prepared {source}: {len(normalized) / 48000:.2f}s, "
        f"48 kHz stereo PCM, loop boundary delta {boundary_delta}, "
        f"gain {20 * math.log10(gain):.2f} dB"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.destination)
