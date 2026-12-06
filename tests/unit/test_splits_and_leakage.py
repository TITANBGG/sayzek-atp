"""Unit and CI integrity tests for Faz 1.8 (T03) 50/10/40 group split and leakage audit."""

import hashlib
import json
import logging
from collections.abc import Sequence
from pathlib import Path

import httpx
import pytest
import scripts.audit_splits as audit_cli
from pydantic import ValidationError
from scripts.audit_splits import evren_embed_texts
from scripts.audit_splits import main as audit_cli_main

from sayzek.sim import (
    RouteItem,
    SplitDataset,
    SplitRatios,
    audit_splits,
    render_audit_markdown,
    split_route_items,
)
from sayzek.sim.splits import (
    _char_ngram_tfidf_vectors,
    _cosine_dense,
    _normalize_for_dedup,
    build_split_manifest,
    find_sparse_cosine_pairs,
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


def _distinct_topics() -> list[str]:
    subjects = [
        "kargo gecikme",
        "donanım garanti",
        "yazılım lisans",
        "fatura itiraz",
        "kurulum randevu",
        "depo sayım",
        "enerji tüketim",
        "personel nöbet",
        "tedarik sözleşme",
        "kalite denetim",
        "gümrük beyanname",
        "bakım onarım",
        "sigorta poliçe",
        "eğitim sertifika",
        "bütçe revizyon",
        "arşiv devir",
        "sunucu yedekleme",
        "network güvenlik",
        "satın alma",
        "muhasebe mahsup",
        "lojistik rota",
        "vergi dilimi",
        "ihale şartname",
        "personel izin",
        "laboratuvar analiz",
        "patent başvuru",
        "tesis kiralama",
        "filo yakıt",
        "çağrı merkezi",
        "çevre atık",
    ]
    verbs = [
        "belgesi hangi birimce onaylanır",
        "kaydı nasıl kapatılır",
        "dosyası ne zaman teslim edilir",
        "özetinde hangi tarih yazar",
        "raporu kime iletilir",
        "metninde geçen tutar nedir",
    ]
    return [f"{subj} süreci {verbs[i % len(verbs)]}" for i, subj in enumerate(subjects)]


def test_split_route_items_exact_50_10_40_and_zero_leakage() -> None:
    """Group splitter achieves 50/10/40 counts with >=25 components and <=8% max share."""
    items: list[RouteItem] = []
    prompts = _distinct_topics()
    for pkg in ("extraction", "numeric"):
        lead = "Belge sorusu:" if pkg == "extraction" else "Sayısal hesap:"
        for g_idx in range(30):
            for k in range(2):
                items.append(
                    _make_item(
                        f"{pkg[:3]}-{g_idx:02d}-{k}",
                        package=pkg,
                        prompt=f"{lead} {prompts[g_idx]} ({pkg}-{g_idx}-{k})",
                        template_id=f"{pkg}-tpl-{g_idx}",
                        source_group_id=f"{pkg}-grp-{g_idx}",
                    )
                )

    ds_a = split_route_items(items, seed=42)
    ds_b = split_route_items(items, seed=42)
    assert ds_a == ds_b
    assert len(ds_a.train) == 60
    assert len(ds_a.val) == 12
    assert len(ds_a.test) == 48

    report = audit_splits(ds_a, mode="strict")
    assert report.passed is True
    assert report.mode == "strict"
    assert report.package_component_counts == {"extraction": 30, "numeric": 30}
    assert report.package_max_component_share["extraction"] <= 0.08
    assert report.package_max_component_share["numeric"] <= 0.08
    assert report.balance_violations == []
    assert report.warnings == []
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
    assert audit_splits(ds, mode="pilot").passed is True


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
        base,
        mode="pilot",
        char_ngram_threshold=0.85,
        embed_fn=_mock_embed_fn,
        embedding_threshold=0.90,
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


def test_audit_splits_strict_vs_pilot_structural_rules() -> None:
    """Component count (<25), share (>8%), and ratio (>±3pp) fail in strict and warn in pilot."""
    prompts = _distinct_topics()

    # Case A: 20 independent components (<25)
    items_20 = [
        _make_item(
            f"a-{i:02d}-{k}",
            prompt=f"{prompts[i]} alt{k}",
            template_id=f"ta-{i}",
            source_group_id=f"ga-{i}",
        )
        for i in range(20)
        for k in range(2)
    ]
    ds_20 = split_route_items(items_20, seed=1)
    rep_strict_a = audit_splits(ds_20, mode="strict")
    rep_pilot_a = audit_splits(ds_20, mode="pilot")
    assert rep_strict_a.passed is False
    assert any("independent components" in msg for msg in rep_strict_a.balance_violations)
    assert rep_pilot_a.passed is True
    assert rep_pilot_a.balance_violations == []
    assert any("independent components" in msg for msg in rep_pilot_a.warnings)

    # Case B: 25 components, one component has 6 of 54 items (11.1% > 8%)
    items_skew: list[RouteItem] = [
        _make_item(
            f"big-{k}",
            prompt=f"{prompts[0]} büyük{k}",
            template_id="tskew-0",
            source_group_id="gskew-0",
        )
        for k in range(6)
    ]
    for i in range(1, 25):
        for k in range(2):
            items_skew.append(
                _make_item(
                    f"sk-{i:02d}-{k}",
                    prompt=f"{prompts[i]} normal{k}",
                    template_id=f"tskew-{i}",
                    source_group_id=f"gskew-{i}",
                )
            )
    ds_skew = split_route_items(items_skew, seed=2)
    rep_strict_b = audit_splits(ds_skew, mode="strict")
    rep_pilot_b = audit_splits(ds_skew, mode="pilot")
    assert rep_strict_b.passed is False
    assert any("largest component share" in msg for msg in rep_strict_b.balance_violations)
    assert rep_pilot_b.passed is True
    assert any("largest component share" in msg for msg in rep_pilot_b.warnings)

    # Case C: 30 clean components manually skewed 55/10/35 (deviation ±5 pp > ±3 pp)
    items_30 = [
        _make_item(
            f"r-{i:02d}-{k}",
            prompt=f"{prompts[i]} oran{k}",
            template_id=f"tr-{i}",
            source_group_id=f"gr-{i}",
        )
        for i in range(30)
        for k in range(2)
    ]
    # 17 components = 34 items (56.7%), 3 = 6 items (10.0%), 10 = 20 items (33.3%).
    ds_ratio = SplitDataset(train=items_30[:34], val=items_30[34:40], test=items_30[40:])
    rep_strict_c = audit_splits(ds_ratio, mode="strict")
    rep_pilot_c = audit_splits(ds_ratio, mode="pilot")
    assert rep_strict_c.passed is False
    assert any("deviates by" in msg for msg in rep_strict_c.balance_violations)
    assert rep_pilot_c.passed is True
    assert any("deviates by" in msg for msg in rep_pilot_c.warnings)


def test_pilot_dataset_splits_and_audits_cleanly_via_cli(tmp_path: Path) -> None:
    """Pilot passes `--mode pilot` with warnings, fails `--mode strict`, and fails on leaks."""
    pilot_path = REPO_ROOT / "data" / "pilot" / "route_pilot.jsonl"
    out_dir = tmp_path / "pilot_splits"
    rc_pilot = audit_cli_main(
        [
            "--split-input",
            str(pilot_path),
            "--out-dir",
            str(out_dir),
            "--seed",
            "42",
            "--mode",
            "pilot",
        ]
    )
    assert rc_pilot == 0

    pilot_report = json.loads((out_dir / "split_audit_report.json").read_text(encoding="utf-8"))
    assert pilot_report["passed"] is True
    assert pilot_report["mode"] == "pilot"
    assert sum(pilot_report["counts"].values()) == 100
    assert len(pilot_report["warnings"]) > 0
    md_path = out_dir / "split_audit_report.md"
    assert md_path.exists()
    top_summary = md_path.read_text(encoding="utf-8").split("## Bölünme Dağılımı")[0]
    assert "41.0% / 28.0% / 31.0%" in top_summary
    assert "Yapısal / Oran Uyarıları" in top_summary

    # Same pilot split must fail in default strict mode due to <25 components and >8% share.
    rc_strict = audit_cli_main(["--audit-dir", str(out_dir), "--mode", "strict"])
    assert rc_strict == 1
    strict_report = json.loads((out_dir / "split_audit_report.json").read_text(encoding="utf-8"))
    assert strict_report["passed"] is False
    assert len(strict_report["balance_violations"]) > 0

    # Inject a template_id leak into test.jsonl: even --mode pilot must return exit code 1.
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

    rc_fail = audit_cli_main(["--audit-dir", str(out_dir), "--mode", "pilot"])
    assert rc_fail == 1
    failed_report = json.loads((out_dir / "split_audit_report.json").read_text(encoding="utf-8"))
    assert failed_report["passed"] is False
    assert train_item.template_id in failed_report["template_id_overlaps"]["train__test"]


def test_find_sparse_cosine_pairs_matches_brute_force_exactly() -> None:
    """Pruned inverted-index cosine join must match brute-force all-pairs cosine identically."""
    texts = [
        "Belediye sokak lambaları haftalardır arızalı ve çok karanlık.",
        "Belediye sokak lambaları haftalardır arızalı ve kapkaranlık.",
        "Belediye sokak lambaları aylar önce onarıldı ama şimdi yine arızalı.",
        "Tarım kooperatifinde elma hasadı eylül ayında tamamlanacak.",
        "Tarım kooperatifinde armut hasadı eylül ayında tamamlanacak.",
        "Tamamen alakasız başka bir konuda farklı kelimelerle yazılmış metin.",
    ]
    groups = ["g1", "g2", "g1", "g3", "g4", "g5"]
    vecs = _char_ngram_tfidf_vectors([_normalize_for_dedup(t) for t in texts])
    skip = {(3, 4)}

    for threshold in (0.45, 0.70, 0.80, 0.85, 0.95):
        expected: list[tuple[int, int, float]] = []
        for idx_a in range(len(vecs)):
            for idx_b in range(idx_a + 1, len(vecs)):
                if groups[idx_a] == groups[idx_b] or (idx_a, idx_b) in skip:
                    continue
                sim = sum(w * vecs[idx_b][g] for g, w in vecs[idx_a].items() if g in vecs[idx_b])
                if sim >= threshold:
                    expected.append((idx_a, idx_b, round(sim, 4)))

        actual = find_sparse_cosine_pairs(
            vecs, group_keys=groups, threshold=threshold, skip_pairs=skip
        )
        assert actual == expected, f"Mismatch at threshold={threshold}"


def test_cosine_dense_checks_equal_length_and_computes_dot() -> None:
    """_cosine_dense validates vector length and matches exact sum of products."""
    assert _cosine_dense([0.6, 0.8], [0.6, 0.8]) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="length"):
        _cosine_dense([1.0, 0.0], [1.0])


