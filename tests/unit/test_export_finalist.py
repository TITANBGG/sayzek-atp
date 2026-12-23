"""Guard the router export against any drift from the decisions of its report."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from scripts import export_finalist, faz1_router_auroc
from scripts.export_finalist import check_decisions, read_finalist
from scripts.faz1_val_analysis import read_jsonl
from tests.unit.test_faz1_val_analysis import _build, _write_jsonl, judge_comparison

from sayzek.router import EmbeddingLogisticRouter, RoutingContext, TwoStageEmbeddingRouter
from sayzek.router.types import load_tier_capabilities


def test_decisions_must_be_equal_to_the_last_digit(tmp_path: Path) -> None:
    saved = {str(i): ["small", 0.5] for i in range(244)}
    check_decisions(saved, dict(saved))
    for row in (["large", 0.5], ["small", 0.5000000000000001]):
        with pytest.raises(ValueError, match="mismatch"):
            check_decisions(saved, {**saved, "1": row})
    with pytest.raises(ValueError, match="mismatch"):
        check_decisions({}, {})
    path = tmp_path / "finalist.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA"):
        read_finalist(path)


@pytest.fixture
def one_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        monkeypatch.setenv(name, "1")


def test_the_router_of_new_labels_is_exported_with_its_own_decisions(
    tmp_path: Path, one_thread: None
) -> None:
    """Golds, tiers and judge scores change the labels; the gateway needs the router of the last."""
    fx = _build(tmp_path)
    judge_comparison(fx)
    data = read_jsonl(fx.data)
    for idx, item in enumerate(data[:15]):
        item["template_id"] = f"triple-{idx // 3}"
    _write_jsonl(fx.data, data)
    cache = json.loads(fx.embedding_manifest.read_text("utf-8"))
    fx.embedding_manifest.write_text(json.dumps({**cache, "model": "qwen3-embedding-8b"}), "utf-8")
    rows = read_jsonl(fx.labels)
    for row in rows:
        hits = 3 if row["oracle_label"] == "small" else 0
        row |= {"scorer_version": "v1.4", "agent_scoring": "first_step"}
        row.setdefault("repeat_scores_by_tier", {"small": [100] * hits + [0] * (3 - hits)})
    _write_jsonl(fx.labels, rows)
    decided = tmp_path / "decided"
    assert faz1_router_auroc.main(["--validate", *fx.routing_args(decided)[1:]]) == 0
    finalist = decided / "finalist.json"
    decisions = json.loads(finalist.read_text("utf-8"))["decisions"]
    assert "cmp-01" in decisions  # a judge has scored it

    def export(folder: str, pin: str) -> Path:
        out = tmp_path / folder
        chosen = ["--finalist", str(finalist), "--finalist-sha256", pin]
        assert export_finalist.main([*fx.routing_args(out)[1:], *chosen]) == 0
        return out / "router.json"

    path = export("router", hashlib.sha256(finalist.read_bytes()).hexdigest())
    saved = json.loads(path.read_text("utf-8"))
    TwoStageEmbeddingRouter.from_dict(saved, load_tier_capabilities(fx.models))
    with pytest.raises(ValueError, match="SHA"):
        export("other", "0" * 64)
    assert not (tmp_path / "other").exists()


def test_the_task_type_rule_is_exported_from_the_train_labels(
    tmp_path: Path, one_thread: None
) -> None:
    """The gateway sees no task type, so the file predicts its tier like the row of the table."""
    fx = _build(tmp_path)
    judge_comparison(fx)
    rows = read_jsonl(fx.labels)
    for row in rows:
        # Small fails numeric questions, every other task type is easy.
        small = 0.0 if row["item_id"].startswith("num-") else 100.0
        row["repeat_scores_by_tier"] = {"small": [small] * 3, "medium": [small] * 3}
        row["repeat_scores_by_tier"]["large"] = [100.0] * 3
    _write_jsonl(fx.labels, rows)
    out = tmp_path / "rule"
    assert export_finalist.main([*fx.routing_args(out)[1:], "--policy", "task_type_rule"]) == 0

    saved = json.loads((out / "router.json").read_text("utf-8"))
    router = EmbeddingLogisticRouter.from_dict(saved, load_tier_capabilities(fx.models))
    assert router.name == "task_type_rule_predicted"
    vectors = {row["item_id"]: row["embedding"] for row in read_jsonl(fx.embeddings)}
    chosen = {
        it.item_id: router.score(
            it.prompt, RoutingContext(embedding=vectors[it.item_id])
        ).selected_tier
        for it in fx.train
    }
    assert {chosen[it.item_id] for it in fx.train if it.package == "numeric"} == {"large"}
