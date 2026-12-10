"""TDD tests for the TR-RouteBench train/validation release package builder."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from tests.unit.test_oracle_labeling_prep import (
    _make_record,
    _write_exp_yaml,
    _write_models_yaml,
    _write_synthetic_split_files,
)

from sayzek.gateway.app import load_runtime_config
from sayzek.sim.b0_b1 import (
    RouteItem,
    load_sampling_config,
    load_tier_pricing,
    resolve_output_key,
)
from sayzek.sim.splits import split_route_items
from sayzek.store import ImmutableParquetStore

TIERS = ("small", "medium", "large")
REPEATS = 3


def _synthetic_items() -> list[RouteItem]:
    items: list[RouteItem] = []
    for idx in range(12):
        if idx % 3 == 0:
            items.append(
                RouteItem(
                    item_id=f"syn-cmp-{idx:02d}",
                    package="comparison",
                    prompt=f"Karşılaştır {idx} SECRET_{idx}",
                    gold_answer=f"cevap {idx}",
                    scorer_type="rubric",
                    template_id=f"tpl-{idx}",
                    source_group_id=f"grp-{idx}",
                    difficulty="medium",
                    rubric=[f"madde {idx}a", f"madde {idx}b"],
                    review_status="draft",
                )
            )
        elif idx % 3 == 1:
            items.append(
                RouteItem(
                    item_id=f"syn-agn-{idx:02d}",
                    package="agent",
                    prompt=f"Görev {idx} SECRET_{idx}",
                    gold_answer=json.dumps({"expected_final_state": {"ok": True}}),
                    scorer_type="state_match",
                    template_id=f"tpl-{idx}",
                    source_group_id=f"grp-{idx}",
                    agent_spec={"tools": [{"type": "function", "function": {"name": f"t{idx}"}}]},
                    review_status="draft",
                )
            )
        else:
            items.append(
                RouteItem(
                    item_id=f"syn-num-{idx:02d}",
                    package="numeric",
                    prompt=f"{idx} + 1 kaç? SECRET_{idx}",
                    gold_answer=str(idx + 1),
                    scorer_type="numeric",
                    template_id=f"tpl-{idx}",
                    source_group_id=f"grp-{idx}",
                    sampling_params={"max_tokens": 64},
                    review_status="draft",
                )
            )
    return items


def _setup(
    tmp_path: Path, *, skip_one_record: bool = False
) -> tuple[Path, list[RouteItem], list[RouteItem], dict[str, str]]:
    """Write split files, a train∪val data file, configs, and a fully populated store."""
    all_items = _synthetic_items()
    split_src, split_mf = _write_synthetic_split_files(tmp_path, all_items, seed=42)
    splits = split_route_items(all_items, seed=42)
    assert splits.train and splits.val and splits.test
    train_val = [*splits.train, *splits.val]
    split_of = {it.item_id: "train" for it in splits.train} | {
        it.item_id: "validation" for it in splits.val
    }

    data_path = tmp_path / "train_val.jsonl"
    data_path.write_text("".join(it.model_dump_json() + "\n" for it in train_val), encoding="utf-8")
    models_yaml = tmp_path / "models.yaml"
    _write_models_yaml(models_yaml)
    store_dir = tmp_path / "store-v1"
    exp_yaml = tmp_path / "exp.yaml"
    _write_exp_yaml(exp_yaml, data_path=data_path, models_path=models_yaml, store_dir=store_dir)

    store = ImmutableParquetStore(store_dir)
    tiers = load_tier_pricing(models_yaml)
    import yaml

    cfg = yaml.safe_load(exp_yaml.read_text(encoding="utf-8"))
    sp, tsp = load_sampling_config(cfg, exp_yaml)
    default_body = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"), models_yaml=models_yaml
    ).default_body
    skipped = False
    for item in train_val:
        for tier_name in TIERS:
            tier = tiers[tier_name]
            for rep in range(REPEATS):
                if skip_one_record and not skipped:
                    skipped = True
                    continue
                key = resolve_output_key(
                    key_version="v1",
                    item=item,
                    tier=tier,
                    model_revision=tier.revision,
                    sampling_params=sp,
                    repeat_idx=rep,
                    tier_sampling_params=tsp.get(tier_name),
                    default_body=default_body,
                    base_seed=42,
                )
                rec = _make_record(
                    key,
                    item,
                    tier_name,
                    tier.revision,
                    rep,
                    f"yanıt {item.item_id} {tier_name} {rep}",
                    upstream_fingerprint=f"fp-{tier_name}",
                )
                rec = rec.model_copy(update={"logprobs_json": '{"secret_logprobs": [1]}'})
                store.put(rec)

    (tmp_path / "split_paths.json").write_text(
        json.dumps({"source": str(split_src), "manifest": str(split_mf)}), encoding="utf-8"
    )
    test_items = list(splits.test)
    return exp_yaml, train_val, test_items, split_of


def _build(tmp_path: Path, exp_yaml: Path, out_dir: Path, *, release_label: str = "draft9") -> Any:
    from scripts.build_trainval_release import build_release

    paths = json.loads((tmp_path / "split_paths.json").read_text(encoding="utf-8"))
    return build_release(
        exp_yaml,
        out_dir,
        split_source=Path(paths["source"]),
        split_manifest=Path(paths["manifest"]),
        split_seed=42,
        license_path=_license(tmp_path),
        git_commit="deadbeef",
        release_label=release_label,
    )


def _license(tmp_path: Path) -> Path:
    lic = tmp_path / "LICENSE"
    lic.write_text("CC BY 4.0 test license text\n", encoding="utf-8")
    return lic


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_release_writes_items_and_outputs_per_split(tmp_path: Path) -> None:
    exp_yaml, train_val, _, split_of = _setup(tmp_path)
    out_dir = tmp_path / "release"
    manifest = _build(tmp_path, exp_yaml, out_dir)

    train_items = _read_jsonl(out_dir / "items" / "train.jsonl")
    val_items = _read_jsonl(out_dir / "items" / "validation.jsonl")
    assert {r["item_id"] for r in train_items} == {k for k, v in split_of.items() if v == "train"}
    assert {r["item_id"] for r in val_items} == {
        k for k, v in split_of.items() if v == "validation"
    }
    assert all(r["split"] == "train" for r in train_items)

    outs = _read_jsonl(out_dir / "outputs" / "train.jsonl") + _read_jsonl(
        out_dir / "outputs" / "validation.jsonl"
    )
    assert len(outs) == len(train_val) * len(TIERS) * REPEATS
    for row in outs:
        assert row["split"] == split_of[row["item_id"]]
    assert manifest.counts["items"] == {"train": len(train_items), "validation": len(val_items)}
    assert manifest.counts["outputs_total"] == len(outs)
    assert manifest.git_commit == "deadbeef"


def test_release_nested_item_fields_are_json_strings_with_stable_schema(tmp_path: Path) -> None:
    """HF/Arrow needs one schema: nested fields become `*_json` strings on every row."""
    exp_yaml, _, _, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    _build(tmp_path, exp_yaml, out_dir)

    rows = _read_jsonl(out_dir / "items" / "train.jsonl") + _read_jsonl(
        out_dir / "items" / "validation.jsonl"
    )
    key_sets = {tuple(sorted(r)) for r in rows}
    assert len(key_sets) == 1
    for row in rows:
        for field in ("sampling_params", "rubric", "agent_spec"):
            assert field not in row
            value = row[f"{field}_json"]
            assert value is None or isinstance(value, str)
        assert not any(isinstance(v, dict | list) for v in row.values())
    cmp_row = next(r for r in rows if r["package"] == "comparison")
    assert json.loads(cmp_row["rubric_json"])[0].startswith("madde")


def test_release_never_contains_test_split_items(tmp_path: Path) -> None:
    exp_yaml, _, test_items, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    _build(tmp_path, exp_yaml, out_dir)

    blob = "\n".join(p.read_text(encoding="utf-8") for p in out_dir.rglob("*") if p.is_file())
    for item in test_items:
        assert item.item_id not in blob
        assert item.prompt not in blob


def test_release_outputs_whitelist_excludes_logprobs(tmp_path: Path) -> None:
    exp_yaml, _, _, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    _build(tmp_path, exp_yaml, out_dir)

    row = _read_jsonl(out_dir / "outputs" / "train.jsonl")[0]
    assert "logprobs_json" not in row
    assert "secret_logprobs" not in (out_dir / "outputs" / "train.jsonl").read_text("utf-8")
    for field in (
        "item_id",
        "split",
        "tier",
        "model_name",
        "model_revision",
        "repeat_idx",
        "response_text",
        "tool_calls_json",
        "finish_reason",
        "tokens_in",
        "tokens_out",
        "latency_ms",
        "upstream_fingerprint",
        "content_hash",
    ):
        assert field in row


def test_release_rejects_test_split_item_in_data(tmp_path: Path) -> None:
    """Hard Gate 7: a test item smuggled into the data file aborts the build."""
    exp_yaml, train_val, test_items, _ = _setup(tmp_path)
    data_path = tmp_path / "train_val.jsonl"
    data_path.write_text(
        "".join(it.model_dump_json() + "\n" for it in [*train_val, test_items[0]]),
        encoding="utf-8",
    )
    out_dir = tmp_path / "release"
    with pytest.raises(ValueError, match="Hard Gate 7"):
        _build(tmp_path, exp_yaml, out_dir)
    assert not out_dir.exists()


def test_release_fails_on_missing_store_record(tmp_path: Path) -> None:
    exp_yaml, _, _, _ = _setup(tmp_path, skip_one_record=True)
    out_dir = tmp_path / "release"
    with pytest.raises(ValueError, match="missing 1 store record"):
        _build(tmp_path, exp_yaml, out_dir)
    assert not out_dir.exists()


def test_release_refuses_to_overwrite_existing_out_dir(tmp_path: Path) -> None:
    exp_yaml, _, _, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    out_dir.mkdir()
    (out_dir / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        _build(tmp_path, exp_yaml, out_dir)
    assert (out_dir / "keep.txt").read_text(encoding="utf-8") == "x"


def test_release_card_license_manifest_and_checksums(tmp_path: Path) -> None:
    exp_yaml, train_val, _, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    manifest = _build(tmp_path, exp_yaml, out_dir)

    card = (out_dir / "README.md").read_text(encoding="utf-8")
    assert card.startswith("---\n")
    front = card.split("---\n")[1]
    assert "license: cc-by-4.0" in front
    assert "- tr" in front
    assert "path: items/train.jsonl" in front
    assert "path: outputs/validation.jsonl" in front
    assert "draft" in card.lower()
    assert "test split" in card.lower()
    assert str(len(train_val) * len(TIERS) * REPEATS) in card
    assert "## Known limitations" in card
    assert "oracle routing labels" in card and "**not** included" in card
    assert "| `large` | stop |" in card

    finish = manifest.counts["finish_reason"]
    assert finish["large"] == {"stop": len(train_val) * REPEATS}
    assert manifest.counts["empty_response_text"] == {"small": 0, "medium": 0, "large": 0}
    assert manifest.git_dirty is None

    assert (out_dir / "LICENSE").read_text(encoding="utf-8") == "CC BY 4.0 test license text\n"

    on_disk = json.loads((out_dir / "release_manifest.json").read_text(encoding="utf-8"))
    assert on_disk["revisions"]["large"] == "glm-5.3@zai/glm-5.3-fp8"
    assert on_disk["fingerprints"]["large"] == {"fp-large": len(train_val) * REPEATS}
    assert manifest.excluded["test_split_items"] > 0

    sums = (out_dir / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in sums}
    assert "SHA256SUMS" not in listed
    assert "items/train.jsonl" in listed
    for rel, digest in listed.items():
        assert hashlib.sha256((out_dir / rel).read_bytes()).hexdigest() == digest


def test_release_card_and_manifest_carry_release_label(tmp_path: Path) -> None:
    """The dataset name comes from `release_label`, never from a hard-coded draft number."""
    exp_yaml, _, _, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    manifest = _build(tmp_path, exp_yaml, out_dir, release_label="draft9")

    card = (out_dir / "README.md").read_text(encoding="utf-8")
    assert "pretty_name: TR-RouteBench v1 (draft9) - train/validation" in card
    assert "# TR-RouteBench v1 (draft9): train/validation" in card
    assert "draft3" not in card
    assert manifest.release_label == "draft9"
    on_disk = json.loads((out_dir / "release_manifest.json").read_text(encoding="utf-8"))
    assert on_disk["release_label"] == "draft9"


@pytest.mark.parametrize("label", ["", "Draft4", "draft 4", "../draft4", "draft4/x"])
def test_release_rejects_invalid_release_label(tmp_path: Path, label: str) -> None:
    exp_yaml, _, _, _ = _setup(tmp_path)
    out_dir = tmp_path / "release"
    with pytest.raises(ValueError, match="release label"):
        _build(tmp_path, exp_yaml, out_dir, release_label=label)
    assert not out_dir.exists()


def test_cli_requires_release_label_and_derives_out_dir() -> None:
    from scripts.build_trainval_release import build_parser, default_out_dir

    assert default_out_dir("draft4") == Path("runs/release/tr-routebench-v1-draft4-trainval")
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["--config", "x.yaml"])
    args = parser.parse_args(["--config", "x.yaml", "--release-label", "draft4"])
    assert args.out_dir is None
