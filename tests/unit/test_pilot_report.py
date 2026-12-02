"""Unit tests for the pilot oracle/B0-B1 report script."""

import json
from pathlib import Path

import pytest
from scripts.pilot_report import build_report, main, render_markdown

from sayzek.sim import RouteItem, TierPricing
from sayzek.store import ImmutableParquetStore, OutputRecord, compute_output_key

SAMPLING = {"temperature": 0.7}
TIER_ORDER = ["small", "medium", "large"]

# Per item: answers of (small, medium, large) for the 3 repeats.
ANSWERS = {
    "easy": (["4", "4", "4"], ["4", "4", "4"], ["4", "4", "4"]),  # oracle small
    "mid": (["0", "0", "6"], ["6", "6", "0"], ["6", "6", "6"]),  # oracle medium
    "nonmono": (["8", "8", "0"], ["0", "0", "8"], ["8", "8", "8"]),  # small, non-monotonic
    "hard": (["0", "0", "0"], ["0", "0", "0"], ["0", "10", "0"]),  # unsolvable
}
GOLD = {"easy": "4", "mid": "6", "nonmono": "8", "hard": "10"}


def _fixture(
    tmp_path: Path,
) -> tuple[list[RouteItem], ImmutableParquetStore, dict[str, TierPricing]]:
    items = [
        RouteItem(
            item_id=name,
            package="numeric" if name != "easy" else "classification",
            prompt=f"soru {name}",
            gold_answer=GOLD[name],
            scorer_type="numeric",
            template_id="t",
            source_group_id=name,
            difficulty="easy",
        )
        for name in ANSWERS
    ]
    tiers = {
        tier: TierPricing(tier=tier, name=f"m-{tier}", revision=f"m-{tier}@rev")
        for tier in TIER_ORDER
    }
    store = ImmutableParquetStore(tmp_path / "store")
    for item in items:
        for tier_idx, tier in enumerate(TIER_ORDER):
            for repeat_idx, answer in enumerate(ANSWERS[item.item_id][tier_idx]):
                key = compute_output_key(
                    prompt=item.prompt,
                    model_revision=tiers[tier].revision,
                    sampling_params=SAMPLING,
                    repeat_idx=repeat_idx,
                )
                store.put(
                    OutputRecord(
                        content_hash=key,
                        item_id=item.item_id,
                        tier=tier,
                        model_name=tiers[tier].name,
                        model_revision=tiers[tier].revision,
                        sampling_params_json="{}",
                        repeat_idx=repeat_idx,
                        response_text=answer,
                        tokens_in=10,
                        tokens_out=2,
                        latency_ms=100.0 * (tier_idx + 1),
                    )
                )
    return items, store, tiers


def test_build_report_applies_oracle_rule(tmp_path: Path) -> None:
    """Oracle labels, unsolvable and non-monotonic counts follow the 2/3 rule."""
    items, store, tiers = _fixture(tmp_path)
    report = build_report(items, store, tiers, TIER_ORDER, sampling_params=SAMPLING)
    labels = {row.item_id: row.label for row in report.items}
    assert labels == {"easy": "small", "mid": "medium", "nonmono": "small", "hard": "unsolvable"}
    assert report.n_unsolvable == 1
    assert report.n_non_monotonic == 1
    assert report.missing == 0


def test_build_report_tier_accuracy_and_discordance(tmp_path: Path) -> None:
    """Repeat-0 accuracy per tier and B0/B1 paired discordance are computed correctly."""
    items, store, tiers = _fixture(tmp_path)
    report = build_report(items, store, tiers, TIER_ORDER, sampling_params=SAMPLING)
    acc = {row.tier: row.accuracy_repeat0 for row in report.tiers}
    # repeat 0 correct: small easy+nonmono (2/4), medium easy+mid (2/4), large easy..nonmono (3/4)
    assert acc == {"small": 50.0, "medium": 50.0, "large": 75.0}
    # B0 (small) vs B1 (large) on repeat 0: only large correct on "mid" → 1 discordant of 4.
    assert report.discordance_b0_b1.only_b == 1
    assert report.discordance_b0_b1.only_a == 0
    assert report.discordance_b0_b1.rate == pytest.approx(0.25)


