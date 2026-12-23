"""T02 offline-vs-online comparison for the frozen validation run (Faz 1.7).

Reads only `runs/t02-online-20261217/` and the immutable output store; makes no model
calls and never opens the test split. Follows the prerecorded protocol in
`docs/superpowers/specs/2026-12-17-t02-design.md` (comparisons 1-6): no criterion or
parameter here may be tuned after seeing the results.
"""

import argparse
import hashlib
import json
import logging
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from sayzek.cascade.confidence import extract_logprob_confidence
from sayzek.scoring import SCORER_VERSION
from sayzek.sim.b0_b1 import RouteItem, TierPricing, load_route_items, score_item
from sayzek.sim.collect import compute_quota_weighted_tokens
from sayzek.sim.cost import PREREG_TRAFFIC_WEIGHTS, restrict_weights
from sayzek.stats.tests import paired_bootstrap_ci
from sayzek.store import OutputRecord
from sayzek.telemetry import hash_text

logger = logging.getLogger(__name__)

type Obj = dict[str, Any]
type Lookup = Callable[[RouteItem, str, int], OutputRecord]

POLICIES = ("B1", "B3c", "B4")
TIERS = ("small", "medium", "large")
PACKAGES = ("extraction", "numeric", "classification", "agent")
REPEATS = (0, 1, 2)
MARGIN = 3.0
CASCADE_THRESHOLD = 0.60
CASCADE_TEMPERATURES: Mapping[str, float] = {"small": 0.50, "medium": 0.50}
SEED = 42
N_RESAMPLES = 10_000
TODO = "TODO(ölçülecek)"
STATUS_TR = {
    "agree": "uyumlu",
    "disagree": "uyumsuz",
    "descriptive": "betimsel (erken duruş)",
    "not_evaluated": "değerlendirilmedi",
}


def record_score(item: RouteItem, record: OutputRecord) -> float:
    """Score a stored output with scorer v1.4; agents use the official `first_step` rule."""
    return score_item(
        item,
        record.response_text,
        tool_calls_json=record.tool_calls_json,
        agent_scoring="first_step",
    )


def online_score(item: RouteItem, message: Mapping[str, Any]) -> float:
    """Score a live message exactly as the v1 collector would have stored it."""
    raw_tool_calls = message.get("tool_calls")
    tool_calls_json = (
        json.dumps(raw_tool_calls, ensure_ascii=False)
        if isinstance(raw_tool_calls, list) and raw_tool_calls
        else None
    )
    return score_item(
        item,
        str(message.get("content") or ""),
        tool_calls_json=tool_calls_json,
        agent_scoring="first_step",
    )


def record_cost(record: OutputRecord, price: TierPricing) -> float:
    """Fixed `configs/models.yaml` prices, the same formula as the offline evaluator."""
    return chat_cost(record.tokens_in, record.tokens_out, price)


def chat_cost(tokens_in: int, tokens_out: int, price: TierPricing) -> float:
    return (tokens_in / 1_000_000.0) * price.price_per_1m_in_usd + (
        tokens_out / 1_000_000.0
    ) * price.price_per_1m_out_usd


def record_weighted(record: OutputRecord) -> float:
    return compute_quota_weighted_tokens(
        record.tokens_in, record.tokens_out, record.cached_tokens_in or 0
    )


def simulate_cascade(
    item: RouteItem, repeat: int, lookup: Lookup
) -> list[tuple[str, OutputRecord]]:
    """Replay the calibrated B4 chain on one stored repeat (missing logprobs escalate)."""
    path: list[tuple[str, OutputRecord]] = []
    for tier in TIERS:
        record = lookup(item, tier, repeat)
        path.append((tier, record))
        if tier == TIERS[-1]:
            break
        confidence = 0.0
        if record.logprobs_json:
            try:
                parsed = json.loads(record.logprobs_json)
            except ValueError:
                parsed = None
            if parsed is not None:
                info = extract_logprob_confidence(
                    {"choices": [{"logprobs": parsed}]},
                    temperature=CASCADE_TEMPERATURES.get(tier, 1.0),
                )
                confidence = info.confidence if info.n_tokens else 0.0
        if confidence >= CASCADE_THRESHOLD:
            break
    return path


