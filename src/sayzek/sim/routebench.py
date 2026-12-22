"""Faz 1.2 TR-RouteBench v1 dataset generation, validation, dedup, backup, and datasheet."""

from __future__ import annotations

import ast
import asyncio
import gzip
import hashlib
import json
import logging
import math
import os
import random
import re
import string
from collections import Counter, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from sayzek.config import load_env_file
from sayzek.normalize import normalize_turkish
from sayzek.sim.b0_b1 import RouteItem, load_route_items
from sayzek.sim.collect import (
    RETRYABLE_STATUS,
    TSI_TZ,
    RevisionDriftError,
    _parse_retry_hint,
)
from sayzek.sim.splits import (
    _char_ngram_tfidf_vectors,
    _normalize_for_dedup,
    find_sparse_cosine_pairs,
)
from sayzek.telemetry import extract_cached_input_tokens

logger = logging.getLogger(__name__)

PackageName = Literal["extraction", "comparison", "numeric", "classification", "agent"]
ScorerType = Literal["em_f1", "rubric", "numeric", "label", "state_match"]

DEFAULT_MODEL = "deepseek-v4.1-flash"
DEFAULT_SEED = 42

EXTRACTION_INSTRUCTION = "Yalnızca cevabı yaz; cümle kurma."
COMPARISON_INSTRUCTION = "Kaynakları karşılaştırarak yalnızca madde madde ve öz yanıtla."
NUMERIC_INSTRUCTION = (
    "Yalnızca sonucu sayı olarak yaz; birim, açıklama veya binlik ayırıcı kullanma."
)
CLASSIFICATION_INSTRUCTION_SUFFIX = "Yalnızca etiketi yaz; başka kelime ekleme."


@dataclass(frozen=True)
class PackagePlanSpec:
    """Planning dimensions per K2+K6+K3 (PREREG §4b)."""

    package: PackageName
    prefix: str
    scorer_type: ScorerType
    n_components: int
    cluster_size: int


PACKAGE_SPECS: dict[PackageName, PackagePlanSpec] = {
    "extraction": PackagePlanSpec("extraction", "ext", "em_f1", 204, 4),
    "comparison": PackagePlanSpec("comparison", "cmp", "rubric", 163, 4),
    "numeric": PackagePlanSpec("numeric", "num", "numeric", 82, 8),
    "classification": PackagePlanSpec("classification", "cls", "label", 123, 4),
    "agent": PackagePlanSpec("agent", "agn", "state_match", 82, 4),
}

_DOMAINS: tuple[str, ...] = (
    "Lojistik ve Depolama",
    "Belediye Ulaşım Hizmetleri",
    "Tarım ve Soğuk Zincir",
    "Yenilenebilir Enerji Bakımı",
    "İmalat ve Kalite Kontrol",
    "E-Ticaret ve Kargo İade",
    "Sağlık Randevu ve Laboratuvar",
    "Kütüphane ve Arşiv Yönetimi",
    "Turizm ve Konaklama Rezervasyonu",
    "Tekstil Tedarik Zinciri",
    "Denizcilik ve Liman İşletmesi",
    "İnşaat ve Şantiye Denetimi",
    "Telekomünikasyon Teknik Destek",
    "Gıda Güvenliği ve Restoran",
    "Eğitim ve Sınav Koordinasyonu",
    "Finansal Muhasebe ve Faturalama",
)

_SUBTOPICS: tuple[str, ...] = (
    "ihale ve teslimat takvimi",
    "vardiya ve görev devri",
    "stok ve raf ömrü takibi",
    "bakım arızası ve yedek parça",
    "müşteri şikâyeti ve tazminat",
    "ekipman kiralama ve sigorta",
    "enerji tüketimi ve verimlilik",
    "bölgesel dağıtım ağı",
    "personel sertifikası ve eğitim",
    "bütçe revizyonu ve kesinti",
    "garanti kapsamı ve değişim",
    "acil durum müdahale planı",
    "kalibrasyon ve ölçüm raporu",
    "sözleşme yenileme ve fesih",
    "gümrük ve belge kontrolü",
    "atık yönetimi ve geri dönüşüm",
)

_PACKAGE_ARCHETYPES: dict[PackageName, tuple[str, ...]] = {
    "extraction": (
        "görev değişikliği ve tarih kayması içeren iç yazışma",
        "iki revizyonlu tedarik sözleşmesi özeti",
        "teknik servis ve parça değişim tutanağı",
        "çok şubeli personel atama ve izin bildirimi",
    ),
    "comparison": (
        "iki şubenin çeyreklik performans raporlarının kıyası",
        "üç tedarikçi teklifinin şartname karşılaştırması",
        "eski ve yeni yönetmelik metinlerinin fark analizi",
        "iki saha denetim raporunun bulgu karşılaştırması",
    ),
    "numeric": (
        "kademeli indirim, vergi veya birim maliyet hesabı",
        "araç hız, mola süresi ve varış zamanı planlaması",
        "güneş/enerji kilovatsaat kademeli tarife ve puant saat faturası",
        "ters yüzde, karışım derişimi veya tarife farkı problemi",
        "depo raf hacmi, koli sığdırma ve doluluk oranı hesabı",
        "vardiya iş yükü, ekip paylaşımı ve tamamlanma süresi",
        "kur dönüşümü, komisyon kesintisi ve net tutar hesabı",
        "basınç, debi veya pompa dolum/boşaltma süresi hesabı",
        "malzeme fire payı, kesim artığı ve ek sipariş adedi",
        "bilet/abonelik kademeli tarife, ek kota ve aşım ücreti",
        "ilaç/çözelti seyreltme, oran orantı ve dozaj hesabı",
        "taşıt yakıt tüketimi, yük ağırlığı etkisi ve menzil hesabı",
        "proje adam-gün bütçesi, gecikme cezası ve erken prim hesabı",
        "gümrük/navlun sigorta bedeli, ardiye günü ve toplam maliyet",
        "palet/konteyner ağırlık sınırı, yük bölme ve navlun ek ücreti",
        "stok devir hızı, güvenlik stoğu ve yeniden sipariş noktası",
    ),
    "classification": (
        "kısa müşteri geri bildirimi ve duygu ayrımı",
        "dolaylı ifade veya ironi içeren destek kaydı",
        "kurumsal duyuru başlığı ve ilgili birim etiketi",
        "denetim bulgusu risk şiddeti sınıflandırması",
        "saha olay bildirimi aciliyet derecelendirmesi",
        "fatura/ödeme itiraz nedeni kategorizasyonu",
        "tedarikçi performans değerlendirme notu tonu",
        "eğitim/sınav başvuru karar gerekçesi ayrımı",
        "lojistik gecikme kök neden etiketi",
        "garanti/hasar kaydı sorumluluk sınıflandırması",
        "iç yazışma gizlilik ve erişim düzeyi etiketi",
        "kalibrasyon sapma kaydı müdahale türü",
        "enerji tüketim anomalisi uyarı sınıfı",
        "gümrük belge eksikliği işlem yönlendirmesi",
        "personel nöbet/izin talebi onay sınıfı",
        "atık ayrıştırma ve geri dönüşüm uyum etiketi",
    ),
    "agent": (
        "depo stok sorgulama, koşullu aktarım ve bildirim akışı",
        "sipariş iptali, iade kontrolü ve ücret iadesi akışı",
        "ekipman arıza kaydı, saha ekibi yönlendirme ve parça tahsisi",
        "kurumsal sözleşme doğrulama, ek protokol tanımlama ve onay kaydı",
        "gümrük beyanname kontrolü, eksik evrak talebi ve sevkiyat izni",
        "laboratuvar numune kabul, analiz başlatma ve sonuç arşivleme",
        "soğuk zincir sıcaklık ihlali tespiti, karantina ve alarm bildirimi",
        "fatura mutabakat kontrolü, kesinti hesaplama ve ödeme emri",
        "sınav salonu kapasite denetimi, gözetmen atama ve oturum kilidi",
        "turizm rezervasyon değişikliği, oda yükseltme ve kupon tanımlama",
        "liman yanaşma sırası kontrolü, kılavuz kaptan atama ve rıhtım onayı",
        "şantiye iş güvenliği ihlal kaydı, durdurma emri ve denetim planı",
        "kütüphane nadir eser ödünç kontrolü, süre uzatma ve ceza tahsilatı",
        "yenilenebilir santral invertör sıfırlama, güç ölçümü ve raporlama",
        "tekstil parti kalite örneklemesi, iade etiketi ve tedarikçi puanlama",
        "tehlikeli atık çıkış izni, taşıyıcı lisans kontrolü ve manifest kaydı",
    ),
}

_VERBOSITY_RE = re.compile(
    r"(?:uzun olmal[ıi]|detayl[ıi] a[cç][ıi]klama|kelime say[ıi]s[ıi]"
    r"|kapsaml[ıi] paragraf|uzun yan[ıi]t|ayr[ıi]nt[ıi]l[ıi] anlat"
    r"|en az \d+ (?:kelime|s[öo]zc[üu]k|c[üu]mle|paragraf|sat[ıi]r|karakter))"
)

