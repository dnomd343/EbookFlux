"""Internal ZIP boundary; the standard-library backend can be replaced independently."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from ._output import ByteWriter, write_all


class ZipWriter:
    """Collect binary entries and finish an ordered, reproducible ZIP archive.

    Only write(bytes) is required of output; its lifecycle belongs to the caller.
    Callers must not rely on output remaining untouched before finish: buffering
    is an implementation detail, allowing a future backend to emit incrementally.
    """

    def __init__(self, output: ByteWriter, *, compression: int = 6) -> None:
        if type(compression) is not int or not 0 <= compression <= 9:
            raise ValueError('ZIP compression must be an integer from 0 to 9')
        self._compression = compression
        self._output = output
        self._entries: dict[str, tuple[bytes, bool]] = {}
        self._state = 'open'

    def write(self, name: str, data: bytes, *, compress: bool = True) -> None:
        """Add a complete file; names are relative ZIP paths separated by /."""
        if self._state != 'open':
            raise ValueError('ZIP writer is no longer open')
        if not isinstance(name, str):
            raise TypeError('ZIP entry name must be str')
        if not name or '\\' in name or '\x00' in name or any(part in ('', '.', '..') for part in name.split('/')):
            raise ValueError('ZIP entry name must be a relative file path using / separators')
        if name in self._entries:
            raise ValueError(f'Duplicate ZIP entry: {name}')
        if not isinstance(data, bytes):
            raise TypeError('ZIP entry data must be bytes')
        if not isinstance(compress, bool):
            raise TypeError('compress must be bool')
        self._entries[name] = (data, compress)

    def finish(self) -> None:
        """Complete output once; failures make this writer unusable."""
        if self._state == 'finished':
            return
        if self._state != 'open':
            raise ValueError('ZIP writer cannot be reused after failure')
        self._state = 'failed'
        try:
            with BytesIO() as buffer:
                with ZipFile(buffer, 'w') as archive:
                    for name, (data, compress) in self._entries.items():
                        entry = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                        entry.compress_type = ZIP_DEFLATED if compress else ZIP_STORED
                        archive.writestr(entry, data, compresslevel=self._compression if compress else None)
                write_all(self._output, buffer.getvalue())
        finally:
            self._entries.clear()
        self._state = 'finished'
