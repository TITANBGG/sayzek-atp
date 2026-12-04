"""Component-aware 50/10/40 split and cross-split leakage audit for TR-CacheBench (Faz 2.7 / T03).

Pairs sharing a `template_id` or `source_group_id` (transitively) form one component and never
straddle splits. Independent test negatives (`independent: true`, Hard Gate 6) and every pair in
their component go to `test`. The audit reports ids, splits, sides and similarities only: pair
text never enters the report, so independent negatives stay blind to whoever reads it.
"""

import hashlib
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sayzek.sim.splits import (
    AuditMode,
    SplitManifest,
    SplitRatios,
    _char_ngram_tfidf_vectors,
    _cosine_dense,
    _l2_normalize,
    _normalize_for_dedup,
    _UnionFind,
    find_sparse_cosine_pairs,
)

CacheSplitName = Literal["dev", "val", "test"]
PairSide = Literal["a", "b"]
CACHE_SPLIT_NAMES: tuple[CacheSplitName, ...] = ("dev", "val", "test")
_CACHE_SPLIT_PAIRS: tuple[tuple[CacheSplitName, CacheSplitName], ...] = (
    ("dev", "val"),
    ("dev", "test"),
    ("val", "test"),
)


class CachePair(BaseModel):
    """One TR-CacheBench pair (mirrors `data/schema/cache_pair.schema.json`)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pair_id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    label: Literal["positive", "hard_negative"]
    query_a: str = Field(min_length=1)
    query_b: str = Field(min_length=1)
    template_id: str = Field(min_length=1)
    source_group_id: str = Field(min_length=1)
    author: str | None = None
    provenance: Literal["insan_yazimi", "llm_taslak"] | None = None
    independent: bool = False


def load_cache_pairs(path: Path) -> list[CachePair]:
    """Load `CachePair` records from a JSONL file; blank lines are skipped."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [CachePair.model_validate_json(line) for line in lines if line.strip()]


class CacheSplitDataset(BaseModel):
    """CacheBench pairs partitioned into dev, val and test."""

    dev: list[CachePair] = Field(default_factory=list)
    val: list[CachePair] = Field(default_factory=list)
    test: list[CachePair] = Field(default_factory=list)

    def by_name(self) -> dict[CacheSplitName, list[CachePair]]:
        """Return splits keyed by split name."""
        return {"dev": self.dev, "val": self.val, "test": self.test}


def _components(pairs: Sequence[CachePair]) -> list[list[CachePair]]:
    """Group pairs into `template_id`/`source_group_id` components, deterministic by `pair_id`."""
    ordered = sorted(pairs, key=lambda p: p.pair_id)
    uf = _UnionFind(len(ordered))
    first_seen: dict[tuple[str, str], int] = {}
    for idx, pair in enumerate(ordered):
        for key in (("t", pair.template_id), ("g", pair.source_group_id)):
            if key in first_seen:
                uf.union(idx, first_seen[key])
            else:
                first_seen[key] = idx
    groups: dict[int, list[CachePair]] = defaultdict(list)
    for idx, pair in enumerate(ordered):
        groups[uf.find(idx)].append(pair)
    return sorted(groups.values(), key=lambda comp: comp[0].pair_id)


def _dominant_category(component: Sequence[CachePair]) -> str:
    counts = Counter(p.category for p in component)
    return min(counts, key=lambda cat: (-counts[cat], cat))


def split_cache_pairs(
    pairs: Sequence[CachePair],
    *,
    ratios: SplitRatios | None = None,
    seed: int = 42,
) -> CacheSplitDataset:
    """Split pairs into dev/val/test (default 50/10/40) without breaking components.

    Components holding an independent pair are placed in `test` first; the remaining components
    are assigned per dominant category, largest first, to the split furthest below its target.
    """
    if not pairs:
        return CacheSplitDataset()
    ratio_values = (ratios or SplitRatios()).as_dict()
    ratio_map: dict[CacheSplitName, float] = {
        "dev": ratio_values["train"],
        "val": ratio_values["val"],
        "test": ratio_values["test"],
    }

    by_category: dict[str, list[list[CachePair]]] = defaultdict(list)
    for comp in _components(pairs):
        by_category[_dominant_category(comp)].append(comp)

    rng = random.Random(seed)
    assigned: dict[CacheSplitName, list[CachePair]] = {"dev": [], "val": [], "test": []}
    for category in sorted(by_category):
        comps = by_category[category]
        total = sum(len(c) for c in comps)
        targets = {s: total * ratio_map[s] for s in CACHE_SPLIT_NAMES}
        current: dict[CacheSplitName, int] = {"dev": 0, "val": 0, "test": 0}

        free: list[list[CachePair]] = []
        for comp in comps:
            if any(p.independent for p in comp):
                assigned["test"].extend(comp)
                current["test"] += len(comp)
            else:
                free.append(comp)

        rng.shuffle(free)
        for _, comp in sorted(enumerate(free), key=lambda item: (-len(item[1]), item[0])):
            best = max(
                CACHE_SPLIT_NAMES,
                key=lambda s: ((targets[s] - current[s]) / targets[s], targets[s], s),
            )
            assigned[best].extend(comp)
            current[best] += len(comp)

    for name in CACHE_SPLIT_NAMES:
        assigned[name].sort(key=lambda p: p.pair_id)
    return CacheSplitDataset(dev=assigned["dev"], val=assigned["val"], test=assigned["test"])


