"""Unit tests for the Faz 1.2 TR-RouteBench v1 generation and validation pipeline."""

import argparse
import gzip
import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
import pytest
import scripts.build_routebench as build_cli

from sayzek.sim.b0_b1 import RouteItem
from sayzek.sim.collect import RevisionDriftError
from sayzek.sim.routebench import (
    PACKAGE_SPECS,
    ComponentSlot,
    FormulaError,
    GenerationConfig,
    GenerationResult,
    NumericVariableSpec,
    _load_valid_checkpoint,
    _parse_json_object,
    _record_capacity_outcome,
    _RunState,
    _sample_variable,
    build_component_plan,
    build_generation_prompt,
    format_gold_number,
    format_tr_number,
    generate_routebench_draft,
    instantiate_numeric_items,
    render_datasheet,
    resolve_evren_credentials,
    safe_eval_formula,
    scan_cross_component_near_duplicates,
    validate_agent_payload,
    validate_classification_payload,
    validate_comparison_payload,
    validate_extraction_payload,
    validate_numeric_spec,
    write_daily_backup,
)
from sayzek.sim.splits import audit_splits, split_route_items


def test_component_plan_matches_k2_k6_k3_targets() -> None:
    """Plan produces 654 independent components / 2944 items matching K2+K6+K3."""
    plan = build_component_plan(seed=42)
    assert len(plan) == 654
    assert plan == build_component_plan(seed=42)

    comp_counts = Counter(slot.package for slot in plan)
    item_counts: Counter[str] = Counter()
    for slot in plan:
        item_counts[slot.package] += slot.cluster_size

    assert dict(comp_counts) == {
        "extraction": 204,
        "comparison": 163,
        "numeric": 82,
        "classification": 123,
        "agent": 82,
    }
    assert dict(item_counts) == {
        "extraction": 816,
        "comparison": 652,
        "numeric": 656,
        "classification": 492,
        "agent": 328,
    }
    assert sum(item_counts.values()) == 2944
    assert len({slot.template_id for slot in plan}) == 654
    assert len({slot.source_group_id for slot in plan}) == 654
    assert len({(slot.package, slot.domain, slot.scenario_key) for slot in plan}) == 654
    assert set(PACKAGE_SPECS) == {"extraction", "comparison", "numeric", "classification", "agent"}


def test_safe_eval_formula_allows_math_and_blocks_unsafe_ast() -> None:
    """Pure arithmetic and safe builtins work; arbitrary AST nodes fail closed."""
    val = safe_eval_formula(
        "round((price * (1 - pct / 100)) * qty, 2)", {"price": 1250, "pct": 20, "qty": 3}
    )
    assert val == pytest.approx(3000.0)
    assert safe_eval_formula("min(a, b) + abs(-c)", {"a": 10, "b": 4, "c": 5}) == pytest.approx(9.0)

    for bad in (
        "__import__('os').system('echo hi')",
        "[x for x in range(3)]",
        "(1).__class__",
        "a / 0",
        "10 ** 100",
        "unknown_var + 1",
    ):
        with pytest.raises(FormulaError):
            safe_eval_formula(bad, {"a": 10})


def test_format_helpers_match_turkish_and_gold_rules() -> None:
    """Prompt formatting uses Turkish separators; gold omits thousands separators."""
    assert format_tr_number(1250.5, decimals=2) == "1.250,50"
    assert format_tr_number(2400, decimals=0) == "2.400"
    assert format_gold_number(2400.0) == "2400"
    assert format_gold_number(123.456) == "123.46"


def _sample_slot(package: str, cluster_size: int = 4) -> ComponentSlot:
    prefix_map = {
        "extraction": "ext",
        "comparison": "cmp",
        "numeric": "num",
        "classification": "cls",
        "agent": "agn",
    }
    scorer_map = {
        "extraction": "em_f1",
        "comparison": "rubric",
        "numeric": "numeric",
        "classification": "label",
        "agent": "state_match",
    }
    p3 = prefix_map[package]
    return ComponentSlot(
        package=package,
        index=1,
        component_id=f"{p3}-001",
        template_id=f"rb1_{p3}_t001",
        source_group_id=f"rb1_{p3}_g001",
        scorer_type=scorer_map[package],  # type: ignore[arg-type]
        cluster_size=cluster_size,
        domain="Tarım Kooperatifi",
        subtopic="Hasat Planı",
        scenario_key="tarim-hasat-01",
        archetype="sözleşme ve teslimat devri",
    )


def _valid_extraction_payload() -> dict[str, Any]:
    passage = (
        "2026 yılı Mayıs ayında Ilgaz Tarım Kooperatifi ile Poyrazlı Soğuk Hava Deposu arasında "
        "yıllık elma ve armut saklama sözleşmesi imzalandı. İlk etapta 140 ton elma Mersin "
        "tesisine yönlendirildi; ancak soğutma ünitesindeki bakım nedeniyle bu parti 18 Mayıs "
        "tarihinde Konya merkez deposuna aktarıldı. Operasyon koordinatörü Selin Aydın günlük "
        "nem ölçüm kayıtlarını tutarken kalite denetimini başlangıçta Emre Demir üstlendi. "
        "Haziran başında Emre Demir yıllık izne ayrıldığı için kalite denetimi görevi "
        "kalıcı olarak İpek Yıldız'a devredildi. Teslimat gecikmesi durumunda günlük ceza "
        "bedeli sözleşmede 4.500 TL olarak sabitlendi."
    )
    return {
        "passage": passage,
        "questions": [
            {
                "question": "Günlük nem ölçüm kayıtlarını kim tutmaktadır?",
                "gold_answer": "Selin Aydın",
                "difficulty": "easy",
            },
            {
                "question": "Sözleşmede belirlenen günlük gecikme cezası nedir?",
                "gold_answer": "4.500 TL",
                "difficulty": "medium",
            },
            {
                "question": "İlk etapta gönderilen elma partisi hangi şehre aktarıldı?",
                "gold_answer": "Konya",
                "difficulty": "hard",
            },
            {
                "question": "Haziran başındaki izin sonrasında kalite denetimini kim devraldı?",
                "gold_answer": "İpek Yıldız",
                "difficulty": "hard",
            },
        ],
    }


