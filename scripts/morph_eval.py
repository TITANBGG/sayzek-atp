"""Faz 0.12 / ADR-009: evaluate morphology guards on the independent D1/D2 cache-eval pairs.

``--split dev`` may be run any number of times (tuning record). ``--split test`` runs every
configured analyzer exactly once: it checks the frozen test file against the hash recorded in
``PREREG.md`` §6 and refuses to run if a test report already exists (Sert Kapı 7).

A guard *vetoes* a pair when the two signatures are incompatible. On ``tuzak`` pairs a veto is
correct (a wrong cache hit is prevented); on ``ayni_anlam`` pairs a veto is a false veto (a lost
cache hit). The pre-registered decision rule is implemented in :func:`decide`.
"""

import argparse
import hashlib
import importlib.metadata
import json
import logging
import platform
import re
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.bench_morph_analyzers import (  # noqa: E402
    SIGNATURE_VERSION,
    MorphAnalyzerProtocol,
    _build_analyzer,
    _percentile,
    signatures_compatible,
)

from sayzek.stats import wilson_ci  # noqa: E402
from sayzek.stats.tests import holm_correction, mcnemar_test  # noqa: E402

logger = logging.getLogger(__name__)

# Pre-registered cost order (cheapest first): dependencies and pilot latency, fixed before test.
COST_ORDER: tuple[str, ...] = ("lightweight_rule", "zeyrek", "zemberek")
ALPHA = 0.05
ADEQUATE_CATCH_LOWER_PCT = 80.0
SENSITIVITY_FLAG = "ornek_ortusmesi"
TEST_REPORT = "morph_test_v1"
DEV_REPORT = "morph_dev_v1"
_PREREG_TEST_HASH = re.compile(r"- `test/pairs\.jsonl`: `([0-9a-f]{64})`")


@dataclass(frozen=True)
class PairOutcome:
    """Guard decision for one pair."""

    pair_id: str
    author: str
    kategori: str
    tur: str
    flags: tuple[str, ...]
    veto: bool

    @property
    def correct(self) -> bool:
        """A veto is correct on ``tuzak`` pairs, a pass is correct on ``ayni_anlam`` pairs."""
        return self.veto if self.tur == "tuzak" else not self.veto


def _rate(k: int, n: int) -> dict[str, Any]:
    low, high = wilson_ci(k, n)
    pct = round(100.0 * k / n, 1) if n else 0.0
    return {"k": k, "n": n, "pct": pct, "ci95_low_pct": low, "ci95_high_pct": high}


def summarize(outcomes: Sequence[PairOutcome]) -> dict[str, Any]:
    """Catch rate on ``tuzak``, false-veto rate on ``ayni_anlam``, by kategori and author."""
    traps = [o for o in outcomes if o.tur == "tuzak"]
    same = [o for o in outcomes if o.tur == "ayni_anlam"]

    def grouped(items: Sequence[PairOutcome], key: Callable[[PairOutcome], str]) -> dict[str, Any]:
        groups: dict[str, list[PairOutcome]] = defaultdict(list)
        for item in items:
            groups[key(item)].append(item)
        return {
            name: _rate(sum(o.veto for o in members), len(members))
            for name, members in sorted(groups.items())
        }

    return {
        "trap_catch": _rate(sum(o.veto for o in traps), len(traps)),
        "false_veto": _rate(sum(o.veto for o in same), len(same)),
        "trap_catch_by_kategori": grouped(traps, lambda o: o.kategori),
        "false_veto_by_kategori": grouped(same, lambda o: o.kategori),
        "trap_catch_by_author": grouped(traps, lambda o: o.author),
        "false_veto_by_author": grouped(same, lambda o: o.author),
    }


def pairwise_mcnemar(
    outcomes: Mapping[str, Sequence[PairOutcome]], tur: str
) -> list[dict[str, Any]]:
    """Paired exact/χ² McNemar on correctness for one ``tur``, Holm-adjusted across pairs."""
    names = [n for n in COST_ORDER if n in outcomes]
    rows: list[dict[str, Any]] = []
    for a, b in combinations(names, 2):
        ca = [o.correct for o in outcomes[a] if o.tur == tur]
        cb = [o.correct for o in outcomes[b] if o.tur == tur]
        result = mcnemar_test(ca, cb)
        rows.append({"a": a, "b": b, "a_only": result.b, "b_only": result.c, "p": result.p_value})
    for row, (adj, significant) in zip(
        rows, holm_correction([r["p"] for r in rows], alpha=ALPHA), strict=True
    ):
        row["p_holm"] = adj
        row["significant"] = significant
    return rows


