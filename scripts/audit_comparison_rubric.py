"""Offline rubric-vs-gold consistency audit across all RouteBench `comparison` items (Kart M)."""

from __future__ import annotations

import argparse
import logging
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sayzek.sim import RouteItem, split_route_items
from sayzek.sim.b0_b1 import load_route_items

logger = logging.getLogger(__name__)

DEFAULT_DATASET = Path("data/routebench/v1_draft3.jsonl")
DEFAULT_REPORT = Path("docs/reports/olcumler/2026-12-07-comparison-rubrik-tutarlilik/README.md")

_SPLITS: tuple[str, ...] = ("train", "val", "test")
_DIFFICULTIES: tuple[str, ...] = ("easy", "medium", "hard")
_RULES: tuple[str, ...] = ("superlative_mismatch", "missing_number", "missing_entity")

_LABEL_NUMBER_RE = re.compile(
    r"\b(?:Kaynak|Sürüm|Teklif|Bölüm|Madde|Aşama|Seçenek|Adım|Grup|Hat|Vinç|Bina|Blok|Depo|"
    r"Kazan|Türbin|Ünite|Sınıf|Çeyrek|Kat)\s+(\d+)\b",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"(?<!\w)(?:%\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?!\w)")
_NUMBER_UNIT_RE = re.compile(
    r"(?:%\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*"
    r"(iş\s+günü|gün|saat|dakika|dk|hafta|ay|yıl|tl|usd|eur|kwh/m³|kwh|mwh|kw|mw|puan|%|adet|"
    r"kişi|ton|kg|lt|litre|m³|m2|m²|km|metre|palet|talep|tatbikat|kez|sefer)?",
    re.IGNORECASE,
)

# Strictly comparative superlatives (`en az` / `en fazla` / `en çok` excluded).
_MAX_SUPERLATIVES: tuple[str, ...] = (
    "en uzun",
    "en yüksek",
    "en büyük",
    "en yavaş",
    "en geç",
    "en pahalı",
    "en ağır",
    "en geniş",
    "en sıkı",
)
_MIN_SUPERLATIVES: tuple[str, ...] = (
    "en kısa",
    "en düşük",
    "en küçük",
    "en hızlı",
    "en erken",
    "en ucuz",
    "en hafif",
    "en dar",
    "en esnek",
)

_ENTITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("kaynak", re.compile(r"\bKaynak\s+[1-9]\b", re.IGNORECASE)),
    ("teklif", re.compile(r"\bTeklif\s+[A-ZÇĞİÖŞÜ1-9]\b", re.IGNORECASE)),
    ("surum", re.compile(r"\bSürüm\s+[A-ZÇĞİÖŞÜ1-9]\b", re.IGNORECASE)),
    ("firma", re.compile(r"\bFirma\s+[A-ZÇĞİÖŞÜ1-9]\b", re.IGNORECASE)),
    (
        "bolge_sube",
        re.compile(
            r"\b([A-ZÇĞİÖŞÜ][a-zçğıöşü]+"
            r"(?:\s+(?!Bölge\b|Bölgesi\b|Şube\b|Şubesi\b|Fabrikası\b|Tesisi\b|Deposu\b)"
            r"[A-ZÇĞİÖŞÜ][a-zçğıöşü]+)?)\s+"
            r"(?:Bölge\s+Şubesi|Bölgesi|Bölge|Şubesi|Şube|Fabrikası|Tesisi|Deposu)\b"
        ),
    ),
)
_GENERIC_LOCATION_WORDS: frozenset[str] = frozenset(
    {"iki", "her", "diğer", "tüm", "aynı", "bu", "bir", "söz", "ilgili", "yeni", "eski"}
)


@dataclass(frozen=True)
class ConsistencyFlag:
    """Single rubric-vs-gold consistency finding on a comparison item."""

    item_id: str
    split: str
    difficulty: str
    rule: str
    rubric_idx: int
    detail: str
    rubric_excerpt: str
    gold_excerpt: str
    subkind: str = ""


@dataclass(frozen=True)
class AuditReport:
    """Aggregate consistency audit statistics and individual flags."""

    total_comparison: int
    counts_by_split: dict[str, int]
    counts_by_difficulty: dict[str, int]
    flagged_items_by_split: dict[str, int]
    flagged_items_by_difficulty: dict[str, int]
    flagged_items_by_split_and_difficulty: dict[tuple[str, str], int]
    flagged_items_by_rule: dict[str, int]
    flagged_items_by_rule_and_split: dict[tuple[str, str], int]
    missing_entity_by_subkind: dict[str, int]
    flags: tuple[ConsistencyFlag, ...]