def offline_path(
    policy: str,
    item: RouteItem,
    repeat: int,
    lookup: Lookup,
    decisions: Mapping[str, Sequence[Any]],
) -> list[tuple[str, OutputRecord]]:
    """The simulator's own path for one repeat: fixed large, frozen decision, or cascade."""
    if policy == "B1":
        return [("large", lookup(item, "large", repeat))]
    if policy == "B3c":
        tier = str(decisions[item.item_id][0])
        return [(tier, lookup(item, tier, repeat))]
    return simulate_cascade(item, repeat, lookup)


def with_corrected_golds(
    items: Sequence[RouteItem], rows: Sequence[Obj], corrected: Sequence[RouteItem]
) -> tuple[list[RouteItem], list[Obj]]:
    """Take the questions from a corrected data version; leave out those it no longer has."""
    current = {it.item_id: it for it in corrected}
    kept = [current[it.item_id] for it in items if it.item_id in current]
    return kept, [row for row in rows if row["item_id"] in current]


def macro_factors(items: Sequence[RouteItem]) -> dict[str, float]:
    """Per-item weights whose plain mean is the PREREG package-weighted macro mean."""
    counts = Counter(it.package for it in items)
    weights = restrict_weights(PREREG_TRAFFIC_WEIGHTS, counts)
    total = len(items)
    return {it.item_id: weights[it.package] * total / counts[it.package] for it in items}


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _comparison(
    online: Sequence[float],
    offline: Sequence[float],
    factors: Sequence[float],
    clusters: Sequence[str],
    *,
    evaluable: bool,
    stopped: bool,
    n_resamples: int,
) -> Obj:
    if not online:
        return {"status": "not_evaluated", "mean_diff": None, "ci_low": None, "ci_high": None}
    ci = paired_bootstrap_ci(
        [f * s for f, s in zip(factors, online, strict=True)],
        [f * s for f, s in zip(factors, offline, strict=True)],
        n_resamples=n_resamples,
        confidence=0.95,
        seed=SEED,
        cluster_ids=list(clusters),
    )
    if not evaluable:
        status = "not_evaluated"
    elif stopped:
        status = "descriptive"
    elif ci.ci_low >= -MARGIN and ci.ci_high <= MARGIN:
        status = "agree"
    else:
        status = "disagree"
    return {
        "status": status,
        "mean_diff": ci.mean_diff,
        "ci_low": ci.ci_low,
        "ci_high": ci.ci_high,
        "n_clusters": ci.n_clusters,
    }


def _validate_rows(rows: Sequence[Obj], items: Mapping[str, RouteItem]) -> dict[str, list[Obj]]:
    by_policy: dict[str, list[Obj]] = {p: [] for p in POLICIES}
    seen: set[tuple[str, str]] = set()
    for row in rows:
        policy, item_id = str(row["policy"]), str(row["item_id"])
        if policy not in by_policy or item_id not in items:
            msg = f"Unknown policy or item in responses: {policy}/{item_id}"
            raise ValueError(msg)
        if (policy, item_id) in seen:
            msg = f"Duplicate response row: {policy}/{item_id}"
            raise ValueError(msg)
        seen.add((policy, item_id))
        if row.get("sha") != hash_text("user:" + items[item_id].prompt):
            msg = f"Prompt hash mismatch for {item_id}"
            raise ValueError(msg)
        by_policy[policy].append(row)
    return by_policy


def _successful(row: Obj) -> bool:
    return row.get("status") == 200 and isinstance(row.get("message"), Mapping)


def _embedding_failed(row: Obj) -> bool:
    hops = [h for h in row.get("hops", []) if h.get("tier") == "embedding"]
    return not hops or "weighted" not in hops[0]