def _significant(rows: Sequence[Mapping[str, Any]], a: str, b: str) -> bool:
    for row in rows:
        if {row["a"], row["b"]} == {a, b}:
            return bool(row["significant"])
    return False


def decide(
    summaries: Mapping[str, Mapping[str, Any]],
    trap_tests: Sequence[Mapping[str, Any]],
    same_tests: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Pre-registered ADR-009 rule (PREREG §6, fixed before the test run).

    1. Leader = highest ``tuzak`` catch count (ties: cheaper in ``COST_ORDER``).
    2. Candidates = analyzers whose catch is not significantly different from the leader's
       (Holm-adjusted McNemar on ``tuzak`` pairs, α = 0.05).
    3. Among candidates, prefer the fewest false vetoes on ``ayni_anlam``; a candidate replaces a
       cheaper one only if it is significantly better on ``ayni_anlam`` (Holm McNemar);
       otherwise the cheaper candidate wins.
    4. ``adequate`` = chosen analyzer's catch-rate 95 % Wilson lower bound ≥ 80 %.
    """
    names = [n for n in COST_ORDER if n in summaries]
    leader = max(names, key=lambda n: (summaries[n]["trap_catch"]["k"], -names.index(n)))
    candidates = [n for n in names if n == leader or not _significant(trap_tests, n, leader)]
    chosen = candidates[0]
    for other in candidates[1:]:
        better = summaries[other]["false_veto"]["k"] < summaries[chosen]["false_veto"][
            "k"
        ] and _significant(same_tests, other, chosen)
        if better:
            chosen = other
    lower = float(summaries[chosen]["trap_catch"]["ci95_low_pct"])
    return {
        "leader": leader,
        "candidates": candidates,
        "chosen": chosen,
        "adequate": lower >= ADEQUATE_CATCH_LOWER_PCT,
        "chosen_trap_catch_ci95_low_pct": lower,
    }


def load_pairs(path: Path) -> list[dict[str, Any]]:
    """Load cache-eval pairs (JSONL)."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def evaluate(
    analyzer: MorphAnalyzerProtocol,
    pairs: Sequence[Mapping[str, Any]],
    *,
    repeats: int,
    clock: Callable[[], float] = time.perf_counter,
) -> tuple[list[PairOutcome], dict[str, float]]:
    """Run one analyzer over all pairs; returns outcomes and per-pair latency stats (ms)."""
    for pair in pairs[:5]:  # warm-up
        signatures_compatible(
            analyzer.signature(pair["cumle_1"]), analyzer.signature(pair["cumle_2"])
        )
    latencies: list[float] = []
    for _ in range(repeats):
        for pair in pairs:
            t0 = clock()
            signatures_compatible(
                analyzer.signature(pair["cumle_1"]), analyzer.signature(pair["cumle_2"])
            )
            latencies.append(max(0.0, (clock() - t0) * 1000.0))
    outcomes = [
        PairOutcome(
            pair_id=str(p["pair_id"]),
            author=str(p["author"]),
            kategori=str(p["kategori"]),
            tur=str(p["tur"]),
            flags=tuple(p.get("flags", ())),
            veto=not signatures_compatible(
                analyzer.signature(p["cumle_1"]), analyzer.signature(p["cumle_2"])
            ),
        )
        for p in pairs
    ]
    stats = {
        "p50_ms": round(_percentile(latencies, 50.0), 4),
        "p95_ms": round(_percentile(latencies, 95.0), 4),
        "mean_ms": round(sum(latencies) / len(latencies), 4) if latencies else 0.0,
    }
    return outcomes, stats


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def build_report(
    split: str,
    pairs: Sequence[Mapping[str, Any]],
    results: Mapping[str, tuple[list[PairOutcome], dict[str, float], float]],
) -> dict[str, Any]:
    """Assemble the full report (primary + sensitivity without flagged pairs)."""
    outcomes = {name: r[0] for name, r in results.items()}
    analyzers: dict[str, Any] = {}
    for name, (items, latency, init_ms) in results.items():
        analyzers[name] = {
            **summarize(items),
            "latency": {**latency, "init_ms": round(init_ms, 2)},
            "excluding_" + SENSITIVITY_FLAG: summarize(
                [o for o in items if SENSITIVITY_FLAG not in o.flags]
            ),
            "vetoes": {o.pair_id: o.veto for o in items},
        }
    trap_tests = pairwise_mcnemar(outcomes, "tuzak")
    same_tests = pairwise_mcnemar(outcomes, "ayni_anlam")
    return {
        "split": split,
        "n_pairs": len(pairs),
        "signature_version": SIGNATURE_VERSION,
        "analyzers": analyzers,
        "mcnemar_tuzak": trap_tests,
        "mcnemar_ayni_anlam": same_tests,
        "decision": decide(analyzers, trap_tests, same_tests),
    }


