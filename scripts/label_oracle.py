"""CLI for Faz 1.3 oracle labeling over the immutable v1 Parquet store."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.scoring import AgentScoringMode
from sayzek.sim.b0_b1 import (
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
)
from sayzek.sim.baselines import ScoreOverrides
from sayzek.sim.oracle_pipeline import build_oracle_labels, write_oracle_artifacts
from sayzek.store import DEFAULT_V1_STORE_DIR, ImmutableParquetStore

logger = logging.getLogger(__name__)


def _load_score_overrides(path: Path | None) -> ScoreOverrides | None:
    if path is None:
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        msg = f"Expected JSON list of score override objects in {path}"
        raise ValueError(msg)
    overrides: dict[tuple[str, str, int], float] = {}
    for entry in raw:
        if not isinstance(entry, Mapping):
            msg = f"Expected mapping element in {path}"
            raise ValueError(msg)
        key = (str(entry["item_id"]), str(entry["tier"]), int(entry["repeat_idx"]))
        overrides[key] = float(entry["score"])
    return overrides


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for Faz 1.3 oracle labeling."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Experiment YAML config path.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("runs/oracle-labels"),
        help="Destination directory for oracle_labels.jsonl and summaries.",
    )
    parser.add_argument(
        "--score-overrides",
        type=Path,
        default=None,
        help="Optional JSON list of {item_id, tier, repeat_idx, score} overrides.",
    )
    parser.add_argument(
        "--agent-scoring",
        choices=("first_step", "full_trace"),
        default="first_step",
        help="Agent (`state_match`) scoring mode: `first_step` (Phase 1 default) or `full_trace`.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Label oracle items from `output_store_dir` without modifying any store entries."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    cfg = load_yaml_config(args.config)

    data_path = Path(str(cfg["data_path"]))
    models_path = Path(str(cfg["models_config"]))
    store_dir = Path(str(cfg.get("output_store_dir", DEFAULT_V1_STORE_DIR)))
    key_version = parse_key_version(cfg.get("key_version", "v1"))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, args.config)
    raw_collect = cfg.get("collect")
    collect_cfg = raw_collect if isinstance(raw_collect, Mapping) else {}
    repeats = int(collect_cfg.get("repeats", 3))
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))

    runtime_cfg = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"),
        models_yaml=models_path,
    )
    items = load_route_items(data_path)
    tiers = load_tier_pricing(models_path)
    store = ImmutableParquetStore(store_dir)
    overrides = _load_score_overrides(args.score_overrides)

    agent_scoring = cast(AgentScoringMode, args.agent_scoring)
    labels, summary = build_oracle_labels(
        items,
        store,
        tiers,
        sampling_params=sampling_params,
        tier_sampling_params=tier_sampling_params,
        repeat_indices=tuple(range(repeats)),
        score_overrides=overrides,
        key_version=key_version,
        default_body=runtime_cfg.default_body,
        base_seed=seed,
        request_logprobs=request_logprobs,
        top_logprobs=top_logprobs,
        agent_scoring=agent_scoring,
    )
    labels_path, summary_json_path, summary_md_path = write_oracle_artifacts(
        labels, summary, args.out_dir
    )
    logger.info(
        "Oracle labeling done: total=%d labeled=%d deferred=%d overwrite_ok=%s -> %s",
        summary.total_items,
        summary.labeled_items,
        summary.deferred_items,
        summary.overwrite_protection_verified,
        args.out_dir,
    )
    _ = (labels_path, summary_json_path, summary_md_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
