"""Turkish text normalizer module."""

from sayzek.normalize.turkish import (
    NORMALIZER_VERSION,
    NormalizeOptions,
    normalize_turkish,
    turkish_casefold,
)

__all__ = [
    "NORMALIZER_VERSION",
    "NormalizeOptions",
    "normalize_turkish",
    "turkish_casefold",
]
