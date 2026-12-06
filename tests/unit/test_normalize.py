"""Unit tests for the Turkish text normalizer and span preservation."""

import unicodedata

from sayzek.normalize import NormalizeOptions, normalize_turkish, turkish_casefold


def test_turkish_casefold_dot_and_dotless_i() -> None:
    """Turkish I/İ/ı/i rules are preserved during casefolding."""
    assert turkish_casefold("İSTANBUL IŞIK İĞNE ILIK") == "istanbul ışık iğne ılık"
    assert normalize_turkish("İZMİR ILIMAN ŞEHİR") == "izmir ılıman şehir"


def test_nfc_and_nfd_equivalence() -> None:
    """NFD and NFC forms of Turkish text normalize to identical NFC output."""
    nfc = "İstanbul Şeker Öğrenci Çiçek"
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    assert normalize_turkish(nfc) == normalize_turkish(nfd) == "istanbul şeker öğrenci çiçek"


def test_whitespace_and_punctuation_normalization() -> None:
    """Excess whitespace and curly quotes/dashes are normalized."""
    raw = "  Merhaba\t\t“dünya” —  bu   bir\n  testtir…  "
    assert normalize_turkish(raw) == 'merhaba "dünya" - bu bir testtir...'


def test_preserves_numbers_dates_and_currency() -> None:
    """Numbers, dates, percentages, and currency amounts remain verbatim."""
    raw = (
        "18.12.2026 ve 2026-12-18 (02/12/2026) tarihinde "
        "₺1.250,50, 100 TL, $49.99, 250 USD ve %40 (-12,5 / 3.14)."
    )
    expected = (
        "18.12.2026 ve 2026-12-18 (02/12/2026) tarihinde "
        "₺1.250,50, 100 tl, $49.99, 250 usd ve %40 (-12,5 / 3.14)."
    )
    assert normalize_turkish(raw) == expected
    assert normalize_turkish("100 TL", NormalizeOptions(lowercase=False)) == "100 TL"


def test_preserves_urls_code_and_json() -> None:
    """URLs, inline code, fenced code blocks, and JSON payloads remain verbatim."""
    raw = (
        "Bakınız https://Example.COM/Path?A=1&B=2, ayrıca `SELECT * FROM Users` "
        've {"ModelName": "Qwen2.5", "Count": 3} çıktısı.\n'
        "```python\nDefFoo = 'BAR'\n```"
    )
    normalized = normalize_turkish(raw)
    assert "https://Example.COM/Path?A=1&B=2" in normalized
    assert "`SELECT * FROM Users`" in normalized
    assert '{"ModelName": "Qwen2.5", "Count": 3}' in normalized
    assert "```python\nDefFoo = 'BAR'\n```" in normalized
    assert normalized.startswith("bakınız https://Example.COM/Path?A=1&B=2")


def test_deasciify_and_stem_are_off_by_default_and_ablation_only() -> None:
    """Default options keep deasciify/stem off; ablation flags alter only prose."""
    defaults = NormalizeOptions()
    assert defaults.deasciify is False
    assert defaults.stem is False

    raw = "Cicek siparisi 100 TL"
    assert normalize_turkish(raw) == "cicek siparisi 100 tl"

    ablation_opts = NormalizeOptions(
        deasciify=True,
        stem=True,
        deasciifier=lambda s: s.replace("cicek", "çiçek").replace("siparisi", "siparişi"),
        stemmer=lambda s: s.replace("siparişi", "sipariş"),
    )
    assert normalize_turkish(raw, ablation_opts) == "çiçek sipariş 100 tl"


def test_ablation_flags_without_callables_raise_value_error() -> None:
    """Enabling deasciify/stem without a callable fails at options construction (AUD-ENG-07)."""
    import pytest

    with pytest.raises(ValueError, match="deasciifier"):
        NormalizeOptions(deasciify=True)
    with pytest.raises(ValueError, match="stemmer"):
        NormalizeOptions(stem=True)
