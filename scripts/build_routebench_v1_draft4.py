"""Build `TR-RouteBench v1_draft4`: minimal-span `extraction` gold answers (owner option 1).

`v1_draft3` extraction gold answers were copied from the source text with case suffixes and
trailing predicates (e.g. "Emre Yalçın'a devredildi"), while the prompts ask for the bare
answer ("Yalnızca cevabı yaz; cümle kurma."). Token F1 then fails correct bare answers.

Two steps, both independent of any model output on the benchmark:

1. `propose`: the dataset's generator model (`deepseek-v4.1-flash`, temperature 0) proposes a
   minimal span for every extraction item from its question and old gold answer only.
2. `build`: each proposal is accepted only if it is a word-start substring of the old gold whose
   cut-off remainder is an apostrophe suffix or a Turkish case/possessive suffix (so it stays
   verbatim in the text). Reviewed manual decisions are applied on top: text corrections for
   wrong golds and span overrides where the LLM over-trimmed (e.g. "kaç X" keeps X). The
   resulting fix list is written as data, then applied deterministically to `v1_draft3`.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import re
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.sim.routebench import (
    DEFAULT_MODEL,
    GenerationConfig,
    _call_chat_completion,
    _RunState,
    resolve_evren_credentials,
)

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.format_classification_v1_draft3 import (  # noqa: E402
    build_train_val_subset_and_manifest,
)

logger = logging.getLogger(__name__)

FixMethod = Literal[
    "minimal_span_llm", "manual_text_correction", "manual_span_override", "unchanged"
]
CorrectionKind = Literal["text_correction", "span_override"]

_APOSTROPHES = ("'", "’")
# Remainders that may be cut from the last kept word: Turkish case, possessive and `-ki` endings.
_SUFFIX_REMAINDER_RE = re.compile(
    r"^(?:[yn]?[aeıiuü]|[dt][ae]|n[dt][ae]|[dt][ae]n|n[dt][ae]n|n?[ıiuü]n|y?l[ae]|(?:n?[dt][ae])?ki)$"
)
_ALNUM_RE = re.compile(r"\w", flags=re.UNICODE)

PROMPT_TEMPLATE = """Aşağıdaki her öğede bir soru ve metinden birebir alınmış bir altın cevap var.
Görevin: altın cevabı, soruyu yanıtlayan EN KISA ifadeye indirmek. Sorular "Yalnızca cevabı yaz;
cümle kurma." talimatıyla soruluyor.

Kurallar:
1. Yeni cevap, altın cevabın içinden birebir alınmış KESİNTİSİZ bir parça olmalı. Sözcük ekleme,
   değiştirme, yeniden sıralama yapma; yalnızca baştan/sondan sözcük ve sözcük sonundan ek at.
2. Özel adlardan sonra kesme işaretiyle gelen ekleri at (Ahmet'e -> Ahmet, 5 Mayıs'ta -> 5 Mayıs).
3. Ad öbeğinin sonundaki hâl eklerini at (birimine -> birimi, şubesinden -> şubesi, liraya -> lira).
4. Soruyu tekrar eden yüklemleri ve sondaki bağlaçları at (devredildi, ertelendi, uzatıldı,
   tespit etti, kadar, itibaren, sonraki, için, nedeniyle).
5. "kim/kime" -> yalnızca ad; "ne zaman/hangi tarih" -> yalnızca tarih; "kaç/ne kadar" -> sayı,
   ölçü birimi soruda geçiyorsa birimi de at; "hangi X" -> ayırt edici ifade ve X (ör. 3. blok).
6. Gerekçe sorularında gerekçe öbeğini koru; yalnızca sondaki bağlacı ve soruyu tekrar eden
   yüklemi at. Zaten en kısa olan cevabı aynen döndür.

Örnekler (bu veri kümesinden değil):
- Soru: Rapor kime iletildi? | Altın: Ayşe Kara'ya iletildi -> Ayşe Kara
- Soru: Kaç adet bilgisayar alındı? | Altın: 40 adet -> 40
- Soru: Dosya hangi birime gönderildi? | Altın: insan kaynakları birimine -> insan kaynakları birimi
- Soru: Toplantı ne zamana ertelendi? | Altın: 9 Ekim'e ertelendi -> 9 Ekim