def normalize_turkish_lower(text: str) -> str:
    """Lowercase Turkish text preserving dotted `İ -> i` and dotless `I -> ı`."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def _parse_number_token(token: str) -> float:
    cleaned = token.strip().lstrip("%").strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", cleaned):
        cleaned = cleaned.replace(".", "").replace(",", ".")
    elif "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    return float(cleaned)


def _extract_numbers(text: str, *, strip_labels: bool = True) -> set[float]:
    source = _LABEL_NUMBER_RE.sub(" ", text) if strip_labels else text
    values: set[float] = set()
    for match in _NUMBER_RE.finditer(source):
        try:
            values.add(_parse_number_token(match.group(1)))
        except ValueError:
            continue
    return values


def _normalize_unit(raw_full: str, raw_unit: str | None) -> str:
    if raw_full.lstrip().startswith("%"):
        return "%"
    unit = re.sub(r"\s+", " ", (raw_unit or "").strip().lower())
    if unit == "dk":
        return "dakika"
    if unit in {"günü", "günlük"}:
        return "gün"
    return unit


def _extract_number_units(text: str) -> list[tuple[float, str]]:
    cleaned = _LABEL_NUMBER_RE.sub(" ", text)
    out: list[tuple[float, str]] = []
    for match in _NUMBER_UNIT_RE.finditer(cleaned):
        raw_full = match.group(0)
        num_str = match.group(1)
        unit = _normalize_unit(raw_full, match.group(2))
        try:
            out.append((_parse_number_token(num_str), unit))
        except ValueError:
            continue
    return out


def _single_line_excerpt(text: str, limit: int = 120) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1] + "…"


def _format_num(value: float) -> str:
    if value.is_integer():
        return str(int(value))
    return f"{value:g}"


def check_missing_numbers(item: RouteItem, *, split: str) -> list[ConsistencyFlag]:
    """Rule 1: flag numbers appearing in a rubric item that are absent from `gold_answer`."""
    gold_nums = _extract_numbers(item.gold_answer, strip_labels=False)
    flags: list[ConsistencyFlag] = []
    for idx, criterion in enumerate(item.rubric or (), start=1):
        rubric_nums = _extract_numbers(criterion, strip_labels=True)
        missing = sorted(val for val in rubric_nums if all(abs(val - g) > 1e-6 for g in gold_nums))
        if missing:
            flags.append(
                ConsistencyFlag(
                    item_id=item.item_id,
                    split=split,
                    difficulty=item.difficulty or "unknown",
                    rule="missing_number",
                    rubric_idx=idx,
                    detail="Eksik sayı(lar): " + ", ".join(_format_num(v) for v in missing),
                    rubric_excerpt=_single_line_excerpt(criterion),
                    gold_excerpt=_single_line_excerpt(item.gold_answer),
                )
            )
    return flags


def check_superlative_consistency(item: RouteItem, *, split: str) -> list[ConsistencyFlag]:
    """Rule 2: flag superlative claims in rubric contradicted by numbers in `gold_answer`."""
    gold_nu = _extract_number_units(item.gold_answer)
    flags: list[ConsistencyFlag] = []
    for idx, criterion in enumerate(item.rubric or (), start=1):
        lowered = normalize_turkish_lower(criterion)
        has_max = any(word in lowered for word in _MAX_SUPERLATIVES)
        has_min = any(word in lowered for word in _MIN_SUPERLATIVES)
        if not (has_max or has_min):
            continue
        for value, unit in _extract_number_units(criterion):
            same_unit = [
                gval
                for gval, gunit in gold_nu
                if (unit and gunit == unit) or (not unit and not gunit)
            ]
            if len(same_unit) < 2:
                continue
            unit_label = unit or "birimsiz"
            if has_max and not has_min and value < max(same_unit) - 1e-6:
                flags.append(
                    ConsistencyFlag(
                        item_id=item.item_id,
                        split=split,
                        difficulty=item.difficulty or "unknown",
                        rule="superlative_mismatch",
                        rubric_idx=idx,
                        detail=(
                            f"Üstünlük (en yüksek/uzun) iddiası={_format_num(value)} {unit_label}, "
                            f"gold max={_format_num(max(same_unit))} {unit_label}"
                        ),
                        rubric_excerpt=_single_line_excerpt(criterion),
                        gold_excerpt=_single_line_excerpt(item.gold_answer),
                    )
                )
                break
            if has_min and not has_max and value > min(same_unit) + 1e-6:
                flags.append(
                    ConsistencyFlag(
                        item_id=item.item_id,
                        split=split,
                        difficulty=item.difficulty or "unknown",
                        rule="superlative_mismatch",
                        rubric_idx=idx,
                        detail=(
                            f"Üstünlük (en düşük/kısa) iddiası={_format_num(value)} {unit_label}, "
                            f"gold min={_format_num(min(same_unit))} {unit_label}"
                        ),
                        rubric_excerpt=_single_line_excerpt(criterion),
                        gold_excerpt=_single_line_excerpt(item.gold_answer),
                    )
                )
                break
    return flags


def check_missing_entities(item: RouteItem, *, split: str) -> list[ConsistencyFlag]:
    """Rule 3: flag named entities in rubric that are absent from `gold_answer`."""
    gold_norm = normalize_turkish_lower(item.gold_answer)
    flags: list[ConsistencyFlag] = []
    for idx, criterion in enumerate(item.rubric or (), start=1):
        seen: set[tuple[str, str]] = set()
        for kind, pattern in _ENTITY_PATTERNS:
            for match in pattern.finditer(criterion):
                display = match.group(0).strip()
                if kind == "bolge_sube":
                    stem = match.group(1).strip()
                    if normalize_turkish_lower(stem) in _GENERIC_LOCATION_WORDS:
                        continue
                    needle = normalize_turkish_lower(stem)
                else:
                    needle = normalize_turkish_lower(display)
                if (kind, needle) in seen:
                    continue
                seen.add((kind, needle))
                if needle not in gold_norm:
                    flags.append(
                        ConsistencyFlag(
                            item_id=item.item_id,
                            split=split,
                            difficulty=item.difficulty or "unknown",
                            rule="missing_entity",
                            rubric_idx=idx,
                            detail=f"Eksik varlık ({kind}): {display}",
                            rubric_excerpt=_single_line_excerpt(criterion),
                            gold_excerpt=_single_line_excerpt(item.gold_answer),
                            subkind=kind,
                        )
                    )
    return flags


def audit_comparison_items(
    items: Sequence[RouteItem],
    *,
    split_seed: int = 42,
) -> AuditReport:
    """Run all 3 rubric-vs-gold consistency checks across `comparison` items."""
    splits = split_route_items(items, seed=split_seed)
    split_by_id: dict[str, str] = {}
    for split_name in _SPLITS:
        for item in getattr(splits, split_name):
            split_by_id[item.item_id] = split_name

    comp_items = [it for it in items if it.package == "comparison"]
    counts_by_split: Counter[str] = Counter()
    counts_by_difficulty: Counter[str] = Counter()
    all_flags: list[ConsistencyFlag] = []

    for item in sorted(comp_items, key=lambda it: it.item_id):
        split_name = split_by_id[item.item_id]
        diff = item.difficulty or "unknown"
        counts_by_split[split_name] += 1
        counts_by_difficulty[diff] += 1
        all_flags.extend(check_missing_numbers(item, split=split_name))
        all_flags.extend(check_superlative_consistency(item, split=split_name))
        all_flags.extend(check_missing_entities(item, split=split_name))

    item_meta: dict[str, tuple[str, str]] = {
        it.item_id: (split_by_id[it.item_id], it.difficulty or "unknown") for it in comp_items
    }
    flagged_ids = sorted({f.item_id for f in all_flags})

    flagged_by_split: Counter[str] = Counter()
    flagged_by_diff: Counter[str] = Counter()
    flagged_by_split_diff: Counter[tuple[str, str]] = Counter()
    for item_id in flagged_ids:
        sp, df = item_meta[item_id]
        flagged_by_split[sp] += 1
        flagged_by_diff[df] += 1
        flagged_by_split_diff[(sp, df)] += 1

    flagged_by_rule: Counter[str] = Counter()
    flagged_by_rule_split: Counter[tuple[str, str]] = Counter()
    for rule_name in _RULES:
        ids_for_rule = {f.item_id for f in all_flags if f.rule == rule_name}
        flagged_by_rule[rule_name] = len(ids_for_rule)
        for item_id in ids_for_rule:
            sp, _ = item_meta[item_id]
            flagged_by_rule_split[(rule_name, sp)] += 1

    entity_subkinds = Counter(
        f.subkind for f in all_flags if f.rule == "missing_entity" and f.subkind
    )

    return AuditReport(
        total_comparison=len(comp_items),
        counts_by_split=dict(counts_by_split),
        counts_by_difficulty=dict(counts_by_difficulty),
        flagged_items_by_split=dict(flagged_by_split),
        flagged_items_by_difficulty=dict(flagged_by_diff),
        flagged_items_by_split_and_difficulty=dict(flagged_by_split_diff),
        flagged_items_by_rule=dict(flagged_by_rule),
        flagged_items_by_rule_and_split=dict(flagged_by_rule_split),
        missing_entity_by_subkind=dict(entity_subkinds),
        flags=tuple(all_flags),
    )


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("`", "'")


def render_markdown_report(
    report: AuditReport,
    *,
    dataset_path: Path = DEFAULT_DATASET,
    max_examples: int = 20,
) -> str:
    """Render the Turkish Kart M consistency report without quoting any `test` item contents."""
    total_flagged = sum(report.flagged_items_by_split.values())
    total_pct = (
        (100.0 * total_flagged / report.total_comparison) if report.total_comparison else 0.0
    )

    # Prioritized non-test examples only (NEVER quote `test` items; Hard Gate 7).
    rule_priority = {"superlative_mismatch": 0, "missing_number": 1, "missing_entity": 2}
    non_test_flags = [f for f in report.flags if f.split in {"train", "val"}]
    non_test_flags.sort(key=lambda f: (rule_priority.get(f.rule, 9), f.item_id, f.rubric_idx))

    examples: list[ConsistencyFlag] = []
    seen_example_items: set[str] = set()
    for flag in non_test_flags:
        if flag.item_id in seen_example_items:
            continue
        seen_example_items.add(flag.item_id)
        examples.append(flag)
        if len(examples) >= max_examples:
            break

    lines: list[str] = [
        "# Kart M — `comparison` Rubrik–Doğru Cevap Tutarlılık Taraması",
        "",
        "## 1. Kapsam ve Yöntem",
        "",
        f"- **Veri kümesi:** `{dataset_path.as_posix()}` (değiştirilmedi; `0` EVREN API çağrısı).",
        (
            f"- **Taranan öğe sayısı:** **`{report.total_comparison}`** `comparison` öğesi "
            "(`seed=42` T03 bölünmesi)."
        ),
        (
            "- **En az bir kuraldan bayrak alan benzersiz öğe:** "
            f"**`{total_flagged} / {report.total_comparison}` (`%{total_pct:.1f}`)**."
        ),
        "- **Denetim kuralları:**",
        (
            "  1. `missing_number`: Rubrik maddesinde geçen ancak `gold_answer` içinde hiç "
            "bulunmayan sayılar (`Kaynak N`, `Sürüm N` gibi etiket numaraları hariç)."
        ),
        (
            "  2. `superlative_mismatch`: Rubrikteki karşılaştırmalı üstünlük ifadelerinin "
            "(`en uzun/yüksek/büyük/yavaş/geç/pahalı/ağır/geniş/sıkı` ve "
            "`en kısa/düşük/küçük/hızlı/erken/ucuz/hafif/dar/esnek`) `gold_answer` içindeki "
            "aynı birimli değerlerle çelişmesi (koşul/eşik bildiren `en az / en fazla` hariç "
            "tutulmuştur)."
        ),
        (
            "  3. `missing_entity`: Rubrikte geçen varlık adlarının (`Kaynak N`, `Teklif X`, "
            "`Sürüm X`, `Firma X` ve özel `Bölge/Şube/Fabrika/Tesis/Depo` adları) `gold_answer` "
            "metninde geçmemesi."
        ),
        (
            "- **Sert Kapı 7 (`test` gizliliği):** `test` bölünmesindeki şüpheli öğeler "
            "yalnızca toplu sayı olarak raporlanmış; içerikleri veya öğe kimlikleri "
            "alıntılanmamıştır."
        ),
        "",
        "---",
        "",
        "## 2. Bölünme, Zorluk ve Kural Bazında Özet Sayılar",
        "",
        "### Bölünmeye Göre Şüpheli Öğe Sayısı",
        "",
        (
            "| Bölünme | Toplam `comparison` | Şüpheli (Benzersiz) | Oran | `missing_number` "
            "| `superlative_mismatch` | `missing_entity` |"
        ),
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for split_name in _SPLITS:
        tot = report.counts_by_split.get(split_name, 0)
        fl = report.flagged_items_by_split.get(split_name, 0)
        pct = (100.0 * fl / tot) if tot else 0.0
        r1 = report.flagged_items_by_rule_and_split.get(("missing_number", split_name), 0)
        r2 = report.flagged_items_by_rule_and_split.get(("superlative_mismatch", split_name), 0)
        r3 = report.flagged_items_by_rule_and_split.get(("missing_entity", split_name), 0)
        lines.append(f"| `{split_name}` | {tot} | **{fl}** | `%{pct:.1f}` | {r1} | {r2} | {r3} |")
    lines.append(
        f"| **Toplam** | **{report.total_comparison}** | **{total_flagged}** "
        f"| **`%{total_pct:.1f}`** "
        f"| **{report.flagged_items_by_rule.get('missing_number', 0)}** "
        f"| **{report.flagged_items_by_rule.get('superlative_mismatch', 0)}** "
        f"| **{report.flagged_items_by_rule.get('missing_entity', 0)}** |"
    )

    lines.extend(
        [
            "",
            "### Zorluk ve `Bölünme × Zorluk` Kırılımı",
            "",
            (
                "| Zorluk | Toplam `comparison` | Şüpheli (Benzersiz) | Oran "
                "| `train` | `val` | `test` |"
            ),
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for diff in _DIFFICULTIES:
        tot = report.counts_by_difficulty.get(diff, 0)
        fl = report.flagged_items_by_difficulty.get(diff, 0)
        pct = (100.0 * fl / tot) if tot else 0.0
        tr_c = report.flagged_items_by_split_and_difficulty.get(("train", diff), 0)
        va_c = report.flagged_items_by_split_and_difficulty.get(("val", diff), 0)
        te_c = report.flagged_items_by_split_and_difficulty.get(("test", diff), 0)
        lines.append(f"| `{diff}` | {tot} | **{fl}** | `%{pct:.1f}` | {tr_c} | {va_c} | {te_c} |")

    subkind_str = ", ".join(
        f"`{k}`={v}" for k, v in sorted(report.missing_entity_by_subkind.items())
    )
    lines.extend(
        [
            "",
            (
                f"- **`missing_entity` alt tür sayıları (anım sayısı):** {subkind_str or 'yok'}. "
                "*(Not: `kaynak` bayrakları çoğu zaman model cevabında `Kaynak 1/2` etiketi "
                "geçmesi beklenmeyen meta-atıflardan, `bolge_sube`/`teklif`/`surum` bayrakları "
                "ise `gold_answer`'ın yalnızca kazananı yazıp elenen seçeneği dışarıda "
                "bırakmasından veya kısmi rubrik kapsamından kaynaklanır.)*"
            ),
            "",
            "---",
            "",
            f"## 3. İlk {len(examples)} Örnek (Yalnızca `train` ve `val`)",
            "",
            (
                "| # | Öğe Kimliği | Bölünme / Zorluk | Kural "
                "| Kısa Alıntı (`rubric` vs `gold_answer`) |"
            ),
            "| :-: | :--- | :---: | :--- | :--- |",
        ]
    )

    for idx, flag in enumerate(examples, start=1):
        snippet = (
            f"{_escape_md_cell(flag.detail)} · "
            f'**R{flag.rubric_idx}:** "{_escape_md_cell(flag.rubric_excerpt)}" · '
            f'**Gold:** "{_escape_md_cell(flag.gold_excerpt)}"'
        )
        lines.append(
            f"| {idx} | `{flag.item_id}` | `{flag.split}` / `{flag.difficulty}` "
            f"| `{flag.rule}` | {snippet} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. `v1_draft4` İçin Düzeltme Önerisi (Veri Değiştirilmedi)",
            "",
            (
                "- Bu taramada `data/routebench/v1_draft3.jsonl` verisi değiştirilmemiştir; "
                "tüm `test` ve `val`/`train` kayıtları korunmaktadır."
            ),
            "- Bulgular iki ayrı kök nedene ayrılmaktadır:",
            (
                "  1. **Doğrudan çelişki (`superlative_mismatch`):** Örn. `rb1-cmp-050-03` "
                "(`R4`: B'nin 7 iş gününü \"en uzun\" sayarken `gold_answer` A'nın 10 iş günü "
                "olduğunu yazıyor). Az sayıdaki gerçek çelişki mutlaka düzeltilmelidir."
            ),
            (
                "  2. **Rubrik kapsam taşması (`missing_number` / `missing_entity`):** Özellikle "
                "`easy` öğelerde `gold_answer` yalnızca sorulan en iyi seçeneği (ör. `Teklif B: "
                "11.500 TL` veya `2 yıl / 3 yıl`) içerirken, rubrik elenen seçeneklerin "
                "sayısını veya ara farkı (`Teklif A: 12.000 TL`, `1 yıl artış`, "
                "`Sürüm A: 30 dakika`) şart koşmaktadır."
            ),
            (
                "- **Öneri (`v1_draft4` karar konusu):** Etkilenen `comparison` öğeleri (ve "
                "bölünmeleri bozmadan eşlenik `v1_draft4` sürümü üzerinde) ya `gold_answer` "
                "tüm rubrik olgularını kapsayacak biçimde genişletilmeli ya da rubrik sorulmayan "
                "karşıt seçenek/meta-atıf maddelerinden arındırılmalıdır; bu karar `Görev C` "
                "insan doğrulamasıyla birlikte ele alınmalıdır."
            ),
            "",
            "---",
            "",
            "## 5. Raporlama",
            "",
            "1. **Uyarılar:**",
            (
                "   - Eşleştirme kuralları sözcüksel/birimsel kalıplara dayanır; dolayısıyla "
                'eşanlamlı ifadeler (ör. `"diğer teklifler"` yerine `"Teklif A"`) veya tam '
                "tersi cümle içi kapsam dışı farklar kısmen yanlış pozitif üretebilir."
            ),
            (
                '   - `en az` / `en fazla` kalıpları çoğunlukla eşik koşulu (`"en fazla 12 ay"`) '
                "olduğundan kural 2 dışında tutulmuştur."
            ),
            (
                "   - `superlative_mismatch` içindeki 3 bulgudan `rb1-cmp-050-03` gerçek "
                "rubrik–cevap çelişkisidir; `rb1-cmp-053-03` (`7 dk iyileşme` vs `29 dk` toplam "
                "süre aynı `dk` birimini paylaştığı için) ve `rb1-cmp-078-02` (`±%0,02` daha "
                'küçük toleransın "en yüksek doğruluk" anlamına gelmesi nedeniyle) sezgisel '
                "yanlış pozitif örnekleridir (benzer biçimde `#19`/`#20` yuvarlama farkları "
                "`83` vs `83,3` içerir)."
            ),
            "2. **Doğrulayamadıklarım:**",
            (
                "   - Bayrak alan her öğenin gerçek anlamda bozuk mu yoksa yalnızca "
                "rubrik–`gold_answer` ayrıntı düzeyi farkı mı olduğu tüm `comparison` "
                "havuzunda tek tek insan incelemesiyle teyit edilmemiştir."
            ),
            (
                "   - `test` bölünmesindeki bayraklı öğelerin içerikleri Sert Kapı 7 gereği "
                "rapora alıntılanmamıştır."
            ),
            "3. **Test edilmeyen varsayımlar:**",
            (
                "   - Birim normalleştirmesinin (`dakika`/`dk`, `%`, `iş günü`, `TL`, `kWh`) "
                "aynı sayısal ölçekteki tüm karşılaştırma birimlerini kapsadığı varsayılmıştır."
            ),
        ]
    )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI parser for the offline comparison rubric consistency audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-examples", type=int, default=20)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the 652-item comparison consistency audit and write the Markdown report."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    items = load_route_items(args.dataset)
    report = audit_comparison_items(items, split_seed=args.seed)
    markdown = render_markdown_report(
        report, dataset_path=args.dataset, max_examples=args.max_examples
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown)
    total_flagged = sum(report.flagged_items_by_split.values())
    logger.info(
        "Audited %d comparison items: %d unique items flagged (rules=%s), wrote %s",
        report.total_comparison,
        total_flagged,
        report.flagged_items_by_rule,
        args.out,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
