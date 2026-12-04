"""Connected-component 50/10/40 group splitting and multi-layer leakage auditing (Faz 1.8 / T03)."""

import hashlib
import math
import random
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from sayzek.normalize import normalize_turkish
from sayzek.sim.b0_b1 import RouteItem

SplitName = Literal["train", "val", "test"]
AuditMode = Literal["strict", "pilot"]
SPLIT_NAMES: tuple[SplitName, ...] = ("train", "val", "test")
SPLIT_PAIRS: tuple[tuple[SplitName, SplitName], ...] = (
    ("train", "val"),
    ("train", "test"),
    ("val", "test"),
)

_WHITESPACE_RE = re.compile(r"\s+")


class SplitRatios(BaseModel):
    """Target dataset split proportions summing to 1.0 (default 50/10/40)."""

    train: float = Field(default=0.50, gt=0.0)
    val: float = Field(default=0.10, gt=0.0)
    test: float = Field(default=0.40, gt=0.0)

    @model_validator(mode="after")
    def _validate_sum(self) -> "SplitRatios":
        total = self.train + self.val + self.test
        if abs(total - 1.0) > 1e-6:
            msg = f"Split ratios must sum to 1.0, got {total:.6f}"
            raise ValueError(msg)
        return self

    def as_dict(self) -> dict[SplitName, float]:
        """Return ratios keyed by split name."""
        return {"train": self.train, "val": self.val, "test": self.test}


class SplitDataset(BaseModel):
    """Partitioned evaluation dataset across train, val, and test splits."""

    train: list[RouteItem] = Field(default_factory=list)
    val: list[RouteItem] = Field(default_factory=list)
    test: list[RouteItem] = Field(default_factory=list)

    def by_name(self) -> dict[SplitName, list[RouteItem]]:
        """Return splits keyed by split name."""
        return {"train": self.train, "val": self.val, "test": self.test}


class SplitManifest(BaseModel):
    """Order-independent fingerprint of which items landed in which split."""

    seed: int
    dataset_sha256: str | None = None
    counts: dict[str, int]
    membership_sha256: dict[str, str]


def build_split_manifest(
    splits: SplitDataset, *, seed: int, dataset_sha256: str | None = None
) -> SplitManifest:
    """Hash each split's sorted item ids so any item moving between splits changes the manifest."""
    split_map = splits.by_name()
    membership: dict[str, str] = {}
    for name in SPLIT_NAMES:
        joined = "\n".join(sorted(item.item_id for item in split_map[name]))
        membership[str(name)] = hashlib.sha256(joined.encode("utf-8")).hexdigest()
    return SplitManifest(
        seed=seed,
        dataset_sha256=dataset_sha256,
        counts={str(name): len(split_map[name]) for name in SPLIT_NAMES},
        membership_sha256=membership,
    )


class NearDuplicateMatch(BaseModel):
    """Cross-split exact or near-duplicate prompt match detected by T03 audit."""

    split_a: SplitName
    item_id_a: str
    split_b: SplitName
    item_id_b: str
    similarity: float
    method: Literal["exact_normalized", "char_ngram_cosine", "embedding_cosine"]


class LeakageAuditReport(BaseModel):
    """Structured T03 leakage and split balance report."""

    passed: bool
    mode: AuditMode = "strict"
    counts: dict[str, int]
    ratios: dict[str, float]
    package_counts: dict[str, dict[str, int]]
    package_component_counts: dict[str, int] = Field(default_factory=dict)
    package_max_component_share: dict[str, float] = Field(default_factory=dict)
    template_id_overlaps: dict[str, list[str]]
    source_group_id_overlaps: dict[str, list[str]]
    exact_duplicates: list[NearDuplicateMatch]
    near_duplicates: list[NearDuplicateMatch]
    embedding_near_duplicates: list[NearDuplicateMatch]
    char_ngram_threshold: float
    embedding_threshold: float | None = None
    balance_violations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class _UnionFind:
    """Disjoint-set structure for atomic `(template_id, source_group_id)` components."""

    def __init__(self, n: int) -> None:
        self._parent = list(range(n))
        self._rank = [0] * n

    def find(self, x: int) -> int:
        root = x
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[x] != root:
            parent = self._parent[x]
            self._parent[x] = root
            x = parent
        return root

    def union(self, a: int, b: int) -> None:
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return
        if self._rank[ra] < self._rank[rb]:
            ra, rb = rb, ra
        self._parent[rb] = ra
        if self._rank[ra] == self._rank[rb]:
            self._rank[ra] += 1