Yalnızca şu biçimde geçerli bir JSON nesnesi döndür: {{"<id>": "<yeni cevap>", ...}}

Öğeler:
{items_json}
"""

PROMPT_TEMPLATE_SHA256 = hashlib.sha256(PROMPT_TEMPLATE.encode("utf-8")).hexdigest()


class GoldFix(BaseModel):
    """One extraction gold decision recorded as data (`extraction_gold_fixes_v1_draft4.jsonl`)."""

    item_id: str
    old_gold: str
    new_gold: str
    method: FixMethod
    proposal: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ManualCorrection:
    """A reviewed gold decision.

    `text_correction`: the old gold is wrong; `new_gold` must be verbatim in the prompt.
    `span_override`: the LLM span was over-trimmed or inconsistent; `new_gold` must be a valid
    minimal span of the old gold (or the old gold itself, which keeps it unchanged).
    """

    new_gold: str
    reason: str
    kind: CorrectionKind = "text_correction"


# Verified against the source text during the 2026-12-10 unsolvable-extraction review.
MANUAL_CORRECTIONS: dict[str, ManualCorrection] = {
    "rb1-ext-062-04": ManualCorrection(
        new_gold="25.09.2025",
        reason="Metin sayımın 25.09.2025'te iptal edildiğini söylüyor; 30.09.2025 sayımın "
        "planlandığı tarih.",
    ),
    "rb1-ext-026-01": ManualCorrection(
        new_gold="İlk revizyon",
        reason="Soru revizyonu soruyor; eski altın cevap revizyonun tarihiydi.",
    ),
    "rb1-ext-147-04": ManualCorrection(
        new_gold="bakım tamamlanana kadar",
        reason="Metin tramvayın 'bakım tamamlanana kadar' seferden çekildiğini söylüyor; "
        "14 Mart yalnızca planlanan değişim tarihi.",
    ),
}

# 2026-12-10 review of all LLM spans (before any relabeling): "kaç X" answers keep the counted
# noun X, because bag-of-words F1 fails "N" vs "N X" in either direction and the LLM was
# inconsistent ("72 saat" kept, "24 saate" -> "24").
_KEEP_UNIT = "'kaç X' sorusunda sayılan ad (birim) korunur; LLM tutarsız biçimde atmıştı."
_UNIT_SPANS: dict[str, str] = {
    "rb1-ext-030-03": "15 kişi",
    "rb1-ext-058-01": "25 oda",
    "rb1-ext-066-01": "18 ay",
    "rb1-ext-070-01": "24 saat",
    "rb1-ext-072-01": "iki personel",
    "rb1-ext-110-04": "48 saat",
    "rb1-ext-132-03": "iki personel",
    "rb1-ext-147-01": "8 adet",
    "rb1-ext-154-01": "24 saat",
    "rb1-ext-155-01": "10 güç kaynağı",
    "rb1-ext-160-02": "iki kişi",
    "rb1-ext-170-01": "45 gün",
    "rb1-ext-178-02": "350 adet",
    "rb1-ext-198-02": "9 ay",
    # Old gold is already the minimal "N X" span: keep it.
    "rb1-ext-033-01": "12 adet",
    "rb1-ext-139-03": "85 puan",
    "rb1-ext-150-02": "2.000 adet",
}
SPAN_OVERRIDES: dict[str, ManualCorrection] = {
    item_id: ManualCorrection(new_gold=span, reason=_KEEP_UNIT, kind="span_override")
    for item_id, span in _UNIT_SPANS.items()
} | {
    "rb1-ext-087-04": ManualCorrection(
        new_gold="iptal edildi",
        reason="Soru tatbikatın durumunu soruyor; cevap yüklemdir, özne soruyu tekrar ediyor.",
        kind="span_override",
    ),
    "rb1-ext-102-02": ManualCorrection(
        new_gold="birinci revizyon",
        reason="Soru revizyonu soruyor; LLM yalnızca revizyon tarihini bırakmıştı.",
        kind="span_override",
    ),
    "rb1-ext-151-03": ManualCorrection(
        new_gold="ikinci ünite",
        reason="Soru 'hangi ünite' diye soruyor; 'kalibrasyonu' soruyu tekrar ediyor.",
        kind="span_override",
    ),
}


def is_valid_minimal_span(old: str, new: str, *, prompt: str) -> bool:
    """Accept `new` only if it is a safe trimmed span of `old` that is verbatim in `prompt`."""
    candidate = new.strip()
    if not candidate or _ALNUM_RE.search(candidate) is None or len(candidate) > len(old):
        return False
    if candidate not in prompt:
        return False
    start = 0
    while True:
        idx = old.find(candidate, start)
        if idx < 0:
            return False
        if _span_boundaries_ok(old, idx, idx + len(candidate)):
            return True
        start = idx + 1


def _span_boundaries_ok(old: str, begin: int, end: int) -> bool:
    if begin > 0 and not old[begin - 1].isspace():
        return False
    if end == len(old) or old[end].isspace():
        return True
    next_space = len(old)
    for pos in range(end, len(old)):
        if old[pos].isspace():
            next_space = pos
            break
    remainder = old[end:next_space]
    if remainder[0] in _APOSTROPHES:
        return True
    if any(ch in remainder for ch in _APOSTROPHES):
        return False
    return _SUFFIX_REMAINDER_RE.fullmatch(remainder) is not None


def extract_question(prompt: str) -> str:
    """Return the `Soru:` line content of an extraction prompt."""
    for line in prompt.splitlines():
        if line.startswith("Soru:"):
            return line[len("Soru:") :].strip()
    msg = "Extraction prompt has no 'Soru:' line"
    raise ValueError(msg)


def parse_proposals(content: str, *, expected_ids: Sequence[str]) -> dict[str, str]:
    """Parse a `{id: span}` JSON object, keeping only expected ids with string values."""
    raw = json.loads(content)
    if not isinstance(raw, dict):
        msg = "Expected a JSON object of {id: span}"
        raise ValueError(msg)
    wanted = set(expected_ids)
    return {k: v for k, v in raw.items() if k in wanted and isinstance(v, str)}


def build_gold_fixes(
    items: Sequence[RouteItem],
    proposals: Mapping[str, str],
    manual: Mapping[str, ManualCorrection],
) -> list[GoldFix]:
    """Decide the new gold for every extraction item (manual > valid proposal > unchanged)."""
    fixes: list[GoldFix] = []
    for item in items:
        old = item.gold_answer
        proposal = proposals.get(item.item_id)
        correction = manual.get(item.item_id)
        if correction is not None and correction.kind == "span_override":
            fixes.append(_span_override_fix(item, old, proposal, correction))
            continue
        if correction is not None:
            if correction.new_gold not in item.prompt:
                msg = f"Manual correction for {item.item_id} is not verbatim in the prompt"
                raise ValueError(msg)
            fixes.append(
                GoldFix(
                    item_id=item.item_id,
                    old_gold=old,
                    new_gold=correction.new_gold,
                    method="manual_text_correction",
                    proposal=proposal,
                    reason=correction.reason,
                )
            )
            continue
        if proposal is None:
            fixes.append(
                GoldFix(
                    item_id=item.item_id,
                    old_gold=old,
                    new_gold=old,
                    method="unchanged",
                    reason="no_proposal",
                )
            )
            continue
        candidate = proposal.strip()
        if candidate == old:
            fixes.append(
                GoldFix(item_id=item.item_id, old_gold=old, new_gold=old, method="unchanged")
            )
        elif is_valid_minimal_span(old, candidate, prompt=item.prompt):
            fixes.append(
                GoldFix(
                    item_id=item.item_id,
                    old_gold=old,
                    new_gold=candidate,
                    method="minimal_span_llm",
                    proposal=proposal,
                )
            )
        else:
            fixes.append(
                GoldFix(
                    item_id=item.item_id,
                    old_gold=old,
                    new_gold=old,
                    method="unchanged",
                    proposal=proposal,
                    reason="rejected_invalid_span",
                )
            )
    return fixes


def _span_override_fix(
    item: RouteItem, old: str, proposal: str | None, correction: ManualCorrection
) -> GoldFix:
    if correction.new_gold == old:
        return GoldFix(
            item_id=item.item_id,
            old_gold=old,
            new_gold=old,
            method="unchanged",
            proposal=proposal,
            reason=f"manual_keep: {correction.reason}",
        )
    if not is_valid_minimal_span(old, correction.new_gold, prompt=item.prompt):
        msg = f"invalid span override for {item.item_id}: {correction.new_gold!r}"
        raise ValueError(msg)
    return GoldFix(
        item_id=item.item_id,
        old_gold=old,
        new_gold=correction.new_gold,
        method="manual_span_override",
        proposal=proposal,
        reason=correction.reason,
    )


def apply_gold_fixes(src: Path, dst: Path, fixes: Sequence[GoldFix]) -> dict[str, Any]:
    """Write `dst` from `src`, replacing only fixed extraction `gold_answer` values."""
    if src.resolve() == dst.resolve():
        msg = f"Refusing in-place overwrite of archived dataset {src}"
        raise ValueError(msg)
    by_id = {fix.item_id: fix for fix in fixes}
    seen: set[str] = set()
    out_lines: list[str] = []
    changed = 0
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("package") != "extraction":
            out_lines.append(line)
            continue
        item_id = str(record["item_id"])
        fix = by_id.get(item_id)
        if fix is None:
            msg = f"missing fix for extraction item {item_id}"
            raise ValueError(msg)
        seen.add(item_id)
        if record["gold_answer"] != fix.old_gold:
            msg = f"old_gold mismatch for {item_id}: fix list built from another dataset"
            raise ValueError(msg)
        if fix.new_gold == fix.old_gold:
            out_lines.append(line)
            continue
        record["gold_answer"] = fix.new_gold
        out_lines.append(json.dumps(record, ensure_ascii=False))
        changed += 1
    unknown = sorted(set(by_id) - seen)
    if unknown:
        msg = f"Fix list has unknown item ids: {unknown[:5]}"
        raise ValueError(msg)
    payload = ("\n".join(out_lines) + "\n").encode("utf-8")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(payload)
    return {
        "dst": dst.as_posix(),
        "changed": changed,
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


async def propose_minimal_spans(
    items: Sequence[RouteItem],
    *,
    base_url: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
    batch_size: int = 20,
    concurrency: int = 2,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Ask the generator model for minimal spans in batches (temperature 0, no thinking)."""
    cfg = GenerationConfig(
        base_url=base_url, api_key=api_key, model=model, temperature=0.0, max_tokens=2048
    )
    state = _RunState()
    semaphore = asyncio.Semaphore(concurrency)
    batches = [list(items[i : i + batch_size]) for i in range(0, len(items), batch_size)]
    proposals: dict[str, str] = {}

    async def run_batch(client: httpx.AsyncClient, batch: list[RouteItem]) -> None:
        payload = [
            {"id": it.item_id, "soru": extract_question(it.prompt), "altin_cevap": it.gold_answer}
            for it in batch
        ]
        prompt = PROMPT_TEMPLATE.format(
            items_json=json.dumps(payload, ensure_ascii=False, indent=1)
        )
        async with semaphore:
            content, _, t_in, t_out, _, _ = await _call_chat_completion(client, cfg, prompt, state)
        state.tokens_in += t_in
        state.tokens_out += t_out
        try:
            proposals.update(parse_proposals(content, expected_ids=[it.item_id for it in batch]))
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("Unparseable proposal batch (%d items): %s", len(batch), exc)

    async with httpx.AsyncClient(transport=transport) as client:
        await asyncio.gather(*(run_batch(client, batch) for batch in batches))

    meta: dict[str, Any] = {
        "created_at": datetime.now(UTC).isoformat(),
        "model": model,
        "model_revision": state.expected_revision,
        "temperature": 0.0,
        "batch_size": batch_size,
        "calls": len(batches),
        "tokens_in": state.tokens_in,
        "tokens_out": state.tokens_out,
        "prompt_template_sha256": PROMPT_TEMPLATE_SHA256,
        "proposals": len(proposals),
        "items": len(items),
    }
    return proposals, meta


