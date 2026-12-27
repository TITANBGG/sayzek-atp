"""Build the TR-RouteBench train/validation release package (items + oracle model outputs).

The package is written to a new directory (never overwritten) and contains:
`items/{train,validation}.jsonl`, `outputs/{train,validation}.jsonl`, a Hugging Face
dataset card (`README.md`), `LICENSE`, `release_manifest.json`, and `SHA256SUMS`.
The frozen test split is never read into the package (Hard Gate 7).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from sayzek.config import load_yaml_config
from sayzek.gateway.app import load_runtime_config
from sayzek.manifest import sha256_file
from sayzek.sim.b0_b1 import (
    RouteItem,
    load_route_items,
    load_sampling_config,
    load_tier_pricing,
    parse_key_version,
    resolve_output_key,
)
from sayzek.sim.oracle_pipeline import (
    DEFAULT_SPLIT_MANIFEST,
    DEFAULT_SPLIT_SEED,
    DEFAULT_SPLIT_SOURCE,
    load_route_items_non_test,
    verify_non_test_split_membership,
)
from sayzek.sim.splits import split_route_items
from sayzek.store import DEFAULT_V1_STORE_DIR, ImmutableParquetStore, OutputRecord

logger = logging.getLogger(__name__)

RELEASE_SCHEMA_VERSION = 1
SPLIT_NAMES: tuple[str, ...] = ("train", "validation")
# Nested item fields are serialized to JSON strings so every row shares one flat schema
# (Arrow/`datasets` cannot infer a stable struct type for heterogeneous tool schemas).
NESTED_ITEM_FIELDS: tuple[str, ...] = (
    "sampling_params",
    "rubric",
    "agent_spec",
    "accepted_answers",
)
OUTPUT_FIELDS: tuple[str, ...] = (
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
    "cached_tokens_in",
    "latency_ms",
    "upstream_fingerprint",
    "sampling_params_json",
    "content_hash",
    "created_at",
)
# Release labels name the dataset version (e.g. `draft4`) and become part of a directory name.
RELEASE_LABEL_RE = re.compile(r"[a-z0-9][a-z0-9.-]*")
RELEASE_DIR = Path("runs/release")
DEFAULT_LICENSE = Path("data/LICENSE")


class ReleaseManifest(BaseModel):
    """Provenance record written to `release_manifest.json`."""

    release_schema_version: int = RELEASE_SCHEMA_VERSION
    release_label: str
    created_at: str
    git_commit: str | None
    git_dirty: bool | None = None
    config_path: str
    source_sha256: dict[str, str]
    counts: dict[str, Any]
    revisions: dict[str, str]
    fingerprints: dict[str, dict[str, int]]
    excluded: dict[str, Any]
    files: dict[str, str] = Field(default_factory=dict)


def validate_release_label(label: str) -> str:
    """Return `label` if it is a safe lowercase dataset version label, else raise `ValueError`."""
    if not RELEASE_LABEL_RE.fullmatch(label):
        msg = f"Invalid release label {label!r}: use lowercase letters, digits, '.' or '-'"
        raise ValueError(msg)
    return label


def default_out_dir(release_label: str) -> Path:
    """Return the default release directory for `release_label`."""
    return RELEASE_DIR / f"tr-routebench-v1-{validate_release_label(release_label)}-trainval"


def flatten_item(item: RouteItem, split: str) -> dict[str, Any]:
    """Return a flat, schema-stable row for `item` with nested fields as JSON strings."""
    raw = item.model_dump(mode="json")
    row: dict[str, Any] = {"split": split}
    for key, value in raw.items():
        if key in NESTED_ITEM_FIELDS:
            row[f"{key}_json"] = (
                None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True)
            )
        elif isinstance(value, dict | list):
            msg = f"Unexpected nested item field {key!r}; add it to NESTED_ITEM_FIELDS"
            raise ValueError(msg)
        else:
            row[key] = value
    return row


def output_row(record: OutputRecord, split: str) -> dict[str, Any]:
    """Return the whitelisted public fields of a store record (no logprobs)."""
    raw = record.model_dump(mode="json")
    raw["split"] = split
    return {field: raw.get(field) for field in OUTPUT_FIELDS}


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def _git_state() -> tuple[str | None, bool | None]:
    """Return `(HEAD commit, working tree dirty)`; `None` values when git is unavailable."""
    commit = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain")
    return (commit or None, None if status is None else bool(status))


def _sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render_dataset_card(manifest: ReleaseManifest) -> str:
    """Render the Hugging Face dataset card (YAML front matter + English body + Turkish summary)."""
    items = manifest.counts["items"]
    outputs = manifest.counts["outputs"]
    packages = manifest.counts["packages"]
    n_items = sum(items.values())
    n_outputs = manifest.counts["outputs_total"]
    tier_rows = "\n".join(
        f"| `{tier}` | `{rev}` |" for tier, rev in sorted(manifest.revisions.items())
    )
    pkg_rows = "\n".join(
        f"| `{pkg}` | {cnt['train']} | {cnt['validation']} |"
        for pkg, cnt in sorted(packages.items())
    )
    excluded_test = manifest.excluded["test_split_items"]
    finish = manifest.counts["finish_reason"]
    empty = manifest.counts["empty_response_text"]
    finish_rows = "\n".join(
        f"| `{tier}` | {reason} | {count} |"
        for tier in sorted(finish)
        for reason, count in sorted(finish[tier].items())
    )
    empty_line = ", ".join(f"`{tier}` {count}" for tier, count in sorted(empty.items()))
    label = manifest.release_label
    return f"""---
