"""Demo page (Faz 3.6): a client of the local gateway plus the published RQ1 table."""

import tomllib
from pathlib import Path

import httpx
import pytest
from scripts.demo import LABELS, POLICIES, ask, chart_rows, decision_text, find_trace

from sayzek.gateway import (
    ApiKeyPolicy,
    GatewayRuntimeConfig,
    ModelInfo,
    UpstreamClient,
    create_app,
)
from sayzek.gateway.routing import AUTO_MODEL
from sayzek.telemetry import TelemetryRecord

ROOT = Path(__file__).resolve().parents[2]


def _transport(tmp_path: Path, status: int = 200) -> httpx.ASGITransport:
    """An in-process gateway whose upstream always gives the same reply."""

    def handler(request: httpx.Request) -> httpx.Response:
        message = {"role": "assistant", "content": "Ankara"}
        body = {
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1},
        }
        return httpx.Response(status, json=body)

    config = GatewayRuntimeConfig(
        telemetry_path=tmp_path / "telemetry.jsonl",
        api_keys=[ApiKeyPolicy(key="k", tenant="t", rpm_limit=100)],
        models=[ModelInfo(id="m-small", tier="small", revision="r")],
    )
    upstream = UpstreamClient(base_url="http://upstream/v1", transport=httpx.MockTransport(handler))
    return httpx.ASGITransport(app=create_app(config=config, upstream_client=upstream))


async def test_answer_comes_with_the_trace_of_the_same_request(tmp_path: Path) -> None:
    path = tmp_path / "telemetry.jsonl"
    transport = _transport(tmp_path)
    for prompt in ("Başkent?", "Başka soru"):
        answer = await ask("http://127.0.0.1:8000", "k", "m-small", prompt, path, transport)
        assert (answer.text, answer.error) == ("Ankara", None)
        assert answer.trace is not None
        assert (answer.trace.tier, answer.trace.tokens_in) == ("small", 5)
    assert find_trace(path, 0, "Başkent?") is not None
    assert find_trace(path, 1, "Başkent?") is None  # older than the request


async def test_gateway_error_is_shown_and_not_raised(tmp_path: Path) -> None:
    path = tmp_path / "telemetry.jsonl"
    answer = await ask("http://127.0.0.1:8000", "wrong", "m-small", "x", path, _transport(tmp_path))
    assert answer.text == ""
    assert answer.error is not None
    assert "401" in answer.error


async def test_routing_switched_off_is_explained(tmp_path: Path) -> None:
    path = tmp_path / "telemetry.jsonl"
    answer = await ask("http://127.0.0.1:8000", "k", AUTO_MODEL, "x", path, _transport(tmp_path))
    assert answer.error is not None
    assert "routing.enabled" in answer.error


async def test_only_a_gateway_on_this_machine_is_called(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        await ask("http://example.com", "k", "m-small", "x", tmp_path / "t.jsonl", None)


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        ({"route_decision": "router:two_stage:small"}, "küçük"),
        ({"route_decision": "router:fallback:timeout", "tier": "large"}, "zamanında gelmedi"),
        ({"route_decision": "cache_hit"}, "önbellek"),
        ({"route_decision": "cascade", "scores": {"escalations": 1.0}}, "1 kez"),
        ({"route_decision": None, "tier": "medium"}, "doğrudan"),
    ],
)
def test_decision_is_explained_in_words(record: dict[str, object], expected: str) -> None:
    trace = TelemetryRecord.model_validate({"request_id": "r", "tenant": "t", **record})
    assert expected in decision_text(trace)


def test_chart_uses_the_published_table() -> None:
    rows = {row["policy"]: row for row in chart_rows(ROOT / POLICIES)}
    assert set(rows) == set(LABELS.values())
    assert rows["Hep büyük"]["cost_pct"] == 100.0
    rule = rows["Görev türü kuralı"]
    assert rule["score"] == 89.23
    assert rule["cost_pct"] == pytest.approx(5.3, abs=0.1)


def test_page_stays_on_this_machine_and_reports_nothing_home() -> None:
    config = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert config["server"]["address"] == "127.0.0.1"
    assert config["browser"]["gatherUsageStats"] is False


def test_page_renders_without_a_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("SAYZEK_DEMO_API_KEY", raising=False)
    page = testing.AppTest.from_file(str(ROOT / "scripts/demo.py"), default_timeout=30).run()
    assert not page.exception
    assert any("SAYZEK_DEMO_API_KEY" in w.value for w in page.warning)
    assert len(page.dataframe) >= 1
