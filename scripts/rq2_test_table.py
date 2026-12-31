"""Build the RQ2 result table from the frozen test pairs and their recorded scores (task 2.10).

The rules file fixes the test's SHA-256 and each threshold before the test is scored; this script
only applies them. The verifier decides the two goals, the signature and the embedding threshold
are comparison arms. Only ids and counts are written, never the messages. Reading rules:
docs/superpowers/specs/2026-12-30-cachebench-test-pool-design.md, section 7
"""

import argparse
import hashlib
import json
import logging
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.cache_pair_report import (  # noqa: E402
    MAX_FALSE_HITS,
    MIN_PARAPHRASE_HITS,
    GroupWeights,
    group_weights,
    is_suitable,
    rate_interval,
    upper_bound,
    veto_reasons,
)
from scripts.score_cache_pairs import (  # noqa: E402
    PairRow,
    load_pairs,
    load_study_config,
    read_records,
)

from sayzek.sim.cache_splits import load_cache_pairs  # noqa: E402
from sayzek.stats.intervals import wilson_ci  # noqa: E402

logger = logging.getLogger(__name__)

ARM_NAMES = {
    "signature": "İmza v2",
    "embedding": "Embedding eşiği",
    "verifier": "Doğrulayıcı (karar veren)",
}


class ArmRule(BaseModel):
    """A scorer with the threshold that a score must exceed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    scorer: str
    threshold: float
    revision: str


class Rules(BaseModel):
    """Everything fixed before the test pairs are scored."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    test_sha256: str
    embedding: ArmRule
    verifier: ArmRule


def arm_scores(
    records: Sequence[Mapping[str, Any]], rows: Sequence[PairRow], rule: ArmRule
) -> dict[str, float]:
    """Return one score per pair; anything missing, repeated or from another model is an error."""
    own = [record for record in records if record["scorer"] == rule.scorer]
    scores = {str(record["key"]): float(record["score"]) for record in own}
    if len(scores) < len(own):
        raise ValueError(f"{rule.scorer} has more than one score for a pair")
    keys = {row.key for row in rows}
    if missing := sorted(keys - scores.keys()):
        raise ValueError(f"{rule.scorer} has no score for {len(missing)} pairs, e.g. {missing[0]}")
    if scores.keys() - keys:
        raise ValueError(f"{rule.scorer} has scores for pairs that are not in the test")
    if found := {record["revision"] for record in own} - {rule.revision}:
        raise ValueError(f"{rule.scorer} has another revision: {sorted(found)}")
    return scores


def _traps(rows: Sequence[PairRow], hits: Mapping[str, bool]) -> dict[str, Any] | None:
    if not rows:
        return None
    wrong = sum(hits[row.key] for row in rows)
    return {"false_hits": wrong, "traps": len(rows), "upper": upper_bound(wrong, len(rows))}


def arm_report(
    rows: Sequence[PairRow], human: set[str], hits: Mapping[str, bool], weights: GroupWeights
) -> dict[str, Any]:
    """Summarise the decisions of one arm."""
    traps = [row for row in rows if not row.positive]
    by_category: dict[str, Counter[str]] = defaultdict(Counter)
    for row in traps:
        by_category[row.category].update(traps=1, false_hits=int(hits[row.key]))
    paraphrases = [row for row in rows if row.category == "paraphrase"]
    ascii_rows = [row for row in rows if row.category == "ascii_mixed"]
    value, low, high = rate_interval(paraphrases, hits, weights)
    return {
        "all": _traps(traps, hits),
        "human": _traps([row for row in traps if row.key in human], hits),
        "drafted": _traps([row for row in traps if row.key not in human], hits),
        "categories": {
            name: {
                "false_hits": count["false_hits"],
                "traps": count["traps"],
                "interval_pct": wilson_ci(count["false_hits"], count["traps"]),
            }
            for name, count in sorted(by_category.items())
        },
        "paraphrases": len(paraphrases),
        "paraphrase_hits": sum(hits[row.key] for row in paraphrases),
        "paraphrase_hit_rate": {"value": value, "low": low, "high": high},
        "ascii": {"pairs": len(ascii_rows), "accepted": sum(hits[r.key] for r in ascii_rows)},
    }


