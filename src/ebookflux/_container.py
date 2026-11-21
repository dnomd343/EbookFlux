"""Internal EPUB 2/3 container with fixed OCF entries."""

from enum import IntEnum

from lxml import etree as ET

from ._output import ByteWriter
from ._zip import ZipWriter


class Compression(IntEnum):
    """DEFLATE compression levels used by an EPUB container."""

    STANDARD = 6
    HIGH = 8
    EXTREME = 9


class EpubContainer:
    """Write EPUB resources without taking ownership of the output stream."""

    def __init__(self, output: ByteWriter, *, compression: Compression) -> None:
        self._archive = ZipWriter(output, compression=Compression(compression).value)
        self._archive.write('mimetype', b'application/epub+zip', compress=False)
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
        self._archive.write(name, data, compress=compress)

    def write_xml(self, name: str, root: ET._Element, *, doctype: str | None = None) -> None:
        """Serialize UTF-8 XML using the container's compression level."""
        data = ET.tostring(root, encoding='utf-8', xml_declaration=True, pretty_print=True, doctype=doctype)
        declaration, document = data.split(b'\n', 1)
        self.write(name, declaration.replace(b"'", b'"') + b'\n' + document)

    def finish(self) -> None:
        """Complete the archive once; callers ensure publication completeness."""
        self._archive.finish()
