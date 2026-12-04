"""Per-tier sampling overrides (e.g. thinking on for the large tier only)."""

from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts.pilot_report import build_report

from sayzek.sim import (
    RouteItem,
    TierPricing,
    collect_outputs,
    effective_sampling_params,
    load_sampling_config,
    simulate_b0_b1,
)
from sayzek.store import ImmutableParquetStore

BASE = {"temperature": 0.7, "max_tokens": 64}
THINK = {"max_tokens": 512, "chat_template_kwargs": {"enable_thinking": True}}


def _item(**update: Any) -> RouteItem:
    item = RouteItem(
        item_id="i1",
        package="numeric",
        prompt="1 + 1 kaç eder?",
        gold_answer="2",
        scorer_type="numeric",
        template_id="t",
        source_group_id="g1",
    )
    return item.model_copy(update=update)


def test_effective_params_merge_order_base_tier_item() -> None:
    """Tier overrides win over experiment defaults; per-item params win over both."""
    item = _item(sampling_params={"max_tokens": 32})
    assert effective_sampling_params(BASE, _item(), THINK) == {
        "temperature": 0.7,
        "max_tokens": 512,
        "chat_template_kwargs": {"enable_thinking": True},
    }
    assert effective_sampling_params(BASE, item, THINK)["max_tokens"] == 32
    assert effective_sampling_params(BASE, _item()) == BASE


def test_load_sampling_config_reads_base_and_tiers(tmp_path: Path) -> None:
    """Experiment YAML mappings are parsed; malformed sections are rejected."""
    base, per_tier = load_sampling_config(
        {"sampling_params": BASE, "tier_sampling_params": {"large": THINK}}, tmp_path / "x.yaml"
    )
    assert base == BASE
    assert per_tier == {"large": THINK}
    assert load_sampling_config({}, tmp_path / "x.yaml") == ({}, {})
    with pytest.raises(ValueError):
        load_sampling_config({"tier_sampling_params": {"large": 5}}, tmp_path / "x.yaml")
    with pytest.raises(ValueError):
        load_sampling_config({"sampling_params": [1]}, tmp_path / "x.yaml")


def _handler(bodies: list[dict[str, Any]]) -> Any:
    def handle(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        bodies.append(body)
        model = body["model"]
        thinking = body.get("chat_template_kwargs", {}).get("enable_thinking", False)
        message = {"role": "assistant", "content": "2" if thinking else "3"}
        if thinking:
            message["reasoning"] = "1 + 1 = 2, so the answer is 2."
        return httpx.Response(
            200,
            json={
                "model": model,
                "system_fingerprint": "fp",
                "choices": [{"message": message}],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 9,
                    "evren": {"routed_model": f"vendor/{model}"},
                },
            },
        )

    return handle


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_collect_applies_tier_overrides_and_simulator_finds_them(tmp_path: Path) -> None:
    """Only the large tier gets thinking; stored text is the answer, not the reasoning."""
    tiers = {
        "small": TierPricing(tier="small", name="m-small", revision="unused"),
        "medium": TierPricing(tier="medium", name="m-medium", revision="unused"),
        "large": TierPricing(tier="large", name="m-large", revision="unused"),
    }
    per_tier = {"large": THINK}
    store = ImmutableParquetStore(tmp_path / "store")
    bodies: list[dict[str, Any]] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(_handler(bodies)), base_url="http://gw/v1"
    ) as client:
        result = await collect_outputs(
            [_item()],
            tiers,
            store,
            client=client,
            sampling_params=BASE,
            tier_sampling_params=per_tier,
            repeats=3,
            sleep=_no_sleep,
        )
    work = [b for b in bodies if b.get("max_tokens") != 1]
    large = [b for b in work if b["model"] == "m-large"]
    small = [b for b in work if b["model"] == "m-small"]
    assert all(b["max_tokens"] == 512 and b["chat_template_kwargs"] for b in large)
    assert all(b["max_tokens"] == 64 and "chat_template_kwargs" not in b for b in small)
    assert {r.response_text for r in store.iter_all() if r.tier == "large"} == {"2"}

    resolved = {
        name: tier.model_copy(update={"revision": result.revisions[name]})
        for name, tier in tiers.items()
    }
    summaries, _ = simulate_b0_b1(
        [_item()],
        store,
        resolved,
        sampling_params=BASE,
        tier_sampling_params=per_tier,
        key_version="v1",
    )
    assert {s.baseline: s.mean_score for s in summaries} == {"B0": 0.0, "B1": 100.0}

    report = build_report(
        [_item()],
        store,
        resolved,
        ["small", "medium", "large"],
        sampling_params=BASE,
        tier_sampling_params=per_tier,
        key_version="v1",
    )
    assert report.missing == 0
    assert report.items[0].label == "large"
