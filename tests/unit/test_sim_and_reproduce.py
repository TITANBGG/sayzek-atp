"""Unit tests for B0/B1 offline simulator, CLI eval runner, and L1 reproduce."""

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from scripts.reproduce import reproduce_run

from sayzek.cli import main as cli_main
from sayzek.manifest import RunManifest
from sayzek.sim import RouteItem, load_tier_pricing
from sayzek.store import ImmutableParquetStore, OutputRecord, compute_output_key
from sayzek.telemetry import read_records


def test_route_item_requires_template_and_source_group() -> None:
    """Hard Gate 4: RouteItem rejects missing or empty template_id/source_group_id."""
    with pytest.raises(ValidationError):
        RouteItem(
            item_id="i1",
            package="extract",
            prompt="Soru?",
            gold_answer="Cevap",
            scorer_type="em_f1",
            template_id="",
            source_group_id="grp-1",
        )
    with pytest.raises(ValidationError):
        RouteItem(
            item_id="i1",
            package="extract",
            prompt="Soru?",
            gold_answer="Cevap",
            scorer_type="em_f1",
            template_id="tpl-1",
            source_group_id="",
        )


def test_end_to_end_b0_b1_cli_and_reproduce_l1(tmp_path: Path) -> None:
    """Offline B0/B1 sim produces T05 manifest, JSONL telemetry, and deterministic L1 tables."""
    items = [
        RouteItem(
            item_id="ex-1",
            package="extract",
            prompt="Teslim tarihi nedir?",
            gold_answer="18 Aralık 2026",
            scorer_type="em_f1",
            template_id="tpl-ex-1",
            source_group_id="grp-ex-1",
        ),
        RouteItem(
            item_id="ex-2",
            package="extract",
            prompt="Garanti süresi kaç yıl?",
            gold_answer="2 yıl",
            scorer_type="em_f1",
            template_id="tpl-ex-2",
            source_group_id="grp-ex-2",
        ),
        RouteItem(
            item_id="num-1",
            package="numeric",
            prompt="Kalan bütçe yüzde kaç?",
            gold_answer="40",
            scorer_type="numeric",
            template_id="tpl-num-1",
            source_group_id="grp-num-1",
        ),
        RouteItem(
            item_id="num-2",
            package="numeric",
            prompt="Toplam tutar kaç TL?",
            gold_answer="1.250,50",
            scorer_type="numeric",
            template_id="tpl-num-2",
            source_group_id="grp-num-2",
        ),
        RouteItem(
            item_id="ch-1",
            package="chat",
            prompt="Bu talep hangi birime?",
            gold_answer="Muhasebe",
            scorer_type="label",
            template_id="tpl-ch-1",
            source_group_id="grp-ch-1",
        ),
        RouteItem(
            item_id="ch-2",
            package="chat",
            prompt="Öncelik düzeyi nedir?",
            gold_answer="Yüksek",
            scorer_type="label",
            template_id="tpl-ch-2",
            source_group_id="grp-ch-2",
        ),
    ]

    data_path = tmp_path / "pilot.jsonl"
    data_path.write_text(
        "\n".join(item.model_dump_json() for item in items) + "\n",
        encoding="utf-8",
    )

    models_cfg = {
        "schema_version": 1,
        "tiers": {
            "small": {
                "name": "mock-3b",
                "revision": "small-rev1",
                "quantization": "4-bit",
                "server": "ollama",
                "price_per_1m_in_usd": 0.1,
                "price_per_1m_out_usd": 0.2,
            },
            "large": {
                "name": "mock-14b",
                "revision": "large-rev1",
                "quantization": "4-bit",
                "server": "vllm",
                "price_per_1m_in_usd": 1.0,
                "price_per_1m_out_usd": 2.0,
            },
        },
    }
    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(yaml.safe_dump(models_cfg, sort_keys=False), encoding="utf-8")

    store_dir = tmp_path / "store"
    store = ImmutableParquetStore(store_dir)
    small_answers = ["bilmiyorum", "2 yıl", "90", "500", "Bilmiyorum", "Düşük"]
    large_answers = ["18 Aralık 2026", "2 yıl", "40", "1.250,50", "Muhasebe", "Yüksek"]

    for item, small_ans, large_ans in zip(items, small_answers, large_answers, strict=True):
        for tier, rev, model_name, ans, gpu_iso, gpu_amo in [
            ("small", "small-rev1", "mock-3b", small_ans, 0.05, 0.02),
            ("large", "large-rev1", "mock-14b", large_ans, 0.25, 0.10),
        ]:
            key = compute_output_key(
                prompt=item.prompt,
                model_revision=rev,
                sampling_params=item.sampling_params,
                repeat_idx=item.repeat_idx,
            )
            store.put(
                OutputRecord(
                    content_hash=key,
                    item_id=item.item_id,
                    tier=tier,
                    model_name=model_name,
                    model_revision=rev,
                    sampling_params_json=json.dumps(item.sampling_params, sort_keys=True),
                    repeat_idx=item.repeat_idx,
                    response_text=ans,
                    tokens_in=20,
                    tokens_out=10,
                    latency_ms=25.0,
                    gpu_seconds_isolated=gpu_iso,
                    gpu_seconds_amortized=gpu_amo,
                )
            )

    runs_dir = tmp_path / "runs"
    exp_cfg = {
        "schema_version": 1,
        "experiment_id": "test-pilot-b0-b1",
        "seed": 42,
        "data_version": "pilot-v0",
        "data_path": str(data_path),
        "models_config": str(models_yaml),
        "output_store_dir": str(store_dir),
        "runs_dir": str(runs_dir),
        "baselines": ["B0", "B1"],
        "prompt_version": "v0.1",
        "scorer_version": "v0.1",
    }
    exp_yaml = tmp_path / "exp.yaml"
    exp_yaml.write_text(yaml.safe_dump(exp_cfg, sort_keys=False), encoding="utf-8")

    exit_code = cli_main(["eval", "run", str(exp_yaml)])
    assert exit_code == 0

    run_dirs = [p for p in runs_dir.iterdir() if p.is_dir()]
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]

    manifest_path = run_dir / "manifest.json"
    telemetry_path = run_dir / "telemetry.jsonl"
    summary_csv = run_dir / "tables" / "b0_b1_summary.csv"
    summary_md = run_dir / "tables" / "b0_b1_summary.md"

    assert manifest_path.exists()
    assert telemetry_path.exists()
    assert summary_csv.exists()
    assert summary_md.exists()

    manifest = RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    assert manifest.seed == 42
    assert len(manifest.outputs) == 2

    records = read_records(telemetry_path)
    assert len(records) == 12
    assert all(r.redacted is True and r.prompt_text is None for r in records)

    b0_scores = [r.scores["score"] for r in records if r.route_decision == "B0" and r.scores]
    b1_scores = [r.scores["score"] for r in records if r.route_decision == "B1" and r.scores]
    assert len(b0_scores) == 6
    assert len(b1_scores) == 6
    assert sum(b1_scores) / 6.0 > sum(b0_scores) / 6.0

    # L1 reproducibility via DuckDB must produce byte-identical outputs across invocations.
    out_a = tmp_path / "repro_a"
    out_b = tmp_path / "repro_b"
    csv_a, md_a = reproduce_run(run_dir, out_a)
    csv_b, md_b = reproduce_run(run_dir, out_b)

    assert csv_a.read_bytes() == csv_b.read_bytes()
    assert md_a.read_bytes() == md_b.read_bytes()
    csv_text = csv_a.read_text(encoding="utf-8")
    assert "B0" in csv_text
    assert "B1" in csv_text


def test_load_tier_pricing_resolves_source_model_revision(tmp_path: Path) -> None:
    """Resolve `<name>@<source_model>` when revision is omitted or a TODO placeholder."""
    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "tiers": {
                    "small": {
                        "name": "gemma-4-31b",
                        "source_model": "google/gemma-4-31b",
                        "revision": "TODO(ölçülecek): per-run system_fingerprint",
                    },
                    "medium": {
                        "name": "qwen3.8-flash-next",
                        "source_model": "qwen/qwen3.8-flash-next",
                        "revision": "pinned-sha-123",
                    },
                    "large": {
                        "name": "glm-5.3",
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    tiers = load_tier_pricing(models_yaml)
    assert tiers["small"].revision == "gemma-4-31b@google/gemma-4-31b"
    assert tiers["medium"].revision == "pinned-sha-123"
    assert tiers["large"].revision == "TODO(ölçülecek)"
