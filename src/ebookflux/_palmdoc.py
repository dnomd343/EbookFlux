"""Pure Python PalmDOC compressor."""


def py_compress_doc(data: bytes) -> bytes:
    """Search only the 2047-byte window. A three-byte probe avoids longer searches
    when no back reference is possible. Matches must end before the current
    position, preserving the reference encoder's non-overlapping policy.
    """
    out = bytearray()
    size = len(data)
    position = 0
    while position < size:
        if position > 10 and size - position > 10:
            start = max(0, position - 2047)
            match = data.rfind(data[position : position + 3], start, position)
            if match >= 0:
                length = 3
                for candidate_length in range(10, 3, -1):
                    candidate = data.rfind(data[position : position + candidate_length], start, position)
                    if candidate >= 0:
                        match, length = candidate, candidate_length
                        break
                code = 0x8000 | ((position - match) << 3) | (length - 3)
                out.append(code >> 8)
                out.append(code & 0xFF)
                position += length
                continue
        value = data[position]
        position += 1
        if value == 0x20 and position < size and 0x40 <= data[position] < 0x80:
            out.append(data[position] ^ 0x80)
            position += 1
        elif value == 0 or 9 <= value < 0x80:
            out.append(value)
        else:
            start = position - 1
            end = min(start + 8, size)
            while position < end:
                value = data[position]
                if value == 0 or 9 <= value < 0x80:
                    break
                position += 1
            out.append(position - start)
            out.extend(data[start:position])
    return bytes(out)