def test_evren_embed_texts_batches_sorts_and_retries() -> None:
    """evren_embed_texts retries transient 503s, batches requests, and restores index order."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content.decode("utf-8"))
        batch = body["input"]
        if calls == 1:
            return httpx.Response(503, json={"error": {"message": "busy"}})
        # Return reverse index order to verify sorting by `index`.
        data = [
            {"index": i, "embedding": [float(len(text)), float(i + 1)]}
            for i, text in reversed(list(enumerate(batch)))
        ]
        return httpx.Response(200, json={"data": data})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        vectors = evren_embed_texts(
            ["bir", "iki2", "üç33"],
            base_url="https://mock.evren/v1",
            api_key="secret",
            model="qwen3-embedding-8b",
            batch_size=2,
            client=client,
            sleep_fn=lambda _: None,
        )

    assert calls == 3  # batch 1 failed once + retried, batch 2 once
    assert vectors == [[3.0, 1.0], [4.0, 2.0], [4.0, 1.0]]


def test_evren_embed_texts_logs_accumulated_token_and_credit_usage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """evren_embed_texts sums prompt/total tokens and credits across batches and logs them."""
    batch_responses = [
        {
            "data": [
                {"index": 0, "embedding": [1.0, 0.0]},
                {"index": 1, "embedding": [0.0, 1.0]},
            ],
            "usage": {
                "prompt_tokens": 11,
                "total_tokens": 11,
                "evren": {"credits_charged_cr": 0.000050},
            },
        },
        {
            "data": [{"index": 0, "embedding": [0.5, 0.5]}],
            "usage": {"prompt_tokens": 7, "evren": {"credits_charged_cr": 0.000025}},
        },
    ]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=batch_responses.pop(0))

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        caplog.at_level(logging.INFO, logger="scripts.audit_splits"),
    ):
        vectors = evren_embed_texts(
            ["a", "b", "c"],
            base_url="https://mock.evren/v1",
            api_key="secret",
            model="qwen3-embedding-8b",
            batch_size=2,
            client=client,
            sleep_fn=lambda _: None,
        )

    assert len(vectors) == 3
    usage_logs = [
        rec.getMessage() for rec in caplog.records if "evren_embed_usage" in rec.getMessage()
    ]
    assert len(usage_logs) == 1
    assert (
        "evren_embed_usage model=qwen3-embedding-8b texts=3 batches=2 "
        "prompt_tokens=18 total_tokens=18 credits_cr=0.000075"
    ) in usage_logs[0]


def test_audit_splits_cli_embed_evren_and_error_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tests missing split files, HTTP error/400/mismatch handling, and --embed-evren CLI."""
    assert audit_cli._load_split_if_exists(tmp_path / "does_not_exist.jsonl") == []

    # Network error triggers retry and recovers on second attempt.
    net_calls = 0

    def net_retry_handler(request: httpx.Request) -> httpx.Response:
        nonlocal net_calls
        net_calls += 1
        if net_calls == 1:
            raise httpx.ConnectError("transient", request=request)
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]})

    with httpx.Client(transport=httpx.MockTransport(net_retry_handler)) as client:
        vecs = evren_embed_texts(
            ["deneme"],
            base_url="https://mock.evren/v1",
            api_key="k",
            client=client,
            sleep_fn=lambda _: None,
        )
    assert net_calls == 2 and vecs == [[1.0, 0.0]]

    # Immediate 400 error and mismatched response count both raise RuntimeError.
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(400, text="bad request"))
        ) as client,
        pytest.raises(RuntimeError, match="HTTP 400"),
    ):
        evren_embed_texts(["a"], base_url="https://u", api_key="k", client=client)

    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"data": []}))
        ) as client,
        pytest.raises(RuntimeError, match="Expected 1 embeddings"),
    ):
        evren_embed_texts(["a"], base_url="https://u", api_key="k", client=client)

    # Full CLI run with --embed-evren over existing split dir (monkeypatched EVREN client).
    prompts = _distinct_topics()
    items = [
        _make_item(f"it-{i}", prompt=prompts[i], template_id=f"t-{i}", source_group_id=f"g-{i}")
        for i in range(6)
    ]
    ds = split_route_items(items, seed=42)
    split_dir = tmp_path / "splits"
    split_dir.mkdir()
    for name, lst in (("train", ds.train), ("val", ds.val), ("test", ds.test)):
        (split_dir / f"{name}.jsonl").write_text(
            "".join(it.model_dump_json() + "\n" for it in lst), encoding="utf-8"
        )

    monkeypatch.setattr(audit_cli, "resolve_evren_credentials", lambda _env: ("https://u", "k"))
    monkeypatch.setattr(
        audit_cli,
        "evren_embed_texts",
        lambda texts, **_kw: [
            [float(i == j) for j in range(len(texts))] for i in range(len(texts))
        ],
    )
    rc = audit_cli_main(["--audit-dir", str(split_dir), "--mode", "pilot", "--embed-evren"])
    assert rc == 0
    rep = json.loads((split_dir / "split_audit_report.json").read_text(encoding="utf-8"))
    assert rep["embedding_near_duplicates"] == []


