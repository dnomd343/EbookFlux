"""Minimal ZIP writer with independent raw DEFLATE streams and no extra metadata."""

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from struct import Struct
from typing import NamedTuple
from zlib import crc32

from ._compression import Compression
from ._compression import compress as compress_data
from ._output import ByteWriter, write_all

_LOCAL = Struct('<4s5H3I2H')
_CENTRAL = Struct('<4s6H3I5H2I')
_END = Struct('<4s4H2IH')
_ZIP32_LIMIT = 0xFFFFFFFF
_MAX_ENTRIES = 0xFFFE
_WORKERS = 8


def _check_size(value: int) -> None:
    if value >= _ZIP32_LIMIT:
        raise ValueError('ZIP64 is not supported')


class _Entry(NamedTuple):
    filename: bytes
    size: int
    checksum: int
    compressed: bool
    payload: bytes | Future[bytes]


class ZipWriter:
    """Write minimal ZIP records in order, with bounded parallel Zopfli compression."""

    def __init__(self, output: ByteWriter, *, compression: int = 6) -> None:
        if type(compression) is not int or not (0 <= compression <= 12 or compression in (30, 3000)):
            raise ValueError('ZIP compression must be 0 to 12 (libdeflate), 30 (HIGH), or 3000 (EXTREME)')
        self._pool = (
            ThreadPoolExecutor(max_workers=_WORKERS) if compression in (Compression.HIGH, Compression.EXTREME) else None
        )
        self._pending: deque[_Entry] = deque()
        self._compression = compression
        self._output = output
        self._entries: dict[bytes, bytes] = {}
        self._offset = 0
        self._directory_size = 0
        self._state = 'open'

    def write(self, name: str, data: bytes, *, compress: bool = True) -> None:
        """Add a complete file; names are relative ZIP paths separated by /."""
        if self._state != 'open':
            raise ValueError('ZIP writer is no longer open')
        if not isinstance(name, str):
            raise TypeError('ZIP entry name must be str')
        if (
            not name
            or '\\' in name
            or '\x00' in name
            or ':' in name.split('/', 1)[0]
            or any(part in ('', '.', '..') for part in name.split('/'))
        ):
            raise ValueError('ZIP entry name must be a relative file path using / separators')
        filename = name.encode('utf-8')
        if len(filename) > 0xFFFF:
            raise ValueError('ZIP entry name exceeds 65535 UTF-8 bytes')
        if filename in self._entries:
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
            if compress:
                payload = (
                    self._pool.submit(compress_data, data, self._compression)
                    if self._pool
                    else compress_data(data, self._compression)
                )
            else:
                payload = data
            self._entries[filename] = b''
            self._pending.append(_Entry(filename, len(data), crc32(data), compress, payload))
            self._drain()
        except BaseException:
            self.abort()
            raise
        self._state = 'open'

    def _drain(self, *, wait: bool = False) -> None:
        while self._pending:
            payload = self._pending[0].payload
            if not wait and isinstance(payload, Future) and not payload.done() and len(self._pending) < 2 * _WORKERS:
                break
            self._emit(self._pending.popleft())

    def _emit(self, entry: _Entry) -> None:
        payload = entry.payload.result() if isinstance(entry.payload, Future) else entry.payload
        version = 20 if entry.compressed else 10
        flags = 0 if entry.filename.isascii() else 0x0800
        method = 8 if entry.compressed else 0
        offset = self._offset + _LOCAL.size + len(entry.filename) + len(payload)
        directory_size = self._directory_size + _CENTRAL.size + len(entry.filename)
        _check_size(offset + directory_size + _END.size)
        fields = (version, flags, method, 0, 33, entry.checksum, len(payload), entry.size, len(entry.filename), 0)
        header = _LOCAL.pack(b'PK\x03\x04', *fields)
        record = _CENTRAL.pack(b'PK\x01\x02', 20, *fields, 0, 0, 0, 0, self._offset) + entry.filename
        write_all(self._output, header + entry.filename)
        write_all(self._output, payload)
        self._entries[entry.filename] = record
        self._offset = offset
        self._directory_size = directory_size

    def _shutdown(self) -> None:
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None
        self._pending.clear()
        self._entries.clear()

    def abort(self) -> None:
        """Cancel pending compression and release workers after an export failure."""
        if self._state != 'finished':
            self._state = 'failed'
            self._shutdown()

    def finish(self) -> None:
        """Drain pending files, write the directory and EOCD, and release workers."""
        if self._state == 'finished':
            return
        if self._state != 'open':
            raise ValueError('ZIP writer cannot be reused after failure')
        self._state = 'failed'
        try:
            self._drain(wait=True)
            count = len(self._entries)
            end = _END.pack(b'PK\x05\x06', 0, 0, count, count, self._directory_size, self._offset, 0)
            for record in self._entries.values():
                write_all(self._output, record)
            write_all(self._output, end)
        finally:
            self._shutdown()
        self._state = 'finished'