def build_cache_split_manifest(
    splits: CacheSplitDataset, *, seed: int, dataset_sha256: str | None = None
) -> SplitManifest:
    """Hash sorted `pair_id`s per split so moving any pair between splits changes the manifest."""
    split_map = splits.by_name()
    membership = {
        str(name): hashlib.sha256(
            "\n".join(sorted(p.pair_id for p in split_map[name])).encode("utf-8")
        ).hexdigest()
        for name in CACHE_SPLIT_NAMES
    }
    return SplitManifest(
        seed=seed,
        dataset_sha256=dataset_sha256,
        counts={str(name): len(split_map[name]) for name in CACHE_SPLIT_NAMES},
        membership_sha256=membership,
    )


class CacheDuplicateMatch(BaseModel):
    """Cross-split text match between one side of two pairs (ids only, never text)."""

    split_a: CacheSplitName
    pair_id_a: str
    side_a: PairSide
    split_b: CacheSplitName
    pair_id_b: str
    side_b: PairSide
    similarity: float
    method: Literal["exact_normalized", "char_ngram_cosine", "embedding_cosine"]


class CacheLeakageAuditReport(BaseModel):
    """Structured T03 (CacheBench) leakage and split balance report."""

    passed: bool
    mode: AuditMode
    counts: dict[str, int]
    ratios: dict[str, float]
    category_counts: dict[str, dict[str, int]]
    category_component_counts: dict[str, int]
    category_max_component_share: dict[str, float]
    template_id_overlaps: dict[str, list[str]]
    source_group_id_overlaps: dict[str, list[str]]
    independent_outside_test: list[str]
    exact_duplicates: list[CacheDuplicateMatch]
    near_duplicates: list[CacheDuplicateMatch]
    embedding_near_duplicates: list[CacheDuplicateMatch]
    char_ngram_threshold: float
    embedding_threshold: float | None = None
    balance_violations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


_Entry = tuple[CacheSplitName, CachePair, PairSide, str]


def _match(
    entries: Sequence[_Entry],
    idx_a: int,
    idx_b: int,
    similarity: float,
    method: Literal["exact_normalized", "char_ngram_cosine", "embedding_cosine"],
) -> CacheDuplicateMatch:
    s_a, p_a, side_a, _ = entries[idx_a]
    s_b, p_b, side_b, _ = entries[idx_b]
    return CacheDuplicateMatch(
        split_a=s_a,
        pair_id_a=p_a.pair_id,
        side_a=side_a,
        split_b=s_b,
        pair_id_b=p_b.pair_id,
        side_b=side_b,
        similarity=similarity,
        method=method,
    )


def _overlaps(
    split_map: dict[CacheSplitName, list[CachePair]],
    field: Literal["template_id", "source_group_id"],
) -> dict[str, list[str]]:
    sets = {s: {getattr(p, field) for p in split_map[s]} for s in CACHE_SPLIT_NAMES}
    out: dict[str, list[str]] = {}
    for s_a, s_b in _CACHE_SPLIT_PAIRS:
        inter = sorted(sets[s_a] & sets[s_b])
        if inter:
            out[f"{s_a}__{s_b}"] = inter
    return out


def _structural_issues(
    counts: dict[str, int], target: SplitRatios, max_ratio_deviation: float
) -> list[str]:
    total = sum(counts.values())
    values = target.as_dict()
    expected = {"dev": values["train"], "val": values["val"], "test": values["test"]}
    issues: list[str] = []
    for name in CACHE_SPLIT_NAMES:
        actual = counts[name] / total if total else 0.0
        if counts[name] == 0:
            issues.append(f"Split `{name}` is empty.")
        elif abs(actual - expected[name]) > max_ratio_deviation + 1e-12:
            issues.append(
                f"Split `{name}` ratio {100.0 * actual:.1f}% deviates by "
                f"{100.0 * abs(actual - expected[name]):.1f} pp from target "
                f"{100.0 * expected[name]:.1f}% (> ±{100.0 * max_ratio_deviation:.1f} pp)."
            )
    return issues