license: cc-by-4.0
language:
- tr
pretty_name: TR-RouteBench v1 ({label}) - train/validation
size_categories:
- 10K<n<100K
task_categories:
- question-answering
- text-classification
- text-generation
tags:
- llm-routing
- turkish
- benchmark
- synthetic
configs:
- config_name: items
  data_files:
  - split: train
    path: items/train.jsonl
  - split: validation
    path: items/validation.jsonl
- config_name: outputs
  data_files:
  - split: train
    path: outputs/train.jsonl
  - split: validation
    path: outputs/validation.jsonl
---

# TR-RouteBench v1 ({label}): train/validation

Turkish benchmark items for difficulty-based LLM routing, together with the raw outputs of
three model tiers that were used to build oracle routing labels. Part of the open-source
SAYZEK-ATP research prototype.

> **Status: draft (preview release).** Gold answers have not yet been human-verified
> (the planned `kappa >= 0.80` blind check is pending), and the rubric used to score
> `comparison` items is still being calibrated. Per-output scores and oracle routing labels
> are **not** included in this release. Expect corrections in later versions.

## Contents

| Config | Split | Rows |
| :--- | :--- | ---: |
| `items` | train | {items["train"]} |
| `items` | validation | {items["validation"]} |
| `outputs` | train | {outputs["train"]} |
| `outputs` | validation | {outputs["validation"]} |

- **Items:** {n_items} prompts with gold answers across five packages.
- **Outputs:** {n_outputs} model responses (every item x 3 tiers x 3 repeats).
- **Test split:** the {excluded_test} test split items are **withheld** to keep the
  benchmark uncontaminated; they are not part of this release.

### Packages

| Package | Train | Validation |
| :--- | ---: | ---: |
{pkg_rows}

### Model tiers (outputs)

| Tier | Model revision |
| :--- | :--- |
{tier_rows}

## Fields

**`items`:** `item_id`, `split`, `package`, `prompt`, `gold_answer`, `scorer_type`,
`template_id`, `source_group_id`, `difficulty`, `repeat_idx`, `generator_model`,
`review_status`, plus `sampling_params_json`, `rubric_json` and `agent_spec_json`.
The last three are JSON-encoded strings (or null) so that every row has the same schema;
decode them with `json.loads`.

**`outputs`:** `item_id`, `split`, `tier`, `model_name`, `model_revision`, `repeat_idx`,
`response_text`, `tool_calls_json`, `finish_reason`, `tokens_in`, `tokens_out`,
`cached_tokens_in`, `latency_ms`, `upstream_fingerprint`, `sampling_params_json`,
`content_hash`, `created_at`. Token log-probabilities are not included.

## How the data was made

- All people, organisations, places and records in the prompts are **fictional and
  synthetic**; there is no real user data.
- Item drafts were generated by a model from a different family than the evaluated tiers
  (`generator_model` field). Numeric gold answers are computed deterministically in code;
  extraction answers are verified to appear verbatim in the source text.
- Train/validation/test are split by `template_id` and `source_group_id` so that templates
  and source groups never cross splits.
- Outputs were collected through an OpenAI-compatible gateway with fixed sampling settings;
  the `large` tier ran with thinking enabled and `max_tokens = 4096`.

## Known limitations

- Gold answers are model-drafted and only automatically validated; human verification is
  pending (`review_status = draft` on every item).
- Some responses hit the token limit (`finish_reason = length`). Outputs with neither text
  nor tool calls: {empty_line}. These are kept as collected and are not filtered out.

| Tier | finish_reason | Outputs |
| :--- | :--- | ---: |
{finish_rows}