def _extraction_items(path: Path) -> list[RouteItem]:
    return [it for it in load_route_items(path) if it.package == "extraction"]


def cmd_propose(args: argparse.Namespace) -> int:
    """Network step: write `{meta, proposals}` JSON to `args.out`."""
    items = _extraction_items(args.data)
    base_url, api_key = resolve_evren_credentials(args.env_file)
    proposals, meta = asyncio.run(
        propose_minimal_spans(items, base_url=base_url, api_key=api_key, batch_size=args.batch_size)
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps({"meta": meta, "proposals": proposals}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )
    logger.info("Wrote %d/%d proposals to %s", len(proposals), len(items), args.out)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    """Deterministic step: fixes file + `v1_draft4` + train/val subset + split manifest."""
    raw = json.loads(args.proposals.read_text(encoding="utf-8"))
    proposals: dict[str, str] = raw["proposals"]
    items = _extraction_items(args.src)
    overlap = MANUAL_CORRECTIONS.keys() & SPAN_OVERRIDES.keys()
    if overlap:
        msg = f"Items listed both as text correction and span override: {sorted(overlap)}"
        raise ValueError(msg)
    fixes = build_gold_fixes(items, proposals, MANUAL_CORRECTIONS | SPAN_OVERRIDES)

    args.fixes_out.parent.mkdir(parents=True, exist_ok=True)
    args.fixes_out.write_bytes(
        "".join(fix.model_dump_json() + "\n" for fix in fixes).encode("utf-8")
    )
    methods = Counter(fix.method for fix in fixes)
    reasons = Counter(fix.reason for fix in fixes if fix.method == "unchanged" and fix.reason)
    meta_out = args.fixes_out.with_suffix(".meta.json")
    meta_out.write_bytes(
        (
            json.dumps(
                {
                    "proposal_meta": raw["meta"],
                    "src": args.src.as_posix(),
                    "src_sha256": hashlib.sha256(args.src.read_bytes()).hexdigest(),
                    "methods": dict(methods),
                    "unchanged_reasons": dict(reasons),
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
    )
    tx = apply_gold_fixes(args.src, args.dst, fixes)
    split = build_train_val_subset_and_manifest(
        args.dst,
        args.train_val_out,
        args.manifest_out,
        reference_manifest_path=args.ref_manifest,
        seed=args.seed,
    )
    logger.info("Fix methods: %s; unchanged reasons: %s", dict(methods), dict(reasons))
    logger.info("Generated %s (changed=%d, sha256=%s)", args.dst, tx["changed"], tx["sha256"])
    logger.info(
        "Generated %s (%d items, sha256=%s); membership preserved",
        args.train_val_out,
        split["train_val_count"],
        split["train_val_sha256"],
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser with `propose` and `build` subcommands."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("propose", help="Ask the generator model for minimal spans (EVREN).")
    p.add_argument("--data", type=Path, default=Path("data/routebench/v1_draft3.jsonl"))
    p.add_argument("--out", type=Path, default=Path("runs/gold-minimization/proposals.json"))
    p.add_argument("--env-file", type=Path, default=Path(".env"))
    p.add_argument("--batch-size", type=int, default=20)

    b = sub.add_parser("build", help="Validate proposals and build v1_draft4 deterministically.")
    b.add_argument("--proposals", type=Path, default=Path("runs/gold-minimization/proposals.json"))
    b.add_argument("--src", type=Path, default=Path("data/routebench/v1_draft3.jsonl"))
    b.add_argument("--dst", type=Path, default=Path("data/routebench/v1_draft4.jsonl"))
    b.add_argument(
        "--fixes-out",
        type=Path,
        default=Path("data/routebench/extraction_gold_fixes_v1_draft4.jsonl"),
    )
    b.add_argument(
        "--train-val-out",
        type=Path,
        default=Path("data/routebench/train_val_1768_v1_draft4.jsonl"),
    )
    b.add_argument(
        "--manifest-out",
        type=Path,
        default=Path("data/routebench/split_manifest_v1_draft4.json"),
    )
    b.add_argument(
        "--ref-manifest",
        type=Path,
        default=Path("data/routebench/split_manifest_v1_draft3.json"),
    )
    b.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    try:
        if args.command == "propose":
            return cmd_propose(args)
        return cmd_build(args)
    except (FileNotFoundError, KeyError, ValueError, RuntimeError) as exc:
        logger.error("v1_draft4 build failed: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
