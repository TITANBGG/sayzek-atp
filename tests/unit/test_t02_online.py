"""T02 canonical request parity and live stopping rules, without external I/O."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts.faz1_val_analysis import build_store_context
from scripts.t02_online import (
    CAPACITY_MAX_TOTAL_WAIT_S,
    CAPACITY_MAX_WAIT_S,
    CAPACITY_WAIT_S,
    ROOT,
    RUNS,
    Budget,
    ObservedUpstream,
    RunInput,
    Trace,
    canonical,
    capacity_delay,
    client_for,
    current,
    gateway_config,
    measure,
    request_body,
)

from sayzek.gateway.errors import GatewayError
from sayzek.router import RoutingContext, TwoStageEmbeddingRouter, load_tier_capabilities
from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.collect import RevisionDriftError

TODAY = ("routebench-v1-draft4-trainval-think", "models")
# Owner decision 12, option A: the middle tier is the small model with thinking switched on.
THINKING_MIDDLE = ("routebench-v1-draft4-thinking-middle", "models-thinking-middle")


def fixture(tmp_path: Path, registry: tuple[str, str] = TODAY) -> RunInput:
    experiment, models = registry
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
        Path(f"configs/experiments/{experiment}.yaml"),
        Path(f"configs/{models}.yaml"),
        tmp_path / "store",
    )
    model = TwoStageEmbeddingRouter(
        load_tier_capabilities(Path(f"configs/{models}.yaml")), feature_mode="embedding"
    ).fit(
        ["a", "b", "c"],
        ["small", "medium", "large"],
        contexts=[RoutingContext(embedding=v) for v in ([1.0, 0.0], [-1.0, 0.0], [0.0, 1.0])],
    )
    path = tmp_path / "model.json"
    path.write_text(json.dumps(model.to_dict()), encoding="utf-8")
    return RunInput(
        [item],
        {"item": 1},
        {"item": [1.0, 0.0]},
        {"item": ["small", 1.0]},
        ctx,
        path,
        Path(f"configs/{models}.yaml"),
    )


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


@pytest.mark.parametrize("registry", [TODAY, THINKING_MIDDLE])
async def test_full_mock(tmp_path: Path, registry: tuple[str, str]) -> None:
    data = fixture(tmp_path, registry)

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
    rows = [json.loads(line) for line in (root / "responses.jsonl").read_bytes().splitlines()]
    assert {row["policy"]: [hop["tier"] for hop in row["hops"]] for row in rows} == {
        "B1": ["large"],
        "B3c": ["embedding", "small"],
        "B4": ["small", "medium", "large"],
    }
    assert [hop["tier"] for hop in summary["probes"]] == ["small", "medium", "large"]
    with pytest.raises(FileExistsError):
        await measure(data, root, transport=httpx.MockTransport(mock))


# --- Protocol amendment 2026-12-19: capacity retries and one large call at a time. ---


def ok_body(data: RunInput, payload: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = response(payload).json()
    model = next(t for t in data.ctx.tiers.values() if t.name == payload["model"])
    result["usage"]["evren"] = {"routed_model": model.revision.split("@")[1]}
    return result


def recording_sleep(log: list[float]) -> Any:
    async def sleep(delay: float) -> None:
        log.append(delay)

    return sleep


@pytest.mark.parametrize(
    ("attempt", "retry_after", "expected"),
    [
        (0, None, CAPACITY_WAIT_S),
        (1, None, 2 * CAPACITY_WAIT_S),
        (10, None, CAPACITY_MAX_WAIT_S),
        (0, "90", 90.0),
        (0, "100000", CAPACITY_MAX_WAIT_S),
        (0, "soon", CAPACITY_WAIT_S),
        (2, "1", 4 * CAPACITY_WAIT_S),
    ],
)
def test_capacity_delay(attempt: int, retry_after: str | None, expected: float) -> None:
    assert capacity_delay(attempt, retry_after) == expected


@pytest.mark.parametrize("status", [503, 429])
async def test_capacity_errors_are_retried_then_succeed(tmp_path: Path, status: int) -> None:
    data = fixture(tmp_path)
    calls = []

    def mock(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) <= 2:
            return httpx.Response(status, json={"error": {"message": "busy"}})
        return httpx.Response(200, json=ok_body(data, json.loads(request.content)))

    waits: list[float] = []
    budget = Budget()
    upstream = ObservedUpstream(
        data, budget, transport=httpx.MockTransport(mock), sleep=recording_sleep(waits)
    )
    trace = Trace()
    token = current.set(trace)
    try:
        await upstream.chat_completion({"model": data.ctx.tiers["large"].name, "max_tokens": 1})
    finally:
        current.reset(token)
        await upstream.aclose()
    assert waits == [CAPACITY_WAIT_S, 2 * CAPACITY_WAIT_S]
    assert trace.hops[0]["capacity_retries"] == 2
    assert trace.hops[0]["capacity_wait_s"] == 3 * CAPACITY_WAIT_S
    assert budget.capacity_retries == 2 and budget.capacity_wait_s == 3 * CAPACITY_WAIT_S
    assert budget.used == 6 and budget.reserved == 0 and budget.unconfirmed == 0


async def test_capacity_retries_are_bounded(tmp_path: Path) -> None:
    data = fixture(tmp_path)

    def mock(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "busy"}})

    waits: list[float] = []
    budget = Budget()
    upstream = ObservedUpstream(
        data, budget, transport=httpx.MockTransport(mock), sleep=recording_sleep(waits)
    )
    try:
        with pytest.raises(GatewayError) as exc:
            await upstream.chat_completion({"model": data.ctx.tiers["large"].name, "max_tokens": 1})
    finally:
        await upstream.aclose()
    assert exc.value.code == "upstream_overloaded"
    assert waits and sum(waits) <= CAPACITY_MAX_TOTAL_WAIT_S
    assert sum(waits) + capacity_delay(len(waits), None) > CAPACITY_MAX_TOTAL_WAIT_S
    assert budget.reserved == 0 and budget.unconfirmed > 0


async def test_other_errors_and_embeddings_are_not_retried(tmp_path: Path) -> None:
    data = fixture(tmp_path)

    def mock(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500 if "messages" in json.loads(request.content) else 503)

    waits: list[float] = []
    upstream = ObservedUpstream(
        data, Budget(), transport=httpx.MockTransport(mock), sleep=recording_sleep(waits)
    )
    try:
        with pytest.raises(GatewayError) as chat_exc:
            await upstream.chat_completion(
                {"model": data.ctx.tiers["small"].name, "messages": [], "max_tokens": 1}
            )
        with pytest.raises(GatewayError) as embed_exc:
            await upstream.embeddings({"model": "qwen3-embedding-8b", "input": "x"})
    finally:
        await upstream.aclose()
    assert chat_exc.value.code == "upstream_error"
    assert embed_exc.value.code == "upstream_overloaded"
    assert waits == []


async def test_retries_end_once_the_run_is_stopping(tmp_path: Path) -> None:
    data = fixture(tmp_path)
    budget = Budget()

    def mock(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async def sleep(_delay: float) -> None:
        budget.stop = "errors"

    upstream = ObservedUpstream(data, budget, transport=httpx.MockTransport(mock), sleep=sleep)
    try:
        with pytest.raises(GatewayError):
            await upstream.chat_completion({"model": data.ctx.tiers["large"].name, "max_tokens": 1})
    finally:
        await upstream.aclose()
    assert budget.capacity_retries == 1


async def test_only_one_large_call_runs_at_a_time(tmp_path: Path) -> None:
    data = fixture(tmp_path)
    active: dict[str, int] = {"small": 0, "large": 0}
    peak: dict[str, int] = {"small": 0, "large": 0}
    tiers = {t.name: t.tier for t in data.ctx.tiers.values()}

    async def mock(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        tier = tiers[payload["model"]]
        active[tier] += 1
        peak[tier] = max(peak[tier], active[tier])
        await asyncio.sleep(0.02)
        active[tier] -= 1
        return httpx.Response(200, json=ok_body(data, payload))

    upstream = ObservedUpstream(data, Budget(), transport=httpx.MockTransport(mock))
    try:
        await asyncio.gather(
            *(
                upstream.chat_completion({"model": data.ctx.tiers[tier].name, "max_tokens": 1})
                for tier in ("large", "large", "large", "small", "small")
            )
        )
    finally:
        await upstream.aclose()
    assert peak == {"small": 2, "large": 1}


async def test_a_run_measures_only_its_policies(tmp_path: Path) -> None:
    data = fixture(tmp_path, THINKING_MIDDLE)
    data.policies = ("B3c",)

    def mock(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            usage = {"prompt_tokens": 2, "total_tokens": 2}
            body = {"data": [{"embedding": [1.0, 0.0]}], "usage": usage}
            return httpx.Response(200, json=body)
        return httpx.Response(200, json=ok_body(data, payload))

    summary = await measure(data, tmp_path / "mock", transport=httpx.MockTransport(mock))
    assert summary["finished"] == 1 and summary["stop"] is None
    # The three tiers are still probed, through the gateway without a router.
    assert [hop["tier"] for hop in summary["probes"]] == ["small", "medium", "large"]
    lines = (tmp_path / "mock" / "responses.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(line)["policy"] for line in lines] == ["B3c"]


def test_the_run_with_the_new_tiers_is_registered() -> None:
    old, new = RUNS["r2"], RUNS["orta-katman"]
    assert old.root == ROOT != new.root
    assert old.policies == ("B1", "B3c", "B4") and new.policies == ("B3c",)
    # 239 validation questions have a score today, 244 had one before the corrected golds.
    assert (old.questions, new.questions) == (244, 239)
    assert "configs/models-thinking-middle.yaml" in new.inputs
    assert new.router != old.router and new.router_sha256 != old.router_sha256


def test_live_records_go_to_a_new_directory() -> None:
    assert Path("runs/t02-online-20261217") != ROOT
    assert Path("runs/t02-online-r2-20261219") == ROOT