- Outputs from one model revision can carry more than one `upstream_fingerprint` when the
  provider's serving backend changed during collection; see `release_manifest.json`.

## Provenance

`release_manifest.json` records the git commit, source file SHA-256 hashes, counts, model
revisions and upstream fingerprints. `SHA256SUMS` lists the hash of every file in the release.

## License

Data: [CC BY 4.0](LICENSE). Code (SAYZEK-ATP): Apache-2.0.

## Citation

TODO: citation entry to be added with the first non-draft release.

## Türkçe özet

TR-RouteBench v1 taslak sürümünün eğitim ve doğrulama bölümleri ile üç model katmanının
ham çıktıları. Test bölümü sızıntıyı önlemek için yayımlanmaz. Altın cevapların insan
doğrulaması henüz tamamlanmadığı için bu sürüm **taslaktır**.
"""


def build_release(
    config_path: Path,
    out_dir: Path,
    *,
    release_label: str,
    split_source: Path = DEFAULT_SPLIT_SOURCE,
    split_manifest: Path = DEFAULT_SPLIT_MANIFEST,
    split_seed: int = DEFAULT_SPLIT_SEED,
    store_dir: Path | None = None,
    license_path: Path = DEFAULT_LICENSE,
    git_commit: str | None = None,
) -> ReleaseManifest:
    """Assemble and write the train/validation release package into a new `out_dir`."""
    validate_release_label(release_label)
    if out_dir.exists() and any(out_dir.iterdir()):
        msg = f"Release directory already exists and is not empty: {out_dir}"
        raise FileExistsError(msg)

    cfg = load_yaml_config(config_path)
    data_path = Path(str(cfg["data_path"]))
    models_path = Path(str(cfg["models_config"]))
    store_root = (
        store_dir
        if store_dir is not None
        else Path(str(cfg.get("output_store_dir", DEFAULT_V1_STORE_DIR)))
    )
    key_version = parse_key_version(cfg.get("key_version", "v1"))
    seed = int(cfg.get("seed", 42))
    sampling_params, tier_sampling_params = load_sampling_config(cfg, config_path)
    raw_collect = cfg.get("collect")
    collect_cfg = raw_collect if isinstance(raw_collect, Mapping) else {}
    repeats = int(collect_cfg.get("repeats", 3))
    request_logprobs = bool(collect_cfg.get("request_logprobs", True))
    top_logprobs = int(collect_cfg.get("top_logprobs", 5))

    # Hard Gate 7: path/field check, then canonical split recomputation + manifest hashes.
    items, _ = load_route_items_non_test(data_path)
    split_mf = verify_non_test_split_membership(
        items, split_source=split_source, split_manifest=split_manifest, split_seed=split_seed
    )
    splits = split_route_items(load_route_items(split_source), seed=split_seed)
    split_of = {it.item_id: "train" for it in splits.train} | {
        it.item_id: "validation" for it in splits.val
    }

    tiers = load_tier_pricing(models_path)
    default_body = load_runtime_config(
        gateway_yaml=Path("no-gateway.yaml"), models_yaml=models_path
    ).default_body
    store = ImmutableParquetStore(store_root)

    item_rows: dict[str, list[dict[str, Any]]] = {name: [] for name in SPLIT_NAMES}
    output_rows: dict[str, list[dict[str, Any]]] = {name: [] for name in SPLIT_NAMES}
    packages: dict[str, Counter[str]] = {}
    fingerprints: dict[str, Counter[str]] = {name: Counter() for name in tiers}
    finish_reasons: dict[str, Counter[str]] = {name: Counter() for name in tiers}
    empty_text: Counter[str] = Counter({name: 0 for name in tiers})
    missing: list[str] = []
    for item in items:
        split = split_of[item.item_id]
        item_rows[split].append(flatten_item(item, split))
        packages.setdefault(item.package, Counter())[split] += 1
        for tier_name, tier in tiers.items():
            for rep in range(repeats):
                key = resolve_output_key(
                    key_version=key_version,
                    item=item,
                    tier=tier,
                    model_revision=tier.revision,
                    sampling_params=sampling_params,
                    repeat_idx=rep,
                    tier_sampling_params=tier_sampling_params.get(tier_name),
                    default_body=default_body,
                    base_seed=seed,
                    request_logprobs=request_logprobs,
                    top_logprobs=top_logprobs,
                )
                record = store.get(key)
                if record is None:
                    missing.append(f"{item.item_id}/{tier_name}/r{rep}")
                    continue
                output_rows[split].append(output_row(record, split))
                fingerprints[tier_name][record.upstream_fingerprint or "unknown"] += 1
                finish_reasons[tier_name][record.finish_reason or "unknown"] += 1
                if not record.response_text and not record.tool_calls_json:
                    empty_text[tier_name] += 1
    if missing:
        preview = ", ".join(missing[:10])
        msg = f"Release incomplete: missing {len(missing)} store record(s) ([{preview}])"
        raise ValueError(msg)

    git_dirty: bool | None = None
    if git_commit is None:
        git_commit, git_dirty = _git_state()
    manifest = ReleaseManifest(
        release_label=release_label,
        created_at=datetime.now(UTC).isoformat(),
        git_commit=git_commit,
        git_dirty=git_dirty,
        config_path=config_path.as_posix(),
        source_sha256={
            "data": sha256_file(data_path),
            "split_source": sha256_file(split_source),
            "split_manifest": sha256_file(split_manifest),
            "config": sha256_file(config_path),
            "models_config": sha256_file(models_path),
        },
        counts={
            "items": {name: len(item_rows[name]) for name in SPLIT_NAMES},
            "outputs": {name: len(output_rows[name]) for name in SPLIT_NAMES},
            "outputs_total": sum(len(rows) for rows in output_rows.values()),
            "packages": {
                pkg: {name: cnt[name] for name in SPLIT_NAMES} for pkg, cnt in packages.items()
            },
            "tiers": sorted(tiers),
            "repeats": repeats,
            "finish_reason": {name: dict(cnt) for name, cnt in finish_reasons.items()},
            "empty_response_text": dict(empty_text),
        },
        revisions={name: tier.revision for name, tier in tiers.items()},
        fingerprints={name: dict(cnt) for name, cnt in fingerprints.items()},
        excluded={
            "test_split_items": split_mf.counts.get("test", 0),
            "output_fields": ["logprobs_json", "gpu_seconds_isolated", "gpu_seconds_amortized"],
        },
    )

    # Build in a sibling temp dir, then move into place so a failure leaves nothing behind.
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".release-", dir=out_dir.parent))
    try:
        for name in SPLIT_NAMES:
            _write_jsonl(staging / "items" / f"{name}.jsonl", item_rows[name])
            _write_jsonl(staging / "outputs" / f"{name}.jsonl", output_rows[name])
        shutil.copyfile(license_path, staging / "LICENSE")
        (staging / "README.md").write_text(
            render_dataset_card(manifest), encoding="utf-8", newline="\n"
        )
        payload_files = sorted(p for p in staging.rglob("*") if p.is_file())
        manifest.files = {
            p.relative_to(staging).as_posix(): _sha256_bytes(p) for p in payload_files
        }
        (staging / "release_manifest.json").write_text(
            manifest.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        sums = sorted(p for p in staging.rglob("*") if p.is_file())
        (staging / "SHA256SUMS").write_text(
            "".join(f"{_sha256_bytes(p)}  {p.relative_to(staging).as_posix()}\n" for p in sums),
            encoding="utf-8",
            newline="\n",
        )
        if out_dir.exists():
            out_dir.rmdir()
        staging.rename(out_dir)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return manifest


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for the release builder."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Experiment YAML config path.")
    parser.add_argument(
        "--release-label",
        required=True,
        help="Dataset version label used in the card and default out dir, e.g. draft4.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="New output dir (default: runs/release/tr-routebench-v1-<label>-trainval).",
    )
    parser.add_argument("--store-dir", type=Path, default=None, help="Read-only store override.")
    parser.add_argument("--license", type=Path, default=DEFAULT_LICENSE, help="Data license file.")
    parser.add_argument("--split-source", type=Path, default=DEFAULT_SPLIT_SOURCE)
    parser.add_argument("--split-manifest", type=Path, default=DEFAULT_SPLIT_MANIFEST)
    parser.add_argument("--split-seed", type=int, default=DEFAULT_SPLIT_SEED)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `build_release`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    try:
        out_dir = args.out_dir if args.out_dir is not None else default_out_dir(args.release_label)
        manifest = build_release(
            args.config,
            out_dir,
            release_label=args.release_label,
            split_source=args.split_source,
            split_manifest=args.split_manifest,
            split_seed=args.split_seed,
            store_dir=args.store_dir,
            license_path=args.license,
        )
    except (FileExistsError, FileNotFoundError, KeyError, ValueError) as exc:
        logger.error("Release build failed: %s", exc)
        return 1
    logger.info(
        "Release written to %s: items=%s outputs=%d",
        out_dir,
        manifest.counts["items"],
        manifest.counts["outputs_total"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
