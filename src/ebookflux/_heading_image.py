"""Generate MOBI8 heading ornaments in memory using only the standard library."""

from functools import cache
from math import pi, sin
from struct import pack
from zlib import compress, crc32


@cache
def diamond_png() -> bytes:
    """Draw a 64×64 hollow diamond on a transparent background."""
    width, height = 64, 64
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # PNG filter: None.
        for x in range(width):
            coverage = 0
            for dy in (0.125, 0.375, 0.625, 0.875):
                for dx in (0.125, 0.375, 0.625, 0.875):
                    px, py = x + dx, y + dy
                    distance = abs(px - width / 2) + abs(py - height / 2)
                    coverage += 20 <= distance <= 28
            alpha = round(255 * coverage / 16)
            rows.extend((0, 0, 0, alpha))
    return _encode_png(width, height, rows)


@cache
def fade_line_png() -> bytes:
    """Draw a 768×64 horizontal line fading to transparent at both ends."""
    width, height = 768, 64
    line = bytearray([0])  # PNG filter: None.
    for x in range(width):
        alpha = round(190 * sin(pi * (x + 0.5) / width) ** 2)
        line.extend((0, 0, 0, alpha))
    blank = bytes(1 + width * 4)
    rows = bytearray(blank * 28) + line * 8 + blank * (height - 36)
    return _encode_png(width, height, rows)


def _encode_png(width: int, height: int, rows: bytearray) -> bytes:
    """Encode RGBA scanlines with their PNG filter bytes."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return pack('>I', len(data)) + kind + data + pack('>I', crc32(kind + data))

    return (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))
        + chunk(b'IDAT', compress(bytes(rows), 9))
        + chunk(b'IEND', b'')
    )
