"""ADR-006 rule 3: scoped cache key and parameter fingerprint."""

from typing import Any

from sayzek.cache.key import ScopeParts, flight_key, params_fingerprint, scope_key


def _parts(**overrides: Any) -> ScopeParts:
    base: dict[str, Any] = {
        "tenant": "t1",
        "user": "u1",
        "role": "default",
        "system_prompt": "Kısa yanıt ver.",
        "document": None,
        "params": "p",
        "model_id": "gemma",
        "model_revision": "rev-1",
        "embedding_model": "qwen3-embedding-8b",
    }
    base.update(overrides)
    return ScopeParts(**base)


def test_scope_key_is_deterministic() -> None:
    assert scope_key(_parts()) == scope_key(_parts())


def test_every_scope_component_changes_the_key() -> None:
    base = scope_key(_parts())
    for field, value in [
        ("tenant", "t2"),
        ("user", "u2"),
        ("role", "admin"),
        ("system_prompt", "Uzun yanıt ver."),
        ("document", "Belge"),
        ("params", "q"),
        ("model_id", "qwen"),
        ("model_revision", "rev-2"),
        ("embedding_model", "e5"),
    ]:
        assert scope_key(_parts(**{field: value})) != base, field


def test_empty_document_differs_from_missing_document() -> None:
    assert scope_key(_parts(document="")) != scope_key(_parts(document=None))


def test_components_cannot_collide_by_concatenation() -> None:
    a = scope_key(_parts(tenant="ab", user="c"))
    b = scope_key(_parts(tenant="a", user="bc"))
    assert a != b


def test_params_fingerprint_ignores_messages_stream_and_user() -> None:
    a: dict[str, Any] = {"model": "m", "messages": [1], "temperature": 0.2}
    b: dict[str, Any] = {
        "model": "m",
        "messages": [2],
        "temperature": 0.2,
        "stream": True,
        "stream_options": {"include_usage": True},
        "user": "someone",
    }
    assert params_fingerprint(a) == params_fingerprint(b)


def test_params_fingerprint_tracks_sampling_and_format_and_key_order() -> None:
    base = {"model": "m", "temperature": 0.2, "response_format": {"type": "text"}}
    assert params_fingerprint(base) != params_fingerprint({**base, "temperature": 0.3})
    assert params_fingerprint(base) != params_fingerprint(
        {**base, "response_format": {"type": "json_object"}}
    )
    reordered = {"response_format": {"type": "text"}, "temperature": 0.2, "model": "m"}
    assert params_fingerprint(base) == params_fingerprint(reordered)


def test_flight_key_depends_on_scope_and_question() -> None:
    assert flight_key("s", "soru") == flight_key("s", "soru")
    assert flight_key("s", "soru") != flight_key("s", "soru2")
    assert flight_key("s", "soru") != flight_key("s2", "soru")
