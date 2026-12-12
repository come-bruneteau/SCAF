"""Experimental G-LOC overlay transport; does NOT modify stable SHD3.

SGC1 packets are advisory visual intensity only, not a medical assessment.
The native receiver must ignore data older than 500 ms and remain opt-in.
"""
from __future__ import annotations

import math
import struct

MAGIC = b"SGC1"
FORMAT = "<4sIfI"
SIZE = struct.calcsize(FORMAT)
FLAG_ACTIVE = 1


def encode_intensity(sequence: int, intensity: float, *, active: bool = True) -> bytes:
    if type(sequence) is not int or not 0 <= sequence <= 0xFFFFFFFF:
        raise ValueError("Invalid sequence")
    if isinstance(intensity, bool) or not isinstance(intensity, (int, float)) or not math.isfinite(intensity):
        raise ValueError("Invalid G-LOC intensity")
    if not 0.0 <= intensity <= 1.0:
        raise ValueError("Intensity must be normalized")
    if type(active) is not bool:
        raise ValueError("Active must be boolean")
    return struct.pack(FORMAT, MAGIC, sequence, float(intensity) if active else 0.0,
                       FLAG_ACTIVE if active else 0)


def decode_intensity(payload: bytes) -> tuple[int, float, bool]:
    if len(payload) != SIZE:
        raise ValueError("Invalid SGC1 packet size")
    magic, sequence, intensity, flags = struct.unpack(FORMAT, payload)
    if magic != MAGIC or flags & ~FLAG_ACTIVE or not math.isfinite(intensity) or not 0 <= intensity <= 1:
        raise ValueError("Invalid SGC1 packet")
    return sequence, intensity if flags & FLAG_ACTIVE else 0.0, bool(flags & FLAG_ACTIVE)