def test_extraction_validator_accepts_verbatim_and_rejects_ungrounded() -> None:
    """Extraction validator enforces passage length, verbatim span, and difficulty mix."""
    slot = _sample_slot("extraction")
    items = validate_extraction_payload(_valid_extraction_payload(), slot, revision="ds@v4.1")
    assert len(items) == 4
    assert {it.difficulty for it in items} == {"easy", "medium", "hard"}
    assert all(it.review_status == "draft" for it in items)

    bad = _valid_extraction_payload()
    bad["questions"][0]["gold_answer"] = "Metinde Hiç Geçmeyen İsim"
    with pytest.raises(ValueError, match="verbatim"):
        validate_extraction_payload(bad, slot, revision="ds@v4.1")

    bad_multipart = _valid_extraction_payload()
    bad_multipart["questions"][0]["question"] = "İsim ve tarih sırasıyla nedir?"
    with pytest.raises(ValueError, match="single fact"):
        validate_extraction_payload(bad_multipart, slot, revision="ds@v4.1")

    long_span = (
        "Selin Aydın günlük nem ölçüm kayıtlarını tutarken kalite denetimini başlangıçta Emre"
    )
    bad_long_gold = _valid_extraction_payload()
    bad_long_gold["questions"][0]["gold_answer"] = long_span
    with pytest.raises(ValueError, match="words"):
        validate_extraction_payload(bad_long_gold, slot, revision="ds@v4.1")


def _valid_comparison_payload() -> dict[str, Any]:
    return {
        "sources": [
            {
                "label": "Kaynak 1",
                "title": "Kuzey Raporu",
                "text": (
                    "Kuzey Lojistik 2026 yılı ilk çeyreğinde 18 elektrikli kamyonetle günlük "
                    "420 paket dağıttı; yakıt ve bakım gideri toplam 190 bin TL oldu. Ortalama "
                    "teslimat süresi 26 saat ölçüldü ve hasar oranı yüzde 1,2 düzeyinde kaldı."
                ),
            },
            {
                "label": "Kaynak 2",
                "title": "Güney Raporu",
                "text": (
                    "Güney Taşımacılık aynı dönemde 24 dizel kamyonetle günlük 510 paket dağıttı; "
                    "ancak yakıt ve bakım gideri 340 bin TL'ye ulaştı. Ortalama teslimat süresi "
                    "31 saat gerçekleşti ve hasar oranı yüzde 2,4 olarak raporlandı."
                ),
            },
        ],
        "questions": [
            {
                "question": "İki firmanın günlük paket sayılarını karşılaştır.",
                "gold_answer": "- Kuzey Lojistik günde 420, Güney Taşımacılık 510 paket dağıttı.",
                "rubric": [
                    "Kuzey 420 paket belirtilir",
                    "Güney 510 paket belirtilir",
                    "Fark doğru kurulur",
                ],
                "difficulty": "easy",
            },
            {
                "question": "Gider ve araç sayısı açısından iki raporu kıyasla.",
                "gold_answer": (
                    "- Kuzey 18 araçla 190 bin TL, Güney 24 araçla 340 bin TL gider yaptı."
                ),
                "rubric": [
                    "Araç sayıları doğru verilir",
                    "Gider tutarları karşılaştırılır",
                    "Daha düşük giderli firma belirtilir",
                ],
                "difficulty": "medium",
            },
            {
                "question": "Hız ve hasar oranı birlikte düşünüldüğünde hangi filo öndedir?",
                "gold_answer": (
                    "- Kuzey hem daha hızlı (26 saat) hem daha düşük hasarlı (%1,2) olduğu "
                    "için daha dengelidir."
                ),
                "rubric": [
                    "Teslimat süreleri kıyaslanır",
                    "Hasar oranları kıyaslanır",
                    "Kuzey lehine gerekçe kurulur",
                ],
                "difficulty": "hard",
            },
            {
                "question": "Paket başına maliyet ve yakıt tipi farkını özetle.",
                "gold_answer": (
                    "- Kuzey elektrikli filoyla paket başına daha düşük giderle çalışırken "
                    "Güney dizel filoyla daha yüksek gider üretti."
                ),
                "rubric": [
                    "Yakıt türleri ayırt edilir",
                    "Paket başına maliyet yönü belirtilir",
                    "İki kaynak çelişmeden özetlenir",
                ],
                "difficulty": "hard",
            },
        ],
    }


