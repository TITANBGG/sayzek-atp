"""Load test client (Faz 3.3/3.4) against an in-process gateway with a mock upstream."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts.faz1_val_analysis import _membership_sha256
from scripts.load_test import (
    Plan,
    Sample,
    check_base_url,
    load_prompts,
    run_plan,
    summarize,
    write_report,
)

from sayzek.cascade import CascadeConfig
from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)

HARD = "zor soru"


def _upstream(broken: bool = False) -> httpx.MockTransport:
    """Answers with low confidence on the hard question, so that only it escalates."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        text = body["messages"][-1]["content"]
        if broken and text == HARD:
            return httpx.Response(500, json={"error": {"message": "down"}})
        logprob = -5.0 if text == HARD and body["model"] == "m-small" else -0.001
        token = {"token": "ok", "logprob": logprob, "top_logprobs": []}
        choice = {
            "index": 0,
            "message": {"role": "assistant", "content": "ok"},
            "finish_reason": "stop",
            "logprobs": {"content": [token]},
        }
        usage = {"prompt_tokens": 5, "completion_tokens": 1}
        if body.get("stream"):
            chunk = {"choices": [{"index": 0, "delta": {"content": "ok"}}], "usage": usage}
            return httpx.Response(
                200,
                text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(200, json={"choices": [choice], "usage": usage})

    return httpx.MockTransport(handler)


def _client(
    tmp_path: Path, *, cascade: bool = False, broken: bool = False, rpm: int = 10**6
) -> httpx.AsyncClient:
    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key="k", tenant="t", rpm_limit=rpm)],
        models=[
            ModelInfo(id=f"m-{tier}", tier=tier, revision="r")
            for tier in ("small", "medium", "large")
        ],
        cascade=CascadeConfig(enabled=cascade),
    )
    upstream = UpstreamClient(base_url="http://upstream/v1", transport=_upstream(broken))
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(config=config, upstream_client=upstream)),
        base_url="http://127.0.0.1:8000",
        headers={"Authorization": "Bearer k"},
    )


def _plan(tmp_path: Path, **changes: Any) -> Plan:
    values: dict[str, Any] = {
        "model": "m-small",
        "baseline_model": None,
        "prompts": ("kolay", HARD),
        "concurrency": (2,),
        "repeats": 2,
        "warmup": 1,
        "max_tokens": 16,
        "telemetry_path": tmp_path / "telemetry.jsonl",
    }
    return Plan(**{**values, **changes})


async def test_escalated_requests_are_reported_apart(tmp_path: Path) -> None:
    async with _client(tmp_path, cascade=True) as client:
        samples = await run_plan(client, _plan(tmp_path))
    assert len(samples) == 4  # 2 prompts x 2 repeats; the warm-up is dropped
    (cell,) = summarize(samples)["cells"]
    assert cell["groups"]["escalated"]["requests"] == 2
    assert cell["groups"]["not_escalated"]["requests"] == 2
    assert cell["errors"] == {}


