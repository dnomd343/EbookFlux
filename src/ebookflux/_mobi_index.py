"""Flat KF7 chapter navigation: INDX/TAGX/IDXT, CNCX labels and record TBS."""

from bisect import bisect_right
from dataclasses import dataclass
from struct import pack, pack_into

_HEADER_SIZE = 192
_RECORD_LIMIT = 0x10000 - 1024


@dataclass(frozen=True, slots=True)
class IndexEntry:
    """Chapter extent in the uncompressed UTF-8 HTML byte stream."""

    title: str
    offset: int
    length: int


def _vwi(value: int, *, backwards: bool = False) -> bytes:
    """Big-endian groups of seven bits, terminated in the reading direction."""
    if value < 0:
        raise ValueError('Cannot encode a negative index value')
    result = [value & 127]
    while value := value >> 7:
        result.append(value & 127)
    result.reverse()
    result[0 if backwards else -1] |= 128
    return bytes(result)


def _align(data: bytes) -> bytes:
    return data + bytes(-len(data) % 4)


def _key(number: int) -> bytes:
    value = f'{number:X}'
    if len(value) % 2:
        value = '0' + value
    return bytes([len(value)]) + value.encode('ascii')


def _labels(entries: list[IndexEntry]) -> tuple[list[bytes], dict[str, int]]:
    records: list[bytes] = []
    offsets: dict[str, int] = {}
    buffer = bytearray()
    for entry in entries:
        if entry.title in offsets:
            continue
        title = entry.title.encode('utf-8')
        encoded = _vwi(len(title)) + title
        if len(encoded) > _RECORD_LIMIT:
            raise ValueError('MOBI6 chapter title exceeds CNCX record capacity')
        if len(buffer) + len(encoded) > _RECORD_LIMIT:
            records.append(_align(bytes(buffer)))
            buffer.clear()
        offsets[entry.title] = len(records) * 0x10000 + len(buffer)
        buffer.extend(encoded)
    if buffer:
        records.append(_align(bytes(buffer)))
    return records, offsets


def build_index(entries: list[IndexEntry]) -> list[bytes]:
    """Return a primary INDX, data INDX records, and CNCX records, in order."""
    if not entries:
        raise ValueError('A MOBI6 index needs at least one chapter')
    labels, offsets = _labels(entries)
    data_records: list[bytes] = []
    geometry: list[tuple[bytes, int]] = []
    body = bytearray()
    positions: list[int] = []
    last_key = b''

    def finish() -> None:
        header = bytearray(_HEADER_SIZE)
        header[:4] = b'INDX'
        block = _align(bytes(body))
        pack_into('>I', header, 4, _HEADER_SIZE)
        pack_into('>I', header, 12, 1)
        pack_into('>II', header, 20, _HEADER_SIZE + len(block), len(positions))
        pack_into('>II', header, 28, 0xFFFFFFFF, 0xFFFFFFFF)
        idxt = b'IDXT' + b''.join(pack('>H', p) for p in positions)
        data_records.append(bytes(header) + block + _align(idxt))
        geometry.append((last_key, len(positions)))
        body.clear()
        positions.clear()

    for number, entry in enumerate(entries):
        if entry.offset < 0 or entry.length <= 0:
            raise ValueError('MOBI6 index chapters need nonnegative offsets and positive lengths')
        key = _key(number)
        # TAGX tags 1..4: byte offset, byte length, CNCX title offset, depth.
        encoded = key + b'\x0f' + b''.join(_vwi(v) for v in (entry.offset, entry.length, offsets[entry.title], 0))
        body_size = len(body) + len(encoded)
        idxt_size = 4 + 2 * (len(positions) + 1)
        projected = _HEADER_SIZE + body_size + (-body_size % 4) + idxt_size + (-idxt_size % 4)
        if projected > _RECORD_LIMIT and positions:
            finish()
        positions.append(_HEADER_SIZE + len(body))
        body.extend(encoded)
        last_key = key
    finish()

    # One control byte, with four one-value tags and a control-byte terminator.
    tagx = b'TAGX' + pack('>II', 32, 1) + b''.join(bytes((tag, 1, 1 << (tag - 1), 0)) for tag in range(1, 5))
    tagx += b'\0\0\0\1'
    master = bytearray(_HEADER_SIZE)
    master[:4] = b'INDX'
    pack_into('>I', master, 4, _HEADER_SIZE)
    pack_into('>I', master, 16, 2)
    pack_into('>IIII', master, 24, len(data_records), 65001, 0xFFFFFFFF, len(entries))
    pack_into('>I', master, 52, len(labels))
    pack_into('>I', master, 180, _HEADER_SIZE)
    master.extend(tagx)
    master_positions = []
    for key, count in geometry:
        master_positions.append(len(master))
        master.extend(key + pack('>H', count))
    master = bytearray(_align(bytes(master)))
    pack_into('>I', master, 20, len(master))
    master.extend(b'IDXT' + b''.join(pack('>H', p) for p in master_positions))
    master = bytearray(_align(bytes(master)))
    if len(master) > _RECORD_LIMIT:
        raise ValueError('MOBI6 index exceeds primary INDX record capacity')
    return [bytes(master), *data_records, *labels]


def trailing_index(entries: list[IndexEntry], text_length: int, record_size: int = 4096) -> list[bytes]:
    """Encode flat-book TBS, including its backwards-readable length suffix.

    The suffix and TBS are appended after compression and excluded from the
    declared uncompressed text length. A reader strips them before decoding.
    """
    starts = [entry.offset for entry in entries]
    ends = [entry.offset + entry.length for entry in entries]
    result = []
    for offset in range(0, text_length, record_size):
        stop = offset + record_size
        first = bisect_right(ends, offset)
        last = bisect_right(starts, stop - 1)
        count = last - first
        payload = b''
        if count:
            if count > 255:
                raise ValueError('Too many MOBI6 chapters in one text record')
            if count > 1 or (starts[first] >= offset and ends[first] <= stop):
                flags = 6  # First intersecting chapter, with explicit chapter count.
            elif starts[first] < offset and ends[first] > stop:
                flags = 3  # A single chapter spans the entire record.
            else:
                flags = 2  # A single chapter starts or ends in the record.
            payload = _vwi((first << 3) | flags) + _vwi(0)
            if flags & 4:
                payload += bytes([count])
            if flags & 1:
                payload += _vwi(0)
        suffix_size = 1
        while True:
            suffix = _vwi(len(payload) + suffix_size, backwards=True)
            if len(suffix) == suffix_size:
                break
            suffix_size = len(suffix)
        result.append(payload + suffix)
    return result
