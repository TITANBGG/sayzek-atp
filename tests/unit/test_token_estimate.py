"""Faz 1.6: the conservative input-token estimate must not undercount measured EVREN tokens.

`tests/fixtures/pilot_prompt_token_counts.json` holds measured `prompt_tokens` per pilot item
and tier (exported by `scripts/token_counts.py`, counts only, no text).
"""

import json
from pathlib import Path
from typing import Any

import pytest

from sayzek.cache.eligibility import assess_eligibility
from sayzek.gateway.app import _estimate_untruncated_input_tokens
from sayzek.tokens import estimate_request_input_tokens, upper_token_estimate

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "pilot_prompt_token_counts.json"


def _rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return rows


def test_fixture_covers_every_tier() -> None:
    rows = _rows()
    assert len(rows) == 300
    assert {r["tier"] for r in rows} == {"small", "medium", "large"}


def test_upper_estimate_never_undercounts_measured_pilot_tokens() -> None:
    under = [
        (r["item_id"], r["tier"], r["prompt_tokens"])
        for r in _rows()
        if upper_token_estimate("x" * int(r["messages_chars"])) < int(r["prompt_tokens"])
    ]
    assert under == []


TOOLS_LONG_FIXTURE = FIXTURE.parent / "tools_long_prompt_token_counts.json"


def test_request_estimate_never_undercounts_tools_and_long_documents() -> None:
    """Measured by `scripts/measure_token_estimate.py` (RouteBench train, 2026-12-05)."""
    rows: list[dict[str, Any]] = json.loads(TOOLS_LONG_FIXTURE.read_text(encoding="utf-8"))
    assert {r["tier"] for r in rows} == {"small", "medium", "large"}
    assert {r["package"] for r in rows} == {"agent", "comparison"}
    assert all(r["tools_chars"] > 0 for r in rows if r["package"] == "agent")
    under = [
        (r["item_id"], r["tier"], r["prompt_tokens"], r["estimate"])
        for r in rows
        if int(r["estimate"]) < int(r["prompt_tokens"])
    ]
    assert under == []


def test_upper_estimate_is_monotone_and_has_template_overhead() -> None:
    assert upper_token_estimate("") == upper_token_estimate("") > 0
    assert upper_token_estimate("ab") <= upper_token_estimate("abc")


def test_request_estimate_counts_messages_and_tools() -> None:
    messages = [{"role": "user", "content": "Ankara'da hava nasıl?"}]
    tools = [{"type": "function", "function": {"name": "hava", "parameters": {"type": "object"}}}]
    without = estimate_request_input_tokens({"messages": messages})
    with_tools = estimate_request_input_tokens({"messages": messages, "tools": tools})
    assert without == upper_token_estimate(json.dumps(messages, ensure_ascii=False))
    assert with_tools > without


def test_gateway_reservation_uses_the_conservative_estimate() -> None:
    payload = {"messages": [{"role": "user", "content": "Kısa bir soru?" * 20}]}
    assert _estimate_untruncated_input_tokens(payload) == estimate_request_input_tokens(payload)


@pytest.mark.parametrize("chars", [1200, 1500])
def test_cache_document_limit_uses_the_conservative_estimate(chars: int) -> None:
    """Between 3 and 2 characters per token the old estimate let >512-token messages through."""
    text = ("Bu bir sözleşme metnidir " * 100)[:chars]
    result = assess_eligibility({"messages": [{"role": "user", "content": text}]})
    assert result.reason == "long_unsplittable"


def test_token_counts_export_writes_counts_without_text(tmp_path: Path) -> None:
    from scripts.token_counts import export_counts, main

    from sayzek.store.parquet_store import ImmutableParquetStore, OutputRecord

    pilot = tmp_path / "pilot.jsonl"
    pilot.write_text(
        json.dumps({"item_id": "i1", "prompt": "Gizli istem metni"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    store = ImmutableParquetStore(tmp_path / "store")
    for idx, (item, tokens) in enumerate([("i1", 21), ("i1", 0), ("other", 9)]):
        store.put(
            OutputRecord(
                content_hash=f"{idx:064x}",
                item_id=item,
                tier="small" if tokens else "large",
                model_name="m",
                model_revision="m@1",
                sampling_params_json="{}",
                repeat_idx=0,
                response_text="yanıt",
                tokens_in=tokens,
                tokens_out=1,
                latency_ms=1.0,
            )
        )
    rows = export_counts(tmp_path / "store", pilot)
    assert rows == [
        {
            "item_id": "i1",
            "tier": "small",
            "model_revision": "m@1",
            "messages_chars": len('[{"role": "user", "content": "Gizli istem metni"}]'),
            "prompt_tokens": 21,
        }
    ]
    out = tmp_path / "counts.json"
    args = ["--store", str(tmp_path / "store"), "--pilot", str(pilot), "--out", str(out)]
    assert main(args) == 0
    assert "Gizli" not in out.read_text(encoding="utf-8")
    assert main(["--store", str(tmp_path / "empty"), "--pilot", str(pilot), "--out", str(out)]) == 1
