"""Unit tests for T05 run manifest schema, hashing, and dirty-tree warnings."""

import hashlib
import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sayzek.manifest import (
    MANIFEST_SCHEMA_VERSION,
    CostSummary,
    HardwareInfo,
    ModelEntry,
    RunManifest,
    build_run_id,
    create_manifest,
    export_manifest_json_schema,
    sha256_file,
    write_manifest,
)

REQUIRED_T05_FIELDS = {
    "run_id",
    "created_at",
    "git_commit",
    "git_dirty",
    "config_path",
    "config_sha256",
    "data_version",
    "data_sha256",
    "models",
    "prompt_version",
    "scorer_version",
    "seed",
    "hardware",
    "server_settings",
    "cost",
    "outputs",
}


def test_sha256_file_matches_hashlib(tmp_path: Path) -> None:
    """sha256_file computes exact SHA-256 hex digest."""
    sample = tmp_path / "sample.yaml"
    payload = b"schema_version: 1\nseed: 42\n"
    sample.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()
    assert sha256_file(sample) == expected


def test_build_run_id_format() -> None:
    """build_run_id formats UTC timestamp and 8-char config hash prefix."""
    ts = datetime(2026, 12, 2, 14, 30, 5, tzinfo=UTC)
    run_id = build_run_id(ts, "abcdef1234567890")
    assert re.fullmatch(r"20261202-143005-abcdef12", run_id) is not None


def test_manifest_json_schema_contains_all_t05_fields() -> None:
    """RunManifest JSON schema exposes every required T05 property."""
    schema = RunManifest.model_json_schema()
    properties = set(schema["properties"].keys())
    assert REQUIRED_T05_FIELDS.issubset(properties)


def test_create_manifest_warns_when_git_dirty(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Dirty git working tree emits a warning log when creating a manifest."""
    config_file = tmp_path / "exp.yaml"
    config_file.write_text("seed: 42\n", encoding="utf-8")
    data_file = tmp_path / "pilot.jsonl"
    data_file.write_text('{"id": "1"}\n', encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        manifest = create_manifest(
            config_path=config_file,
            data_version="pilot-v0",
            data_path=data_file,
            models=[
                ModelEntry(
                    tier="small",
                    name="TODO(ölçülecek)-small-3b",
                    revision="TODO(ölçülecek)",
                    quantization="4-bit",
                    server="ollama",
                )
            ],
            prompt_version="v0.1",
            scorer_version="v0.1",
            seed=42,
            git_commit="abc1234",
            git_dirty=True,
        )

    assert manifest.schema_version == MANIFEST_SCHEMA_VERSION
    assert manifest.git_dirty is True
    assert manifest.hardware == HardwareInfo()
    assert manifest.cost == CostSummary()
    assert any("dirty" in rec.message.lower() for rec in caplog.records)


def test_create_manifest_no_warning_when_clean(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Clean git state creates a manifest without dirty-tree warnings."""
    config_file = tmp_path / "exp.yaml"
    config_file.write_text("seed: 42\n", encoding="utf-8")
    data_file = tmp_path / "pilot.jsonl"
    data_file.write_text('{"id": "1"}\n', encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        manifest = create_manifest(
            config_path=config_file,
            data_version="pilot-v0",
            data_path=data_file,
            models=[],
            prompt_version="v0.1",
            scorer_version="v0.1",
            seed=42,
            git_commit="abc1234",
            git_dirty=False,
        )

    assert manifest.git_dirty is False
    assert not any("dirty" in rec.message.lower() for rec in caplog.records)


def test_write_manifest_and_export_schema_roundtrip(tmp_path: Path) -> None:
    """write_manifest persists valid UTF-8 JSON and export_manifest_json_schema writes JSON."""
    config_file = tmp_path / "exp.yaml"
    config_file.write_text("seed: 7\n", encoding="utf-8")
    data_file = tmp_path / "pilot.jsonl"
    data_file.write_text('{"id": "1"}\n', encoding="utf-8")

    manifest = create_manifest(
        config_path=config_file,
        data_version="pilot-v0",
        data_path=data_file,
        models=[],
        prompt_version="v0.1",
        scorer_version="v0.1",
        seed=7,
        git_commit="deadbeef",
        git_dirty=False,
        outputs=["tables/b0_b1.csv"],
    )

    out_path = write_manifest(manifest, tmp_path / "runs" / "manifest.json")
    loaded = RunManifest.model_validate_json(out_path.read_text(encoding="utf-8"))
    assert loaded.run_id == manifest.run_id
    assert loaded.outputs == ["tables/b0_b1.csv"]

    schema_path = export_manifest_json_schema(tmp_path / "schemas" / "manifest.schema.json")
    schema_obj = json.loads(schema_path.read_text(encoding="utf-8"))
    assert REQUIRED_T05_FIELDS.issubset(set(schema_obj["properties"].keys()))


def test_committed_run_manifest_schema_matches_export(tmp_path: Path) -> None:
    """Committed static T05 JSON schema stays identical to export_manifest_json_schema()."""
    repo_root = Path(__file__).resolve().parents[2]
    committed = repo_root / "data" / "schema" / "run_manifest.schema.json"
    assert committed.exists(), f"Missing committed schema at {committed}"

    exported = export_manifest_json_schema(tmp_path / "run_manifest.schema.json")
    committed_text = committed.read_text(encoding="utf-8")
    exported_text = exported.read_text(encoding="utf-8")
    assert committed_text == exported_text
    assert json.loads(committed_text) == json.loads(exported_text)