def test_missing_outputs_are_counted_not_guessed(tmp_path: Path) -> None:
    """Items without all repeats in the store are excluded and reported as missing."""
    items, store, tiers = _fixture(tmp_path)
    extra = items[0].model_copy(update={"item_id": "ghost", "prompt": "yok"})
    report = build_report([*items, extra], store, tiers, TIER_ORDER, sampling_params=SAMPLING)
    assert report.missing == 1
    assert len(report.items) == 4


def test_render_and_main_write_tables(tmp_path: Path) -> None:
    """Markdown mentions the threshold; CLI writes markdown and JSON next to the run."""
    items, store, tiers = _fixture(tmp_path)
    report = build_report(items, store, tiers, TIER_ORDER, sampling_params=SAMPLING)
    text = render_markdown(report)
    assert "Doğruluk eşiği" in text and "unsolvable" in text

    data = tmp_path / "pilot.jsonl"
    data.write_text("".join(i.model_dump_json() + "\n" for i in items), encoding="utf-8")
    config = tmp_path / "exp.yaml"
    config.write_text(
        f"data_path: {data.as_posix()}\noutput_store_dir: {(tmp_path / 'store').as_posix()}\n"
        "sampling_params:\n  temperature: 0.7\n",
        encoding="utf-8",
    )
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    manifest = {
        "models": [
            {
                "tier": t,
                "name": f"m-{t}",
                "revision": f"m-{t}@rev",
                "quantization": "q",
                "server": "s",
            }
            for t in TIER_ORDER
        ]
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert main(["--config", str(config), "--run-dir", str(run_dir)]) == 0
    assert (run_dir / "tables" / "pilot_oracle.md").exists()
    payload = json.loads((run_dir / "tables" / "pilot_oracle.json").read_text(encoding="utf-8"))
    assert payload["n_unsolvable"] == 1


def test_build_report_uses_per_scorer_thresholds_for_em_f1(tmp_path: Path) -> None:
    """Approved 3A threshold passes F1=80.0 for em_f1 while keeping numeric at 100.0."""
    items = [
        RouteItem(
            item_id="ex-80",
            package="extraction",
            prompt="Ürün nedir?",
            gold_answer="dizüstü bilgisayar",
            scorer_type="em_f1",
            template_id="t1",
            source_group_id="g1",
        ),
        RouteItem(
            item_id="num-80",
            package="numeric",
            prompt="Sayı kaç?",
            gold_answer="100",
            scorer_type="numeric",
            template_id="t2",
            source_group_id="g2",
        ),
    ]
    tiers = {
        tier: TierPricing(tier=tier, name=f"m-{tier}", revision=f"m-{tier}@rev")
        for tier in TIER_ORDER
    }
    store = ImmutableParquetStore(tmp_path / "store_3a")
    for item in items:
        # em_f1: token F1("yeni dizüstü bilgisayar", "dizüstü bilgisayar") == 80.0
        # numeric: "200" vs "100" == 0.0; exact "100" == 100.0
        for tier_idx, tier in enumerate(TIER_ORDER):
            for repeat_idx in range(3):
                if item.item_id == "ex-80":
                    ans = "yeni dizüstü bilgisayar"
                else:
                    ans = "100" if tier == "large" else "0"
                key = compute_output_key(
                    prompt=item.prompt,
                    model_revision=tiers[tier].revision,
                    sampling_params=SAMPLING,
                    repeat_idx=repeat_idx,
                )
                store.put(
                    OutputRecord(
                        content_hash=key,
                        item_id=item.item_id,
                        tier=tier,
                        model_name=tiers[tier].name,
                        model_revision=tiers[tier].revision,
                        sampling_params_json="{}",
                        repeat_idx=repeat_idx,
                        response_text=ans,
                        tokens_in=5,
                        tokens_out=2,
                        latency_ms=10.0 * (tier_idx + 1),
                    )
                )

    report_3a = build_report(items, store, tiers, TIER_ORDER, sampling_params=SAMPLING)
    labels_3a = {row.item_id: row.label for row in report_3a.items}
    assert labels_3a == {"ex-80": "small", "num-80": "large"}

    report_100 = build_report(
        items, store, tiers, TIER_ORDER, sampling_params=SAMPLING, correct_threshold=100.0
    )
    labels_100 = {row.item_id: row.label for row in report_100.items}
    assert labels_100 == {"ex-80": "unsolvable", "num-80": "large"}
