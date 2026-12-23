"""Offline validation of the judge configuration and disclosure policy."""

from pathlib import Path

import pytest
import yaml

from sayzek.scoring.judge_config import JudgeConfig, load_judge_config

CONFIG = Path("configs/judge.yaml")


def test_template_only_allows_dry_runs() -> None:
    assert load_judge_config(CONFIG, dry_run=True).prompt_version == "judge-v1.0"
    with pytest.raises(ValueError, match="TODO"):
        load_judge_config(CONFIG)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("model_id", "qwen-new"),
        ("provider", "google"),
        ("pinned_model_revision", "deepseek"),
        ("temperature", 0.5),
        ("judge_version", "../test"),
        ("price_in_per_1m", -1),
        ("prompt_version", "judge-v2"),
        ("api_key", "forbidden"),
    ],
)
def test_reject_bad_config(name: str, value: object) -> None:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    with pytest.raises(ValueError):
        JudgeConfig.model_validate({**cfg, name: value})


@pytest.mark.parametrize(
    ("name", "value"), [("model_id", "vendor/Claude"), ("provider", "Anthropic")]
)
def test_disclosure(name: str, value: str, caplog: pytest.LogCaptureFixture) -> None:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert JudgeConfig.model_validate({**cfg, name: value}).disclosure_required
    assert "disclosure_required" in caplog.text


def test_reasoning_effort_is_a_chat_completions_option() -> None:
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    openai = {**cfg, "provider": "openai-compatible", "reasoning_effort": "none"}
    assert JudgeConfig.model_validate(openai).reasoning_effort == "none"
    assert JudgeConfig.model_validate(cfg).reasoning_effort is None
    with pytest.raises(ValueError, match="reasoning_effort"):
        JudgeConfig.model_validate({**openai, "provider": "anthropic"})
    with pytest.raises(ValueError):
        JudgeConfig.model_validate({**openai, "reasoning_effort": "off"})
