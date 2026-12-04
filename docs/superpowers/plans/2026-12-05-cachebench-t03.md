# CacheBench T03 Split & Leakage Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Component-aware 50/10/40 dev/val/test splitter and cross-split leakage auditor for TR-CacheBench pairs.

**Architecture:** New `src/sayzek/sim/cache_splits.py` reusing `splits.py` helpers (union-find, char n-gram TF-IDF, sparse cosine, normalization). CLI entry via `scripts/audit_splits.py --kind cache`.

**Tech Stack:** Python 3.12, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12-05-cachebench-t03-design.md`

## Global Constraints
- Ratios `dev/val/test = 0.50/0.10/0.40`, deviation `±0.03`; char threshold `0.85`; embedding threshold `0.90`.
- Report/JSON/log never contain pair text — ids, splits, similarity, method only.
- `splits.py` public behavior and RouteBench manifest unchanged.
- English identifiers/docstrings; Turkish Markdown report; mypy strict on `sim`.

## Review Focus
- Independent pair sharing `source_group_id` with a non-independent pair → whole component in `test` (test: `test_independent_component_forced_to_test`).
- Same text appearing as `query_a` in dev and `query_b` in test → exact duplicate (test: `test_cross_side_exact_duplicate_detected`).
- Report JSON contains no `query_a`/`query_b` text (test: `test_report_contains_no_pair_text`).
- Empty input → empty splits, audit not passed in strict (empty split violation).
- Unknown extra field in JSONL → load error (schema `additionalProperties: false`).

---

### Task 1: `CachePair`, loader, splitter, manifest

**Files:** Create `src/sayzek/sim/cache_splits.py`; Test `tests/unit/test_cache_splits.py`

**Produces:**
- `class CachePair(BaseModel)` (extra=forbid): `pair_id, category, label, query_a, query_b, template_id, source_group_id, author: str|None, provenance: str|None, independent: bool = False`
- `load_cache_pairs(path: Path) -> list[CachePair]`
- `class CacheSplitDataset(BaseModel)`: `dev, val, test: list[CachePair]`, `by_name()`
- `split_cache_pairs(pairs, *, ratios: SplitRatios | None = None, seed: int = 42) -> CacheSplitDataset` — components via shared template/source; components containing any independent pair go to test first; rest assigned per dominant category greedily (same rule as `split_route_items`, train→dev).
- `build_cache_split_manifest(splits, *, seed, dataset_sha256=None) -> SplitManifest`

Tests: no template/source overlap across splits; ratios within ±0.03 for 400 synthetic pairs over 100 components; independent forced to test (incl. shared component); deterministic per seed; extra field rejected.

### Task 2: `audit_cache_splits` + Markdown

**Produces:** `audit_cache_splits(splits, *, mode="strict", target_ratios=None, max_ratio_deviation=0.03, char_ngram_threshold=0.85, embed_fn=None, embedding_threshold=0.90) -> CacheLeakageAuditReport`; `render_cache_audit_markdown(report) -> str`.
Report fields: `passed, mode, counts, ratios, category_counts, category_component_counts, category_max_component_share, template_id_overlaps, source_group_id_overlaps, independent_outside_test: list[str], exact_duplicates, near_duplicates, embedding_near_duplicates (CacheDuplicateMatch: split_a, pair_id_a, side_a, split_b, pair_id_b, side_b, similarity, method), char_ngram_threshold, embedding_threshold, balance_violations, warnings`.

Tests: clean split passes; cross-side exact dup; near dup via char n-gram; embedding dup via fake embed_fn; independent outside test fails even in pilot; ratio violation strict→fail / pilot→warning; no text in JSON/Markdown.

### Task 3: CLI `--kind cache` + docs

**Files:** Modify `scripts/audit_splits.py`; Test `tests/unit/test_audit_splits_cli_cache.py`; update `docs/phases/faz-2.md` 2.7 note, `docs/cachebench-kilavuz.md` §4 command.
Tests: `main(["--kind","cache","--split-input",f,"--out-dir",d,"--mode","pilot"])` writes `dev/val/test.jsonl`, manifest, reports; returns 0 on clean, 1 on leaked `--audit-dir`.