def test_comparison_validator_checks_sources_and_atomic_rubric() -> None:
    """Comparison validator enforces >=2 sources, atomic rubric, and anti-verbosity."""
    slot = _sample_slot("comparison")
    items = validate_comparison_payload(_valid_comparison_payload(), slot, revision="ds@v4.1")
    assert len(items) == 4
    assert all(it.scorer_type == "rubric" and it.rubric for it in items)

    factual_threshold = _valid_comparison_payload()
    factual_threshold["questions"][0]["rubric"] = [
        "Şartnamede yılda en az 4 etkinlik istenmektedir.",
        "Güney 510 paket belirtilir",
    ]
    factual_items = validate_comparison_payload(factual_threshold, slot, revision="ds@v4.1")
    assert len(factual_items[0].rubric or []) == 2

    bad = _valid_comparison_payload()
    bad["questions"][0]["rubric"] = [
        "Yanıt en az 100 kelime olmalı ve uzun olmalı",
        "Güney 510 paket belirtilir",
    ]
    with pytest.raises(ValueError, match="anti-verbosity"):
        validate_comparison_payload(bad, slot, revision="ds@v4.1")


def _valid_numeric_spec() -> dict[str, Any]:
    return {
        "variants": [
            {
                "difficulty": "easy",
                "prompt_template": (
                    "Bir depoda {kasa} kasa ürünün her birinde {adet} şişe vardır. "
                    "Toplam kaç şişe bulunur?"
                ),
                "variables": {
                    "kasa": {"type": "int", "min": 10, "max": 40, "step": 2},
                    "adet": {"type": "int", "min": 6, "max": 18, "step": 3},
                },
                "formula": "kasa * adet",
            },
            {
                "difficulty": "medium",
                "prompt_template": (
                    "Birim fiyatı {fiyat} TL olan üründen {adet} adet alınıp %{indirim} "
                    "indirim uygulanıyor. Ödenecek tutar kaç TL?"
                ),
                "variables": {
                    "fiyat": {"type": "int", "min": 100, "max": 500, "step": 50},
                    "adet": {"type": "int", "min": 2, "max": 9, "step": 1},
                    "indirim": {"type": "choice", "values": [10, 20, 25]},
                },
                "formula": "fiyat * adet * (1 - indirim / 100)",
            },
            {
                "difficulty": "hard",
                "prompt_template": (
                    "Toplam {hedef} km yolun ilk bölümünde saatte {hiz} km hızla {saat} "
                    "saat gidiliyor. Kalan yolu {kalan_saat} saatte bitirmek için hız kaç "
                    "km olmalıdır?"
                ),
                "variables": {
                    "hiz": {"type": "int", "min": 60, "max": 100, "step": 10},
                    "saat": {"type": "int", "min": 2, "max": 4, "step": 1},
                    "hedef": {"type": "int", "min": 500, "max": 700, "step": 20},
                    "kalan_saat": {"type": "choice", "values": [2, 4, 5]},
                },
                "formula": "(hedef - hiz * saat) / kalan_saat",
            },
        ]
    }


def test_formula_language_can_round_up() -> None:
    """Without `ceil`, "how many racks are needed" templates used `//` and stored 9 for 9.6."""
    assert safe_eval_formula("ceil(kalan / raf)", {"kalan": 240, "raf": 25}) == 10.0
    assert safe_eval_formula("ceil(kalan / raf)", {"kalan": 250, "raf": 25}) == 10.0
    # 0.1 * 3 / 0.1 is 3.0000000000000004 in floating point; that noise must not add a unit.
    assert safe_eval_formula("ceil(oran * 3 / oran)", {"oran": 0.1}) == 3.0
    assert "// % ** round ceil abs min max" in build_generation_prompt(_sample_slot("numeric"))


def test_numeric_validator_and_instantiation_produces_8_exact_items() -> None:
    """Numeric pipeline validates formulas safely and deterministically creates 8 items."""
    slot = _sample_slot("numeric", cluster_size=8)
    spec = validate_numeric_spec(_valid_numeric_spec())
    items = instantiate_numeric_items(spec, slot, revision="ds@v4.1", seed=42)
    assert len(items) == 8
    assert Counter(it.difficulty for it in items) == {"easy": 2, "medium": 3, "hard": 3}
    assert all(it.scorer_type == "numeric" for it in items)
    assert len({it.prompt for it in items}) == 8


def _valid_classification_payload() -> dict[str, Any]:
    return {
        "task_instruction": "Aşağıdaki belediye başvurusunun birimini sınıflandır.",
        "labels": ["ulaşım", "park", "aydınlatma", "temizlik"],
        "items": [
            {
                "text": "Duraktaki otobüs saatleri akşamları güncellenmiyor.",
                "gold_answer": "ulaşım",
                "difficulty": "easy",
            },
            {
                "text": "Mahalle parkındaki bankların ahşapları kırılmış durumda.",
                "gold_answer": "park",
                "difficulty": "medium",
            },
            {
                "text": "Sokak lambaları günlerdir yanmıyor ama çöp kutuları düzenli boşaltıldı.",
                "gold_answer": "aydınlatma",
                "difficulty": "hard",
            },
            {
                "text": (
                    "Otobüs durağının arkasındaki yeşil alanda biriken atıklar hiç toplanmamış."
                ),
                "gold_answer": "temizlik",
                "difficulty": "hard",
            },
        ],
    }


