"""Internal EPUB 2/3 container with fixed OCF entries."""

from types import TracebackType

from lxml import etree as ET

from ._compression import CompressionPreset
from ._epub import EpubCompression
from ._output import ByteWriter
from ._zip import ZipWriter


class EpubContainer:
    """Write EPUB resources without taking ownership of the output stream."""

    def __init__(self, output: ByteWriter, *, compression: EpubCompression, compact: bool = False) -> None:
        self._compact = compact
        self._compression: CompressionPreset = EpubCompression(compression).value
        self._archive = ZipWriter(output)
        self._archive.write('mimetype', b'application/epub+zip', compression='store')
        namespace = 'urn:oasis:names:tc:opendocument:xmlns:container'
        root = ET.Element(f'{{{namespace}}}container', version='1.0', nsmap={None: namespace})
        files = ET.SubElement(root, f'{{{namespace}}}rootfiles')
        ET.SubElement(
            files,
            f'{{{namespace}}}rootfile',
            {'full-path': 'content.opf', 'media-type': 'application/oebps-package+xml'},
        )
        self.write_xml('META-INF/container.xml', root)

    def write(self, name: str, data: bytes, *, compress: bool = True) -> None:
        """Add bytes at a relative archive path, optionally without compression."""
        if not isinstance(compress, bool):
            raise TypeError('compress must be bool')
        self._archive.write(name, data, compression=self._compression if compress else 'store')

    def write_xml(self, name: str, root: ET._Element) -> None:
        """Serialize UTF-8 XML using the container's compression preset."""
        data = ET.tostring(root, encoding='utf-8', xml_declaration=True, pretty_print=not self._compact)
        declaration, document = data.split(b'\n', 1)
        separator = b'' if self._compact else b'\n'
        self.write(name, declaration.replace(b"'", b'"') + separator + document)

    def finish(self) -> None:
        """Complete the archive once; callers ensure publication completeness."""
        self._archive.finish()

    def __enter__(self) -> 'EpubContainer':
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        if exc_type is None:
            self.finish()
        else:
            self._archive.abort()
