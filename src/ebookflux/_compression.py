"""Compression presets shared by EPUB exporters and the ZIP writer."""

from enum import IntEnum

from deflate import deflate_compress
from zopfli.zlib import compress as zopfli_compress


class Compression(IntEnum):
    """STANDARD uses libdeflate; HIGH/EXTREME use Zopfli."""

    STANDARD = 6
    HIGH = 30
    EXTREME = 3000


_ZOPFLI_ITERATIONS: dict[int, tuple[int, ...]] = {
    Compression.HIGH: (30,),
    Compression.EXTREME: (10, 20, 30, 100, 1000, 3000),
}


def compress(data: bytes, level: int) -> bytes:
    iterations = _ZOPFLI_ITERATIONS.get(level)
    if iterations is None:
        return bytes(deflate_compress(data, level))
    return min(
        (zopfli_compress(data, numiterations=n, blocksplitting=1, blocksplittingmax=0) for n in iterations),
        key=len,
    )[2:-4]