def audit_cache_splits(
    splits: CacheSplitDataset,
    *,
    mode: AuditMode = "strict",
    target_ratios: SplitRatios | None = None,
    max_ratio_deviation: float = 0.03,
    char_ngram_threshold: float = 0.85,
    embed_fn: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None = None,
    embedding_threshold: float = 0.90,
) -> CacheLeakageAuditReport:
    """Audit CacheBench splits for id overlap, cross-split text duplicates and balance.

    Both sides of every pair are compared against every text in the other splits. Ratio and
    empty-split issues fail in `strict` mode and only warn in `pilot`; leakage and independent
    negatives outside `test` fail in both modes.
    """
    split_map = splits.by_name()
    counts = {str(s): len(split_map[s]) for s in CACHE_SPLIT_NAMES}
    total = sum(counts.values())
    ratios = {str(s): round(counts[s] / total, 4) if total else 0.0 for s in CACHE_SPLIT_NAMES}
    category_counts = {
        str(s): dict(sorted(Counter(p.category for p in split_map[s]).items()))
        for s in CACHE_SPLIT_NAMES
    }

    entries: list[_Entry] = []
    for name in CACHE_SPLIT_NAMES:
        for pair in split_map[name]:
            entries.append((name, pair, "a", _normalize_for_dedup(pair.query_a)))
            entries.append((name, pair, "b", _normalize_for_dedup(pair.query_b)))

    exact: list[CacheDuplicateMatch] = []
    exact_keys: set[tuple[int, int]] = set()
    by_text: dict[str, list[int]] = defaultdict(list)
    for idx, entry in enumerate(entries):
        by_text[entry[3]].append(idx)
    for indices in by_text.values():
        for pos, idx_a in enumerate(indices):
            for idx_b in indices[pos + 1 :]:
                if entries[idx_a][0] != entries[idx_b][0]:
                    exact_keys.add((idx_a, idx_b))
                    exact.append(_match(entries, idx_a, idx_b, 1.0, "exact_normalized"))

    near = [
        _match(entries, idx_a, idx_b, sim, "char_ngram_cosine")
        for idx_a, idx_b, sim in find_sparse_cosine_pairs(
            _char_ngram_tfidf_vectors([e[3] for e in entries]),
            group_keys=[e[0] for e in entries],
            threshold=char_ngram_threshold,
            skip_pairs=exact_keys,
        )
    ]

    embedded: list[CacheDuplicateMatch] = []
    used_embedding_threshold: float | None = None
    if embed_fn is not None and entries:
        used_embedding_threshold = embedding_threshold
        raw = embed_fn([e[1].query_a if e[2] == "a" else e[1].query_b for e in entries])
        if len(raw) != len(entries):
            msg = f"embed_fn returned {len(raw)} vectors for {len(entries)} texts"
            raise ValueError(msg)
        vecs = [_l2_normalize(v) for v in raw]
        for idx_a in range(len(entries)):
            for idx_b in range(idx_a + 1, len(entries)):
                if entries[idx_a][0] == entries[idx_b][0]:
                    continue
                sim = _cosine_dense(vecs[idx_a], vecs[idx_b])
                if sim >= embedding_threshold:
                    embedded.append(
                        _match(entries, idx_a, idx_b, round(sim, 4), "embedding_cosine")
                    )

    comp_by_category: dict[str, list[int]] = defaultdict(list)
    for comp in _components([p for name in CACHE_SPLIT_NAMES for p in split_map[name]]):
        comp_by_category[_dominant_category(comp)].append(len(comp))
    component_counts = {cat: len(sizes) for cat, sizes in sorted(comp_by_category.items())}
    max_share = {
        cat: round(max(sizes) / sum(sizes), 4) for cat, sizes in sorted(comp_by_category.items())
    }

    independent_outside = sorted(
        p.pair_id for name in ("dev", "val") for p in split_map[name] if p.independent
    )
    template_overlaps = _overlaps(split_map, "template_id")
    group_overlaps = _overlaps(split_map, "source_group_id")
    issues = _structural_issues(counts, target_ratios or SplitRatios(), max_ratio_deviation)
    violations = issues if mode == "strict" else []
    warnings = issues if mode == "pilot" else []

    passed = not (
        template_overlaps
        or group_overlaps
        or independent_outside
        or exact
        or near
        or embedded
        or violations
    )
    return CacheLeakageAuditReport(
        passed=passed,
        mode=mode,
        counts=counts,
        ratios=ratios,
        category_counts=category_counts,
        category_component_counts=component_counts,
        category_max_component_share=max_share,
        template_id_overlaps=template_overlaps,
        source_group_id_overlaps=group_overlaps,
        independent_outside_test=independent_outside,
        exact_duplicates=exact,
        near_duplicates=near,
        embedding_near_duplicates=embedded,
        char_ngram_threshold=char_ngram_threshold,
        embedding_threshold=used_embedding_threshold,
        balance_violations=violations,
        warnings=warnings,
    )