_TOOL_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_WORD_RE = re.compile(r"\S+")


class FormulaError(ValueError):
    """Raised when a numeric formula uses disallowed AST nodes or invalid math."""


@dataclass(frozen=True)
class ComponentSlot:
    """Single independent connected component `(template_id, source_group_id)` to generate."""

    package: PackageName
    index: int
    component_id: str
    template_id: str
    source_group_id: str
    scorer_type: ScorerType
    cluster_size: int
    domain: str
    subtopic: str
    scenario_key: str
    archetype: str


class DuplicatePair(BaseModel):
    """Near-duplicate prompt match between two distinct RouteBench components."""

    component_a: str
    item_id_a: str
    component_b: str
    item_id_b: str
    similarity: float


@dataclass(frozen=True)
class GenerationConfig:
    """Runtime configuration for Faz 1.2 TR-RouteBench v1 draft generation."""

    base_url: str
    api_key: str
    model: str = DEFAULT_MODEL
    seed: int = DEFAULT_SEED
    out_path: Path = Path("data/routebench/v1_draft.jsonl")
    numeric_specs_path: Path = Path("data/routebench/numeric_specs_v1.jsonl")
    checkpoint_dir: Path = Path("runs/routebench-v1-checkpoints")
    backup_root: Path = Path("runs/backups/routebench")
    datasheet_path: Path = Path("data/routebench/DATASHEET.md")
    limit_per_package: int | None = None
    packages: tuple[PackageName, ...] | None = None
    base_dataset_path: Path | None = None
    regen_packages: tuple[PackageName, ...] | None = None
    concurrency: int = 6

    def __post_init__(self) -> None:
        if (self.base_dataset_path is None) != (self.regen_packages is None):
            msg = "base_dataset_path and regen_packages must either both be set or both be None"
            raise ValueError(msg)
        if self.regen_packages is not None and not self.regen_packages:
            msg = "regen_packages must be non-empty when base_dataset_path is set"
            raise ValueError(msg)

    temperature: float = 0.65
    max_tokens: int = 4096
    request_timeout_s: float = 120.0
    max_retries: int = 6
    max_validation_retries: int = 3
    base_delay_s: float = 2.0
    max_delay_s: float = 45.0
    max_total_wait_s: float = 240.0
    capacity_window_size: int = 50
    capacity_failure_rate_threshold: float = 0.20
    near_dup_threshold: float = 0.80
    max_dup_repair_rounds: int = 2


class GenerationResult(BaseModel):
    """Summary metrics produced by `generate_routebench_draft`."""

    model: str
    observed_revision: str | None = None
    planned_components: int = 0
    completed_components: int = 0
    resumed_components: int = 0
    generated_components: int = 0
    failed_components: int = 0
    total_items: int = 0
    retries: int = 0
    validation_retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens_in: int = 0
    credits_charged: float = 0.0
    stopped_for_capacity: bool = False
    near_duplicate_pairs_remaining: int = 0
    draft_sha256: str = ""
    numeric_specs_sha256: str = ""
    backup_dir: str = ""
    failures: list[str] = Field(default_factory=list)


def build_component_plan(
    *,
    seed: int = DEFAULT_SEED,
    limit_per_package: int | None = None,
    packages: Sequence[PackageName] | None = None,
) -> list[ComponentSlot]:
    """Build deterministic thematic component slots matching PREREG §4b K2+K6+K3."""
    selected = tuple(packages) if packages is not None else tuple(PACKAGE_SPECS.keys())
    rng = random.Random(seed)
    base_pairs = [(domain, sub) for domain in _DOMAINS for sub in _SUBTOPICS]
    slots: list[ComponentSlot] = []

    for pkg in selected:
        spec = PACKAGE_SPECS[pkg]
        shuffled_pairs = list(base_pairs)
        rng.shuffle(shuffled_pairs)
        archetypes = _PACKAGE_ARCHETYPES[pkg]
        target_count = (
            min(limit_per_package, spec.n_components)
            if limit_per_package is not None
            else spec.n_components
        )
        if target_count > len(shuffled_pairs):
            msg = f"{pkg}: requested {target_count} unique slots, max {len(shuffled_pairs)}"
            raise ValueError(msg)

        for idx in range(1, target_count + 1):
            domain, subtopic = shuffled_pairs[idx - 1]
            archetype = archetypes[(idx - 1) % len(archetypes)]
            slots.append(
                ComponentSlot(
                    package=pkg,
                    index=idx,
                    component_id=f"{spec.prefix}-{idx:03d}",
                    template_id=f"rb1_{spec.prefix}_t{idx:03d}",
                    source_group_id=f"rb1_{spec.prefix}_g{idx:03d}",
                    scorer_type=spec.scorer_type,
                    cluster_size=spec.cluster_size,
                    domain=domain,
                    subtopic=subtopic,
                    scenario_key=f"{spec.prefix}-{idx:03d}-{len(domain)}-{len(subtopic)}",
                    archetype=archetype,
                )
            )
    return slots


# --- Safe arithmetic evaluator & formatting -------------------------------------

_ALLOWED_FUNCS: dict[str, Callable[..., float]] = {
    "round": lambda val, ndigits=0: float(round(float(val), int(ndigits))),
    # Rounded first so that floating-point noise (3.0000000000000004) does not add a unit.
    "ceil": lambda val: float(math.ceil(round(float(val), 9))),
    "abs": lambda val: float(abs(float(val))),
    "min": lambda *args: float(min(args)),
    "max": lambda *args: float(max(args)),
}


