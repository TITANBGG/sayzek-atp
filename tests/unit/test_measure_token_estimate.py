"""Faz 1.6: token-estimate measurement on long-document and tool-schema requests."""

import json
from typing import Any

import httpx
import pytest
from scripts.measure_token_estimate import measure_prompt_tokens, select_items

from sayzek.sim import RouteItem, TierPricing
from sayzek.tokens import estimate_request_input_tokens


def _item(item_id: str, package: str, prompt_len: int, *, tools: bool = False) -> RouteItem:
    spec: dict[str, Any] | None = None
    if tools:
        spec = {
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": f"arac_{item_id}",
                        "parameters": {"type": "object", "properties": {"x": {"type": "string"}}},
                    },
                }
            ]
        }
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt="a" * prompt_len,
        gold_answer="g",
        scorer_type="em_f1",
        template_id=f"t-{item_id}",
        source_group_id=f"g-{item_id}",
        agent_spec=spec,
    )


def _tier(name: str, tier: str) -> TierPricing:
    return TierPricing(
        tier=tier,
        name=name,
        revision=f"{name}@rev",
        price_per_1m_in_usd=1.0,
        price_per_1m_out_usd=1.0,
        extra_body={"chat_template_kwargs": {"enable_thinking": tier == "large"}},
    )


def test_select_items_takes_tool_items_and_longest_comparisons() -> None:
    items = (
        [_item(f"ag{i}", "agent", 100 + i, tools=True) for i in range(10)]
        + [_item(f"cmp{i}", "comparison", 1000 + 10 * i) for i in range(10)]
        + [_item(f"ex{i}", "extraction", 5000) for i in range(3)]
    )
    chosen = select_items(items, n_tools=4, n_long=3)
    ids = [it.item_id for it in chosen]
    assert ids[4:] == ["cmp9", "cmp8", "cmp7"]
    assert len(ids[:4]) == 4 and all(i.startswith("ag") for i in ids[:4])
    # Tool items are spread over the length range, so the longest one is always included.
    assert "ag9" in ids and "ag0" in ids
    assert select_items(items, n_tools=4, n_long=3) == chosen


def test_select_items_rejects_too_few() -> None:
    with pytest.raises(ValueError, match="tool"):
        select_items([_item("a", "agent", 10, tools=True)], n_tools=2, n_long=0)


def test_measure_sends_collector_body_with_one_output_token() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["Authorization"] == "Bearer k"
        return httpx.Response(200, json={"usage": {"prompt_tokens": 77, "completion_tokens": 1}})

    tiers = {"small": _tier("s-model", "small"), "large": _tier("l-model", "large")}
    item = _item("ag1", "agent", 300, tools=True)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rows = measure_prompt_tokens(
            [item],
            tiers,
            sampling_params={"temperature": 0.7, "max_tokens": 256},
            base_url="http://evren/v1",
            api_key="k",
            client=client,
            sleep_fn=lambda _s: None,
        )

    assert [b["model"] for b in seen] == ["s-model", "l-model"]
    for body in seen:
        assert body["max_tokens"] == 1
        assert "logprobs" not in body
        assert body["tools"][0]["function"]["name"] == "arac_ag1"
    assert seen[1]["chat_template_kwargs"] == {"enable_thinking": True}

    row = rows[0]
    assert set(row) == {
        "item_id",
        "package",
        "tier",
        "model_revision",
        "messages_chars",
        "tools_chars",
        "estimate",
        "prompt_tokens",
    }
    assert row["prompt_tokens"] == 77
    assert row["estimate"] == estimate_request_input_tokens(seen[0])
    assert row["tools_chars"] > 0
    assert "a" * 300 not in json.dumps(rows)  # counts only, never text


def test_measure_retries_429_then_succeeds() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"usage": {"prompt_tokens": 5}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rows = measure_prompt_tokens(
            [_item("c", "comparison", 50)],
            {"small": _tier("s", "small")},
            sampling_params={},
            base_url="http://evren/v1",
            api_key="k",
            client=client,
            sleep_fn=lambda _s: None,
        )
    assert calls == 2 and rows[0]["prompt_tokens"] == 5


def test_measure_resumes_and_reports_each_row() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"usage": {"prompt_tokens": 9}})

    tiers = {"small": _tier("s", "small"), "large": _tier("l", "large")}
    emitted: list[dict[str, Any]] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rows = measure_prompt_tokens(
            [_item("c", "comparison", 50)],
            tiers,
            sampling_params={},
            base_url="http://evren/v1",
            api_key="k",
            client=client,
            sleep_fn=lambda _s: None,
            done={("c", "small")},
            on_row=emitted.append,
        )
    assert calls == ["l"]
    assert [(r["item_id"], r["tier"]) for r in rows] == [("c", "large")]
    assert emitted == rows


def test_measure_fails_on_missing_usage() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(RuntimeError, match="usage"),
    ):
        measure_prompt_tokens(
            [_item("c", "comparison", 50)],
            {"small": _tier("s", "small")},
            sampling_params={},
            base_url="http://evren/v1",
            api_key="k",
            client=client,
            sleep_fn=lambda _s: None,
        )
