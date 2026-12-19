"""T02 canonical request parity and live stopping rules, without external I/O."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts.faz1_val_analysis import build_store_context
from scripts.t02_online import (
    Budget,
    ObservedUpstream,
    RunInput,
    canonical,
    client_for,
    gateway_config,
    measure,
    request_body,
)

from sayzek.router import RoutingContext, TwoStageEmbeddingRouter, load_tier_capabilities
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.collect import RevisionDriftError


def fixture(tmp_path: Path) -> RunInput:
    item = RouteItem(
        item_id="item",
        prompt="Bir soru",
        gold_answer="a",
        package="classification",
        scorer_type="label",
        template_id="template",
        source_group_id="source",
    )
    ctx = build_store_context(
        Path("configs/experiments/routebench-v1-draft4-trainval-think.yaml"),
        Path("configs/models.yaml"),
        tmp_path / "store",
    )
    model = TwoStageEmbeddingRouter(
        load_tier_capabilities(Path("configs/models.yaml")), feature_mode="embedding"
    ).fit(
        ["a", "b", "c"],
        ["small", "medium", "large"],
        contexts=[RoutingContext(embedding=v) for v in ([1.0, 0.0], [-1.0, 0.0], [0.0, 1.0])],
    )
    path = tmp_path / "model.json"
    path.write_text(json.dumps(model.to_dict()), encoding="utf-8")
    return RunInput([item], {"item": 1}, {"item": [1.0, 0.0]}, {"item": ["small", 1.0]}, ctx, path)


def response(payload: dict[str, Any], logprob: float = -0.4) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": payload["model"],
            "choices": [
                {"message": {"content": "a"}, "logprobs": {"content": [{"logprob": logprob}]}}
            ],
            "usage": {"prompt_tokens": 4, "completion_tokens": 2},
        },
    )


@pytest.mark.parametrize(
    ("policy", "tiers"),
    [("B1", ["large"]), ("B3c", ["small"]), ("B4", ["small", "medium", "large"])],
)
async def test_body_and_temperatures(tmp_path: Path, policy: str, tiers: list[str]) -> None:
    data = fixture(tmp_path)
    item = data.items[0]
    sent = []

    def mock(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"data": [{"embedding": [1.0, 0.0]}]})
        sent.append(payload)
        # exp(-.4) passes .60 but exp(-.4/.5) does not.
        return response(payload)

    from sayzek.gateway import UpstreamClient

    upstream = UpstreamClient(base_url="https://stub/v1", transport=httpx.MockTransport(mock))
    try:
        async with client_for(policy, data, tmp_path, upstream) as client:
            reply = await client.post(
                "/v1/chat/completions", json=request_body(policy, item, data.ctx)
            )
        assert reply.status_code == 200
        assert sent == [canonical(item, tier, data.ctx) for tier in tiers]
        assert sent[-1]["max_tokens"] == (4096 if tiers[-1] == "large" else 256)
        assert sent[-1]["chat_template_kwargs"]["enable_thinking"] == (tiers[-1] == "large")
        assert all("stream" not in p for p in sent)
    finally:
        await upstream.aclose()


def test_budget_and_error_boundary() -> None:
    budget = Budget()
    budget.finished = 19
    budget.finish(False)
    assert budget.stop is None
    budget.finish(False)
    assert budget.stop == "errors"


def test_error_rate_waits_for_twenty_completed_requests() -> None:
    budget = Budget()
    budget.finish(False)
    for _ in range(18):
        budget.finish(True)
    assert budget.finished == 19
    assert budget.stop is None
    budget.finish(True)
    assert budget.stop is None  # 1/20 is exactly 5%, not above it.
    budget.finish(False)
    assert budget.stop == "errors"


def test_error_rate_stops_at_twentieth_request_when_above_five_percent() -> None:
    budget = Budget()
    for _ in range(18):
        budget.finish(True)
    budget.finish(False)
    assert budget.stop is None
    budget.finish(False)
    assert budget.stop == "errors"


def test_gateway_config_forces_redaction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAYZEK_REDACT_PAYLOADS", "false")
    data = fixture(tmp_path)
    for policy in ("B1", "B3c", "B4"):
        cfg = gateway_config(policy, data, tmp_path)
        assert cfg.redact_payloads is True
        assert cfg.cache.enabled is False


def test_budget_limit_boundary() -> None:
    budget = Budget()
    budget.used = 2_999_999
    with pytest.raises(RuntimeError, match="budget"):
        budget.reserve({"max_tokens": 1})
    assert budget.stop == "budget"


async def test_revision_drift(tmp_path: Path) -> None:
    data = fixture(tmp_path)

    def mock(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "usage": {
                    "prompt_tokens": 30,
                    "completion_tokens": 4,
                    "evren": {"routed_model": "changed"},
                }
            },
        )

    budget = Budget()
    upstream = ObservedUpstream(data, budget, transport=httpx.MockTransport(mock))
    try:
        with pytest.raises(RevisionDriftError):
            await upstream.chat_completion({"model": data.ctx.tiers["large"].name, "max_tokens": 1})
    finally:
        await upstream.aclose()
    assert budget.stop == "revision" and budget.used == 34


async def test_full_mock(tmp_path: Path) -> None:
    data = fixture(tmp_path)

    def mock(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(
                200,
                json={
                    "data": [{"embedding": [1.0, 0.0]}],
                    "usage": {"prompt_tokens": 2, "total_tokens": 2},
                },
            )
        result = response(payload).json()
        model = next(t for t in data.ctx.tiers.values() if t.name == payload["model"])
        result["usage"]["evren"] = {"routed_model": model.revision.split("@")[1]}
        return httpx.Response(200, json=result)

    root = tmp_path / "mock"
    summary = await measure(data, root, transport=httpx.MockTransport(mock))
    assert summary["finished"] == 3 and summary["stop"] is None
    assert summary["weighted_tokens"] == 50
    assert len((root / "responses.jsonl").read_text("utf-8").splitlines()) == 3
    with pytest.raises(FileExistsError):
        await measure(data, root, transport=httpx.MockTransport(mock))
