"""ADR-006 rules 1-2 and L2: cache eligibility, document split, time-sensitive bypass."""

from typing import Any

import pytest

from sayzek.cache.eligibility import (
    DOCUMENT_TOKEN_LIMIT,
    assess_eligibility,
    is_time_sensitive,
)


def _body(*messages: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"model": "m", "messages": list(messages), **extra}


def _user(content: Any) -> dict[str, Any]:
    return {"role": "user", "content": content}


def test_single_user_message_is_eligible_as_general() -> None:
    result = assess_eligibility(_body(_user("Türkiye'nin başkenti neresidir?")))
    assert result.eligible
    assert result.reason is None
    assert result.question == "Türkiye'nin başkenti neresidir?"
    assert result.document is None
    assert result.category == "genel"


def test_system_prompt_is_excluded_from_turn_count_and_kept_for_key() -> None:
    result = assess_eligibility(
        _body({"role": "system", "content": "Kısa yanıt ver."}, _user("Ankara nerede?"))
    )
    assert result.eligible
    assert result.system_prompt == "Kısa yanıt ver."


def test_developer_role_counts_as_system_prompt() -> None:
    result = assess_eligibility(
        _body({"role": "developer", "content": "Resmi yaz."}, _user("Ankara nerede?"))
    )
    assert result.eligible
    assert result.system_prompt == "Resmi yaz."


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            _body(
                _user("Merhaba"),
                {"role": "assistant", "content": "Merhaba!"},
                _user("Ankara nerede?"),
            ),
            "multi_turn",
        ),
        (_body(_user("a"), _user("b")), "multi_turn"),
        (
            _body(_user("Hava nasıl?"), tools=[{"type": "function", "function": {"name": "f"}}]),
            "tools",
        ),
        (_body(_user("Hava nasıl?"), tool_choice="auto"), "tools"),
        (_body(_user("Hava nasıl?"), functions=[{"name": "f"}]), "tools"),
        (
            _body(
                _user("Hava nasıl?"),
                {"role": "tool", "tool_call_id": "c1", "content": "14°C"},
            ),
            "tool_role",
        ),
        (_body({"role": "function", "name": "f", "content": "x"}), "tool_role"),
        (_body({"role": "system", "content": "s"}), "no_user_message"),
        (_body(_user([{"type": "text", "text": "Ankara?"}])), "non_text_content"),
        (_body({"role": "system", "content": ["x"]}, _user("Ankara?")), "non_text_content"),
        (_body(_user("   ")), "empty_question"),
        (_body(_user("Ankara nerede?"), n=2), "multiple_choices"),
    ],
)
def test_ineligible_requests_bypass_with_reason(body: dict[str, Any], reason: str) -> None:
    result = assess_eligibility(body)
    assert not result.eligible
    assert result.reason == reason


def test_malformed_messages_bypass() -> None:
    assert assess_eligibility({"messages": "x"}).reason == "malformed_messages"
    assert assess_eligibility({"messages": ["x"]}).reason == "malformed_messages"


def test_n_equal_one_stays_eligible() -> None:
    assert assess_eligibility(_body(_user("Ankara nerede?"), n=1)).eligible


def test_document_with_trailing_question_splits_into_document_and_question() -> None:
    document = "Madde 1. Kiracı kirayı her ayın beşinde öder.\nMadde 2. Depozito iki aydır."
    result = assess_eligibility(_body(_user(f"{document}\n\nDepozito kaç aylık?")))
    assert result.eligible
    assert result.question == "Depozito kaç aylık?"
    assert result.document == document
    assert result.category == "belge_bagli"


def test_long_message_without_separable_question_bypasses() -> None:
    long_text = "Bu bir sözleşme metnidir. " * (DOCUMENT_TOKEN_LIMIT // 4)
    result = assess_eligibility(_body(_user(long_text)))
    assert not result.eligible
    assert result.reason == "long_unsplittable"


def test_long_document_with_separable_question_is_eligible() -> None:
    document = "Bu bir sözleşme metnidir. " * (DOCUMENT_TOKEN_LIMIT // 4)
    result = assess_eligibility(_body(_user(f"{document}\n\nSözleşme kaç sayfa?")))
    assert result.eligible
    assert result.category == "belge_bagli"


def test_overlong_trailing_question_bypasses() -> None:
    question = "Neden " * (DOCUMENT_TOKEN_LIMIT) + "?"
    result = assess_eligibility(_body(_user(f"Belge.\n\n{question}")))
    assert not result.eligible
    assert result.reason == "long_unsplittable"


def test_short_multi_paragraph_message_without_question_is_one_question() -> None:
    result = assess_eligibility(_body(_user("Birinci paragraf.\n\nİkinci paragraf.")))
    assert result.eligible
    assert result.document is None
    assert result.question == "Birinci paragraf.\n\nİkinci paragraf."


@pytest.mark.parametrize(
    "text",
    [
        "Bugün İstanbul'da hava nasıl?",
        "BUGÜN maç var mı?",
        "bugun mac var mi",
        "Şu an saat kaç?",
        "su an ne oluyor",
        "Şimdi ne yapmalıyım?",
        "Son durum nedir?",
        "Güncel enflasyon oranı ne?",
        "Bu hafta hangi filmler vizyonda?",
        "Dolar kuru ne kadar?",
        "Euro kur bilgisi",
        "Ankara hava durumu",
    ],
)
def test_time_sensitive_queries_are_detected(text: str) -> None:
    assert is_time_sensitive(text)


@pytest.mark.parametrize(
    "text",
    [
        "Türkiye'nin başkenti neresidir?",
        "Kurtuluş Savaşı ne zaman bitti?",
        "Şirket kurmak için ne gerekir?",
        "Havalimanına nasıl giderim?",
    ],
)
def test_general_queries_are_not_time_sensitive(text: str) -> None:
    assert not is_time_sensitive(text)


def test_time_sensitive_body_is_ineligible() -> None:
    """ADR-006 L2 at the eligibility layer (end-to-end test: test_cache_lifecycle.py)."""
    result = assess_eligibility(_body(_user("Bugün dolar kuru ne kadar?")))
    assert not result.eligible
    assert result.reason == "time_sensitive"