def build(
    rows: Sequence[PairRow],
    human: set[str],
    records: Sequence[Mapping[str, Any]],
    rules: Rules,
    *,
    bootstrap: int,
    seed: int,
) -> dict[str, Any]:
    """Apply the fixed rules to every arm and read the goals from the verifier."""
    if not any(row.category == "paraphrase" for row in rows) or all(r.positive for r in rows):
        raise ValueError("The test needs both paraphrases and traps")
    decisions = {"signature": {r.key: not veto_reasons(r.stored, r.incoming) for r in rows}}
    for name, rule in (("embedding", rules.embedding), ("verifier", rules.verifier)):
        scores = arm_scores(records, rows, rule)
        decisions[name] = {key: score > rule.threshold for key, score in scores.items()}
    weights = group_weights(rows, n=bootstrap, seed=seed)
    arms = {name: arm_report(rows, human, hits, weights) for name, hits in decisions.items()}
    main_arm = arms["verifier"]
    wrong, traps = main_arm["all"]["false_hits"], main_arm["all"]["traps"]
    rate = main_arm["paraphrase_hit_rate"]["value"]
    return {
        "rules": rules.model_dump(),
        "bootstrap": bootstrap,
        "seed": seed,
        "goals": {
            "arm": "verifier",
            "false_hits_met": upper_bound(wrong, traps) <= MAX_FALSE_HITS,
            "paraphrases_met": rate >= MIN_PARAPHRASE_HITS,
            "both_met": is_suitable(wrong, traps, rate),
        },
        "arms": arms,
    }


def _pct(share: float) -> str:
    return "%" + f"{100 * share:.1f}".replace(".", ",")


def _trap_cell(part: Mapping[str, Any] | None) -> str:
    if part is None:
        return "–"
    return f"{part['false_hits']}/{part['traps']} (≤ {_pct(part['upper'])})"


def markdown(result: Mapping[str, Any]) -> str:
    """Render the arms and the false hits per category."""
    arms, goals = result["arms"], result["goals"]
    word = {True: "tuttu", False: "tutmadı"}
    lines = [
        "# RQ2 testi",
        "",
        f"- Yanlış isabet hedefi (üst sınır ≤ %2): **{word[goals['false_hits_met']]}**",
        f"- Parafraz isabeti hedefi (≥ %60): **{word[goals['paraphrases_met']]}**",
        "",
        "Parantez içi tek yönlü %95 üst sınır, köşeli ayraç konu bazında %95 aralıktır.",
        "",
        "| Kol | Yanlış isabet | İnsan tuzakları | Ajan tuzakları | Parafraz isabeti | ASCII |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, arm in arms.items():
        rate = arm["paraphrase_hit_rate"]
        cells = [_trap_cell(arm[part]) for part in ("all", "human", "drafted")]
        cells.append(
            f"{arm['paraphrase_hits']}/{arm['paraphrases']} = {_pct(rate['value'])} "
            f"[{_pct(rate['low'])}; {_pct(rate['high'])}]"
        )
        cells.append(f"{arm['ascii']['accepted']}/{arm['ascii']['pairs']}")
        lines.append(f"| {ARM_NAMES[name]} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Kategoriye göre yanlış isabet (köşeli ayraç: iki yönlü %95 Wilson aralığı)",
        "",
        "| Kategori | " + " | ".join(ARM_NAMES[name] for name in arms) + " |",
        "| :--- |" + " ---: |" * len(arms),
    ]
    for category in arms["verifier"]["categories"]:
        cells = []
        for arm in arms.values():
            part = arm["categories"][category]
            low, high = (_pct(bound / 100) for bound in part["interval_pct"])
            cells.append(f"{part['false_hits']}/{part['traps']} [{low}; {high}]")
        lines.append(f"| `{category}` | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _run(args: argparse.Namespace) -> dict[str, Any]:
    rules = Rules.model_validate(yaml.safe_load(args.rules.read_text(encoding="utf-8")))
    if hashlib.sha256(args.pairs.read_bytes()).hexdigest() != rules.test_sha256:
        raise ValueError("The pairs do not have the SHA-256 fixed in the rules")
    study = load_study_config(args.study)
    pairs = load_cache_pairs(args.pairs)
    human = {f"{args.source}/{pair.pair_id}" for pair in pairs if pair.independent}
    rows = load_pairs(args.source, args.pairs)
    records = [
        record
        for record in read_records(args.scores)
        if str(record["key"]).startswith(f"{args.source}/")
    ]
    result = build(rows, human, records, rules, bootstrap=study.bootstrap, seed=study.seed)
    args.out_dir.mkdir(parents=True)
    (args.out_dir / "rq2.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (args.out_dir / "rq2.md").write_text(markdown(result), encoding="utf-8", newline="\n")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--pairs", type=Path, required=True, help="Frozen test pairs")
    parser.add_argument("--scores", type=Path, required=True, help="Journal of score_cache_pairs")
    parser.add_argument("--rules", type=Path, required=True, help="Hash and thresholds, YAML")
    parser.add_argument("--study", type=Path, required=True, help="Bootstrap size and seed")
    parser.add_argument("--source", default="test", help="Source name used when scoring")
    parser.add_argument("--out-dir", type=Path, required=True, help="New folder")
    args = parser.parse_args(argv)
    try:
        result = _run(args)
    except ValidationError as exc:
        # The default message quotes the input, and the test messages must stay unseen.
        logger.error("Invalid input: %s", [error["type"] for error in exc.errors()])
        return 1
    except (OSError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    logger.info("%s", json.dumps(result["goals"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