def test_classification_validator_enforces_closed_labels() -> None:
    """Classification items must have closed labels listed in prompt and >=2 distinct golds."""
    slot = _sample_slot("classification")
    items = validate_classification_payload(
        _valid_classification_payload(), slot, revision="ds@v4.1"
    )
    assert len(items) == 4
    assert all("ulaşım" in it.prompt and it.scorer_type == "label" for it in items)

    bad = _valid_classification_payload()
    bad["items"][0]["gold_answer"] = "etiket_disi"
    with pytest.raises(ValueError, match="closed label set"):
        validate_classification_payload(bad, slot, revision="ds@v4.1")


def _valid_agent_payload() -> dict[str, Any]:
    return {
        "tools": [
            {
                "name": "depo_sorgula",
                "description": "Ürün stok miktarını getirir.",
                "parameters": {
                    "type": "object",
                    "properties": {"urun_kodu": {"type": "string"}},
                    "required": ["urun_kodu"],
                },
            },
            {
                "name": "sevkiyat_olustur",
                "description": "Belirtilen şehre sevkiyat kaydı açar.",
                "parameters": {
                    "type": "object",
                    "properties": {"urun_kodu": {"type": "string"}, "sehir": {"type": "string"}},
                    "required": ["urun_kodu", "sehir"],
                },
            },
            {
                "name": "bildirim_gonder",
                "description": "Sorumlu kişiye özet bildirimi gönderir.",
                "parameters": {
                    "type": "object",
                    "properties": {"alici": {"type": "string"}},
                    "required": ["alici"],
                },
            },
        ],
        "tasks": [
            {
                "prompt": "U-10 stoğunu kontrol et ve Bursa sevkiyatını aç.",
                "difficulty": "easy",
                "initial_state": {"stok": {"U-10": 15}},
                "expected_tool_trace": [
                    {"name": "depo_sorgula", "arguments": {"urun_kodu": "U-10"}},
                    {
                        "name": "sevkiyat_olustur",
                        "arguments": {"urun_kodu": "U-10", "sehir": "Bursa"},
                    },
                ],
                "expected_final_state": {"sevkiyat": "Bursa"},
            },
            {
                "prompt": "U-10 stoğuna bakıp İzmir sevkiyatı aç ve Ali'ye bildir.",
                "difficulty": "medium",
                "initial_state": {"stok": {"U-10": 20}},
                "expected_tool_trace": [
                    {"name": "depo_sorgula", "arguments": {"urun_kodu": "U-10"}},
                    {
                        "name": "sevkiyat_olustur",
                        "arguments": {"urun_kodu": "U-10", "sehir": "İzmir"},
                    },
                    {"name": "bildirim_gonder", "arguments": {"alici": "Ali"}},
                ],
                "expected_final_state": {"sevkiyat": "İzmir", "bildirildi": True},
            },
            {
                "prompt": (
                    "U-20 stoğunu kontrol et; stok yeterliyse Adana'ya gönderip Ayşe'ye haber ver."
                ),
                "difficulty": "hard",
                "initial_state": {"stok": {"U-20": 30}},
                "expected_tool_trace": [
                    {"name": "depo_sorgula", "arguments": {"urun_kodu": "U-20"}},
                    {
                        "name": "sevkiyat_olustur",
                        "arguments": {"urun_kodu": "U-20", "sehir": "Adana"},
                    },
                    {"name": "bildirim_gonder", "arguments": {"alici": "Ayşe"}},
                ],
                "expected_final_state": {"sevkiyat": "Adana", "bildirildi": True},
            },
            {
                "prompt": (
                    "U-30 stoğunu sorgula, Trabzon için sevkiyat oluştur ve Can'ı bilgilendir."
                ),
                "difficulty": "hard",
                "initial_state": {"stok": {"U-30": 12}},
                "expected_tool_trace": [
                    {"name": "depo_sorgula", "arguments": {"urun_kodu": "U-30"}},
                    {
                        "name": "sevkiyat_olustur",
                        "arguments": {"urun_kodu": "U-30", "sehir": "Trabzon"},
                    },
                    {"name": "bildirim_gonder", "arguments": {"alici": "Can"}},
                ],
                "expected_final_state": {"sevkiyat": "Trabzon", "bildirildi": True},
            },
        ],
    }


def test_agent_validator_enforces_tool_names_and_required_args() -> None:
    """Agent validator verifies declared tools and required tool call arguments."""
    slot = _sample_slot("agent")
    items = validate_agent_payload(_valid_agent_payload(), slot, revision="ds@v4.1")
    assert len(items) == 4
    assert all(it.scorer_type == "state_match" and it.agent_spec is not None for it in items)

    bad = _valid_agent_payload()
    bad["tasks"][0]["expected_tool_trace"][1]["arguments"] = {"urun_kodu": "U-10"}
    with pytest.raises(ValueError, match="required"):
        validate_agent_payload(bad, slot, revision="ds@v4.1")