def _policy_report(
    policy: str,
    rows: Sequence[Obj],
    items: Mapping[str, RouteItem],
    lookup: Lookup,
    decisions: Mapping[str, Sequence[Any]],
    components: Mapping[str, int],
    prices: Mapping[str, TierPricing],
    *,
    stopped: bool,
    n_resamples: int,
) -> Obj:
    success = sorted((r for r in rows if _successful(r)), key=lambda r: str(r["item_id"]))
    evaluated = [items[str(r["item_id"])] for r in success]
    factors = macro_factors(evaluated) if evaluated else {}
    per_item: list[Obj] = []
    online_tiers: Counter[str] = Counter()
    offline_tiers: Counter[str] = Counter()
    online_cr = offline_cr = 0.0
    online_chat_weighted = online_embedding_weighted = offline_weighted = 0.0
    online_chat_raw = 0
    offline_raw = 0.0
    hops_without_usage = 0
    capacity_retries = 0
    for row, item in zip(success, evaluated, strict=True):
        tier = str(row["tier"])
        online_tiers[tier] += 1
        references = [record_score(item, lookup(item, tier, rep)) for rep in REPEATS]
        own_scores: list[float] = []
        own_costs: list[float] = []
        own_weighted: list[float] = []
        own_raw: list[int] = []
        for rep in REPEATS:
            path = offline_path(policy, item, rep, lookup, decisions)
            offline_tiers[path[-1][0]] += 1
            own_scores.append(record_score(item, path[-1][1]))
            own_costs.append(sum(record_cost(rec, prices[t]) for t, rec in path))
            own_weighted.append(sum(record_weighted(rec) for _, rec in path))
            own_raw.append(sum(rec.tokens_in + rec.tokens_out for _, rec in path))
        offline_cr += _mean(own_costs)
        offline_weighted += _mean(own_weighted)
        offline_raw += _mean([float(v) for v in own_raw])
        for hop in row.get("hops", []):
            capacity_retries += int(hop.get("capacity_retries", 0))
            if "weighted" not in hop:
                hops_without_usage += 1
                continue
            if hop["tier"] == "embedding":
                online_embedding_weighted += float(hop["weighted"])
                continue
            online_chat_weighted += float(hop["weighted"])
            online_chat_raw += int(hop["tokens_in"]) + int(hop["tokens_out"])
            online_cr += chat_cost(
                int(hop["tokens_in"]), int(hop["tokens_out"]), prices[hop["tier"]]
            )
        score = online_score(item, row["message"])
        per_item.append(
            {
                "item_id": item.item_id,
                "package": item.package,
                "component": components[item.item_id],
                "tier": tier,
                "online": score,
                "offline_mean": _mean(references),
                "offline_repeat0": references[0],
                "offline_own_path": _mean(own_scores),
                "diff": score - _mean(references),
            }
        )
    weights = [factors[r["item_id"]] for r in per_item]
    clusters = [str(r["component"]) for r in per_item]
    evaluable = set(PACKAGES) <= {it.package for it in evaluated} and len(set(clusters)) >= 2
    online = [r["online"] for r in per_item]

    def compare(offline_key: str) -> Obj:
        return _comparison(
            online,
            [r[offline_key] for r in per_item],
            weights,
            clusters,
            evaluable=evaluable,
            stopped=stopped,
            n_resamples=n_resamples,
        )

    def macro(key: str) -> float | None:
        if not per_item:
            return None
        return _mean([w * r[key] for w, r in zip(weights, per_item, strict=True)])

    report: Obj = {
        "n_target": len(items),
        "n_attempted": len(rows),
        "n_success": len(success),
        "n_failed": len(rows) - len(success),
        "n_missing": len(items) - len(rows),
        "packages": dict(Counter(it.package for it in evaluated)),
        "capacity_retries": capacity_retries,
        "primary": compare("offline_mean"),
        "sensitivity_repeat0": compare("offline_repeat0"),
        "macro": {
            "online": macro("online"),
            "offline_reference": macro("offline_mean"),
            "offline_own_path": macro("offline_own_path"),
        },
        "tiers": {"online": dict(online_tiers), "offline_repeats": dict(offline_tiers)},
        "cost": {
            "online_cr": online_cr,
            "offline_cr": offline_cr,
            "diff_cr": online_cr - offline_cr,
            "online_chat_raw_tokens": online_chat_raw,
            "offline_raw_tokens": offline_raw,
            "online_chat_weighted_tokens": online_chat_weighted,
            "offline_weighted_tokens": offline_weighted,
            "online_embedding_weighted_tokens": online_embedding_weighted,
            "embedding_cost": TODO,
            "hops_without_usage": hops_without_usage,
        },
        "items": per_item,
    }
    if policy == "B3c":
        cosines = [float(r["cosine"]) for r in success if r.get("cosine") is not None]
        failed_embeddings = [r for r in rows if _embedding_failed(r)]
        report["decisions"] = {
            "agreement": sum(
                str(r["tier"]) == str(decisions[str(r["item_id"])][0]) for r in success
            ),
            "n_compared": len(success),
            "embedding_errors": len(failed_embeddings),
            "fallback_successes": sum(_successful(r) for r in failed_embeddings),
            "cosine_n": len(cosines),
            "cosine_mean": _mean(cosines) if cosines else None,
            "cosine_min": min(cosines) if cosines else None,
        }
    return report


