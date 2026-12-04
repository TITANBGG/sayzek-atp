"""T05 experiment run manifest schema, builders, and JSON Schema export."""

import hashlib
import json
import logging
import os
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

MANIFEST_SCHEMA_VERSION = "1.0"

logger = logging.getLogger(__name__)


class ModelEntry(BaseModel):
    """Registered model tier metadata captured per experiment run."""

    tier: str
    name: str
    revision: str
    quantization: str
    server: str
    price_per_1m_in_usd: float = Field(default=0.0, ge=0.0)
    price_per_1m_out_usd: float = Field(default=0.0, ge=0.0)
    currency: str = "CR"


class HardwareInfo(BaseModel):
    """Host hardware snapshot; unmeasured GPU fields remain TODO(ölçülecek)."""

    gpu: str = "TODO(ölçülecek)"
    driver: str = "TODO(ölçülecek)"
    vram: str = "TODO(ölçülecek)"
    cpu: str = Field(
        default_factory=lambda: platform.processor() or platform.machine() or "unknown"
    )


class CostSummary(BaseModel):
    """Aggregate token and GPU-second cost summary for a run (ADR-005)."""

    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    usd: float = Field(default=0.0, ge=0.0)
    gpu_seconds_isolated: float | None = Field(default=None, ge=0.0)
    gpu_seconds_amortized: float | None = Field(default=None, ge=0.0)


class RunManifest(BaseModel):
    """T05 run manifest linking code, config, data, models, hardware, and outputs."""

    schema_version: str = MANIFEST_SCHEMA_VERSION
    run_id: str
    created_at: datetime
    git_commit: str
    git_dirty: bool
    config_path: str
    config_sha256: str
    models_yaml_sha256: str | None = None
    data_version: str
    data_sha256: str
    key_version: Literal["v0", "v1"] = "v0"
    store_path: str | None = None
    models: list[ModelEntry]
    prompt_version: str
    scorer_version: str
    seed: int
    hardware: HardwareInfo = Field(default_factory=HardwareInfo)
    server_settings: dict[str, Any] = Field(default_factory=dict)
    cost: CostSummary = Field(default_factory=CostSummary)
    outputs: list[str] = Field(default_factory=list)


def sha256_file(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file using chunked reads."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def get_git_state(repo_dir: Path | None = None) -> tuple[str, bool]:
    """Return `(commit_sha, is_dirty)` for the git repository, or `('unknown', True)`."""
    cwd = str(repo_dir) if repo_dir is not None else None
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ("unknown", True)
    return (commit or "unknown", bool(status))


def detect_hardware_info() -> HardwareInfo:
    """Return host CPU info while leaving GPU/driver/VRAM unfabricated unless configured."""
    cpu_desc = platform.processor() or platform.machine() or f"cpu-{os.cpu_count() or 1}"
    return HardwareInfo(cpu=cpu_desc)


def build_run_id(created_at: datetime, config_sha256: str) -> str:
    """Format a deterministic run directory identifier `<YYYYMMDD-HHMMSS>-<hash8>`."""
    ts_utc = created_at.astimezone(UTC)
    return f"{ts_utc.strftime('%Y%m%d-%H%M%S')}-{config_sha256[:8]}"


def create_manifest(
    *,
    config_path: Path,
    data_version: str,
    data_path: Path,
    models: list[ModelEntry],
    prompt_version: str,
    scorer_version: str,
    seed: int,
    server_settings: dict[str, Any] | None = None,
    cost: CostSummary | None = None,
    outputs: list[str] | None = None,
    hardware: HardwareInfo | None = None,
    git_commit: str | None = None,
    git_dirty: bool | None = None,
    created_at: datetime | None = None,
    models_yaml_sha256: str | None = None,
    key_version: Literal["v0", "v1"] = "v0",
    store_path: str | None = None,
) -> RunManifest:
    """Create a validated T05 RunManifest and warn if the working tree is dirty."""
    resolved_ts = created_at or datetime.now(UTC)
    config_sha256 = sha256_file(config_path)
    data_sha256 = sha256_file(data_path)

    if git_commit is None or git_dirty is None:
        detected_commit, detected_dirty = get_git_state()
        resolved_commit = detected_commit if git_commit is None else git_commit
        resolved_dirty = detected_dirty if git_dirty is None else git_dirty
    else:
        resolved_commit = git_commit
        resolved_dirty = git_dirty

    if resolved_dirty:
        logger.warning(
            "Experiment manifest created with dirty git working tree (commit=%s).",
            resolved_commit,
        )

    return RunManifest(
        run_id=build_run_id(resolved_ts, config_sha256),
        created_at=resolved_ts,
        git_commit=resolved_commit,
        git_dirty=resolved_dirty,
        config_path=config_path.as_posix(),
        config_sha256=config_sha256,
        models_yaml_sha256=models_yaml_sha256,
        data_version=data_version,
        data_sha256=data_sha256,
        key_version=key_version,
        store_path=store_path,
        models=models,
        prompt_version=prompt_version,
        scorer_version=scorer_version,
        seed=seed,
        hardware=hardware or detect_hardware_info(),
        server_settings=server_settings or {},
        cost=cost or CostSummary(),
        outputs=outputs or [],
    )


def write_manifest(manifest: RunManifest, path: Path) -> Path:
    """Write a RunManifest as formatted UTF-8 JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def export_manifest_json_schema(path: Path) -> Path:
    """Export the T05 RunManifest JSON Schema to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    schema = RunManifest.model_json_schema()
    path.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