def _normalize_for_dedup(text: str) -> str:
    """Normalize Turkish text and collapse whitespace for duplicate detection."""
    return _WHITESPACE_RE.sub(" ", normalize_turkish(text)).strip()


def _dominant_package(component: Sequence[RouteItem]) -> str:
    counts = Counter(item.package for item in component)
    return min(counts, key=lambda pkg: (-counts[pkg], pkg))


def connected_component_ids(items: Sequence[RouteItem]) -> dict[str, int]:
    """Map each `item_id` to its atomic connected-component id.

    Items sharing a `template_id` or a `source_group_id` (transitively) form one component;
    these components are the clusters of the K3 design effect and the units of the
    50/10/40 split. Component ids are the smallest index of a member in `item_id` order,
    so they are deterministic for a given item set.
    """
    ordered_items = sorted(items, key=lambda it: it.item_id)
    uf = _UnionFind(len(ordered_items))
    template_first: dict[str, int] = {}
    group_first: dict[str, int] = {}
    for idx, item in enumerate(ordered_items):
        if item.template_id in template_first:
            uf.union(idx, template_first[item.template_id])
        else:
            template_first[item.template_id] = idx
        if item.source_group_id in group_first:
            uf.union(idx, group_first[item.source_group_id])
        else:
            group_first[item.source_group_id] = idx

    root_to_id: dict[int, int] = {}
    ids: dict[str, int] = {}
    for idx, item in enumerate(ordered_items):
        ids[item.item_id] = root_to_id.setdefault(uf.find(idx), idx)
    return ids


def _connected_components_by_package(
    items: Sequence[RouteItem],
) -> dict[str, list[list[RouteItem]]]:
    """Group items into atomic `(template_id, source_group_id)` connected components per package."""
    if not items:
        return {}
    component_ids = connected_component_ids(items)
    comp_map: dict[int, list[RouteItem]] = defaultdict(list)
    for item in sorted(items, key=lambda it: it.item_id):
        comp_map[component_ids[item.item_id]].append(item)

    pkg_components: dict[str, list[list[RouteItem]]] = defaultdict(list)
    for comp in comp_map.values():
        pkg_components[_dominant_package(comp)].append(comp)
    return pkg_components


def split_route_items(
    items: Sequence[RouteItem],
    *,
    ratios: SplitRatios | None = None,
    seed: int = 42,
) -> SplitDataset:
    """Split items into train/val/test without breaking `template_id` or `source_group_id` links.

    Builds connected components over shared `template_id` and `source_group_id` edges so
    transitive dependencies always land in the same split, then assigns components per dominant
    package to match `ratios` (default 50/10/40).
    """
    resolved_ratios = ratios or SplitRatios()
    ratio_map = resolved_ratios.as_dict()
    if not items:
        return SplitDataset()

    pkg_components = _connected_components_by_package(items)

    rng = random.Random(seed)
    assigned: dict[SplitName, list[RouteItem]] = {"train": [], "val": [], "test": []}

    for pkg in sorted(pkg_components):
        comps = pkg_components[pkg]
        rng.shuffle(comps)
        # Largest components first so small splits (val) can still be filled smoothly later.
        indexed_comps = sorted(
            enumerate(comps),
            key=lambda pair: (-len(pair[1]), pair[0]),
        )
        pkg_total = sum(len(c) for c in comps)
        targets: dict[SplitName, float] = {s: pkg_total * ratio_map[s] for s in SPLIT_NAMES}
        current: dict[SplitName, int] = {"train": 0, "val": 0, "test": 0}

        for _, comp in indexed_comps:
            best_split = max(
                SPLIT_NAMES,
                key=lambda s: (
                    (targets[s] - current[s]) / targets[s] if targets[s] > 0 else float("-inf"),
                    targets[s],
                    s,
                ),
            )
            assigned[best_split].extend(comp)
            current[best_split] += len(comp)

    for split_name in SPLIT_NAMES:
        assigned[split_name].sort(key=lambda it: it.item_id)

    return SplitDataset(train=assigned["train"], val=assigned["val"], test=assigned["test"])


