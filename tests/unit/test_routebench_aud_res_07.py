"""TDD regression tests for AUD-RES-07 fixes and selective RouteBench regeneration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts import build_routebench

from sayzek.sim.b0_b1 import load_route_items
from sayzek.sim.routebench import (
    ComponentSlot,
    GenerationConfig,
    PackageName,
    _load_valid_checkpoint,
    build_component_plan,
    generate_routebench_draft,
    instantiate_numeric_items,
    validate_agent_payload,
    validate_classification_payload,
    validate_numeric_spec,
)


def _slot(package: PackageName, index: int = 1) -> ComponentSlot:
    return build_component_plan(packages=(package,), limit_per_package=index, seed=42)[index - 1]


def _valid_numeric_payload(unused_in_easy: bool = False) -> dict[str, Any]:
    easy_formula = "kasa * adet" if not unused_in_easy else "kasa * 2"
    return {
        "variants": [
            {
                "difficulty": "easy",
                "prompt_template": "Depoda {kasa} kasa ve her kasada {adet} adet ürün var.",
                "variables": {
                    "kasa": {"type": "int", "min": 10, "max": 20, "step": 2},
                    "adet": {"type": "int", "min": 5, "max": 10, "step": 1},
                },
                "formula": easy_formula,
            },
            {
                "difficulty": "medium",
                "prompt_template": "Fiyatı {f} TL olan {n} kalem ürün alındı.",
                "variables": {
                    "f": {"type": "int", "min": 100, "max": 300, "step": 50},
                    "n": {"type": "int", "min": 2, "max": 8, "step": 1},
                },
                "formula": "f * n",
            },
            {
                "difficulty": "hard",
                "prompt_template": "Toplam {a} kutudan {b} kutu çıkarılıp {c} ile çarpılır.",
                "variables": {
                    "a": {"type": "int", "min": 50, "max": 80, "step": 5},
                    "b": {"type": "int", "min": 10, "max": 20, "step": 5},
                    "c": {"type": "int", "min": 2, "max": 5, "step": 1},
                },
                "formula": "(a - b) * c",
            },
        ]
    }


def _valid_agent_payload(*, noop_task0: bool = False, wrapped: bool = False) -> dict[str, Any]:
    tools: list[dict[str, Any]] = [
        {
            "name": "stok_oku",
            "description": "Ürün stok miktarını döner.",
            "parameters": {
                "type": "object",
                "properties": {"kod": {"type": "string"}},
                "required": ["kod"],
            },
        },
        {
            "name": "stok_guncelle",
            "description": "Ürün stok miktarını günceller.",
            "parameters": {
                "type": "object",
                "properties": {"kod": {"type": "string"}, "adet": {"type": "integer"}},
                "required": ["kod", "adet"],
            },
        },
        {
            "name": "uyari_yaz",
            "description": "Kayıt uyarısı ekler.",
            "parameters": {
                "type": "object",
                "properties": {"kod": {"type": "string"}},
                "required": ["kod"],
            },
        },
    ]
    if wrapped:
        tools = [{"type": "function", "function": t} for t in tools]

    init_state_0 = {"kod": "AGN-10", "adet": 5}
    final_state_0 = dict(init_state_0) if noop_task0 else {"kod": "AGN-10", "adet": 12}

    return {
        "tools": tools,
        "tasks": [
            {
                "prompt": "AGN-10 stoğunu kontrol edip adedi 12 yap.",
                "difficulty": "easy",
                "initial_state": init_state_0,
                "expected_tool_trace": [
                    {"name": "stok_oku", "arguments": {"kod": "AGN-10"}},
                    {"name": "stok_guncelle", "arguments": {"kod": "AGN-10", "adet": 12}},
                ],
                "expected_final_state": final_state_0,
            },
            {
                "prompt": "AGN-20 stoğunu oku ve uyarı yaz.",
                "difficulty": "medium",
                "initial_state": {"kod": "AGN-20", "adet": 3},
                "expected_tool_trace": [
                    {"name": "stok_oku", "arguments": {"kod": "AGN-20"}},
                    {"name": "uyari_yaz", "arguments": {"kod": "AGN-20"}},
                ],
                "expected_final_state": {"kod": "AGN-20", "adet": 3, "uyari": True},
            },
            {
                "prompt": "AGN-30 stoğunu 20 olarak güncelle ve uyarı oluştur.",
                "difficulty": "hard",
                "initial_state": {"kod": "AGN-30", "adet": 8},
                "expected_tool_trace": [
                    {"name": "stok_guncelle", "arguments": {"kod": "AGN-30", "adet": 20}},
                    {"name": "uyari_yaz", "arguments": {"kod": "AGN-30"}},
                ],
                "expected_final_state": {"kod": "AGN-30", "adet": 20, "uyari": True},
            },
            {
                "prompt": "AGN-40 stoğunu okuyup 0'a çek ve uyarı ekle.",
                "difficulty": "hard",
                "initial_state": {"kod": "AGN-40", "adet": 4},
                "expected_tool_trace": [
                    {"name": "stok_oku", "arguments": {"kod": "AGN-40"}},
                    {"name": "stok_guncelle", "arguments": {"kod": "AGN-40", "adet": 0}},
                    {"name": "uyari_yaz", "arguments": {"kod": "AGN-40"}},
                ],
                "expected_final_state": {"kod": "AGN-40", "adet": 0, "uyari": True},
            },
        ],
    }


def _classification_payload(tag: str) -> dict[str, Any]:
    return {
        "task_instruction": f"Kayıt {tag} metnine uygun tek sınıf etiketini seç.",
        "labels": ["Acil Onay", "Standart İşlem", "İptal Talebi"],
        "items": [
            {
                "text": f"Bölüm {tag} sabah raporu: tüm teslimatlar sorunsuz tamamlandı.",
                "gold_answer": "Standart İşlem",
                "difficulty": "easy",
            },
            {
                "text": f"Bölüm {tag} destek notu: soğutucu alarmı verdiği için derhal onay gerek.",
                "gold_answer": "Acil Onay",
                "difficulty": "medium",
            },
            {
                "text": (
                    f"Bölüm {tag} bildiriminde gecikme yok ama sevkiyat iptal edildiği yazıldı."
                ),
                "gold_answer": "İptal Talebi",
                "difficulty": "hard",
            },
            {
                "text": f"Bölüm {tag} denetimi acil görünse de aslında standart sıraya alındı.",
                "gold_answer": "Standart İşlem",
                "difficulty": "hard",
            },
        ],
    }


def test_validate_numeric_spec_rejects_unused_declared_variable() -> None:
    """AST validation rejects formulas that omit any declared variable."""
    spec = validate_numeric_spec(_valid_numeric_payload(unused_in_easy=False))
    assert len(spec.variants) == 3

    with pytest.raises(ValueError, match="unused"):
        validate_numeric_spec(_valid_numeric_payload(unused_in_easy=True))


def test_validate_agent_payload_wraps_openai_tools_and_rejects_noop() -> None:
    """Agent tools must use OpenAI function envelope and reject initial == final state."""
    slot = _slot("agent", index=1)
    items_flat = validate_agent_payload(_valid_agent_payload(wrapped=False), slot, revision="r1")
    assert items_flat[0].agent_spec is not None
    tools = items_flat[0].agent_spec["tools"]
    assert all(
        t.get("type") == "function"
        and isinstance(t.get("function"), dict)
        and isinstance(t["function"].get("name"), str)
        for t in tools
    )

    items_wrapped = validate_agent_payload(_valid_agent_payload(wrapped=True), slot, revision="r1")
    assert items_wrapped[0].agent_spec == items_flat[0].agent_spec

    with pytest.raises(ValueError, match="initial_state"):
        validate_agent_payload(_valid_agent_payload(noop_task0=True), slot, revision="r1")


async def test_near_duplicate_repair_preserves_checkpoint_when_repair_fails(
    tmp_path: Path,
) -> None:
    """Failing repair round must leave existing valid checkpoint intact (AUD-RES-07)."""
    dup_text_a = (
        "Kurumsal lojistik deposunda sabah sayımında tüm paletlerin soğuk zincir "
        "etiketleri tek tek tarandı ve vardiya raporu imzalandı."
    )
    dup_text_b = (
        "Kurumsal lojistik deposunda sabah sayımında tüm paletlerin soğuk zincir "
        "etiketleri tek tek tarandı ve vardiya tutanağı onaylandı."
    )

    def _cls_payload(body_line: str, extra: str) -> str:
        return json.dumps(
            {
                "task_instruction": f"Duruma uygun etiketi seç ({extra}).",
                "labels": ["Acil Onay", "Standart İşlem", "İptal Talebi"],
                "items": [
                    {
                        "text": body_line,
                        "gold_answer": "Standart İşlem",
                        "difficulty": "easy",
                    },
                    {
                        "text": f"İkinci kayıt {extra}: soğutucu basıncı alarm eşiğine ulaştı.",
                        "gold_answer": "Acil Onay",
                        "difficulty": "medium",
                    },
                    {
                        "text": f"Üçüncü kayıt {extra}: sipariş iptal formu müşteriden ulaştı.",
                        "gold_answer": "İptal Talebi",
                        "difficulty": "hard",
                    },
                    {
                        "text": f"Dördüncü kayıt {extra}: ertelenen kontrol tekrar sıraya alındı.",
                        "gold_answer": "Standart İşlem",
                        "difficulty": "hard",
                    },
                ],
            },
            ensure_ascii=False,
        )

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content)
        prompt = body["messages"][1]["content"]
        if "EK DÜZELTME NOTU" in prompt:
            # Repair attempt fails upstream with 400 so component would disappear if pre-unlinked.
            return httpx.Response(400, json={"error": {"message": "repair rejected"}})
        content = (
            _cls_payload(dup_text_a, "ilk") if calls == 1 else _cls_payload(dup_text_b, "ikinci")
        )
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 30,
                    "evren": {"routed_model": "deepseek/deepseek-v4.1-flash"},
                },
            },
        )

    cp_dir = tmp_path / "cp"
    cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="k",
        out_path=tmp_path / "v1_draft.jsonl",
        numeric_specs_path=tmp_path / "specs.jsonl",
        checkpoint_dir=cp_dir,
        backup_root=tmp_path / "bk",
        datasheet_path=tmp_path / "DS.md",
        packages=("classification",),
        limit_per_package=2,
        concurrency=1,
        max_retries=0,
        near_dup_threshold=0.70,
        max_dup_repair_rounds=1,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res = await generate_routebench_draft(cfg, client=client)

    # Both components remain in output and checkpoints even though the repair call failed.
    assert res.completed_components == 2
    assert res.total_items == 8
    assert len(list(cp_dir.glob("cls-*.json"))) == 2


async def test_selective_regeneration_preserves_other_packages_verbatim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Selective regen only calls EVREN for regen_packages and preserves base_dataset packages."""
    cls_slot = _slot("classification", index=1)

    cls_items = validate_classification_payload(
        _classification_payload("korunan"), cls_slot, revision="ds@v4.1"
    )
    num_slot = _slot("numeric", index=1)
    old_num_spec = validate_numeric_spec(_valid_numeric_payload(unused_in_easy=False))
    num_items = instantiate_numeric_items(old_num_spec, num_slot, revision="ds@v4.1", seed=42)
    agn_slot = _slot("agent", index=1)
    agn_items = validate_agent_payload(_valid_agent_payload(), agn_slot, revision="ds@v4.1")

    base_path = tmp_path / "v1_draft.jsonl"
    base_items = cls_items + num_items + agn_items
    base_path.write_text(
        "".join(it.model_dump_json() + "\n" for it in base_items), encoding="utf-8"
    )
    base_bytes_before = base_path.read_bytes()

    called_packages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt = body["messages"][1]["content"]
        if "PAKET: numeric" in prompt:
            called_packages.append("numeric")
            content = json.dumps(_valid_numeric_payload(unused_in_easy=False), ensure_ascii=False)
        elif "PAKET: agent" in prompt:
            called_packages.append("agent")
            content = json.dumps(_valid_agent_payload(wrapped=True), ensure_ascii=False)
        else:
            raise AssertionError(f"Unexpected regeneration request: {prompt[:80]}")
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 20,
                    "evren": {"routed_model": "deepseek/deepseek-v4.1-flash"},
                },
            },
        )

    out_path = tmp_path / "v1_draft2.jsonl"
    cfg = GenerationConfig(
        base_url="https://mock.evren/v1",
        api_key="k",
        out_path=out_path,
        numeric_specs_path=tmp_path / "specs.jsonl",
        checkpoint_dir=tmp_path / "cp2",
        backup_root=tmp_path / "bk",
        datasheet_path=tmp_path / "DS.md",
        packages=("classification", "numeric", "agent"),
        limit_per_package=1,
        base_dataset_path=base_path,
        regen_packages=("numeric", "agent"),
        concurrency=1,
        max_retries=0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res = await generate_routebench_draft(cfg, client=client)

    assert set(called_packages) == {"numeric", "agent"}
    assert res.completed_components == 3
    assert base_path.read_bytes() == base_bytes_before

    new_items = load_route_items(out_path)
    preserved_cls = [it for it in new_items if it.package == "classification"]
    assert preserved_cls == cls_items

    # CLI validation rejects mismatched --base-dataset / --regen-packages flags.
    monkeypatch.setenv("SAYZEK_UPSTREAM_BASE_URL", "https://mock.evren/v1")
    monkeypatch.setenv("SAYZEK_UPSTREAM_API_KEY", "k")
    with pytest.raises(SystemExit):
        build_routebench.main(["--regen-packages", "numeric"])
    with pytest.raises(SystemExit):
        build_routebench.main(["--base-dataset", str(base_path)])


def test_load_valid_checkpoint_rejects_unused_numeric_and_flat_or_noop_agent(
    tmp_path: Path,
) -> None:
    """Checkpoint resume must reject legacy invalid numeric specs and flat/no-op agent rows."""
    num_slot = _slot("numeric", index=1)
    num_cp = tmp_path / "num-001.json"
    bad_spec = _valid_numeric_payload(unused_in_easy=True)
    num_items = instantiate_numeric_items(
        validate_numeric_spec(_valid_numeric_payload(unused_in_easy=False)),
        num_slot,
        revision="ds",
        seed=42,
    )
    num_cp.write_text(
        json.dumps(
            {
                "component_id": num_slot.component_id,
                "items": [it.model_dump() for it in num_items],
                "numeric_spec": {"variants": bad_spec["variants"]},
            }
        ),
        encoding="utf-8",
    )
    assert _load_valid_checkpoint(num_cp, num_slot) is None

    agn_slot = _slot("agent", index=1)
    agn_items = validate_agent_payload(_valid_agent_payload(wrapped=True), agn_slot, revision="ds")
    agn_cp = tmp_path / "agn-001.json"
    flat_items = [it.model_dump() for it in agn_items]
    flat_items[0]["agent_spec"]["tools"] = [
        t["function"] for t in flat_items[0]["agent_spec"]["tools"]
    ]
    agn_cp.write_text(
        json.dumps({"component_id": agn_slot.component_id, "items": flat_items}),
        encoding="utf-8",
    )
    assert _load_valid_checkpoint(agn_cp, agn_slot) is None

    noop_items = [it.model_dump() for it in agn_items]
    noop_items[0]["agent_spec"]["expected_final_state"] = dict(
        noop_items[0]["agent_spec"]["initial_state"]
    )
    agn_cp.write_text(
        json.dumps({"component_id": agn_slot.component_id, "items": noop_items}),
        encoding="utf-8",
    )
    assert _load_valid_checkpoint(agn_cp, agn_slot) is None
