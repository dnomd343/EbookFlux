"""Binary output contract shared by all exporters."""

from typing import Protocol


class ByteWriter(Protocol):
    """A blocking binary sink; write returns the number of bytes accepted."""

    def write(self, data: bytes, /) -> int: ...


def write_all(output: ByteWriter, data: bytes) -> None:
    """Write complete bytes without taking ownership of the destination."""
    if not callable(getattr(output, 'write', None)):
        raise TypeError('output must provide write(bytes) -> int')
    offset = 0
    while offset < len(data):
        count = output.write(data[offset:])
        if type(count) is not int or not 0 < count <= len(data) - offset:
            raise OSError('write() must return a positive byte count within the supplied data')
        offset += count