def _eval_ast_node(node: ast.AST, env: Mapping[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            msg = f"Disallowed constant type: {type(node.value).__name__}"
            raise FormulaError(msg)
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in env:
            msg = f"Unknown variable in formula: {node.id!r}"
            raise FormulaError(msg)
        return float(env[node.id])
    if isinstance(node, ast.UnaryOp):
        val = _eval_ast_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +val
        if isinstance(node.op, ast.USub):
            return -val
        msg = f"Disallowed unary operator: {type(node.op).__name__}"
        raise FormulaError(msg)
    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, env)
        right = _eval_ast_node(node.right, env)
        return _apply_binop(node.op, left, right)
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
            msg = "Disallowed function call in formula"
            raise FormulaError(msg)
        if node.keywords:
            msg = "Keyword arguments are not allowed in formulas"
            raise FormulaError(msg)
        args = [_eval_ast_node(arg, env) for arg in node.args]
        if not args:
            msg = "Function call requires at least one argument"
            raise FormulaError(msg)
        return _ALLOWED_FUNCS[node.func.id](*args)
    msg = f"Disallowed AST node in formula: {type(node).__name__}"
    raise FormulaError(msg)


def _apply_binop(op: ast.operator, left: float, right: float) -> float:
    if isinstance(op, ast.Add):
        return left + right
    if isinstance(op, ast.Sub):
        return left - right
    if isinstance(op, ast.Mult):
        return left * right
    if isinstance(op, ast.Div):
        if right == 0.0:
            raise FormulaError("Division by zero in formula")
        return left / right
    if isinstance(op, ast.FloorDiv):
        if right == 0.0:
            raise FormulaError("Floor division by zero in formula")
        return left // right
    if isinstance(op, ast.Mod):
        if right == 0.0:
            raise FormulaError("Modulo by zero in formula")
        return left % right
    if isinstance(op, ast.Pow):
        if abs(right) > 12.0:
            raise FormulaError("Exponent magnitude > 12 is disallowed")
        return float(left**right)
    msg = f"Disallowed binary operator: {type(op).__name__}"
    raise FormulaError(msg)


def safe_eval_formula(formula: str, variables: Mapping[str, int | float]) -> float:
    """Safely evaluate a pure arithmetic Python formula against numeric variables."""
    if not isinstance(formula, str) or not formula.strip():
        raise FormulaError("Formula must be a non-empty string")
    try:
        tree = ast.parse(formula.strip(), mode="eval")
    except SyntaxError as exc:
        raise FormulaError(f"Invalid formula syntax: {exc}") from exc

    env = {str(k): float(v) for k, v in variables.items()}
    try:
        result = _eval_ast_node(tree, env)
    except (OverflowError, ValueError, ArithmeticError) as exc:
        raise FormulaError(f"Arithmetic failure: {exc}") from exc

    if not math.isfinite(result) or abs(result) > 1e12:
        raise FormulaError(f"Result out of finite range: {result!r}")
    return result


def format_tr_number(value: int | float, *, decimals: int = 0) -> str:
    """Format a numeric parameter for Turkish prompts (dot thousands, comma decimal)."""
    text = f"{float(value):,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def format_gold_number(value: float) -> str:
    """Format numeric gold value with no thousands separators (PREREG §2b)."""
    rounded = round(float(value), 2)
    if abs(rounded - round(rounded)) < 1e-9:
        return str(int(round(rounded)))
    return f"{rounded:.2f}"


# --- Payload validators for all 5 packages ---------------------------------------


def _as_dict(raw: object, what: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        msg = f"{what} must be a JSON object"
        raise ValueError(msg)
    return dict(raw)


def _as_nonempty_str(raw: object, what: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        msg = f"{what} must be a non-empty string"
        raise ValueError(msg)
    return raw.strip()


def _validate_difficulty_mix(
    items: Sequence[Mapping[str, Any]],
    expected_counts: Mapping[str, int],
) -> list[str]:
    difficulties: list[str] = []
    for idx, entry in enumerate(items):
        diff = entry.get("difficulty")
        if diff not in {"easy", "medium", "hard"}:
            msg = f"Item {idx} has invalid difficulty {diff!r}"
            raise ValueError(msg)
        difficulties.append(str(diff))
    if Counter(difficulties) != Counter(expected_counts):
        msg = (
            f"Expected difficulty counts {dict(expected_counts)}, got {dict(Counter(difficulties))}"
        )
        raise ValueError(msg)
    return difficulties


def _make_item(
    slot: ComponentSlot,
    *,
    item_idx: int,
    prompt: str,
    gold_answer: str,
    difficulty: Literal["easy", "medium", "hard"],
    revision: str,
    rubric: list[str] | None = None,
    agent_spec: dict[str, Any] | None = None,
) -> RouteItem:
    return RouteItem(
        item_id=f"rb1-{PACKAGE_SPECS[slot.package].prefix}-{slot.index:03d}-{item_idx:02d}",
        package=slot.package,
        prompt=prompt,
        gold_answer=gold_answer,
        scorer_type=slot.scorer_type,
        template_id=slot.template_id,
        source_group_id=slot.source_group_id,
        difficulty=difficulty,
        sampling_params={},
        repeat_idx=0,
        rubric=rubric,
        agent_spec=agent_spec,
        generator_model=revision,
        review_status="draft",
    )


def validate_extraction_payload(
    raw: object,
    slot: ComponentSlot,
    *,
    revision: str,
) -> list[RouteItem]:
    """Validate an extraction component payload (passage >=80 words, 4 verbatim-grounded QAs)."""
    data = _as_dict(raw, "extraction payload")
    passage = _as_nonempty_str(data.get("passage"), "passage")
    words = _WORD_RE.findall(passage)
    if len(words) < 80:
        msg = f"Extraction passage too short ({len(words)} words < 80)"
        raise ValueError(msg)

    raw_questions = data.get("questions")
    if not isinstance(raw_questions, list) or len(raw_questions) != slot.cluster_size:
        msg = f"Expected {slot.cluster_size} extraction questions"
        raise ValueError(msg)
    q_dicts = [_as_dict(q, "question") for q in raw_questions]
    _validate_difficulty_mix(q_dicts, {"easy": 1, "medium": 1, "hard": 2})

    norm_passage = normalize_turkish(passage)
    seen_questions: set[str] = set()
    items: list[RouteItem] = []
    for idx, q in enumerate(q_dicts, start=1):
        question = _as_nonempty_str(q.get("question"), "question")
        if "sırasıyla" in normalize_turkish(question):
            msg = "Extraction questions must ask a single fact (no 'sırasıyla')"
            raise ValueError(msg)
        gold = _as_nonempty_str(q.get("gold_answer"), "gold_answer")
        if len(gold) > 100 or len(gold.split()) > 10:
            msg = f"Extraction gold_answer too long ({len(gold)} chars / {len(gold.split())} words)"
            raise ValueError(msg)
        norm_q = _normalize_for_dedup(question)
        if norm_q in seen_questions:
            msg = "Duplicate question inside extraction component"
            raise ValueError(msg)
        seen_questions.add(norm_q)

        norm_gold = normalize_turkish(gold)
        if gold not in passage and norm_gold not in norm_passage:
            msg = f"Extraction gold_answer {gold!r} is not a verbatim substring of passage"
            raise ValueError(msg)

        prompt = f"Metin: {passage}\nSoru: {question}\n{EXTRACTION_INSTRUCTION}"
        diff: Literal["easy", "medium", "hard"] = q["difficulty"]
        items.append(
            _make_item(
                slot,
                item_idx=idx,
                prompt=prompt,
                gold_answer=gold,
                difficulty=diff,
                revision=revision,
            )
        )
    return items


def validate_comparison_payload(
    raw: object,
    slot: ComponentSlot,
    *,
    revision: str,
) -> list[RouteItem]:
    """Validate a multi-source comparison component (>=2 sources, 4 questions, atomic rubrics)."""
    data = _as_dict(raw, "comparison payload")
    raw_sources = data.get("sources")
    if not isinstance(raw_sources, list) or not (2 <= len(raw_sources) <= 3):
        msg = "Comparison component requires 2 or 3 sources"
        raise ValueError(msg)

    rendered_sources: list[str] = []
    seen_labels: set[str] = set()
    for s_idx, src in enumerate(raw_sources, start=1):
        s_dict = _as_dict(src, f"source {s_idx}")
        label = _as_nonempty_str(s_dict.get("label"), "source.label")
        title = _as_nonempty_str(s_dict.get("title"), "source.title")
        text = _as_nonempty_str(s_dict.get("text"), "source.text")
        if len(_WORD_RE.findall(text)) < 25:
            msg = f"Comparison source {label!r} too short (< 25 words)"
            raise ValueError(msg)
        if normalize_turkish(label) in seen_labels:
            msg = f"Duplicate source label {label!r}"
            raise ValueError(msg)
        seen_labels.add(normalize_turkish(label))
        rendered_sources.append(f"[{label} — {title}]\n{text}")

    raw_questions = data.get("questions")
    if not isinstance(raw_questions, list) or len(raw_questions) != slot.cluster_size:
        msg = f"Expected {slot.cluster_size} comparison questions"
        raise ValueError(msg)
    q_dicts = [_as_dict(q, "question") for q in raw_questions]
    _validate_difficulty_mix(q_dicts, {"easy": 1, "medium": 1, "hard": 2})

    sources_block = "\n\n".join(rendered_sources)
    seen_questions: set[str] = set()
    items: list[RouteItem] = []
    for idx, q in enumerate(q_dicts, start=1):
        question = _as_nonempty_str(q.get("question"), "question")
        gold = _as_nonempty_str(q.get("gold_answer"), "gold_answer")
        if len(gold) < 5:
            msg = "Comparison gold_answer too short"
            raise ValueError(msg)
        norm_q = _normalize_for_dedup(question)
        if norm_q in seen_questions:
            msg = "Duplicate question inside comparison component"
            raise ValueError(msg)
        seen_questions.add(norm_q)

        raw_rubric = q.get("rubric")
        if not isinstance(raw_rubric, list) or not (2 <= len(raw_rubric) <= 6):
            msg = "Comparison rubric must contain 2 to 6 criteria"
            raise ValueError(msg)
        rubric: list[str] = []
        seen_criteria: set[str] = set()
        for crit_raw in raw_rubric:
            crit = _as_nonempty_str(crit_raw, "rubric item")
            if len(crit) < 8:
                msg = f"Rubric criterion too short: {crit!r}"
                raise ValueError(msg)
            norm_crit = normalize_turkish(crit)
            if _VERBOSITY_RE.search(norm_crit) is not None:
                msg = f"Rubric violates ADR-010 anti-verbosity rule: {crit!r}"
                raise ValueError(msg)
            if norm_crit in seen_criteria:
                msg = "Duplicate rubric criterion"
                raise ValueError(msg)
            seen_criteria.add(norm_crit)
            rubric.append(crit)

        prompt = f"{sources_block}\n\nSoru: {question}\n{COMPARISON_INSTRUCTION}"
        diff: Literal["easy", "medium", "hard"] = q["difficulty"]
        items.append(
            _make_item(
                slot,
                item_idx=idx,
                prompt=prompt,
                gold_answer=gold,
                difficulty=diff,
                revision=revision,
                rubric=rubric,
            )
        )
    return items


class NumericVariableSpec(BaseModel):
    """Parameter domain specification for safe deterministic numeric instantiation."""

    type: Literal["int", "choice", "decimal"]
    min: float | None = None
    max: float | None = None
    step: float | None = None
    decimals: int = Field(default=0, ge=0, le=2)
    values: list[int | float] | None = None


class NumericVariantSpec(BaseModel):
    """One difficulty variant of a numeric component template."""

    difficulty: Literal["easy", "medium", "hard"]
    prompt_template: str = Field(min_length=15)
    variables: dict[str, NumericVariableSpec]
    formula: str = Field(min_length=1)


class NumericComponentSpec(BaseModel):
    """Validated numeric spec producing `m = 8` program-computed items (K3)."""

    variants: list[NumericVariantSpec]


def _sample_variable(spec: NumericVariableSpec, rng: random.Random) -> tuple[int | float, int]:
    if spec.type == "choice":
        if not spec.values:
            raise ValueError("choice variable requires non-empty values")
        chosen = rng.choice(spec.values)
        if isinstance(chosen, bool):
            raise ValueError("bool value not allowed in numeric choice")
        dec = spec.decimals
        if isinstance(chosen, float) and dec == 0 and not float(chosen).is_integer():
            dec = min(2, len(str(chosen).split(".", 1)[1]))
        return chosen, dec

    if spec.min is None or spec.max is None or spec.max <= spec.min:
        raise ValueError("int/decimal variable requires min < max")

    if spec.type == "int":
        step = max(1, int(spec.step or 1))
        lo = int(math.ceil(spec.min))
        hi = int(math.floor(spec.max))
        if hi < lo:
            raise ValueError("Invalid int bounds")
        choices = list(range(lo, hi + 1, step))
        if len(choices) < 2:
            raise ValueError("Int variable range has fewer than 2 possible values")
        return rng.choice(choices), 0

    dec = spec.decimals if spec.decimals in {1, 2} else 2
    scale = 10**dec
    lo_s = int(round(spec.min * scale))
    hi_s = int(round(spec.max * scale))
    step_s = max(1, int(round((spec.step or (1.0 / scale)) * scale)))
    choices = list(range(lo_s, hi_s + 1, step_s))
    if len(choices) < 2:
        raise ValueError("Decimal variable range has fewer than 2 possible values")
    return rng.choice(choices) / scale, dec


def validate_numeric_spec(raw: object) -> NumericComponentSpec:
    """Validate a parameterized numeric component spec with easy/medium/hard formulas."""
    data = _as_dict(raw, "numeric payload")
    spec = NumericComponentSpec.model_validate(data)
    diffs = [v.difficulty for v in spec.variants]
    if Counter(diffs) != Counter({"easy": 1, "medium": 1, "hard": 1}):
        msg = f"Numeric spec requires exactly one easy/medium/hard variant, got {diffs}"
        raise ValueError(msg)

    formatter = string.Formatter()
    for variant in spec.variants:
        fields = [
            fname
            for _, fname, _, _ in formatter.parse(variant.prompt_template)
            if fname is not None
        ]
        if not fields or any(not fname.isidentifier() for fname in fields):
            msg = "Numeric prompt_template must use named {identifier} placeholders"
            raise ValueError(msg)
        if set(fields) != set(variant.variables):
            msg = (
                f"Template placeholders {sorted(set(fields))} must match declared variables "
                f"{sorted(variant.variables)}"
            )
            raise ValueError(msg)

        tree = ast.parse(variant.formula.strip(), mode="eval")
        used_names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        unused = sorted(set(variant.variables) - used_names)
        if unused:
            msg = (
                f"Numeric formula for {variant.difficulty!r} must use every declared variable; "
                f"unused: {unused}"
            )
            raise ValueError(msg)

        # Dry-test formula AST and variable sample.
        test_rng = random.Random(101)
        sample_env: dict[str, int | float] = {}
        for name, var_spec in variant.variables.items():
            val, _ = _sample_variable(var_spec, test_rng)
            sample_env[name] = val
        safe_eval_formula(variant.formula, sample_env)
    return spec


def instantiate_numeric_items(
    spec: NumericComponentSpec,
    slot: ComponentSlot,
    *,
    revision: str,
    seed: int = DEFAULT_SEED,
) -> list[RouteItem]:
    """Deterministically sample `m = 8` items (2 easy, 3 medium, 3 hard) from validated spec."""
    target_counts = {"easy": 2, "medium": 3, "hard": 3}
    by_diff = {variant.difficulty: variant for variant in spec.variants}
    rng = random.Random(seed * 10_007 + slot.index)

    items: list[RouteItem] = []
    seen_prompts: set[str] = set()
    item_idx = 1

    for difficulty in ("easy", "medium", "hard"):
        variant = by_diff[difficulty]
        needed = target_counts[difficulty]
        produced = 0
        attempts = 0
        while produced < needed and attempts < 200:
            attempts += 1
            env: dict[str, int | float] = {}
            rendered_vars: dict[str, str] = {}
            try:
                for name, var_spec in variant.variables.items():
                    val, dec = _sample_variable(var_spec, rng)
                    env[name] = val
                    rendered_vars[name] = format_tr_number(val, decimals=dec)
                raw_val = safe_eval_formula(variant.formula, env)
            except (FormulaError, ValueError):
                continue

            if raw_val < 0.0:
                continue
            body = variant.prompt_template.format(**rendered_vars).strip()
            prompt = f"{body}\n{NUMERIC_INSTRUCTION}"
            if prompt in seen_prompts:
                continue
            seen_prompts.add(prompt)
            items.append(
                _make_item(
                    slot,
                    item_idx=item_idx,
                    prompt=prompt,
                    gold_answer=format_gold_number(raw_val),
                    difficulty=variant.difficulty,
                    revision=revision,
                )
            )
            item_idx += 1
            produced += 1

        if produced < needed:
            msg = f"Could not instantiate {needed} distinct non-negative {difficulty} items"
            raise ValueError(msg)

    return items


def validate_classification_payload(
    raw: object,
    slot: ComponentSlot,
    *,
    revision: str,
) -> list[RouteItem]:
    """Validate closed-set classification items and label diversity."""
    data = _as_dict(raw, "classification payload")
    instruction = _as_nonempty_str(data.get("task_instruction"), "task_instruction")
    raw_labels = data.get("labels")
    if not isinstance(raw_labels, list) or not (3 <= len(raw_labels) <= 6):
        msg = "Classification component requires 3 to 6 labels"
        raise ValueError(msg)

    canonical_by_norm: dict[str, str] = {}
    labels: list[str] = []
    for lbl in raw_labels:
        clean = _as_nonempty_str(lbl, "label").strip(".,;:!? ")
        norm = normalize_turkish(clean)
        if not norm or norm in canonical_by_norm:
            msg = f"Invalid or duplicate classification label: {lbl!r}"
            raise ValueError(msg)
        canonical_by_norm[norm] = clean
        labels.append(clean)

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or len(raw_items) != slot.cluster_size:
        msg = f"Expected {slot.cluster_size} classification items"
        raise ValueError(msg)
    item_dicts = [_as_dict(it, "classification item") for it in raw_items]
    _validate_difficulty_mix(item_dicts, {"easy": 1, "medium": 1, "hard": 2})

    label_listing = ", ".join(labels[:-1]) + f" veya {labels[-1]}"
    seen_texts: set[str] = set()
    used_golds: set[str] = set()
    items: list[RouteItem] = []

    for idx, entry in enumerate(item_dicts, start=1):
        text = _as_nonempty_str(entry.get("text"), "text")
        if len(text) < 15:
            msg = "Classification text too short (< 15 chars)"
            raise ValueError(msg)
        norm_text = _normalize_for_dedup(text)
        if norm_text in seen_texts:
            msg = "Duplicate text in classification component"
            raise ValueError(msg)
        seen_texts.add(norm_text)

        raw_gold = _as_nonempty_str(entry.get("gold_answer"), "gold_answer")
        norm_gold = normalize_turkish(raw_gold)
        if norm_gold not in canonical_by_norm:
            msg = f"Gold label {raw_gold!r} is not in closed label set {labels!r}"
            raise ValueError(msg)
        gold = canonical_by_norm[norm_gold]
        used_golds.add(norm_gold)

        prompt = (
            f"{instruction} {CLASSIFICATION_INSTRUCTION_SUFFIX}\n"
            f"Seçenekler: {label_listing}.\nMetin: {text}"
        )
        diff: Literal["easy", "medium", "hard"] = entry["difficulty"]
        items.append(
            _make_item(
                slot,
                item_idx=idx,
                prompt=prompt,
                gold_answer=gold,
                difficulty=diff,
                revision=revision,
            )
        )

    if len(used_golds) < 2:
        msg = "Classification component must cover at least 2 distinct gold labels"
        raise ValueError(msg)
    return items


def validate_agent_payload(
    raw: object,
    slot: ComponentSlot,
    *,
    revision: str,
) -> list[RouteItem]:
    """Validate OpenAI tool schemas, task states, and required-arg tool traces."""
    data = _as_dict(raw, "agent payload")
    raw_tools = data.get("tools")
    if not isinstance(raw_tools, list) or not (3 <= len(raw_tools) <= 6):
        msg = "Agent component requires 3 to 6 tools"
        raise ValueError(msg)

    tool_map: dict[str, list[str]] = {}
    validated_tools: list[dict[str, Any]] = []
    for raw_tool in raw_tools:
        tool_obj = _as_dict(raw_tool, "tool")
        if tool_obj.get("type") == "function" and isinstance(tool_obj.get("function"), dict):
            tool = _as_dict(tool_obj["function"], "tool.function")
        else:
            tool = tool_obj
        name = _as_nonempty_str(tool.get("name"), "tool.name")
        if _TOOL_NAME_RE.fullmatch(name) is None or name in tool_map:
            msg = f"Invalid or duplicate tool name: {name!r}"
            raise ValueError(msg)
        desc = _as_nonempty_str(tool.get("description"), "tool.description")
        params = _as_dict(tool.get("parameters"), "tool.parameters")
        if params.get("type") != "object" or not isinstance(params.get("properties"), dict):
            msg = f"Tool {name!r} parameters must define object + properties"
            raise ValueError(msg)
        raw_req = params.get("required", [])
        if not isinstance(raw_req, list) or not all(isinstance(k, str) for k in raw_req):
            msg = f"Tool {name!r} parameters.required must be a list of strings"
            raise ValueError(msg)
        tool_map[name] = list(raw_req)
        validated_tools.append(
            {
                "type": "function",
                "function": {"name": name, "description": desc, "parameters": params},
            }
        )

    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list) or len(raw_tasks) != slot.cluster_size:
        msg = f"Expected {slot.cluster_size} agent tasks"
        raise ValueError(msg)
    task_dicts = [_as_dict(t, "agent task") for t in raw_tasks]
    _validate_difficulty_mix(task_dicts, {"easy": 1, "medium": 1, "hard": 2})

    tool_summary = ", ".join(
        f"{t['function']['name']}({', '.join(tool_map[t['function']['name']])})"
        for t in validated_tools
    )
    seen_prompts: set[str] = set()
    items: list[RouteItem] = []

    for idx, task in enumerate(task_dicts, start=1):
        task_prompt = _as_nonempty_str(task.get("prompt"), "task.prompt")
        norm_p = _normalize_for_dedup(task_prompt)
        if norm_p in seen_prompts:
            msg = "Duplicate task prompt in agent component"
            raise ValueError(msg)
        seen_prompts.add(norm_p)

        init_state = _as_dict(task.get("initial_state"), "initial_state")
        final_state = _as_dict(task.get("expected_final_state"), "expected_final_state")
        if not init_state or not final_state:
            msg = "Agent initial_state and expected_final_state must be non-empty objects"
            raise ValueError(msg)
        if init_state == final_state:
            msg = "Agent initial_state and expected_final_state must differ (no-op task rejected)"
            raise ValueError(msg)

        raw_trace = task.get("expected_tool_trace")
        if not isinstance(raw_trace, list) or not (2 <= len(raw_trace) <= 5):
            msg = "Agent expected_tool_trace must have 2 to 5 steps"
            raise ValueError(msg)

        validated_trace: list[dict[str, Any]] = []
        for step_raw in raw_trace:
            step = _as_dict(step_raw, "tool trace step")
            tool_name = _as_nonempty_str(step.get("name"), "trace.name")
            if tool_name not in tool_map:
                msg = f"Unknown tool {tool_name!r} in expected_tool_trace"
                raise ValueError(msg)
            args = _as_dict(step.get("arguments"), "trace.arguments")
            missing = set(tool_map[tool_name]) - set(args.keys())
            if missing:
                msg = f"Tool {tool_name!r} missing required arguments {sorted(missing)}"
                raise ValueError(msg)
            validated_trace.append({"name": tool_name, "arguments": args})

        init_json = json.dumps(init_state, ensure_ascii=False)
        prompt = f"Görev: {task_prompt}\nBaşlangıç durumu: {init_json}\nAraçlar: {tool_summary}"
        gold_json = json.dumps(
            {"expected_tool_trace": validated_trace, "expected_final_state": final_state},
            ensure_ascii=False,
            sort_keys=True,
        )
        agent_spec = {
            "tools": validated_tools,
            "initial_state": init_state,
            "expected_tool_trace": validated_trace,
            "expected_final_state": final_state,
        }
        diff: Literal["easy", "medium", "hard"] = task["difficulty"]
        items.append(
            _make_item(
                slot,
                item_idx=idx,
                prompt=prompt,
                gold_answer=gold_json,
                difficulty=diff,
                revision=revision,
                agent_spec=agent_spec,
            )
        )
    return items


# --- Prompt builders for deepseek-v4.1-flash ------------------------------------


def build_generation_prompt(slot: ComponentSlot, *, extra_note: str | None = None) -> str:
    """Build a crisp Turkish JSON-generation prompt tailored to `slot.package`."""
    header = (
        f"PAKET: {slot.package}\n"
        f"ALAN: {slot.domain} / {slot.subtopic}\n"
        f"SENARYO TİPİ: {slot.archetype}\n"
        "KURALLAR: Tüm kişi, kurum, ürün ve kodlar tamamen kurgusal olmalıdır; gerçek kişi/kurum "
        "adı kullanma. Doğal, akıcı Türkçe yaz ve yalnızca geçerli JSON döndür.\n"
    )
    if extra_note:
        header += f"EK DÜZELTME NOTU: {extra_note}\n"
    if slot.package == "extraction":
        body = (
            "105-145 kelimelik kurgusal bir Türkçe metin (`passage`) ve bu metne dayalı 4 soru "
            "(`questions`) üret: 1 `easy`, 1 `medium`, 2 `hard`. Zor sorularda görev devri, "
            "tarih ertelemesi, iptal/istisna veya iki adımlı eşleştirme olsun. Her soru tek bir "
            "net olguyu sorsun; iki parçalı ('sırasıyla') sorular yazma. Her `gold_answer` "
            "kısa (<= 60 karakter) olmalı ve `passage` metninin içinde BİREBİR (aynı "
            "yazım/ekle) geçmelidir.\n"
            'JSON şeması: {"passage": "...", "questions": [{"question": "...", '
            '"gold_answer": "...", "difficulty": "easy|medium|hard"}]}'
        )
    elif slot.package == "comparison":
        body = (
            "Aynı konu hakkında 2 veya 3 kısa kaynak metin (`sources`, her biri 45-75 kelime) ve "
            "bu kaynakları birlikte kıyaslamayı gerektiren 4 soru (`questions`: 1 `easy`, "
            "1 `medium`, 2 `hard`) üret. Her `gold_answer` kısa ve maddeli olsun. `rubric` "
            "listesi 3-5 adet ATOMİK olgusal kontrol maddesi içersin; yanıt uzunluğunu "
            "ödüllendiren ('uzun/detaylı olmalı' gibi) ifadeler ASLA yazma.\n"
            'JSON şeması: {"sources": [{"label": "Kaynak 1", "title": "...", "text": "..."}], '
            '"questions": [{"question": "...", "gold_answer": "...", '
            '"rubric": ["...", "...", "..."], "difficulty": "easy|medium|hard"}]}'
        )
    elif slot.package == "numeric":
        body = (
            "Verilen senaryo için 3 zorluk varyantlı (`easy`, `medium`, `hard`) parametrik "
            "Türkçe sayısal problem şablonu üret (`variants`). Her `prompt_template` içinde "
            "`{degisken}` yer tutucuları kullan; tüm yer tutucuları `variables` içinde tanımla "
            "(`type`: `int`, `choice` veya `decimal`). Tüm değişkenler ve `choice` `values` "
            "yalnızca sayı (`int`/`float`) olmalıdır; metin/isim değişkeni tanımlama. "
            "Tanımlanan HER değişken `formula` içinde "
            "mutlaka kullanılmalıdır (hiçbir kullanılmayan değişken bırakma). "
            "`formula` yalnızca saf Python aritmetiği "
            "(`+ - * / // % ** round ceil abs min max`) içermeli, sonucu sıfıra düşen veya "
            "belirsiz durum bırakmadan kesin pozitif üretmeli ve sıfıra bölme riski "
            "taşımamalıdır. Temiz sayılar için gerekirse `choice` kullan. "
            "Genel 'fabrika saatlik üretim hızı ve fire oranı' kalıbını tekrarlama; verilen "
            "alana ve senaryo tipine özgü somut değişkenler kur.\n"
            'JSON şeması: {"variants": [{"difficulty": "easy|medium|hard", '
            '"prompt_template": "...", '
            '"variables": {"x": {"type": "int", "min": 10, "max": 90, "step": 5}}, '
            '"formula": "..."}]}'
        )
    elif slot.package == "classification":
        body = (
            f"'{slot.domain} / {slot.subtopic}' bağlamına tamamen özgü, 3 ile 6 arasında kapalı "
            "Türkçe sınıf etiketi (`labels`), tek cümlelik kısa bir görev yönergesi "
            "(`task_instruction`) ve 4 özgün örnek metin (`items`: 1 `easy`, 1 `medium`, 2 `hard`) "
            "üret. `task_instruction` içinde etiket adlarını ASLA sıralama ve genel "
            "'Uygun/Uygun Değil' veya 'Vardiya Devri/Görev Yönlendirme' kalıplarını kullanma. "
            "Zor örnekler olumsuzlama, karşıt bağlaç ('ama/rağmen'), ironi veya ince ayrım "
            "içersin; en az 2 farklı etiket kullanılsın ve her `gold_answer` `labels` listesinde "
            "birebir yer alsın.\n"
            'JSON şeması: {"task_instruction": "...", "labels": ["...", "..."], '
            '"items": [{"text": "...", "gold_answer": "...", "difficulty": "easy|medium|hard"}]}'
        )
    else:
        prefix_code = slot.component_id.upper()
        body = (
            "Bu alan için 3-5 adet OpenAI uyumlu araç tanımı (`tools`) ve 4 çok adımlı ajan "
            "görevi (`tasks`: 1 `easy`, 1 `medium`, 2 `hard`) üret. Açıklamaları ve state "
            "sözlüklerini kısa tut (her araç açıklaması 1 kısa cümle; `initial_state` ve "
            "`expected_final_state` 2-4 alanlı, asla boş olmayan JSON nesneleri olsun). "
            f"Kayıt/işlem kodlarında yalnızca '{prefix_code}' veya bu alana özgü özgün ön ekler "
            "kullan; genel 'REQ-1001', 'TECH-05', 'PART-123', 'AB-1024' kodlarını ASLA kullanma. "
            "Her araçta alana özgü İngilizce/ASCII snake_case `name`, Türkçe `description`, "
            "`parameters` (`type`: 'object', `properties`, `required`) bulunsun. Her görevde "
            "`expected_final_state` mutlaka `initial_state` durumundan farklı olmalıdır "
            "(durumu değiştirmeyen no-op görev yazma) ve "
            "2-5 adımlı `expected_tool_trace` (her çağrıdaki `name` tanımlı araçlardan biri ve "
            "`required` anahtarları tam olmalı) bulunsun.\n"
            'JSON şeması: {"tools": [{"name": "...", "description": "...", '
            '"parameters": {"type": "object", "properties": {...}, "required": [...]}}], '
            '"tasks": [{"prompt": "...", "difficulty": "easy|medium|hard", '
            '"initial_state": {...}, "expected_tool_trace": [{"name": "...", '
            '"arguments": {...}}], "expected_final_state": {...}}]}'
        )
    return header + body


# --- Cross-component near-duplicate scanner, backup & datasheet -----------------


def scan_cross_component_near_duplicates(
    items: Sequence[RouteItem],
    *,
    threshold: float = 0.80,
) -> list[DuplicatePair]:
    """Find prompt pairs across different components whose TF-IDF char-ngram cosine >= threshold."""
    if not items:
        return []
    ordered = sorted(items, key=lambda it: it.item_id)
    texts = [_normalize_for_dedup(it.prompt) for it in ordered]
    vectors = _char_ngram_tfidf_vectors(texts)
    comp_keys = [it.template_id for it in ordered]

    return [
        DuplicatePair(
            component_a=ordered[idx_a].template_id,
            item_id_a=ordered[idx_a].item_id,
            component_b=ordered[idx_b].template_id,
            item_id_b=ordered[idx_b].item_id,
            similarity=sim,
        )
        for idx_a, idx_b, sim in find_sparse_cosine_pairs(
            vectors,
            group_keys=comp_keys,
            threshold=threshold,
        )
    ]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_daily_backup(
    draft_path: Path,
    numeric_specs_path: Path | None,
    backup_root: Path,
    *,
    date_str: str | None = None,
) -> Path:
    """Write dated gzip snapshot(s) and `SHA256SUMS` under `backup_root/YYYY-MM-DD/`."""
    stamp = date_str or datetime.now(TSI_TZ).strftime("%Y-%m-%d")
    backup_dir = backup_root / stamp
    backup_dir.mkdir(parents=True, exist_ok=True)

    checksum_lines: list[str] = []
    for src in (draft_path, numeric_specs_path):
        if src is None or not src.exists():
            continue
        raw_bytes = src.read_bytes()
        gz_name = f"{src.name}.gz"
        gz_bytes = gzip.compress(raw_bytes, compresslevel=6, mtime=0)
        _atomic_write_bytes(backup_dir / gz_name, gz_bytes)
        checksum_lines.append(f"{_sha256_bytes(raw_bytes)}  {src.name}")
        checksum_lines.append(f"{_sha256_bytes(gz_bytes)}  {gz_name}")

    _atomic_write_text(backup_dir / "SHA256SUMS", "\n".join(checksum_lines) + "\n")
    return backup_dir


def render_datasheet(
    *,
    generator_revision: str,
    package_items: Mapping[str, int],
    package_components: Mapping[str, int],
    draft_sha256: str,
    numeric_specs_sha256: str,
    tokens_in: int,
    tokens_out: int,
    credits_charged: float,
    out_filename: str = "v1_draft.jsonl",
    numeric_specs_filename: str = "numeric_specs_v1.jsonl",
) -> str:
    """Render the Turkish datasheet for TR-RouteBench v1 draft (`data/routebench/DATASHEET.md`)."""
    total_items = sum(package_items.values())
    total_comps = sum(package_components.values())
    rows = []
    for pkg in ("extraction", "comparison", "numeric", "classification", "agent"):
        spec = PACKAGE_SPECS[pkg]
        n_items = package_items.get(pkg, 0)
        n_comps = package_components.get(pkg, 0)
        share = (100.0 * n_items / total_items) if total_items else 0.0
        rows.append(
            f"| `{pkg}` | `{spec.scorer_type}` | {n_comps} | {n_items} ({share:.1f}%) "
            f"| `m={spec.cluster_size}` |"
        )
    table = "\n".join(rows)
    return (
        f"# Datasheet · TR-RouteBench v1 Taslak (`{out_filename}`)\n\n"
        "- **Görev:** Faz 1.2 (`TR-RouteBench v1`, `K2+K6+K3` planlama boyutu)\n"
        f"- **Taslak üretici model / revizyon:** `{generator_revision}` (`K10`, değerlendirilen "
        "`gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3` katmanlarından farklı aile)\n"
        f"- **Toplam öğe / bağımsız bileşen:** `{total_items}` öğe / `{total_comps}` bileşen\n"
        f"- **Taslak SHA-256 (`{out_filename}`):** `{draft_sha256}`\n"
        f"- **Sayısal şablon özeti (`{numeric_specs_filename}`):** `{numeric_specs_sha256}`\n"
        f"- **Üretim maliyeti (taslak koşusu):** `{tokens_in:,}` girdi / `{tokens_out:,}` çıktı "
        f"token (`{credits_charged:.4f}` CR)\n"
        "- **Şema:** [`data/schema/route_item.schema.json`](../schema/route_item.schema.json) "
        "(`template_id` ve `source_group_id` zorunlu, Sert Kapı 4)\n"
        "- **İnceleme durumu:** `draft` *(Altın cevap insan doğrulaması ve `κ ≥ 0,80` / 200 kör "
        "çift ölçümü `docs/proje-sahibi/05-faz1-veri-uretimi.md` 5.2–5.3 sonrası tamamlanır.)*\n\n"
        "## Paket Dağılımı (K2 + K6 + K3)\n"
        "| Paket | Puanlayıcı | Bileşen | Öğe (Pay) | Küme Boyutu |\n"
        "| :--- | :--- | ---: | ---: | :---: |\n"
        f"{table}\n\n"
        "## Altın Cevap Kaynağı ve Doğrulama\n"
        "- **`numeric` (`m = 8`):** Taslak üretici yalnızca parametrik problem şablonu ve formül "
        "üretir; somut sayılar ve altın cevaplar AST-kısıtlı güvenli hesaplayıcı "
        "(`safe_eval_formula`) ile kodda deterministik hesaplanır (`numeric_specs_v1.jsonl`). "
        "Binlik ayırıcısız yazılır (`PREREG.md` §2b).\n"
        "- **`extraction` (`em_f1`):** Her altın cevabın kurgusal metin içinde birebir (verbatim) "
        "geçtiği otomatik doğrulanır.\n"
        "- **`comparison` (`rubric`):** Her soru 2–6 atomik olgusal rubrik maddesi içerir; "
        "uzunluğu ödüllendiren rubrik ifadeleri otomatik reddedilir (`ADR-010`).\n"
        "- **`classification` (`label`):** Kapalı Türkçe etiket kümesi doğrulamalıdır.\n"
        "- **`agent` (`state_match`):** OpenAI uyumlu araç şeması ve zorunlu argüman kapsamı "
        "doğrulanır (`ADR-008`).\n\n"
        "## Bilinen Sınırlılıklar ve Uyarılar\n"
        "- **ADR-010 Yargıç–Üretici Ayrımı:** `deepseek-v4.1-flash` burada taslak soru üretici "
        "olarak kullanıldığı için `comparison` paketindeki rubriklerin insan kalibrasyon setinde "
        "(≥ 100 öğe) uzunluk yanlılığı ve uyum açısından doğrulanması zorunludur.\n"
        "- **Dondurma Kapısı:** `data/routebench/test/` henüz dondurulmamıştır; T03 `strict` "
        "bölünmesi ve nihai `ICC_val` test boyutu kontrolü (Faz 1.1 + Faz 1.3 + Faz 1.8) "
        "sonrasında dondurulacaktır.\n\n"
        "## Gizlilik ve Lisans\n"
        "- Tüm kişi, kurum, yer ve kayıtlar kurgusal sentetiktir; gerçek kullanıcı verisi yok.\n"
        "- Lisans: veri kümeleri `CC BY 4.0` (`data/LICENSE`), kod `Apache-2.0` (`LICENSE`).\n"
    )


# --- Async generation client & checkpointed runner ------------------------------


def _parse_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        msg = "Model response root must be a JSON object"
        raise ValueError(msg)
    return parsed


def _checkpoint_path(checkpoint_dir: Path, slot: ComponentSlot) -> Path:
    return checkpoint_dir / f"{slot.component_id}.json"


def _load_valid_checkpoint(path: Path, slot: ComponentSlot) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        raw_items = data.get("items")
        if not isinstance(raw_items, list) or len(raw_items) != slot.cluster_size:
            return None
        items = [RouteItem.model_validate(item) for item in raw_items]
        if any(it.template_id != slot.template_id for it in items):
            return None
        if slot.package == "numeric":
            ns = data.get("numeric_spec")
            if not isinstance(ns, dict) or "variants" not in ns:
                return None
            validate_numeric_spec({"variants": ns["variants"]})
        elif slot.package == "agent":
            for it in items:
                spec = it.agent_spec
                if not isinstance(spec, dict):
                    return None
                tools = spec.get("tools")
                if not isinstance(tools, list) or not all(
                    isinstance(t, dict)
                    and t.get("type") == "function"
                    and isinstance(t.get("function"), dict)
                    for t in tools
                ):
                    return None
                if spec.get("initial_state") == spec.get("expected_final_state"):
                    return None
        return dict(data)
    except Exception:
        return None


def _validate_component_payload(
    raw: dict[str, Any],
    slot: ComponentSlot,
    *,
    revision: str,
    seed: int,
) -> tuple[list[RouteItem], dict[str, Any] | None]:
    if slot.package == "extraction":
        return validate_extraction_payload(raw, slot, revision=revision), None
    if slot.package == "comparison":
        return validate_comparison_payload(raw, slot, revision=revision), None
    if slot.package == "numeric":
        spec = validate_numeric_spec(raw)
        items = instantiate_numeric_items(spec, slot, revision=revision, seed=seed)
        return items, spec.model_dump()
    if slot.package == "classification":
        return validate_classification_payload(raw, slot, revision=revision), None
    return validate_agent_payload(raw, slot, revision=revision), None


@dataclass
class _RunState:
    expected_revision: str | None = None
    retries: int = 0
    validation_retries: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens_in: int = 0
    credits_charged: float = 0.0
    stopped_for_capacity: bool = False
    capacity_outcomes: deque[bool] = field(default_factory=lambda: deque(maxlen=50))
    failures: list[str] = field(default_factory=list)


def _record_capacity_outcome(
    state: _RunState,
    *,
    succeeded: bool,
    cfg: GenerationConfig,
) -> None:
    state.capacity_outcomes.append(succeeded)
    if len(state.capacity_outcomes) >= max(10, cfg.capacity_window_size // 2):
        fail_rate = sum(1 for ok in state.capacity_outcomes if not ok) / len(
            state.capacity_outcomes
        )
        if fail_rate > cfg.capacity_failure_rate_threshold:
            state.stopped_for_capacity = True


async def _call_chat_completion(
    client: httpx.AsyncClient,
    cfg: GenerationConfig,
    prompt: str,
    state: _RunState,
) -> tuple[str, str, int, int, int, float]:
    url = f"{cfg.base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {cfg.api_key}"}
    payload = {
        "model": cfg.model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Türkçe kıyaslama veri üretecisin. Yalnızca istenen şemada geçerli JSON üret."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "response_format": {"type": "json_object"},
        "chat_template_kwargs": {"enable_thinking": False},
    }

    waited = 0.0
    for attempt in range(cfg.max_retries + 1):
        try:
            resp = await client.post(
                url, headers=headers, json=payload, timeout=cfg.request_timeout_s
            )
        except httpx.HTTPError as exc:
            if attempt >= cfg.max_retries:
                _record_capacity_outcome(state, succeeded=False, cfg=cfg)
                raise RuntimeError(
                    f"HTTP error after retries ({type(exc).__name__}): {exc}"
                ) from exc
            delay = min(cfg.max_delay_s, cfg.base_delay_s * (2**attempt))
            if waited + delay > cfg.max_total_wait_s:
                _record_capacity_outcome(state, succeeded=False, cfg=cfg)
                raise RuntimeError("Retry wait budget exhausted on network error") from exc
            state.retries += 1
            waited += delay
            await asyncio.sleep(delay)
            continue

        if resp.status_code == 200:
            body = resp.json()
            choices = body.get("choices") or []
            content = (choices[0].get("message") or {}).get("content") if choices else None
            if not isinstance(content, str) or not content.strip():
                if attempt < cfg.max_retries:
                    state.retries += 1
                    continue
                _record_capacity_outcome(state, succeeded=False, cfg=cfg)
                raise RuntimeError("Empty content in 200 response")

            usage = body.get("usage") or {}
            evren = usage.get("evren") or {}
            routed = evren.get("routed_model") or body.get("model") or cfg.model
            revision = f"{cfg.model}@{routed}" if routed != cfg.model else cfg.model
            if state.expected_revision is None:
                state.expected_revision = revision
            elif revision != state.expected_revision:
                raise RevisionDriftError(
                    f"Model revision drifted from {state.expected_revision!r} to {revision!r}"
                )

            _record_capacity_outcome(state, succeeded=True, cfg=cfg)
            t_in = int(usage.get("prompt_tokens") or 0)
            t_out = int(usage.get("completion_tokens") or 0)
            cached = extract_cached_input_tokens(usage)
            try:
                cr = float(evren.get("credits_charged_cr") or 0.0)
            except (TypeError, ValueError):
                cr = 0.0
            return content, revision, t_in, t_out, cached, cr

        if resp.status_code in RETRYABLE_STATUS and attempt < cfg.max_retries:
            retry_after, _ = _parse_retry_hint(resp, datetime.now(UTC))
            delay = min(
                cfg.max_delay_s,
                retry_after if retry_after is not None else cfg.base_delay_s * (2**attempt),
            )
            if waited + delay > cfg.max_total_wait_s:
                _record_capacity_outcome(state, succeeded=False, cfg=cfg)
                raise RuntimeError(f"Retry wait budget exhausted on HTTP {resp.status_code}")
            state.retries += 1
            waited += delay
            await asyncio.sleep(delay)
            continue

        _record_capacity_outcome(state, succeeded=False, cfg=cfg)
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")

    _record_capacity_outcome(state, succeeded=False, cfg=cfg)
    raise RuntimeError("Exhausted retries")


async def _generate_single_component(
    client: httpx.AsyncClient,
    cfg: GenerationConfig,
    slot: ComponentSlot,
    state: _RunState,
    *,
    extra_note: str | None = None,
) -> dict[str, Any]:
    last_err = ""
    comp_in = 0
    comp_out = 0
    comp_cached = 0
    comp_cr = 0.0
    for val_attempt in range(cfg.max_validation_retries):
        note = extra_note
        if last_err:
            note = f"{extra_note + ' | ' if extra_note else ''}Önceki çıktı hatası: {last_err}"
        prompt = build_generation_prompt(slot, extra_note=note)
        content, revision, t_in, t_out, cached, cr = await _call_chat_completion(
            client, cfg, prompt, state
        )
        state.tokens_in += t_in
        state.tokens_out += t_out
        state.cached_tokens_in += cached
        state.credits_charged += cr
        comp_in += t_in
        comp_out += t_out
        comp_cached += cached
        comp_cr += cr
        try:
            raw_obj = _parse_json_object(content)
            items, numeric_spec = _validate_component_payload(
                raw_obj, slot, revision=revision, seed=cfg.seed
            )
            record: dict[str, Any] = {
                "component_id": slot.component_id,
                "package": slot.package,
                "revision": revision,
                "usage": {
                    "tokens_in": comp_in,
                    "tokens_out": comp_out,
                    "cached_tokens_in": comp_cached,
                    "credits_charged": round(comp_cr, 6),
                },
                "items": [it.model_dump() for it in items],
            }
            if numeric_spec is not None:
                record["numeric_spec"] = {
                    "component_id": slot.component_id,
                    "template_id": slot.template_id,
                    "source_group_id": slot.source_group_id,
                    **numeric_spec,
                }
            _atomic_write_text(
                _checkpoint_path(cfg.checkpoint_dir, slot),
                json.dumps(record, ensure_ascii=False) + "\n",
            )
            return record
        except (ValueError, json.JSONDecodeError, KeyError, TypeError) as exc:
            last_err = str(exc)
            if val_attempt + 1 < cfg.max_validation_retries:
                state.validation_retries += 1
                logger.warning(
                    "component_validation_retry id=%s attempt=%d error=%s",
                    slot.component_id,
                    val_attempt + 1,
                    last_err,
                )
            continue

    raise ValueError(f"{slot.component_id} failed validation after retries: {last_err}")


async def generate_routebench_draft(
    cfg: GenerationConfig,
    *,
    client: httpx.AsyncClient | None = None,
) -> GenerationResult:
    """Generate, validate, checkpoint, deduplicate, back up, and document TR-RouteBench v1."""
    cfg.checkpoint_dir.mkdir(parents=True, exist_ok=True)
    plan = build_component_plan(
        seed=cfg.seed,
        limit_per_package=cfg.limit_per_package,
        packages=cfg.packages,
    )
    state = _RunState(capacity_outcomes=deque(maxlen=cfg.capacity_window_size))
    loaded_records: dict[str, dict[str, Any]] = {}
    pending: list[ComponentSlot] = []
    preserved_by_tid: dict[str, list[RouteItem]] = {}
    regen_set: set[PackageName] | None = (
        set(cfg.regen_packages) if cfg.regen_packages is not None else None
    )
    if cfg.base_dataset_path is not None:
        for base_item in load_route_items(cfg.base_dataset_path):
            preserved_by_tid.setdefault(base_item.template_id, []).append(base_item)

    preserved_tids: set[str] = set()
    for slot in plan:
        if regen_set is not None and slot.package not in regen_set:
            preserved_items = preserved_by_tid.get(slot.template_id)
            if not preserved_items or len(preserved_items) != slot.cluster_size:
                msg = (
                    f"Base dataset missing valid preserved component {slot.template_id!r} "
                    f"(expected {slot.cluster_size} items)"
                )
                raise ValueError(msg)
            loaded_records[slot.component_id] = {
                "component_id": slot.component_id,
                "package": slot.package,
                "revision": preserved_items[0].generator_model or cfg.model,
                "items": [it.model_dump() for it in preserved_items],
            }
            preserved_tids.add(slot.template_id)
            continue
        cp = _load_valid_checkpoint(_checkpoint_path(cfg.checkpoint_dir, slot), slot)
        if cp is not None:
            loaded_records[slot.component_id] = cp
            if state.expected_revision is None and cp.get("revision"):
                state.expected_revision = str(cp["revision"])
        else:
            pending.append(slot)

    resumed_count = len(loaded_records)
    generated_count = 0
    failed_count = 0
    slot_by_id = {s.component_id: s for s in plan}

    async def _run_batch(
        http_client: httpx.AsyncClient, batch: list[ComponentSlot], note: str | None = None
    ) -> None:
        nonlocal generated_count, failed_count
        sem = asyncio.Semaphore(max(1, cfg.concurrency))

        async def _worker(slot: ComponentSlot) -> None:
            nonlocal generated_count, failed_count
            async with sem:
                if state.stopped_for_capacity:
                    return
                try:
                    rec = await _generate_single_component(
                        http_client, cfg, slot, state, extra_note=note
                    )
                    loaded_records[slot.component_id] = rec
                    generated_count += 1
                    done_total = len(loaded_records)
                    if done_total % 25 == 0 or done_total == len(plan):
                        logger.info(
                            "routebench_progress completed=%d/%d failed=%d "
                            "tokens_in=%d tokens_out=%d cr=%.4f",
                            done_total,
                            len(plan),
                            failed_count,
                            state.tokens_in,
                            state.tokens_out,
                            state.credits_charged,
                        )
                except RevisionDriftError:
                    raise
                except Exception as exc:
                    failed_count += 1
                    state.failures.append(f"{slot.component_id}: {exc}")
                    logger.error(
                        "component_generation_failed id=%s error=%s",
                        slot.component_id,
                        exc,
                    )

        tasks = [asyncio.create_task(_worker(slot)) for slot in batch]
        await asyncio.gather(*tasks)

    owns_client = client is None
    http_client = client or httpx.AsyncClient()
    ordered_items: list[RouteItem] = []
    remaining_dups: list[DuplicatePair] = []
    needs_rescan = True
    try:
        if pending:
            await _run_batch(http_client, pending)

        # Cross-component near-duplicate detection & targeted repair.
        for round_idx in range(cfg.max_dup_repair_rounds + 1):
            ordered_items = _collect_ordered_items(plan, loaded_records)
            remaining_dups = scan_cross_component_near_duplicates(
                ordered_items, threshold=cfg.near_dup_threshold
            )
            if not remaining_dups or state.stopped_for_capacity:
                needs_rescan = False
                break
            if round_idx == cfg.max_dup_repair_rounds:
                needs_rescan = False
                break
            to_regen_tids: set[str] = set()
            for dup in remaining_dups:
                if dup.component_b not in preserved_tids:
                    to_regen_tids.add(dup.component_b)
                elif dup.component_a not in preserved_tids:
                    to_regen_tids.add(dup.component_a)
            regen_slots = [slot for slot in plan if slot.template_id in to_regen_tids]
            if not regen_slots:
                needs_rescan = False
                break
            await _run_batch(
                http_client,
                regen_slots,
                note=(
                    "Önceki bileşenlerle benzerlik çıktı; tamamen farklı kurgu ve cümleler kullan."
                ),
            )
            needs_rescan = True
    finally:
        if owns_client:
            await http_client.aclose()

    if needs_rescan:
        ordered_items = _collect_ordered_items(plan, loaded_records)
        remaining_dups = scan_cross_component_near_duplicates(
            ordered_items, threshold=cfg.near_dup_threshold
        )

    draft_text = "".join(it.model_dump_json() + "\n" for it in ordered_items)
    _atomic_write_text(cfg.out_path, draft_text)
    draft_sha = _sha256_bytes(cfg.out_path.read_bytes())

    spec_lines: list[str] = []
    for slot in plan:
        rec = loaded_records.get(slot.component_id)
        if rec and "numeric_spec" in rec:
            spec_lines.append(json.dumps(rec["numeric_spec"], ensure_ascii=False) + "\n")
    _atomic_write_text(cfg.numeric_specs_path, "".join(spec_lines))
    specs_sha = _sha256_bytes(cfg.numeric_specs_path.read_bytes())

    backup_dir = write_daily_backup(cfg.out_path, cfg.numeric_specs_path, cfg.backup_root)

    pkg_items: dict[str, int] = dict(Counter(it.package for it in ordered_items))
    pkg_comps: dict[str, int] = dict(
        Counter(str(slot_by_id[cid].package) for cid in loaded_records)
    )
    cum_in = 0
    cum_out = 0
    cum_cr = 0.0
    for rec in loaded_records.values():
        rec_usage = rec.get("usage")
        if isinstance(rec_usage, dict):
            cum_in += int(rec_usage.get("tokens_in") or 0)
            cum_out += int(rec_usage.get("tokens_out") or 0)
            cum_cr += float(rec_usage.get("credits_charged") or 0.0)
    ds_in = max(cum_in, state.tokens_in)
    ds_out = max(cum_out, state.tokens_out)
    ds_cr = max(cum_cr, state.credits_charged)
    datasheet_md = render_datasheet(
        generator_revision=state.expected_revision or cfg.model,
        package_items=pkg_items,
        package_components=pkg_comps,
        draft_sha256=draft_sha,
        numeric_specs_sha256=specs_sha,
        tokens_in=ds_in,
        tokens_out=ds_out,
        credits_charged=ds_cr,
        out_filename=cfg.out_path.name,
        numeric_specs_filename=cfg.numeric_specs_path.name,
    )
    _atomic_write_text(cfg.datasheet_path, datasheet_md)

    return GenerationResult(
        model=cfg.model,
        observed_revision=state.expected_revision,
        planned_components=len(plan),
        completed_components=len(loaded_records),
        resumed_components=resumed_count,
        generated_components=generated_count,
        failed_components=failed_count,
        total_items=len(ordered_items),
        retries=state.retries,
        validation_retries=state.validation_retries,
        tokens_in=state.tokens_in,
        tokens_out=state.tokens_out,
        cached_tokens_in=state.cached_tokens_in,
        credits_charged=state.credits_charged,
        stopped_for_capacity=state.stopped_for_capacity,
        near_duplicate_pairs_remaining=len(remaining_dups),
        draft_sha256=draft_sha,
        numeric_specs_sha256=specs_sha,
        backup_dir=str(backup_dir),
        failures=state.failures,
    )


def _collect_ordered_items(
    plan: Sequence[ComponentSlot],
    loaded_records: Mapping[str, dict[str, Any]],
) -> list[RouteItem]:
    items: list[RouteItem] = []
    for slot in plan:
        rec = loaded_records.get(slot.component_id)
        if rec is None:
            continue
        for raw in rec["items"]:
            items.append(RouteItem.model_validate(raw))
    return items


def resolve_evren_credentials(env_path: Path = Path(".env")) -> tuple[str, str]:
    """Load EVREN base URL and API key from environment or `.env` (never logs secrets)."""
    file_env = load_env_file(env_path)
    base_url = (
        os.environ.get("SAYZEK_UPSTREAM_BASE_URL") or file_env.get("SAYZEK_UPSTREAM_BASE_URL", "")
    ).strip()
    api_key = (
        os.environ.get("SAYZEK_UPSTREAM_API_KEY") or file_env.get("SAYZEK_UPSTREAM_API_KEY", "")
    ).strip()
    if not base_url or not api_key:
        msg = "Missing SAYZEK_UPSTREAM_BASE_URL or SAYZEK_UPSTREAM_API_KEY"
        raise RuntimeError(msg)
    return base_url, api_key
