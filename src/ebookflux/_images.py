"""Read JPEG and PNG dimensions without decoding image pixels."""

from typing import BinaryIO


def image_info(source: BinaryIO) -> tuple[str, str, int, int]:
    header = source.read(8)
    if header == b'\x89PNG\r\n\x1a\n':
        chunk = source.read(16)
        if len(chunk) == 16 and chunk[:8] == b'\x00\x00\x00\rIHDR':
            width = int.from_bytes(chunk[8:12], 'big')
            height = int.from_bytes(chunk[12:16], 'big')
            if width > 0 and height > 0:
                return 'cover.png', 'image/png', width, height
        raise ValueError('Invalid PNG cover dimensions')

    if not header.startswith(b'\xff\xd8\xff'):
        raise ValueError('Cover must be a JPEG or PNG image')
    source.seek(2)
    while source.read(1) == b'\xff':
        marker = source.read(1)
        while marker == b'\xff':
            marker = source.read(1)
        if not marker or marker in (b'\xda', b'\xd9'):
            break
        if marker == b'\x01' or b'\xd0' <= marker <= b'\xd8':
            continue
        length = source.read(2)
        if len(length) != 2:
            break
        size = int.from_bytes(length, 'big')
        if size < 2:
            break
        if b'\xc0' <= marker <= b'\xcf' and marker not in (b'\xc4', b'\xc8', b'\xcc'):
            frame = source.read(5)
            if size < 8 or len(frame) != 5:
                break
            height = int.from_bytes(frame[1:3], 'big')
            width = int.from_bytes(frame[3:5], 'big')
            if width > 0 and height > 0:
                return 'cover.jpg', 'image/jpeg', width, height
            break
        source.seek(size - 2, 1)
    raise ValueError('Invalid JPEG cover dimensions')