def _char_ngrams(text: str, min_n: int = 3, max_n: int = 5) -> Counter[str]:
    padded = f" {text} "
    if len(padded) < min_n:
        return Counter({padded: 1}) if padded.strip() else Counter()
    grams: Counter[str] = Counter()
    for n_gram in range(min_n, max_n + 1):
        if len(padded) < n_gram:
            continue
        for pos in range(len(padded) - n_gram + 1):
            grams[padded[pos : pos + n_gram]] += 1
    return grams


def _char_ngram_tfidf_vectors(texts: Sequence[str]) -> list[dict[str, float]]:
    doc_tfs = [_char_ngrams(t) for t in texts]
    n_docs = len(doc_tfs)
    df: Counter[str] = Counter()
    for tf in doc_tfs:
        df.update(tf.keys())

    vectors: list[dict[str, float]] = []
    for tf in doc_tfs:
        weights: dict[str, float] = {}
        sq_norm = 0.0
        for gram, count in tf.items():
            idf = math.log((1.0 + n_docs) / (1.0 + df[gram])) + 1.0
            val = (1.0 + math.log(count)) * idf
            weights[gram] = val
            sq_norm += val * val
        norm = math.sqrt(sq_norm)
        if norm > 0.0:
            vectors.append({g: v / norm for g, v in weights.items()})
        else:
            vectors.append({})
    return vectors


def find_sparse_cosine_pairs(
    vectors: Sequence[Mapping[str, float]],
    *,
    group_keys: Sequence[str],
    threshold: float,
    skip_pairs: set[tuple[int, int]] | None = None,
) -> list[tuple[int, int, float]]:
    """Find all cross-group vector pairs with cosine similarity >= threshold.

    Uses exact Cauchy-Schwarz suffix pruning over high-frequency postings lists so
    high-df n-grams whose cumulative L2 norm stays below `threshold` cannot reach
    the threshold alone and can be omitted from candidate generation with zero
    approximation.
    """
    if len(vectors) != len(group_keys):
        msg = f"vectors ({len(vectors)}) and group_keys ({len(group_keys)}) must match"
        raise ValueError(msg)
    if not vectors:
        return []

    postings: dict[str, list[int]] = defaultdict(list)
    for idx, vec in enumerate(vectors):
        for gram in vec:
            postings[gram].append(idx)

    skip = skip_pairs or set()
    # Clamp before squaring: for threshold < 1e-6 squaring a negative margin would yield a
    # positive bound and prune pairs that do reach the threshold (AUD-ENG-08).
    limit_sq = max(0.0, threshold - 1e-6) ** 2
    matches: list[tuple[int, int, float]] = []

    for idx_a, vec_a in enumerate(vectors):
        if not vec_a:
            continue
        key_a = group_keys[idx_a]
        ordered = sorted(
            vec_a.items(),
            key=lambda item: ((item[1] * item[1]) / len(postings[item[0]]), item[0]),
        )
        excluded_sq = 0.0
        probe_start = 0
        for pos, (_, weight) in enumerate(ordered):
            next_sq = excluded_sq + weight * weight
            if next_sq < limit_sq:
                excluded_sq = next_sq
                probe_start = pos + 1
            else:
                break

        candidates: set[int] = set()
        for gram, _ in ordered[probe_start:]:
            for idx_b in postings[gram]:
                if idx_b > idx_a and group_keys[idx_b] != key_a and (idx_a, idx_b) not in skip:
                    candidates.add(idx_b)

        for idx_b in sorted(candidates):
            vec_b = vectors[idx_b]
            smaller, larger = (vec_a, vec_b) if len(vec_a) <= len(vec_b) else (vec_b, vec_a)
            sim = sum(w * larger[g] for g, w in smaller.items() if g in larger)
            if sim >= threshold:
                matches.append((idx_a, idx_b, round(sim, 4)))

    return matches


