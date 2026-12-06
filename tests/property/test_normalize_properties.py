"""Hypothesis property-based tests for Turkish normalizer invariants."""

import json
import unicodedata

from hypothesis import given
from hypothesis import strategies as st

from sayzek.normalize import normalize_turkish

TURKISH_CHARS = "abcçdefgğhıijklmnoöprsştuüvyzABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ "


@given(st.text(max_size=120))
def test_normalize_is_idempotent_for_arbitrary_text(text: str) -> None:
    """Normalizing any string twice yields the exact same output as normalizing once."""
    once = normalize_turkish(text)
    twice = normalize_turkish(once)
    assert twice == once


@given(st.text(alphabet=TURKISH_CHARS, min_size=1, max_size=80))
def test_nfc_and_nfd_normalize_identically(text: str) -> None:
    """NFC and NFD variants of Turkish strings normalize to the same result."""
    nfc = unicodedata.normalize("NFC", text)
    nfd = unicodedata.normalize("NFD", text)
    assert normalize_turkish(nfc) == normalize_turkish(nfd)


@given(
    domain=st.from_regex(r"[A-Za-z0-9]{3,10}", fullmatch=True),
    path_seg=st.from_regex(r"[A-Za-z0-9_]{2,10}", fullmatch=True),
    day=st.integers(min_value=1, max_value=28),
    month=st.integers(min_value=1, max_value=12),
    year=st.integers(min_value=2020, max_value=2030),
    amount=st.integers(min_value=1, max_value=99999),
    code_ident=st.from_regex(r"[A-Z][a-zA-Z0-9_]{2,12}", fullmatch=True),
)
def test_protected_spans_preserved_verbatim_and_idempotent(
    domain: str,
    path_seg: str,
    day: int,
    month: int,
    year: int,
    amount: int,
    code_ident: str,
) -> None:
    """URLs, dates, currencies, inline code, and JSON payloads survive normalization verbatim."""
    url = f"https://{domain}.COM/{path_seg}?Q=1"
    date_str = f"{day:02d}.{month:02d}.{year}"
    currency = f"{amount} TL"
    inline_code = f"`{code_ident}`"
    json_payload = json.dumps({"KeyName": code_ident, "Value": amount}, ensure_ascii=False)

    sentence = (
        f"İSTANBUL IŞIK {url} tarihinde {date_str} tutarı {currency} "
        f"komutu {inline_code} ve {json_payload}!"
    )
    normalized = normalize_turkish(sentence)
    assert url in normalized
    assert date_str in normalized
    assert currency.lower() in normalized
    assert inline_code in normalized
    assert json_payload in normalized
    assert "istanbul ışık" in normalized
    assert normalize_turkish(normalized) == normalized
