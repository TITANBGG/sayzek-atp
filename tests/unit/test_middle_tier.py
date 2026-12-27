"""Tests for `gemma-4-31b` with thinking as the middle tier (owner decision 12, option A)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from scripts import reproduce
from scripts.faz1_val_analysis import build_store_context
from scripts.rq1_table import thinking_small

from sayzek.gateway.app import load_runtime_config
from sayzek.sim import RouteItem
from sayzek.sim.b0_b1 import load_tier_pricing, resolve_output_key

_ROOT = Path(__file__).resolve().parents[2]
_CONFIGS = _ROOT / "configs"
_EXPERIMENTS = _CONFIGS / "experiments"
_TODAY = _EXPERIMENTS / "routebench-v1-draft4-trainval-think.yaml", _CONFIGS / "models.yaml"
_COLLECTED = (
    _EXPERIMENTS / "routebench-v1-draft4-numfix2-thinking-small-r3.yaml",
    _CONFIGS / "models.yaml",
)
_PROPOSED = (
    _EXPERIMENTS / "routebench-v1-draft4-thinking-middle.yaml",
    _CONFIGS / "models-thinking-middle.yaml",
)
_PLAN = _CONFIGS / "reproduce" / "faz1-trainval-thinking-middle.yaml"


def _key(run: tuple[Path, Path], tier: str, repeat: int, tmp_path: Path) -> str:
    ctx = build_store_context(*run, tmp_path)
    settings = {**ctx.lookup_kwargs(), "tier_sampling_params": ctx.tier_sampling_params.get(tier)}
    item = RouteItem(
        item_id="n",
        package="numeric",
        prompt="2+2?",
        gold_answer="4",
        scorer_type="numeric",
        template_id="t",
        source_group_id="t",
    )
    model = ctx.tiers[tier]
    return resolve_output_key(
        item=item, tier=model, model_revision=model.revision, repeat_idx=repeat, **settings
    )


def test_stored_answers_serve_the_new_tiers(tmp_path: Path) -> None:
    for repeat in range(3):
        thinking = _key(_COLLECTED, "small", repeat, tmp_path)
        assert _key(_PROPOSED, "medium", repeat, tmp_path) == thinking
        for tier in ("small", "large"):
            today = _key(_TODAY, tier, repeat, tmp_path)
            assert _key(_PROPOSED, tier, repeat, tmp_path) == today != thinking


def test_only_the_middle_tier_differs_from_todays_registry() -> None:
    today, proposed = (
        yaml.safe_load(models.read_text("utf-8")) for _, models in (_TODAY, _PROPOSED)
    )
    small, medium = proposed["tiers"]["small"], proposed["tiers"].pop("medium")
    today["tiers"].pop("medium")
    assert proposed == today
    # The same model at the same price; only the mode, the limit and the public name differ.
    changed = {key for key in medium.keys() | small.keys() if medium.get(key) != small.get(key)}
    assert changed == {"id", "max_output_tokens", "extra_body"}
    assert medium["extra_body"] == today["tiers"]["large"]["extra_body"]
    assert medium["max_output_tokens"] == today["tiers"]["large"]["max_output_tokens"]


def test_tables_know_which_policy_is_the_thinking_small_model() -> None:
    assert thinking_small(load_tier_pricing(_TODAY[1])) == "B0_small_thinking_on"
    assert thinking_small(load_tier_pricing(_PROPOSED[1])) == "always_medium"


def test_gateway_serves_the_new_tiers_unless_told_otherwise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(_ROOT)
    monkeypatch.delenv("SAYZEK_GATEWAY_MODELS", raising=False)
    ids = [model.id for model in load_runtime_config().models]
    assert ids == ["gemma-4-26b-moe", "gemma-4-26b-moe-thinking", "deepseek-v4.1-flash"]
    # The RQ4 pilot was registered with the old middle tier.
    monkeypatch.setenv("SAYZEK_GATEWAY_MODELS", "configs/models.yaml")
    ids = [model.id for model in load_runtime_config().models]
    assert ids == ["gemma-4-31b", "qwen3.8-flash-next", "glm-5.3"]


def test_gateway_waits_long_enough_for_a_thinking_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_ROOT)
    monkeypatch.delenv("SAYZEK_UPSTREAM_TIMEOUT_S", raising=False)
    config = load_runtime_config()
    # The slowest of the 12,222 stored answers took 557 s; the collector waits as long.
    assert config.upstream_timeout_s == 600
    assert config.upstream_pool_timeout_s == 60  # a busy pool still fails early


def test_plan_reads_only_train_and_validation_and_builds_its_own_labels() -> None:
    plan = yaml.safe_load(_PLAN.read_text("utf-8"))
    published = yaml.safe_load((_PLAN.parent / "faz1-trainval.yaml").read_text("utf-8"))
    # Every input is one of the published plan; the labels are not among them.
    assert plan["inputs"].items() <= published["inputs"].items()
    assert not [path for path in plan["inputs"] if "oracle-labels" in path]
    for path in plan["inputs"]:
        if path.startswith("data/"):
            assert reproduce.input_sha256(_ROOT / path) == plan["inputs"][path], path
    commands = [step["run"] for step in plan["steps"].values()]
    assert not [command for command in commands if "/test/" in command]
    assert plan["store"]["models"] == "configs/models-thinking-middle.yaml"