def test_cross_component_near_duplicate_detector() -> None:
    """Detect cross-component near-duplicates while ignoring within-component pairs."""
    base = RouteItem(
        item_id="rb1-cls-001-01",
        package="classification",
        prompt="Belediye sokak lambaları haftalardır arızalı ve karanlık.",
        gold_answer="aydınlatma",
        scorer_type="label",
        template_id="rb1_cls_t001",
        source_group_id="rb1_cls_g001",
    )
    same_comp = base.model_copy(
        update={
            "item_id": "rb1-cls-001-02",
            "prompt": "Belediye sokak lambaları haftalardır arızalı ve çok karanlık.",
        }
    )
    other_comp = base.model_copy(
        update={
            "item_id": "rb1-cls-002-01",
            "prompt": "Belediye sokak lambaları haftalardır arızalı ve kapkaranlık.",
            "template_id": "rb1_cls_t002",
            "source_group_id": "rb1_cls_g002",
        }
    )
    dups = scan_cross_component_near_duplicates([base, same_comp, other_comp], threshold=0.80)
    assert len(dups) >= 1
    assert any(d.item_id_a == "rb1-cls-001-01" and d.item_id_b == "rb1-cls-002-01" for d in dups)
    assert all(d.component_a != d.component_b for d in dups)


def _mock_payload_for_prompt(prompt_text: str) -> dict[str, Any]:
    if "PAKET: extraction" in prompt_text:
        return _valid_extraction_payload()
    if "PAKET: comparison" in prompt_text:
        return _valid_comparison_payload()
    if "PAKET: numeric" in prompt_text:
        return _valid_numeric_spec()
    if "PAKET: classification" in prompt_text:
        return _valid_classification_payload()
    return _valid_agent_payload()


async def test_generate_pipeline_mocked_with_retry_resume_backup_and_datasheet(
    tmp_path: Path,
) -> None:
    """Async pipeline handles 503 retry, checkpoint resume, backup gzip, and datasheet."""
    attempts: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_msg = body["messages"][-1]["content"]
        attempts[user_msg] = attempts.get(user_msg, 0) + 1
        if len(attempts) == 1 and attempts[user_msg] == 1:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        payload = _mock_payload_for_prompt(user_msg)
        return httpx.Response(
            200,
            json={
                "model": "deepseek-v4.1-flash",
                "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 200,
                    "prompt_tokens_details": {"cached_tokens": 0},
                    "evren": {
                        "routed_model": "deepseek/deepseek-v4.1-flash",
                        "credits_charged_cr": "0.001",
                    },
                },
            },
        )

    transport = httpx.MockTransport(handler)
    cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="test-key",
        out_path=tmp_path / "data" / "routebench" / "v1_draft.jsonl",
        numeric_specs_path=tmp_path / "data" / "routebench" / "numeric_specs_v1.jsonl",
        checkpoint_dir=tmp_path / "runs" / "checkpoints",
        backup_root=tmp_path / "runs" / "backups",
        datasheet_path=tmp_path / "data" / "routebench" / "DATASHEET.md",
        limit_per_package=1,
        concurrency=2,
        base_delay_s=0.0,
        max_delay_s=0.0,
    )
    async with httpx.AsyncClient(transport=transport) as client:
        res1 = await generate_routebench_draft(cfg, client=client)

    assert res1.completed_components == 5
    assert res1.generated_components == 5
    assert res1.total_items == 24
    assert res1.retries == 1
    assert res1.observed_revision == "deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash"
    assert cfg.out_path.exists()
    assert cfg.numeric_specs_path.exists()
    assert cfg.datasheet_path.exists()

    backups = list(cfg.backup_root.glob("*/v1_draft.jsonl.gz"))
    assert len(backups) == 1
    assert gzip.decompress(backups[0].read_bytes()) == cfg.out_path.read_bytes()
    sha_line = (backups[0].parent / "SHA256SUMS").read_text(encoding="utf-8")
    expected_sha = hashlib.sha256(cfg.out_path.read_bytes()).hexdigest()
    assert expected_sha in sha_line

    # Resuming must skip all 5 completed components with 0 upstream calls.
    called_on_resume = False

    def fail_if_called(request: httpx.Request) -> httpx.Response:
        nonlocal called_on_resume
        called_on_resume = True
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_if_called)) as client:
        res2 = await generate_routebench_draft(cfg, client=client)

    assert not called_on_resume
    assert res2.resumed_components == 5
    assert res2.generated_components == 0
    assert res2.total_items == 24

    # Splits over generated draft have 0 leakage in pilot audit mode.
    loaded = [
        RouteItem.model_validate_json(line) for line in cfg.out_path.read_text("utf-8").splitlines()
    ]
    splits = split_route_items(loaded, seed=42)
    report = audit_splits(splits, mode="pilot")
    assert report.passed


async def test_generate_aborts_on_routed_model_drift(tmp_path: Path) -> None:
    """Mid-run routed_model change triggers RevisionDriftError (Hard Gate 8)."""
    call_num = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_num
        call_num += 1
        body = json.loads(request.content.decode("utf-8"))
        payload = _mock_payload_for_prompt(body["messages"][-1]["content"])
        routed = "deepseek/deepseek-v4.1-flash" if call_num == 1 else "deepseek/other-rev"
        return httpx.Response(
            200,
            json={
                "model": "deepseek-v4.1-flash",
                "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 50,
                    "evren": {"routed_model": routed},
                },
            },
        )

    cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="test-key",
        out_path=tmp_path / "v1_draft.jsonl",
        numeric_specs_path=tmp_path / "numeric_specs.jsonl",
        checkpoint_dir=tmp_path / "checkpoints",
        backup_root=tmp_path / "backups",
        datasheet_path=tmp_path / "DATASHEET.md",
        limit_per_package=1,
        concurrency=1,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RevisionDriftError):
            await generate_routebench_draft(cfg, client=client)