def _l2_normalize(vec: Sequence[float]) -> list[float]:
    sq_norm = sum(float(v) * float(v) for v in vec)
    norm = math.sqrt(sq_norm)
    if norm == 0.0:
        return [0.0 for _ in vec]
    return [float(v) / norm for v in vec]


def _cosine_dense(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if len(vec_a) != len(vec_b):
        msg = f"Dense vector length mismatch: {len(vec_a)} != {len(vec_b)}"
        raise ValueError(msg)
    return float(math.sumprod(vec_a, vec_b))


def audit_splits(
    splits: SplitDataset,
    *,
    mode: AuditMode = "strict",
    target_ratios: SplitRatios | None = None,
    min_components_per_package: int = 25,
    max_component_share: float = 0.08,
    max_ratio_deviation: float = 0.03,
    char_ngram_threshold: float = 0.85,
    embed_fn: Callable[[Sequence[str]], Sequence[Sequence[float]]] | None = None,
    embedding_threshold: float = 0.90,
) -> LeakageAuditReport:
    """Audit splits for leakage plus component-count, max-share, and split-ratio constraints."""
    split_map = splits.by_name()
    counts: dict[str, int] = {str(s): len(split_map[s]) for s in SPLIT_NAMES}
    total = sum(counts.values())
    ratios: dict[str, float] = {
        str(s): round(counts[s] / total, 4) if total else 0.0 for s in SPLIT_NAMES
    }

    package_counts: dict[str, dict[str, int]] = {}
    for s in SPLIT_NAMES:
        pkg_cnt = Counter(item.package for item in split_map[s])
        package_counts[s] = dict(sorted(pkg_cnt.items()))

    template_sets = {s: {it.template_id for it in split_map[s]} for s in SPLIT_NAMES}
    group_sets = {s: {it.source_group_id for it in split_map[s]} for s in SPLIT_NAMES}

    template_overlaps: dict[str, list[str]] = {}
    group_overlaps: dict[str, list[str]] = {}
    for s_a, s_b in SPLIT_PAIRS:
        t_inter = sorted(template_sets[s_a] & template_sets[s_b])
        if t_inter:
            template_overlaps[f"{s_a}__{s_b}"] = t_inter
        g_inter = sorted(group_sets[s_a] & group_sets[s_b])
        if g_inter:
            group_overlaps[f"{s_a}__{s_b}"] = g_inter

    entries: list[tuple[SplitName, RouteItem, str]] = [
        (split_name, item, _normalize_for_dedup(item.prompt))
        for split_name in SPLIT_NAMES
        for item in split_map[split_name]
    ]

    exact_dups: list[NearDuplicateMatch] = []
    exact_pair_keys: set[tuple[int, int]] = set()
    norm_index: dict[str, list[int]] = defaultdict(list)
    for idx, (_, _, norm_text) in enumerate(entries):
        norm_index[norm_text].append(idx)

    for doc_indices in norm_index.values():
        if len(doc_indices) < 2:
            continue
        for pos_i, idx_a in enumerate(doc_indices):
            for idx_b in doc_indices[pos_i + 1 :]:
                s_a, it_a, _ = entries[idx_a]
                s_b, it_b, _ = entries[idx_b]
                if s_a == s_b:
                    continue
                exact_pair_keys.add((idx_a, idx_b))
                exact_dups.append(
                    NearDuplicateMatch(
                        split_a=s_a,
                        item_id_a=it_a.item_id,
                        split_b=s_b,
                        item_id_b=it_b.item_id,
                        similarity=1.0,
                        method="exact_normalized",
                    )
                )

    tfidf_vectors = _char_ngram_tfidf_vectors([norm_text for _, _, norm_text in entries])
    split_keys = [split_name for split_name, _, _ in entries]
    near_dups: list[NearDuplicateMatch] = [
        NearDuplicateMatch(
            split_a=entries[idx_a][0],
            item_id_a=entries[idx_a][1].item_id,
            split_b=entries[idx_b][0],
            item_id_b=entries[idx_b][1].item_id,
            similarity=sim,
            method="char_ngram_cosine",
        )
        for idx_a, idx_b, sim in find_sparse_cosine_pairs(
            tfidf_vectors,
            group_keys=split_keys,
            threshold=char_ngram_threshold,
            skip_pairs=exact_pair_keys,
        )
    ]

    embed_dups: list[NearDuplicateMatch] = []
    used_embed_thresh: float | None = None
    if embed_fn is not None and entries:
        used_embed_thresh = embedding_threshold
        raw_vecs = embed_fn([it.prompt for _, it, _ in entries])
        if len(raw_vecs) != len(entries):
            msg = f"embed_fn returned {len(raw_vecs)} vectors for {len(entries)} items"
            raise ValueError(msg)
        norm_vecs = [_l2_normalize(v) for v in raw_vecs]
        for idx_a in range(len(entries)):
            s_a = entries[idx_a][0]
            for idx_b in range(idx_a + 1, len(entries)):
                s_b = entries[idx_b][0]
                if s_a == s_b:
                    continue
                sim = _cosine_dense(norm_vecs[idx_a], norm_vecs[idx_b])
                if sim >= embedding_threshold:
                    embed_dups.append(
                        NearDuplicateMatch(
                            split_a=s_a,
                            item_id_a=entries[idx_a][1].item_id,
                            split_b=s_b,
                            item_id_b=entries[idx_b][1].item_id,
                            similarity=round(sim, 4),
                            method="embedding_cosine",
                        )
                    )

    all_items = [item for _, item, _ in entries]
    pkg_components = _connected_components_by_package(all_items)
    package_component_counts: dict[str, int] = {}
    package_max_component_share: dict[str, float] = {}
    structural_issues: list[str] = []

    for pkg in sorted(pkg_components):
        comps = pkg_components[pkg]
        comp_count = len(comps)
        pkg_total = sum(len(c) for c in comps)
        max_share = max(len(c) for c in comps) / pkg_total if pkg_total else 0.0
        package_component_counts[pkg] = comp_count
        package_max_component_share[pkg] = round(max_share, 4)
        if comp_count < min_components_per_package:
            structural_issues.append(
                f"Package `{pkg}` has {comp_count} independent components "
                f"(< {min_components_per_package}; target 30)."
            )
        if max_share > max_component_share + 1e-12:
            structural_issues.append(
                f"Package `{pkg}` largest component share is {100.0 * max_share:.1f}% "
                f"(> {100.0 * max_component_share:.1f}%)."
            )

    expected_ratios = (target_ratios or SplitRatios()).as_dict()
    for split_name in SPLIT_NAMES:
        actual_ratio = counts[split_name] / total if total else 0.0
        target_ratio = expected_ratios[split_name]
        if counts[split_name] == 0:
            structural_issues.append(f"Split `{split_name}` is empty.")
        elif abs(actual_ratio - target_ratio) > max_ratio_deviation + 1e-12:
            dev_pp = 100.0 * abs(actual_ratio - target_ratio)
            structural_issues.append(
                f"Split `{split_name}` ratio {100.0 * actual_ratio:.1f}% deviates by "
                f"{dev_pp:.1f} pp from target {100.0 * target_ratio:.1f}% "
                f"(> ±{100.0 * max_ratio_deviation:.1f} pp)."
            )

    balance_violations = structural_issues if mode == "strict" else []
    warnings = structural_issues if mode == "pilot" else []

    passed = (
        not template_overlaps
        and not group_overlaps
        and not exact_dups
        and not near_dups
        and not embed_dups
        and not balance_violations
    )
    return LeakageAuditReport(
        passed=passed,
        mode=mode,
        counts=counts,
        ratios=ratios,
        package_counts=package_counts,
        package_component_counts=package_component_counts,
        package_max_component_share=package_max_component_share,
        template_id_overlaps=template_overlaps,
        source_group_id_overlaps=group_overlaps,
        exact_duplicates=exact_dups,
        near_duplicates=near_dups,
        embedding_near_duplicates=embed_dups,
        char_ngram_threshold=char_ngram_threshold,
        embedding_threshold=used_embed_thresh,
        balance_violations=balance_violations,
        warnings=warnings,
    )


def render_audit_markdown(report: LeakageAuditReport) -> str:
    """Render a Turkish Markdown summary of the T03 split & leakage audit report."""
    status_label = "GEÇTİ (0 sızıntı)" if report.passed else "KALDI"
    ratio_str = " / ".join(f"{100.0 * report.ratios.get(s, 0.0):.1f}%" for s in SPLIT_NAMES)
    lines = [
        "# T03 · Bölünme Bütünlüğü ve Veri Sızıntısı Denetim Raporu",
        "",
        f"- **Durum:** `{status_label}`",
        f"- **Denetim modu:** `{report.mode}`",
        f"- **Gerçekleşen oran (train/val/test):** `{ratio_str}` (hedef `%50.0 / %10.0 / %40.0`)",
        f"- **Karakter n-gram eşiği:** `{report.char_ngram_threshold:.2f}`",
    ]
    if report.balance_violations:
        ratio_msgs = [v for v in report.balance_violations if "Split `" in v]
        other_cnt = len(report.balance_violations) - len(ratio_msgs)
        summary_parts = ratio_msgs + ([f"{other_cnt} bileşen/pay ihlali"] if other_cnt else [])
        lines.append(
            f"- **Yapısal / Oran İhlalleri ({len(report.balance_violations)}):** "
            + "; ".join(summary_parts)
        )
    elif report.warnings:
        ratio_msgs = [w for w in report.warnings if "Split `" in w]
        other_cnt = len(report.warnings) - len(ratio_msgs)
        summary_parts = ratio_msgs + ([f"{other_cnt} bileşen/pay uyarısı"] if other_cnt else [])
        lines.append(
            f"- **Yapısal / Oran Uyarıları ({len(report.warnings)}):** " + "; ".join(summary_parts)
        )
    lines += [
        "",
        "## Bölünme Dağılımı (50 / 10 / 40 Hedefi)",
        "",
        "| Bölünme | Adet | Oran | Paket Dağılımı |",
        "| :--- | ---: | ---: | :--- |",
    ]
    for s in SPLIT_NAMES:
        pkg_summary = ", ".join(
            f"{pkg}={cnt}" for pkg, cnt in sorted(report.package_counts.get(s, {}).items())
        )
        lines.append(
            f"| `{s}` | {report.counts.get(s, 0)} | "
            f"{100.0 * report.ratios.get(s, 0.0):.1f}% | {pkg_summary or '-'} |"
        )

    if report.package_component_counts:
        lines += [
            "",
            "## Paket Bağımsız Bileşenleri ve En Büyük Pay (Hedef ≥ 25 bileşen, pay ≤ %8)",
            "",
            "| Paket | Bağımsız Bileşen | En Büyük Bileşen Payı |",
            "| :--- | ---: | ---: |",
        ]
        for pkg in sorted(report.package_component_counts):
            comp_cnt = report.package_component_counts[pkg]
            share_pct = 100.0 * report.package_max_component_share.get(pkg, 0.0)
            lines.append(f"| `{pkg}` | {comp_cnt} | %{share_pct:.1f} |")

    n_tpl_overlap = sum(len(v) for v in report.template_id_overlaps.values())
    n_grp_overlap = sum(len(v) for v in report.source_group_id_overlaps.values())
    lines += [
        "",
        "## Sızıntı Kontrolleri",
        "",
        f"- `template_id` kesişimi: **{n_tpl_overlap}**",
        f"- `source_group_id` kesişimi: **{n_grp_overlap}**",
        f"- Normalize birebir kopya: **{len(report.exact_duplicates)}**",
        f"- Yakın kopya (char 3–5 gram TF-IDF): **{len(report.near_duplicates)}**",
        (
            "- Embedding yakın kopya: **koşulmadı**"
            if report.embedding_threshold is None
            else f"- Embedding yakın kopya (eşik `{report.embedding_threshold:.2f}`): "
            f"**{len(report.embedding_near_duplicates)}**"
        ),
    ]
    if report.balance_violations:
        lines += ["", "## Yapısal ve Oran İhlalleri", ""]
        lines.extend(f"- {v}" for v in report.balance_violations)
    if report.warnings:
        lines += ["", "## Uyarılar", ""]
        lines.extend(f"- {w}" for w in report.warnings)
    return "\n".join(lines) + "\n"