async def test_each_repeat_has_its_own_percentiles_and_policies_alternate(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        samples = await run_plan(
            client, _plan(tmp_path, baseline_model="m-large", concurrency=(1, 2), repeats=2)
        )
    order = list(dict.fromkeys((s.concurrency, s.repeat, s.policy) for s in samples))
    assert order == [
        (1, 0, "policy"),
        (1, 0, "baseline"),
        (1, 1, "baseline"),
        (1, 1, "policy"),
        (2, 0, "policy"),
        (2, 0, "baseline"),
        (2, 1, "baseline"),
        (2, 1, "policy"),
    ]
    report = summarize(samples)
    assert len(report["cells"]) == 4
    group = report["cells"][0]["groups"]["not_escalated"]
    assert len(group["per_repeat_p95_ms"]) == 2
    assert group["ttft_ms"]["n"] == 4
    assert [row["concurrency"] for row in report["p95_check"]] == [1, 2]


def test_p95_check_compares_only_requests_that_were_not_escalated() -> None:
    def sample(policy: str, ms: float, escalated: bool) -> Sample:
        return Sample(policy, 5, 0, ms, None, escalated, False, None)

    samples = [sample("policy", 10.0, False), sample("policy", 900.0, True)]
    (row,) = summarize([*samples, sample("baseline", 50.0, False)])["p95_check"]
    assert (row["policy_p95_ms"], row["baseline_p95_ms"], row["holds"]) == (10.0, 50.0, True)
    (row,) = summarize([*samples, sample("baseline", 5.0, False)])["p95_check"]
    assert row["holds"] is False


async def test_errors_are_counted_and_left_out_of_the_latency(tmp_path: Path) -> None:
    async with _client(tmp_path, broken=True) as client:
        samples = await run_plan(client, _plan(tmp_path, warmup=0))
    (cell,) = summarize(samples)["cells"]
    assert sum(cell["errors"].values()) == 2
    assert cell["groups"]["not_escalated"]["requests"] == 2


async def test_rate_limited_requests_are_errors_too(tmp_path: Path) -> None:
    async with _client(tmp_path, rpm=3) as client:
        samples = await run_plan(client, _plan(tmp_path, warmup=0))
    (cell,) = summarize(samples)["cells"]
    assert cell["errors"] == {"http_429": 1}


async def test_other_traffic_in_the_telemetry_file_stops_the_run(tmp_path: Path) -> None:
    plan = _plan(tmp_path, telemetry_path=tmp_path / "another.jsonl", telemetry_wait_s=0.05)
    async with _client(tmp_path) as client:
        with pytest.raises(RuntimeError, match="telemetry"):
            await run_plan(client, plan)


async def test_the_request_cap_protects_the_quota(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        with pytest.raises(ValueError, match="max_requests"):
            await run_plan(client, _plan(tmp_path, max_requests=4))  # needs 5 with the warm-up
    assert not (tmp_path / "telemetry.jsonl").exists()


def test_only_the_pinned_train_or_val_split_gives_prompts(tmp_path: Path) -> None:
    items, manifest = tmp_path / "items.jsonl", tmp_path / "manifest.json"
    splits = {"train": {"a", "b"}, "val": {"d"}, "test": {"c"}}
    pinned = {name: _membership_sha256(ids) for name, ids in splits.items()}
    manifest.write_text(json.dumps({"membership_sha256": pinned}), encoding="utf-8")

    def write(*ids: str) -> None:
        rows = [json.dumps({"item_id": i, "prompt": f"soru {i}"}) for i in ids]
        items.write_text("\n".join(rows), encoding="utf-8")

    write("a", "b")
    assert sorted(load_prompts(items, manifest, 2)) == ["soru a", "soru b"]
    with pytest.raises(ValueError, match="distinct"):
        load_prompts(items, manifest, 3)
    for ids in (("c",), ("a", "b", "c"), ("a",)):  # test split, a mixture, an unknown subset
        write(*ids)
        with pytest.raises(ValueError, match="split"):
            load_prompts(items, manifest, 1)


@pytest.mark.parametrize(
    "url", ["https://example.com/v1", "http://10.0.0.5:8000", "ftp://localhost"]
)
def test_only_a_local_gateway_is_loaded(url: str) -> None:
    with pytest.raises(ValueError):
        check_base_url(url)
    check_base_url("http://127.0.0.1:8000")


async def test_report_files_hold_no_prompt_text(tmp_path: Path) -> None:
    async with _client(tmp_path) as client:
        samples = await run_plan(client, _plan(tmp_path, baseline_model="m-large"))
    write_report(summarize(samples), tmp_path / "out")
    text = (tmp_path / "out" / "load_test.md").read_text(encoding="utf-8")
    assert "P95" in text and HARD not in text
    assert HARD not in (tmp_path / "out" / "load_test.json").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_report(summarize(samples), tmp_path / "out")
