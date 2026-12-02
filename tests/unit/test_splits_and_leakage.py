"""Unit and CI integrity tests for Faz 1.8 (T03) 50/10/40 group split and leakage audit."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import ValidationError
from scripts.audit_splits import main as audit_cli_main

from sayzek.sim import (
    RouteItem,
    SplitDataset,
    SplitRatios,
    audit_splits,
    render_audit_markdown,
    split_route_items,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_item(
    item_id: str,
    *,
    package: str = "extraction",
    prompt: str | None = None,
    template_id: str | None = None,
    source_group_id: str | None = None,
) -> RouteItem:
    return RouteItem(
        item_id=item_id,
        package=package,
        prompt=prompt or f"Benzersiz içerik kimliği {item_id} için ayrıntılı soru metni nedir?",
        gold_answer="cevap",
        scorer_type="em_f1",
        template_id=template_id or f"tpl-{item_id}",
        source_group_id=source_group_id or f"grp-{item_id}",
    )


def test_split_ratios_validation_rejects_bad_sum() -> None:
    """SplitRatios enforces strictly positive weights summing to 1.0."""
    with pytest.raises(ValidationError):
        SplitRatios(train=0.5, val=0.2, test=0.2)
    with pytest.raises(ValidationError):
        SplitRatios(train=0.0, val=0.5, test=0.5)


def test_split_route_items_exact_50_10_40_and_zero_leakage() -> None:
    """Group splitter achieves 50/10/40 counts deterministically with zero leakage."""
    items: list[RouteItem] = []
    prompts_by_idx = [
        ("Kargo gecikme cezası hangi tarihte uygulanır", "Günlük ceza tutarı kaç TL"),
        ("Donanım garanti kapsamı kaç ay geçerlidir", "Toplam bakım bedeli nedir"),
        ("Yazılım lisans yenileme yetkisi kime aittir", "Yıllık lisans ücreti kaç dolardır"),
        ("Fatura itiraz dilekçesi nereye gönderilir", "Net indirim yüzdesi kaçtır"),
        ("Kurulum randevusu nasıl iptal edilir", "Servis ekibi saat kaçta gelir"),
        ("Depo sayım mutabakatını kim imzalar", "Kalan stok adedi kaçtır"),
        ("Enerji tüketim raporunu hangi birim hazırlar", "Aylık elektrik gideri kaç kWh"),
        ("Personel nöbet çizelgesi ne zaman yayımlanır", "Haftalık fazla mesai kaç saattir"),
        ("Tedarikçi sözleşme fesih ihbarı kaç gün öncedir", "Peşinat kesintisi yüzde kaç"),
        ("Kalite kontrol denetim tutanağı nerede saklanır", "Hatalı parça oranı kaçtır"),
    ]
    for pkg in ("extraction", "numeric"):
        for g_idx in range(10):
            base_q = prompts_by_idx[g_idx][0 if pkg == "extraction" else 1]
            for k in range(3):
                items.append(
                    _make_item(
                        f"{pkg[:3]}-{g_idx:02d}-{k}",
                        package=pkg,
                        prompt=f"{base_q}? Örnek varyant numarası {k + 1} açıklaması.",
                        template_id=f"{pkg}-tpl-{g_idx}",
                        source_group_id=f"{pkg}-grp-{g_idx}",
                    )
                )

    ds_a = split_route_items(items, seed=42)
    ds_b = split_route_items(items, seed=42)
    assert ds_a == ds_b
    assert len(ds_a.train) == 30
    assert len(ds_a.val) == 6
    assert len(ds_a.test) == 24

    report = audit_splits(ds_a)
    assert report.passed is True
    assert report.template_id_overlaps == {}
    assert report.source_group_id_overlaps == {}
    assert report.exact_duplicates == []
    assert report.near_duplicates == []
    assert "GEÇTİ" in render_audit_markdown(report)


def test_split_route_items_keeps_transitive_template_and_source_group_together() -> None:
    """Transitive template_id <-> source_group_id edges stay in the same connected component."""
    chain = [
        _make_item(
            "c1",
            template_id="T_SHARED",
            source_group_id="G_1",
            prompt="Birinci sözleşmedeki ödeme vadesi nedir?",
        ),
        _make_item(
            "c2",
            template_id="T_SHARED",
            source_group_id="G_2",
            prompt="İkinci belgede yer alan teslimat adresi neresidir?",
        ),
        _make_item(
            "c3",
            template_id="T_OTHER",
            source_group_id="G_2",
            prompt="Üçüncü tablodaki stok miktarı kaç adettir?",
        ),
    ]
    singles = [
        _make_item(
            f"s-{i:02d}",
            prompt=f"Bağımsız örnek numarası {i:02d} kapsamında yıllık bütçe ne kadardır?",
        )
        for i in range(17)
    ]

    ds = split_route_items([*chain, *singles], seed=7)
    split_for_chain = {
        name
        for name, split_items in ds.by_name().items()
        for it in split_items
        if it.item_id in {"c1", "c2", "c3"}
    }
    assert len(split_for_chain) == 1
    assert audit_splits(ds).passed is True


def test_audit_splits_catches_all_five_leakage_types() -> None:
    """Auditor catches template, source_group, normalized exact, char-ngram, and embed leaks."""
    base = SplitDataset(
        train=[
            _make_item(
                "tr-1",
                template_id="tpl-leak",
                source_group_id="grp-tr-1",
                prompt="İstanbul merkezli sözleşme teslim tarihi kaç gündür?",
            ),
            _make_item(
                "tr-2",
                template_id="tpl-tr-2",
                source_group_id="grp-tr-2",
                prompt="Ankara deposundan çıkan sevkiyatların toplam ağırlığı kaç kilogramdır?",
            ),
        ],
        val=[
            _make_item(
                "va-1",
                template_id="tpl-val-1",
                source_group_id="grp-leak",
                prompt="İzmir şubesindeki aylık elektrik faturası kaç Türk lirasıdır?",
            )
        ],
        test=[
            _make_item(
                "te-template-leak",
                template_id="tpl-leak",
                source_group_id="grp-te-1",
                prompt="Bursa fabrikasında üretilen vardiya parçası sayısı kaçtır?",
            ),
            _make_item(
                "te-group-leak",
                template_id="tpl-te-2",
                source_group_id="grp-leak",
                prompt="Antalya bölgesindeki araç kiralama sözleşmesi kaç aylıktır?",
            ),
            _make_item(
                "te-exact-dup",
                template_id="tpl-te-3",
                source_group_id="grp-te-3",
                prompt="İSTANBUL   merkezli sözleşme teslim tarihi kaç gündür?",
            ),
            _make_item(
                "te-near-dup",
                template_id="tpl-te-4",
                source_group_id="grp-te-4",
                prompt="Ankara deposundan çıkan sevkiyatların toplam ağırlığı kaç kilodur?",
            ),
        ],
    )

    def _mock_embed_fn(texts: Sequence[str]) -> list[list[float]]:
        vecs: list[list[float]] = []
        for idx, text in enumerate(texts):
            if "İzmir" in text or "Antalya" in text:
                vecs.append([0.99, 0.14])
            else:
                vecs.append([0.0 if idx % 2 else 1.0, 1.0 if idx % 2 else 0.0])
        return vecs

    report = audit_splits(
        base, char_ngram_threshold=0.85, embed_fn=_mock_embed_fn, embedding_threshold=0.90
    )
    assert report.passed is False
    assert report.template_id_overlaps == {"train__test": ["tpl-leak"]}
    assert report.source_group_id_overlaps == {"val__test": ["grp-leak"]}
    assert any(
        m.item_id_a == "tr-1" and m.item_id_b == "te-exact-dup" and m.method == "exact_normalized"
        for m in report.exact_duplicates
    )
    assert any(
        m.item_id_a == "tr-2" and m.item_id_b == "te-near-dup" and m.method == "char_ngram_cosine"
        for m in report.near_duplicates
    )
    assert any(
        m.item_id_a == "va-1" and m.item_id_b == "te-group-leak" and m.method == "embedding_cosine"
        for m in report.embedding_near_duplicates
    )
    assert "KALDI" in render_audit_markdown(report)


def test_pilot_dataset_splits_and_audits_cleanly_via_cli(tmp_path: Path) -> None:
    """Real 100-item pilot splits cleanly via CLI with 0 leakage, and injected leak fails CI."""
    pilot_path = REPO_ROOT / "data" / "pilot" / "route_pilot.jsonl"
    out_dir = tmp_path / "pilot_splits"
    rc = audit_cli_main(
        ["--split-input", str(pilot_path), "--out-dir", str(out_dir), "--seed", "42"]
    )
    assert rc == 0

    report_json = json.loads((out_dir / "split_audit_report.json").read_text(encoding="utf-8"))
    assert report_json["passed"] is True
    assert sum(report_json["counts"].values()) == 100
    assert (out_dir / "split_audit_report.md").exists()

    # Inject a template_id leak into test.jsonl and confirm --audit-dir returns exit code 1.
    train_first_line = (out_dir / "train.jsonl").read_text(encoding="utf-8").splitlines()[0]
    train_item = RouteItem.model_validate_json(train_first_line)
    leaked_item = _make_item(
        "leaked-test-999",
        template_id=train_item.template_id,
        source_group_id="grp-unique-leak",
        prompt="Tamamen farklı bir konu hakkında yapay sızıntı testi sorusu nedir?",
    )
    test_path = out_dir / "test.jsonl"
    test_path.write_text(
        test_path.read_text(encoding="utf-8") + leaked_item.model_dump_json() + "\n",
        encoding="utf-8",
    )

    rc_fail = audit_cli_main(["--audit-dir", str(out_dir)])
    assert rc_fail == 1
    failed_report = json.loads((out_dir / "split_audit_report.json").read_text(encoding="utf-8"))
    assert failed_report["passed"] is False
    assert train_item.template_id in failed_report["template_id_overlaps"]["train__test"]
