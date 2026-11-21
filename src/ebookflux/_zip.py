"""Minimal ZIP writer with independent raw DEFLATE streams and no extra metadata."""

from struct import Struct
from zlib import crc32

from deflate import deflate_compress

from ._output import ByteWriter, write_all

_LOCAL = Struct('<4s5H3I2H')
_CENTRAL = Struct('<4s6H3I5H2I')
_END = Struct('<4s4H2IH')
_ZIP32_LIMIT = 0xFFFFFFFF
_MAX_ENTRIES = 0xFFFE


def _check_size(value: int) -> None:
    if value >= _ZIP32_LIMIT:
        raise ValueError('ZIP64 is not supported')


class ZipWriter:
    """Write minimal ZIP records to a write-only stream, retaining only the directory."""

    def __init__(self, output: ByteWriter, *, compression: int = 6) -> None:
        if type(compression) is not int or not 0 <= compression <= 12:
            raise ValueError('ZIP compression must be an integer from 0 to 12')
        self._compression = compression
        self._output = output
        self._entries: dict[str, bytes] = {}
        self._offset = 0
        self._directory_size = 0
        self._state = 'open'

    def write(self, name: str, data: bytes, *, compress: bool = True) -> None:
        """Add a complete file; names are relative ZIP paths separated by /."""
        if self._state != 'open':
            raise ValueError('ZIP writer is no longer open')
        if not isinstance(name, str):
            raise TypeError('ZIP entry name must be str')
        if not name or '\\' in name or '\x00' in name or any(part in ('', '.', '..') for part in name.split('/')):
            raise ValueError('ZIP entry name must be a relative file path using / separators')
        filename = name.encode('utf-8')
        if len(filename) > 0xFFFF:
            raise ValueError('ZIP entry name exceeds 65535 UTF-8 bytes')
        if name in self._entries:
            raise ValueError(f'Duplicate ZIP entry: {name}')
        if len(self._entries) >= _MAX_ENTRIES:
            raise ValueError('ZIP64 is not supported')
        if not isinstance(data, bytes):
            raise TypeError('ZIP entry data must be bytes')
        if not isinstance(compress, bool):
            raise TypeError('compress must be bool')
        _check_size(len(data))
        self._state = 'failed'
        try:
            flags = 0 if name.isascii() else 0x0800
            method = 8 if compress else 0
            version = 20 if compress else 10
            payload = bytes(deflate_compress(data, self._compression)) if compress else data
            offset = self._offset + _LOCAL.size + len(filename) + len(payload)
            directory_size = self._directory_size + _CENTRAL.size + len(filename)
            _check_size(offset + directory_size + _END.size)
            fields = (version, flags, method, 0, 33, crc32(data), len(payload), len(data), len(filename), 0)
            header = _LOCAL.pack(b'PK\x03\x04', *fields)
            record = _CENTRAL.pack(b'PK\x01\x02', 20, *fields, 0, 0, 0, 0, self._offset) + filename
            write_all(self._output, header + filename)
            write_all(self._output, payload)
            self._entries[name] = record
            self._offset = offset
            self._directory_size = directory_size
        except BaseException:
            self._entries.clear()
            raise
        self._state = 'open'

    def finish(self) -> None:
        """Write only the central directory and EOCD; leave the output open."""
        if self._state == 'finished':
            return
        if self._state != 'open':
            raise ValueError('ZIP writer cannot be reused after failure')
        self._state = 'failed'
        try:
            count = len(self._entries)
            end = _END.pack(b'PK\x05\x06', 0, 0, count, count, self._directory_size, self._offset, 0)
            for record in self._entries.values():
                write_all(self._output, record)
            write_all(self._output, end)
        finally:
            self._entries.clear()
        self._state = 'finished'
