"""Generate MOBI heading ornaments in memory using only the standard library."""

from functools import cache
from math import pi, sin
from struct import pack
from zlib import compress, crc32


@cache
def diamond_line_gif() -> bytes:
    """Flatten the complete diamond divider onto white for legacy KF7 readers."""
    return _encode_gif(768, 64, _diamond_line_rows())


@cache
def fade_line_gif() -> bytes:
    """Flatten the gradient divider onto white for legacy KF7 readers."""
    return _encode_gif(768, 64, _fade_line_rows())


def _encode_gif(width: int, height: int, rows: bytearray) -> bytes:
    """Flatten black RGBA scanlines onto white and encode a grayscale GIF.

    Reset the LZW dictionary before codes need ten bits. This keeps a small,
    fixed-width encoder while retaining compression of repeated scanlines.
    """
    stride = 1 + width * 4
    pixels = bytes(255 - rows[y * stride + 4 * x + 4] for y in range(height) for x in range(width))
    codes = [256]  # LZW clear code; 257 is the end code.
    dictionary = {bytes([value]): value for value in range(256)}
    prefix = b''
    for value in pixels:
        suffix = bytes([value])
        candidate = prefix + suffix
        if candidate in dictionary:
            prefix = candidate
            continue
        codes.append(dictionary[prefix])
        dictionary[candidate] = len(dictionary) + 2
        if len(dictionary) + 2 >= 510:
            codes.append(256)
            dictionary = {bytes([value]): value for value in range(256)}
        prefix = suffix
    if prefix:
        codes.append(dictionary[prefix])
    codes.append(257)
    encoded = bytearray()
    bits = count = 0
    for code in codes:
        bits |= code << count
        count += 9
        while count >= 8:
            encoded.append(bits & 255)
            bits >>= 8
            count -= 8
    if count:
        encoded.append(bits & 255)
    palette = bytes(value for gray in range(256) for value in (gray, gray, gray))
    blocks = b''.join(bytes([len(encoded[p : p + 255])]) + encoded[p : p + 255] for p in range(0, len(encoded), 255))
    return (
        b'GIF89a'
        + pack('<HHBBB', width, height, 0xF7, 255, 0)
        + palette
        + b','
        + pack('<HHHHB', 0, 0, width, height, 0)
        + b'\x08'
        + blocks
        + b'\0;'
    )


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


def _diamond_line_rows() -> bytearray:
    """Draw pale side rules and a hollow diamond as black RGBA scanlines."""
    width, height = 768, 64
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            alpha = 0
            if (x < 308 or x >= 460) and 28 <= y < 36:
                alpha = 128
            elif abs(x - width / 2) <= 28:
                coverage = sum(
                    20 <= abs(x + dx - width / 2) + abs(y + dy - height / 2) <= 28
                    for dy in (0.125, 0.375, 0.625, 0.875)
                    for dx in (0.125, 0.375, 0.625, 0.875)
                )
                alpha = round(128 * coverage / 16)
            rows.extend((0, 0, 0, alpha))
    return rows


@cache
def fade_line_png() -> bytes:
    """Draw a 768×64 horizontal line fading to transparent at both ends."""
    return _encode_png(768, 64, _fade_line_rows())


def _fade_line_rows() -> bytearray:
    """Draw the gradient once in the scanline format shared by PNG and GIF."""
    width, height = 768, 64
    line = bytearray([0])  # PNG filter: None.
    for x in range(width):
        alpha = round(190 * sin(pi * (x + 0.5) / width) ** 2)
        line.extend((0, 0, 0, alpha))
    blank = bytes(1 + width * 4)
    return bytearray(blank * 28) + line * 8 + blank * (height - 36)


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