def render_cache_audit_markdown(report: CacheLeakageAuditReport) -> str:
    """Render a Turkish Markdown summary of the CacheBench T03 audit (ids and counts only)."""
    status = "GEÇTİ (0 sızıntı)" if report.passed else "KALDI"
    ratio_str = " / ".join(f"%{100.0 * report.ratios.get(s, 0.0):.1f}" for s in CACHE_SPLIT_NAMES)
    lines = [
        "# T03 (CacheBench) · Bölünme Bütünlüğü ve Veri Sızıntısı Denetim Raporu",
        "",
        f"- **Durum:** `{status}`",
        f"- **Denetim modu:** `{report.mode}`",
        f"- **Gerçekleşen oran (dev/val/test):** `{ratio_str}` (hedef `%50.0 / %10.0 / %40.0`)",
        f"- **Karakter n-gram eşiği:** `{report.char_ngram_threshold:.2f}`",
        "- Rapor çift metni içermez; yalnızca kimlik, bölüm ve taraf (`a`/`b`) yazılır.",
        "",
        "## Bölünme Dağılımı",
        "",
        "| Bölüm | Çift | Oran | Kategori Dağılımı |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for s in CACHE_SPLIT_NAMES:
        cats = ", ".join(f"{c}={n}" for c, n in report.category_counts.get(s, {}).items())
        lines.append(
            f"| `{s}` | {report.counts.get(s, 0)} | "
            f"%{100.0 * report.ratios.get(s, 0.0):.1f} | {cats or '-'} |"
        )
    if report.category_component_counts:
        lines += [
            "",
            "## Kategori Bileşenleri (yalnızca raporlanır)",
            "",
            "| Kategori | Bağımsız Bileşen | En Büyük Bileşen Payı |",
            "| :--- | ---: | ---: |",
        ]
        for cat, n in report.category_component_counts.items():
            share = 100.0 * report.category_max_component_share.get(cat, 0.0)
            lines.append(f"| `{cat}` | {n} | %{share:.1f} |")

    n_tpl = sum(len(v) for v in report.template_id_overlaps.values())
    n_grp = sum(len(v) for v in report.source_group_id_overlaps.values())
    lines += [
        "",
        "## Sızıntı Kontrolleri",
        "",
        f"- `template_id` kesişimi: **{n_tpl}**",
        f"- `source_group_id` kesişimi: **{n_grp}**",
        f"- Bağımsız negatif test dışında: **{len(report.independent_outside_test)}**",
        f"- Normalize birebir kopya: **{len(report.exact_duplicates)}**",
        f"- Yakın kopya (char 3–5 gram TF-IDF): **{len(report.near_duplicates)}**",
        (
            "- Embedding yakın kopya: **koşulmadı**"
            if report.embedding_threshold is None
            else f"- Embedding yakın kopya (eşik `{report.embedding_threshold:.2f}`): "
            f"**{len(report.embedding_near_duplicates)}**"
        ),
    ]
    findings = report.exact_duplicates + report.near_duplicates + report.embedding_near_duplicates
    if findings:
        lines += [
            "",
            "## Kopya Bulguları",
            "",
            "| Yöntem | A | B | Benzerlik |",
            "| :--- | :--- | :--- | ---: |",
        ]
        for m in findings:
            lines.append(
                f"| `{m.method}` | `{m.split_a}:{m.pair_id_a}:{m.side_a}` | "
                f"`{m.split_b}:{m.pair_id_b}:{m.side_b}` | {m.similarity:.4f} |"
            )
    if report.independent_outside_test:
        lines += ["", "## Test Dışındaki Bağımsız Negatifler", ""]
        lines.extend(f"- `{pid}`" for pid in report.independent_outside_test)
    if report.balance_violations:
        lines += ["", "## Yapısal ve Oran İhlalleri", ""]
        lines.extend(f"- {v}" for v in report.balance_violations)
    if report.warnings:
        lines += ["", "## Uyarılar", ""]
        lines.extend(f"- {w}" for w in report.warnings)
    return "\n".join(lines) + "\n"