def render_markdown(report: Mapping[str, Any]) -> str:
    """Human-readable summary for ADR-009."""
    lines = [
        f"# ADR-009 analizör ölçümü — `{report['split']}` ({report['n_pairs']} çift)",
        "",
        "| Analizör | Tuzak yakalama (%95 GA) | Yanlış veto, aynı anlam (%95 GA) "
        "| P50 ms | P95 ms |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]

    def cell(r: Mapping[str, Any]) -> str:
        return f"{r['k']}/{r['n']} (%{r['pct']}, [{r['ci95_low_pct']}, {r['ci95_high_pct']}])"

    for name, a in report["analyzers"].items():
        lines.append(
            f"| `{name}` | {cell(a['trap_catch'])} | {cell(a['false_veto'])} | "
            f"{a['latency']['p50_ms']} | {a['latency']['p95_ms']} |"
        )
    names = list(report["analyzers"])
    for title, key in (
        ("Kategori bazında tuzak yakalama", "trap_catch_by_kategori"),
        ("Kategori bazında yanlış veto", "false_veto_by_kategori"),
    ):
        lines += ["", f"## {title}", "", "| Kategori | " + " | ".join(names) + " |"]
        lines.append("| :--- |" + " ---: |" * len(names))
        cats = sorted(report["analyzers"][names[0]][key])
        for cat in cats:
            lines.append(
                f"| `{cat}` | "
                + " | ".join(cell(report["analyzers"][n][key][cat]) for n in names)
                + " |"
            )
    lines += ["", "## Karar (önceden kayıtlı kural)", "", "```json"]
    lines.append(json.dumps(report["decision"], ensure_ascii=False, indent=2))
    lines += ["```", ""]
    return "\n".join(lines)


def _prereg_test_hash(prereg: Path) -> str:
    match = _PREREG_TEST_HASH.search(prereg.read_text(encoding="utf-8"))
    if match is None:
        msg = "PREREG.md has no recorded test/pairs.jsonl hash"
        raise ValueError(msg)
    return match.group(1)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--root", type=Path, default=_ROOT)
    parser.add_argument("--analyzers", nargs="+", default=list(COST_ORDER))
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args(argv)

    root: Path = args.root
    data = root / "data" / "cache_eval"
    pairs_path = data / args.split / "pairs.jsonl"
    reports = data / "reports"
    stem = TEST_REPORT if args.split == "test" else DEV_REPORT
    out_json, out_md = reports / f"{stem}.json", reports / f"{stem}.md"

    if args.split == "test":
        if out_json.exists():
            logger.error("Test report %s exists; the test split is run once only.", out_json)
            return 1
        expected = _prereg_test_hash(root / "PREREG.md")
        if _sha256(pairs_path) != expected:
            logger.error("Frozen test file hash differs from PREREG.md §6; refusing to run.")
            return 1

    pairs = load_pairs(pairs_path)
    results: dict[str, tuple[list[PairOutcome], dict[str, float], float]] = {}
    for name in args.analyzers:
        analyzer, init_ms = _build_analyzer(name)
        outcomes, latency = evaluate(analyzer, pairs, repeats=args.repeats)
        results[name] = (outcomes, latency, init_ms)
        logger.info("%s done", name)

    report = build_report(args.split, pairs, results)
    report["environment"] = {
        "run_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "packages": {p: _version(p) for p in ("zeyrek", "zemberek-python")},
        "pairs_sha256": _sha256(pairs_path),
        "code_sha256": {
            name: _sha256(root / "scripts" / name)
            for name in ("bench_morph_analyzers.py", "morph_eval.py")
        },
        "repeats": args.repeats,
    }
    reports.mkdir(parents=True, exist_ok=True)
    out_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    out_md.write_text(render_markdown(report), encoding="utf-8")
    logger.info("Wrote %s and %s; decision=%s", out_json, out_md, report["decision"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