def test_render_audit_markdown_marks_embedding_check_as_not_run() -> None:
    """Regression: a skipped embedding audit must not be reported as `0` near-duplicates."""
    splits = SplitDataset(train=[_make_item("a")], val=[_make_item("b")], test=[_make_item("c")])
    skipped = render_audit_markdown(audit_splits(splits, mode="pilot"))
    assert "Embedding yakın kopya: **koşulmadı**" in skipped

    def _orthogonal(texts: Sequence[str]) -> list[list[float]]:
        return [[1.0 if i == j else 0.0 for j in range(len(texts))] for i in range(len(texts))]

    ran = render_audit_markdown(audit_splits(splits, mode="pilot", embed_fn=_orthogonal))
    assert "Embedding yakın kopya (eşik `0.90`): **0**" in ran


def test_build_split_manifest_pins_membership_independent_of_order() -> None:
    a, b, c, d = (_make_item(x) for x in "abcd")
    manifest = build_split_manifest(
        SplitDataset(train=[a, b], val=[c], test=[d]), seed=7, dataset_sha256="ab" * 32
    )
    reordered = build_split_manifest(
        SplitDataset(train=[b, a], val=[c], test=[d]), seed=7, dataset_sha256="ab" * 32
    )
    moved = build_split_manifest(
        SplitDataset(train=[a], val=[c], test=[b, d]), seed=7, dataset_sha256="ab" * 32
    )
    assert manifest == reordered
    assert manifest.counts == {"train": 2, "val": 1, "test": 1}
    assert manifest.seed == 7
    assert manifest.membership_sha256["val"] == moved.membership_sha256["val"]
    assert manifest.membership_sha256["train"] != moved.membership_sha256["train"]
    assert manifest.membership_sha256["test"] != moved.membership_sha256["test"]


def test_split_cli_writes_manifest_with_input_digest(tmp_path: Path) -> None:
    pilot_path = REPO_ROOT / "data" / "pilot" / "route_pilot.jsonl"
    out_dir = tmp_path / "out"
    audit_cli_main(["--split-input", str(pilot_path), "--out-dir", str(out_dir), "--mode", "pilot"])
    manifest = json.loads((out_dir / "split_manifest.json").read_text(encoding="utf-8"))
    assert manifest["dataset_sha256"] == hashlib.sha256(pilot_path.read_bytes()).hexdigest()
    assert manifest["seed"] == 42
    assert sum(manifest["counts"].values()) == 100