def analyze(
    *,
    rows: Sequence[Obj],
    items: Sequence[RouteItem],
    lookup: Lookup,
    decisions: Mapping[str, Sequence[Any]],
    components: Mapping[str, int],
    prices: Mapping[str, TierPricing],
    run_summary: Mapping[str, Any],
    n_resamples: int = N_RESAMPLES,
) -> Obj:
    """Run comparisons 1-6 of the T02 protocol on successful, matched requests only."""
    by_id = {it.item_id: it for it in items}
    by_policy = _validate_rows(rows, by_id)
    stopped = run_summary.get("stop") is not None
    return {
        "scorer_version": SCORER_VERSION,
        "agent_scoring": "first_step",
        "margin_points": MARGIN,
        "bootstrap": {"n_resamples": n_resamples, "seed": SEED, "confidence": 0.95},
        "run": {
            "stop": run_summary.get("stop"),
            "weighted_tokens": run_summary.get("weighted_tokens"),
            "unconfirmed_reserved": run_summary.get("unconfirmed"),
            "errors": run_summary.get("errors"),
            "finished": run_summary.get("finished"),
            "capacity_retries": run_summary.get("capacity_retries"),
            "capacity_wait_s": run_summary.get("capacity_wait_s"),
        },
        "policies": {
            policy: _policy_report(
                policy,
                by_policy[policy],
                by_id,
                lookup,
                decisions,
                components,
                prices,
                stopped=stopped,
                n_resamples=n_resamples,
            )
            for policy in POLICIES
        },
    }


def _fmt(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}".replace(".", ",")