def test_render_datasheet_contains_required_metadata() -> None:
    """Rendered Turkish datasheet captures model revision, counts, SHA-256, and caveats."""
    md = render_datasheet(
        generator_revision="deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash",
        package_items={
            "extraction": 816,
            "comparison": 652,
            "numeric": 656,
            "classification": 492,
            "agent": 328,
        },
        package_components={
            "extraction": 204,
            "comparison": 163,
            "numeric": 82,
            "classification": 123,
            "agent": 82,
        },
        draft_sha256="abc123",
        numeric_specs_sha256="def456",
        tokens_in=1000,
        tokens_out=2000,
        credits_charged=0.5,
    )
    assert "deepseek-v4.1-flash@deepseek/deepseek-v4.1-flash" in md
    assert "abc123" in md
    assert "ADR-010" in md
    assert "CC BY 4.0" in md


def test_write_daily_backup_creates_gzip_and_checksums(tmp_path: Path) -> None:
    """write_daily_backup compresses files and records raw and gzip SHA-256 digests."""
    draft = tmp_path / "v1_draft.jsonl"
    specs = tmp_path / "numeric_specs_v1.jsonl"
    draft.write_text('{"a": 1}\n', encoding="utf-8")
    specs.write_text('{"b": 2}\n', encoding="utf-8")
    backup_dir = write_daily_backup(draft, specs, tmp_path / "backups", date_str="2026-12-03")
    assert backup_dir.name == "2026-12-03"
    assert gzip.decompress((backup_dir / "v1_draft.jsonl.gz").read_bytes()) == draft.read_bytes()
    sha_text = (backup_dir / "SHA256SUMS").read_text(encoding="utf-8")
    assert hashlib.sha256(draft.read_bytes()).hexdigest() in sha_text
    assert hashlib.sha256(specs.read_bytes()).hexdigest() in sha_text


