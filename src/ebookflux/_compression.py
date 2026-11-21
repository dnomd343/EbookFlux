"""Raw DEFLATE backends independent of ebook formats."""

from typing import Literal

from deflate import deflate_compress
from zopfli.zlib import compress as zopfli_compress

CompressionPreset = Literal['standard', 'high', 'extreme']
_ZOPFLI_ITERATIONS: dict[str, tuple[int, ...]] = {
    'high': (30,),
    'extreme': (10, 20, 30, 100, 1000, 3000),
}


def compress(data: bytes, preset: CompressionPreset) -> bytes:
    if preset == 'standard':
        return bytes(deflate_compress(data, 6))
    if preset not in _ZOPFLI_ITERATIONS:
        raise ValueError('Compression preset must be standard, high, or extreme')
    return min(
        (
            zopfli_compress(data, numiterations=n, blocksplitting=1, blocksplittingmax=0)
            for n in _ZOPFLI_ITERATIONS[preset]
        ),
        key=len,
    )[2:-4]