def render_markdown(result: Mapping[str, Any]) -> list[str]:
    """Turkish summary tables; per-item rows stay in the JSON output."""
    run = result["run"]
    lines = [
        "# Faz 1.7 · T02 çevrimiçi ve çevrimdışı karşılaştırma",
        "",
        f"Uyum ölçütü: birincil farkın %95 GA'sı [-3, +3] puan içinde. Scorer "
        f"{result['scorer_version']}, ajanlar `first_step`. Koşu durumu: "
        f"`{run['stop'] or 'tamamlandı'}`, ağırlıklı token {_fmt(run['weighted_tokens'])}.",
        "",
        "| Yapılandırma | Başarılı / hedef | Çevrimiçi − çevrimdışı makro | %95 GA | Durum "
        "| Yalnız tekrar 0 farkı |",
        "| --- | ---: | ---: | --- | --- | ---: |",
    ]
    for policy, rep in result["policies"].items():
        primary, sens = rep["primary"], rep["sensitivity_repeat0"]
        lines.append(
            f"| {policy} | {rep['n_success']} / {rep['n_target']} | {_fmt(primary['mean_diff'])} "
            f"| [{_fmt(primary['ci_low'])}, {_fmt(primary['ci_high'])}] "
            f"| {STATUS_TR[primary['status']]} | {_fmt(sens['mean_diff'])} |"
        )
    lines += [
        "",
        "## Makro puanlar ve katmanlar",
        "",
        "| Yapılandırma | Çevrimiçi | Çevrimdışı referans | Simülatörün kendi yolu "
        "| Çevrimiçi katmanlar | Çevrimdışı katmanlar (3 tekrar) |",
        "| --- | ---: | ---: | ---: | --- | --- |",
    ]
    for policy, rep in result["policies"].items():
        m, t = rep["macro"], rep["tiers"]
        lines.append(
            f"| {policy} | {_fmt(m['online'])} | {_fmt(m['offline_reference'])} "
            f"| {_fmt(m['offline_own_path'])} | {_tiers(t['online'])} "
            f"| {_tiers(t['offline_repeats'])} |"
        )
    lines += [
        "",
        "## Maliyet (aynı başarılı öğeler)",
        "",
        "| Yapılandırma | Çevrimiçi CR | Çevrimdışı CR | Fark | Çevrimiçi ham sohbet token "
        "| Çevrimdışı ham token | Sohbet ağırlıklı token | Embedding ağırlıklı token |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for policy, rep in result["policies"].items():
        c = rep["cost"]
        lines.append(
            f"| {policy} | {_fmt(c['online_cr'], 4)} | {_fmt(c['offline_cr'], 4)} "
            f"| {_fmt(c['diff_cr'], 4)} | {c['online_chat_raw_tokens']} "
            f"| {_fmt(c['offline_raw_tokens'])} | {_fmt(c['online_chat_weighted_tokens'])} "
            f"| {_fmt(c['online_embedding_weighted_tokens'])} |"
        )
    lines.append("")
    lines.append(
        f"Embedding fiyatı bilinmiyor: {TODO}. Ham token sayıları önbellek indiriminden "
        "bağımsızdır; ağırlıklı token farkları önek önbelleği isabetlerini yansıtır."
    )
    lines.append(
        f"Kapasite yeniden denemesi: {run.get('capacity_retries')}, toplam bekleme "
        f"{_fmt(run.get('capacity_wait_s'))} sn."
    )
    decisions = result["policies"]["B3c"].get("decisions")
    if decisions:
        lines += [
            "",
            "## B3c karar uyumu",
            "",
            f"- Sabit kararla aynı katman: {decisions['agreement']} / {decisions['n_compared']}",
            f"- Embedding hatası: {decisions['embedding_errors']}, başarılı yedek yanıt: "
            f"{decisions['fallback_successes']}",
            f"- Kosinüs (n={decisions['cosine_n']}): ortalama "
            f"{_fmt(decisions['cosine_mean'], 4)}, en düşük {_fmt(decisions['cosine_min'], 4)}",
        ]
    return lines


def _tiers(counts: Mapping[str, int]) -> str:
    return ", ".join(f"{t} {counts[t]}" for t in TIERS if t in counts) or "—"


def _read_jsonl(path: Path) -> list[Obj]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main(argv: Sequence[str] | None = None) -> int:
    from scripts.t02_online import ROOT, load_inputs

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument(
        "--corrected-data",
        type=Path,
        help="Score against the golds of this later train/val version instead of the pinned one",
    )
    args = parser.parse_args(argv)
    if args.out_dir.exists():
        parser.error(f"Refusing to reuse existing output directory: {args.out_dir}")
    responses = args.run_dir / "responses.jsonl"
    data = load_inputs()
    items, rows = data.items, _read_jsonl(responses)
    if args.corrected_data is not None:
        items, rows = with_corrected_golds(items, rows, load_route_items(args.corrected_data))
    result = analyze(
        rows=rows,
        items=items,
        lookup=data.ctx.record,
        decisions=data.decisions,
        components=data.components,
        prices=data.ctx.tiers,
        run_summary=json.loads((args.run_dir / "summary.json").read_text(encoding="utf-8")),
    )
    result["inputs"] = {
        "run_dir": args.run_dir.as_posix(),
        "responses_sha256": hashlib.sha256(responses.read_bytes()).hexdigest(),
    }
    if args.corrected_data is not None:
        result["inputs"]["corrected_data"] = args.corrected_data.as_posix()
    args.out_dir.mkdir(parents=True)
    with (args.out_dir / "t02_analysis.json").open("x", encoding="utf-8", newline="\n") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")
    with (args.out_dir / "README.md").open("x", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(render_markdown(result)) + "\n")
    logger.info("Wrote T02 comparison to %s", args.out_dir)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