def test_parse_json_checkpoint_capacity_and_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Covers JSON fence stripping, checkpoint guards, capacity circuit-breaker, and env lookup."""
    assert _parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError, match="JSON object"):
        _parse_json_object("[1, 2, 3]")

    slot = _sample_slot("extraction")
    cp = tmp_path / "ext-001.json"
    assert _load_valid_checkpoint(cp, slot) is None
    cp.write_text("{corrupt", encoding="utf-8")
    assert _load_valid_checkpoint(cp, slot) is None
    cp.write_text('{"items": [1]}', encoding="utf-8")
    assert _load_valid_checkpoint(cp, slot) is None

    valid_items = validate_extraction_payload(_valid_extraction_payload(), slot, revision="ds")
    wrong_tpl = [it.model_copy(update={"template_id": "other"}).model_dump() for it in valid_items]
    cp.write_text(json.dumps({"items": wrong_tpl}), encoding="utf-8")
    assert _load_valid_checkpoint(cp, slot) is None

    cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="k",
        out_path=tmp_path / "out.jsonl",
        numeric_specs_path=tmp_path / "specs.jsonl",
        checkpoint_dir=tmp_path / "cp",
        backup_root=tmp_path / "bk",
        datasheet_path=tmp_path / "DS.md",
        capacity_window_size=10,
        capacity_failure_rate_threshold=0.30,
    )
    state = _RunState()
    for _ in range(10):
        _record_capacity_outcome(state, succeeded=False, cfg=cfg)
    assert state.stopped_for_capacity is True

    monkeypatch.delenv("SAYZEK_UPSTREAM_BASE_URL", raising=False)
    monkeypatch.delenv("SAYZEK_UPSTREAM_API_KEY", raising=False)
    missing_env = tmp_path / "missing.env"
    with pytest.raises(RuntimeError, match="Missing"):
        resolve_evren_credentials(missing_env)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "SAYZEK_UPSTREAM_BASE_URL=https://from.file/v1\nSAYZEK_UPSTREAM_API_KEY=file-key\n",
        encoding="utf-8",
    )
    assert resolve_evren_credentials(env_file) == ("https://from.file/v1", "file-key")
    monkeypatch.setenv("SAYZEK_UPSTREAM_API_KEY", "env-override")
    assert resolve_evren_credentials(env_file) == ("https://from.file/v1", "env-override")


def test_safe_eval_formula_extended_ast_and_sampling_errors() -> None:
    """Covers remaining safe AST operators/errors and variable domain checks."""
    assert (
        safe_eval_formula("+a - (-b) + (c // d) + (c % d)", {"a": 1, "b": 2, "c": 7, "d": 3}) == 6
    )
    assert safe_eval_formula("max(a, b)", {"a": 2, "b": 9}) == pytest.approx(9.0)

    for expr in (
        "",
        "1 +",
        "~a",
        "True",
        "a & b",
        "a // 0",
        "a % 0",
        "a ** 20",
        "round(a, ndigits=1)",
        "min()",
        "1e13",
    ):
        with pytest.raises(FormulaError):
            safe_eval_formula(expr, {"a": 4, "b": 2})

    rng = random.Random(7)
    dec_val, dec_places = _sample_variable(
        NumericVariableSpec(type="decimal", min=1.0, max=2.5, step=0.25, decimals=2), rng
    )
    assert 1.0 <= dec_val <= 2.5 and dec_places == 2

    ch_val, ch_dec = _sample_variable(NumericVariableSpec(type="choice", values=[0.25, 0.5]), rng)
    assert ch_val in {0.25, 0.5} and ch_dec in {1, 2}

    for bad_var in (
        NumericVariableSpec(type="choice", values=[]),
        NumericVariableSpec.model_construct(type="choice", decimals=0, values=[True]),
        NumericVariableSpec(type="int", min=10, max=10),
        NumericVariableSpec(type="int", min=1.2, max=1.5),
        NumericVariableSpec(type="int", min=1, max=5, step=10),
        NumericVariableSpec(type="decimal", min=1.0, max=1.1, step=1.0, decimals=1),
    ):
        with pytest.raises(ValueError):
            _sample_variable(bad_var, rng)


def test_package_validators_reject_malformed_inputs() -> None:
    """Exercises structural and semantic rejection paths across all five packages."""
    ext_slot = _sample_slot("extraction")
    for mutate in (
        lambda p: p.update({"passage": "Çok kısa metin."}),
        lambda p: p.update({"questions": p["questions"][:2]}),
        lambda p: p["questions"][0].update({"difficulty": "extreme"}),
        lambda p: p["questions"][1].update({"difficulty": "easy"}),
        lambda p: p["questions"][1].update({"question": p["questions"][0]["question"]}),
    ):
        bad_ext = _valid_extraction_payload()
        mutate(bad_ext)
        with pytest.raises(ValueError):
            validate_extraction_payload(bad_ext, ext_slot, revision="ds")

    cmp_slot = _sample_slot("comparison")
    for mutate in (
        lambda p: p.update({"sources": p["sources"][:1]}),
        lambda p: p["sources"][0].update({"text": "Kısa kaynak metni."}),
        lambda p: p["sources"][1].update({"label": p["sources"][0]["label"]}),
        lambda p: p.update({"questions": p["questions"][:2]}),
        lambda p: p["questions"][0].update({"gold_answer": "yok"}),
        lambda p: p["questions"][1].update({"question": p["questions"][0]["question"]}),
        lambda p: p["questions"][0].update({"rubric": ["Tek kriter"]}),
        lambda p: p["questions"][0].update({"rubric": ["Kısa", "Güney 510 paket belirtilir"]}),
        lambda p: p["questions"][0].update(
            {"rubric": ["Kuzey 420 paket belirtilir", "Kuzey 420 paket belirtilir"]}
        ),
    ):
        bad_cmp = _valid_comparison_payload()
        mutate(bad_cmp)
        with pytest.raises(ValueError):
            validate_comparison_payload(bad_cmp, cmp_slot, revision="ds")

    bad_num = _valid_numeric_spec()
    bad_num["variants"][1]["difficulty"] = "easy"
    with pytest.raises(ValueError, match="one easy/medium/hard"):
        validate_numeric_spec(bad_num)

    bad_num2 = _valid_numeric_spec()
    bad_num2["variants"][0]["prompt_template"] = "Bu soruda hiç değişken yok ama yeterli uzun."
    with pytest.raises(ValueError, match="placeholders"):
        validate_numeric_spec(bad_num2)

    bad_num3 = _valid_numeric_spec()
    bad_num3["variants"][0]["variables"]["extra"] = {"type": "int", "min": 1, "max": 5}
    with pytest.raises(ValueError, match="declared variables"):
        validate_numeric_spec(bad_num3)

    # Always-negative formula triggers numeric instantiation failure guard.
    neg_spec_raw = _valid_numeric_spec()
    neg_spec_raw["variants"][0]["formula"] = "0 - (kasa * adet)"
    neg_spec = validate_numeric_spec(neg_spec_raw)
    with pytest.raises(ValueError, match="non-negative"):
        instantiate_numeric_items(neg_spec, _sample_slot("numeric", cluster_size=8), revision="ds")

    cls_slot = _sample_slot("classification")
    for mutate in (
        lambda p: p.update({"labels": ["bir", "iki"]}),
        lambda p: p.update({"labels": ["bir", "BİR", "üç"]}),
        lambda p: p.update({"items": p["items"][:2]}),
        lambda p: p["items"][0].update({"text": "Kısa"}),
        lambda p: p["items"][1].update({"text": p["items"][0]["text"]}),
        lambda p: [it.update({"gold_answer": p["labels"][0]}) for it in p["items"]],
    ):
        bad_cls = _valid_classification_payload()
        mutate(bad_cls)
        with pytest.raises(ValueError):
            validate_classification_payload(bad_cls, cls_slot, revision="ds")

    agn_slot = _sample_slot("agent")
    for mutate in (
        lambda p: p.update({"tools": p["tools"][:2]}),
        lambda p: p["tools"][1].update({"name": p["tools"][0]["name"]}),
        lambda p: p["tools"][0].update({"parameters": {"type": "array"}}),
        lambda p: p["tools"][0]["parameters"].update({"required": [123]}),
        lambda p: p.update({"tasks": p["tasks"][:2]}),
        lambda p: p["tasks"][1].update({"prompt": p["tasks"][0]["prompt"]}),
        lambda p: p["tasks"][0].update({"initial_state": {}}),
        lambda p: p["tasks"][0].update(
            {"expected_tool_trace": p["tasks"][0]["expected_tool_trace"][:1]}
        ),
        lambda p: p["tasks"][0]["expected_tool_trace"][0].update({"name": "olmayan_arac"}),
    ):
        bad_agn = _valid_agent_payload()
        mutate(bad_agn)
        with pytest.raises(ValueError):
            validate_agent_payload(bad_agn, agn_slot, revision="ds")


async def test_generate_retries_repair_round_and_capacity_stop(tmp_path: Path) -> None:
    """Covers empty-200 retry, validation retry, duplicate repair round, and failure/stop paths."""
    calls_by_prompt: dict[str, int] = {}

    def repair_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_msg = body["messages"][-1]["content"]
        calls_by_prompt[user_msg] = calls_by_prompt.get(user_msg, 0) + 1
        call_idx = sum(calls_by_prompt.values())
        if call_idx == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "  "}}]})
        if call_idx == 2:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"bad": "schema"}'}}]},
            )
        payload = _valid_classification_payload()
        if "tamamen farklı kurgu" in user_msg:
            payload = {
                "task_instruction": "Farklı alan için kütüphane talebini etiketle.",
                "labels": ["üyelik", "katalog", "salon"],
                "items": [
                    {
                        "text": "Kütüphane kartımın yenilenmesi için hangi belge gerekiyor?",
                        "gold_answer": "üyelik",
                        "difficulty": "easy",
                    },
                    {
                        "text": "Sessiz okuma odasındaki prizlerin bir kısmı çalışmıyor.",
                        "gold_answer": "salon",
                        "difficulty": "medium",
                    },
                    {
                        "text": "Aradığım dergi arşivde görünüyor ama rafta bulunamadı.",
                        "gold_answer": "katalog",
                        "difficulty": "hard",
                    },
                    {
                        "text": "Kartım aktif görünse de çevrimiçi veritabanına bağlanamıyorum.",
                        "gold_answer": "üyelik",
                        "difficulty": "hard",
                    },
                ],
            }
        return httpx.Response(
            200,
            json={
                "model": "deepseek-v4.1-flash",
                "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 30},
            },
        )

    cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="k",
        out_path=tmp_path / "v1_draft.jsonl",
        numeric_specs_path=tmp_path / "specs.jsonl",
        checkpoint_dir=tmp_path / "cp",
        backup_root=tmp_path / "bk",
        datasheet_path=tmp_path / "DS.md",
        packages=("classification",),
        limit_per_package=2,
        concurrency=1,
        base_delay_s=0.0,
        max_delay_s=0.0,
        max_dup_repair_rounds=1,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(repair_handler)) as client:
        res = await generate_routebench_draft(cfg, client=client)

    assert res.completed_components == 2
    assert res.retries == 1
    assert res.validation_retries == 1
    assert res.near_duplicate_pairs_remaining == 0

    # Non-retryable 400 + ConnectError exhaustion triggers failure + capacity stop cleanly.
    def fail_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    fail_cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="k",
        out_path=tmp_path / "fail_out.jsonl",
        numeric_specs_path=tmp_path / "fail_specs.jsonl",
        checkpoint_dir=tmp_path / "fail_cp",
        backup_root=tmp_path / "fail_bk",
        datasheet_path=tmp_path / "FAIL_DS.md",
        packages=("classification",),
        limit_per_package=15,
        concurrency=1,
        max_retries=1,
        max_validation_retries=1,
        base_delay_s=0.0,
        max_delay_s=0.0,
        capacity_window_size=10,
        capacity_failure_rate_threshold=0.50,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)) as client:
        fail_res = await generate_routebench_draft(fail_cfg, client=client)

    assert fail_res.stopped_for_capacity is True
    assert fail_res.failed_components >= 5
    assert fail_res.failures


def test_build_routebench_cli_parse_and_exit_codes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tests scripts/build_routebench.py argument parsing and exit status handling."""
    assert build_cli._parse_packages(None) is None
    assert build_cli._parse_packages(["agent", "numeric", "agent"]) == ("agent", "numeric")
    with pytest.raises(argparse.ArgumentTypeError):
        build_cli._parse_packages(["unknown_pkg"])

    monkeypatch.setattr(build_cli, "resolve_evren_credentials", lambda _env: ("https://u", "key"))

    ok_result = GenerationResult(
        model="deepseek-v4.1-flash",
        observed_revision="deepseek-v4.1-flash",
        planned_components=1,
        completed_components=1,
        resumed_components=0,
        generated_components=1,
        failed_components=0,
        total_items=4,
        retries=0,
        validation_retries=0,
        tokens_in=10,
        tokens_out=20,
        cached_tokens_in=0,
        credits_charged=0.001,
        stopped_for_capacity=False,
        near_duplicate_pairs_remaining=0,
        draft_sha256="a" * 64,
        numeric_specs_sha256="b" * 64,
        backup_dir=str(tmp_path),
    )

    async def _fake_ok(_cfg: GenerationConfig) -> GenerationResult:
        return ok_result

    monkeypatch.setattr(build_cli, "generate_routebench_draft", _fake_ok)
    assert build_cli.main(["--packages", "classification", "--limit-per-package", "1"]) == 0

    async def _fake_stop(_cfg: GenerationConfig) -> GenerationResult:
        return ok_result.model_copy(update={"stopped_for_capacity": True, "failed_components": 1})

    monkeypatch.setattr(build_cli, "generate_routebench_draft", _fake_stop)
    assert build_cli.main(["--packages", "classification"]) == 1
