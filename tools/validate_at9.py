#!/usr/bin/env python3
"""Validate the ATRAC9 RIFF/WAVE container used for PS4 theme BGM."""

from __future__ import annotations

import struct
import sys
from pathlib import Path


def chunks(data: bytes):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("Not a RIFF/WAVE ATRAC9 file")
    offset = 12
    while offset + 8 <= len(data):
        chunk_id = data[offset:offset + 4]
        size = struct.unpack_from("<I", data, offset + 4)[0]
        start = offset + 8
        end = start + size
        if end > len(data):
            raise ValueError(f"Truncated RIFF chunk {chunk_id!r}")
        yield chunk_id, data[start:end]
        offset = end + (size & 1)


def validate_at9(path: str | Path) -> dict:
    path = Path(path)
    data = path.read_bytes()
    if len(data) > 2 * 1024 * 1024:
        raise ValueError(f"ATRAC9 file exceeds 2 MiB ({len(data)} bytes)")

    declared_size = struct.unpack_from("<I", data, 4)[0]
    if declared_size != len(data) - 8:
        raise ValueError("RIFF size field does not match the file length")

    parsed = {name: payload for name, payload in chunks(data)}
    fmt = parsed.get(b"fmt ")
    if fmt is None or len(fmt) < 52:
        raise ValueError("Missing or incomplete ATRAC9 fmt chunk")

    tag, channels, sample_rate, byte_rate, block_align, bits = struct.unpack_from(
        "<HHIIHH", fmt, 0
    )
    if tag != 0xFFFE:
        raise ValueError(f"Expected ATRAC9 extensible format tag 0xFFFE, got 0x{tag:04X}")
    if channels != 2:
        raise ValueError(f"PS4 theme BGM must be stereo, got {channels} channels")
    if sample_rate != 48000:
        raise ValueError(f"PS4 theme BGM must be 48 kHz, got {sample_rate}")
    if byte_rate * 8 // 1000 != 144:
        raise ValueError(f"Expected 144 kbps ATRAC9, got {byte_rate * 8 // 1000} kbps")
    if block_align != 384:
        raise ValueError(f"Unexpected ATRAC9 block alignment: {block_align}")
    if b"smpl" not in parsed:
        raise ValueError("Missing smpl loop metadata; whole-file looping was not encoded")

    smpl = parsed[b"smpl"]
    if len(smpl) < 36:
        raise ValueError("Invalid smpl loop metadata")
    loop_count = struct.unpack_from("<I", smpl, 28)[0]
    if loop_count < 1:
        raise ValueError("ATRAC9 file has no enabled loop points")

    return {
        "bytes": len(data),
        "channels": channels,
        "sample_rate": sample_rate,
        "bitrate_kbps": byte_rate * 8 // 1000,
        "loop_count": loop_count,
    }


if __name__ == "__main__":
    try:
        result = validate_at9(sys.argv[1])
    except (IndexError, OSError, ValueError) as error:
        raise SystemExit(f"ATRAC9 validation failed: {error}")
    print("ATRAC9 OK:", result)
