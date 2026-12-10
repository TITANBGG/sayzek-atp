"""TDD tests for minimal-span extraction gold answers (`TR-RouteBench v1_draft4`)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from sayzek.sim.b0_b1 import RouteItem


def _ext(item_id: str, question: str, gold: str, text: str | None = None) -> RouteItem:
    body = text if text is not None else f"Bir olayda {gold} geçti."
    return RouteItem(
        item_id=item_id,
        package="extraction",
        prompt=f"Metin: {body}\nSoru: {question}\nYalnızca cevabı yaz; cümle kurma.",
        gold_answer=gold,
        scorer_type="em_f1",
        template_id=f"tpl-{item_id}",
        source_group_id=f"grp-{item_id}",
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Emre Yalçın'a devredildi", "Emre Yalçın"),
        ("mali işler birimine", "mali işler birimi"),
        ("420 bin liraya", "420 bin lira"),
        ("3. bloktaki", "3. blok"),
        ("Antalya şubesinden", "Antalya şubesi"),
        ("%12'ye", "%12"),
        ("12 adet", "12"),
        ("21 Mart'a ertelendi", "21 Mart"),
        ("gündüz vardiyasında", "gündüz vardiyası"),
        ("tüm personel eğitimde", "personel eğitimde"),
        ("Emre Yalçın", "Emre Yalçın"),
    ],
)
def test_minimal_span_accepts_trimmed_substrings(old: str, new: str) -> None:
    from scripts.build_routebench_v1_draft4 import is_valid_minimal_span

    assert is_valid_minimal_span(old, new, prompt=f"Metin: x {old} y") is True


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Emre Yalçın'a devredildi", "Emre Yal"),  # cut inside a proper noun
        ("8 adet fren balatası", "8 adet fren bala"),  # remainder is not a suffix
        ("Emre Yalçın'a devredildi", "Emre Yalçın'a gönderildi"),  # not a substring
        ("mali işler birimine", "ali işler"),  # does not start at a word boundary
        ("12 adet", ""),
        ("12 adet", "   "),
        ("%12'ye", "'ye"),  # no alphanumeric content
    ],
)
def test_minimal_span_rejects_invalid_proposals(old: str, new: str) -> None:
    from scripts.build_routebench_v1_draft4 import is_valid_minimal_span

    assert is_valid_minimal_span(old, new, prompt=f"Metin: x {old} y") is False


def test_minimal_span_requires_verbatim_presence_in_prompt() -> None:
    from scripts.build_routebench_v1_draft4 import is_valid_minimal_span

    assert is_valid_minimal_span("Emre Yalçın'a", "Emre Yalçın", prompt="başka metin") is False


def test_extract_question() -> None:
    from scripts.build_routebench_v1_draft4 import extract_question

    item = _ext("a", "Görev kime devredildi?", "Emre Yalçın'a")
    assert extract_question(item.prompt) == "Görev kime devredildi?"
    with pytest.raises(ValueError, match="Soru:"):
        extract_question("Metin: yok")


def test_parse_proposals_keeps_only_expected_string_ids() -> None:
    from scripts.build_routebench_v1_draft4 import parse_proposals

    content = json.dumps({"a": "Emre Yalçın", "b": 5, "zzz": "extra"})
    assert parse_proposals(content, expected_ids=["a", "b"]) == {"a": "Emre Yalçın"}
    with pytest.raises(ValueError, match="JSON object"):
        parse_proposals("[1, 2]", expected_ids=["a"])


def test_build_fixes_applies_valid_rejects_invalid_and_manual_overrides() -> None:
    from scripts.build_routebench_v1_draft4 import ManualCorrection, build_gold_fixes

    items = [
        _ext("a", "Görev kime devredildi?", "Emre Yalçın'a devredildi"),
        _ext("b", "Kaç adet araç?", "12 adet"),
        _ext("c", "Hangi parça?", "fren balatası"),
        _ext(
            "d", "Hangi revizyonla?", "15 Mayıs 2025", text="İlk revizyon 15 Mayıs 2025'te yapıldı."
        ),
        _ext("e", "Ne?", "aynı cevap"),
    ]
    proposals = {"a": "Emre Yalçın", "b": "12", "c": "fren bala", "e": "aynı cevap"}
    manual = {"d": ManualCorrection(new_gold="İlk revizyon", reason="question asks the revision")}
    fixes = {f.item_id: f for f in build_gold_fixes(items, proposals, manual)}

    assert fixes["a"].new_gold == "Emre Yalçın" and fixes["a"].method == "minimal_span_llm"
    assert fixes["b"].new_gold == "12"
    assert fixes["c"].new_gold == "fren balatası" and fixes["c"].method == "unchanged"
    assert fixes["c"].reason == "rejected_invalid_span"
    assert fixes["d"].new_gold == "İlk revizyon" and fixes["d"].method == "manual_text_correction"
    assert fixes["e"].method == "unchanged" and fixes["e"].reason is None


def test_manual_correction_must_be_verbatim_in_prompt() -> None:
    from scripts.build_routebench_v1_draft4 import ManualCorrection, build_gold_fixes

    items = [_ext("d", "Hangi revizyonla?", "15 Mayıs 2025")]
    manual = {"d": ManualCorrection(new_gold="Üçüncü revizyon", reason="x")}
    with pytest.raises(ValueError, match="not verbatim"):
        build_gold_fixes(items, {}, manual)


def test_span_override_replaces_proposal_or_keeps_old_gold() -> None:
    from scripts.build_routebench_v1_draft4 import ManualCorrection, build_gold_fixes

    items = [
        _ext("a", "Kaç kişiye düşürüldü?", "15 kişiye"),
        _ext("b", "Kaç adet araç?", "12 adet"),
    ]
    proposals = {"a": "15", "b": "12"}
    manual = {
        "a": ManualCorrection(new_gold="15 kişi", reason="keep unit", kind="span_override"),
        "b": ManualCorrection(new_gold="12 adet", reason="keep unit", kind="span_override"),
    }
    fixes = {f.item_id: f for f in build_gold_fixes(items, proposals, manual)}

    assert fixes["a"].new_gold == "15 kişi" and fixes["a"].method == "manual_span_override"
    assert fixes["a"].proposal == "15" and fixes["a"].reason == "keep unit"
    assert fixes["b"].new_gold == "12 adet" and fixes["b"].method == "unchanged"
    assert fixes["b"].reason == "manual_keep: keep unit"


def test_span_override_must_be_valid_span_of_old_gold() -> None:
    from scripts.build_routebench_v1_draft4 import ManualCorrection, build_gold_fixes

    items = [_ext("a", "Kaç kişiye?", "15 kişiye", text="Kontenjan 15 kişiye ve 15 kişilik.")]
    manual = {"a": ManualCorrection(new_gold="15 kişilik", reason="x", kind="span_override")}
    with pytest.raises(ValueError, match="invalid span override"):
        build_gold_fixes(items, {}, manual)


def _write_dataset(path: Path, items: list[RouteItem], extra: list[str]) -> None:
    lines = [json.dumps(it.model_dump(mode="json"), ensure_ascii=False) for it in items] + extra
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_apply_fixes_changes_only_extraction_gold_lines(tmp_path: Path) -> None:
    from scripts.build_routebench_v1_draft4 import GoldFix, apply_gold_fixes

    items = [_ext("a", "Kime?", "Emre Yalçın'a"), _ext("b", "Kaç?", "12 adet")]
    other = json.dumps(
        {
            "item_id": "n1",
            "package": "numeric",
            "prompt": "2+2?",
            "gold_answer": "4",
            "scorer_type": "numeric",
            "template_id": "t",
            "source_group_id": "g",
        },
        ensure_ascii=False,
    )
    src = tmp_path / "src.jsonl"
    _write_dataset(src, items, [other])
    original_lines = src.read_text(encoding="utf-8").splitlines()
    fixes = [
        GoldFix(
            item_id="a", old_gold="Emre Yalçın'a", new_gold="Emre Yalçın", method="minimal_span_llm"
        ),
        GoldFix(item_id="b", old_gold="12 adet", new_gold="12 adet", method="unchanged"),
    ]
    dst = tmp_path / "dst.jsonl"
    info = apply_gold_fixes(src, dst, fixes)

    out_lines = dst.read_text(encoding="utf-8").splitlines()
    assert json.loads(out_lines[0])["gold_answer"] == "Emre Yalçın"
    assert out_lines[1] == original_lines[1]
    assert out_lines[2] == original_lines[2]
    assert info["changed"] == 1
    assert src.read_text(encoding="utf-8").splitlines() == original_lines


def test_apply_fixes_guards(tmp_path: Path) -> None:
    from scripts.build_routebench_v1_draft4 import GoldFix, apply_gold_fixes

    src = tmp_path / "src.jsonl"
    _write_dataset(src, [_ext("a", "Kime?", "Emre Yalçın'a")], [])
    with pytest.raises(ValueError, match="in-place"):
        apply_gold_fixes(src, src, [])
    stale = [GoldFix(item_id="a", old_gold="başka", new_gold="x", method="minimal_span_llm")]
    with pytest.raises(ValueError, match="old_gold mismatch"):
        apply_gold_fixes(src, tmp_path / "d1.jsonl", stale)
    unknown = [
        GoldFix(
            item_id="a", old_gold="Emre Yalçın'a", new_gold="Emre Yalçın'a", method="unchanged"
        ),
        GoldFix(item_id="zz", old_gold="a", new_gold="a", method="unchanged"),
    ]
    with pytest.raises(ValueError, match="unknown item"):
        apply_gold_fixes(src, tmp_path / "d2.jsonl", unknown)
    with pytest.raises(ValueError, match="missing fix"):
        apply_gold_fixes(src, tmp_path / "d3.jsonl", [])


def test_propose_minimal_spans_batches_via_mock_transport() -> None:
    from scripts.build_routebench_v1_draft4 import propose_minimal_spans

    items = [_ext(f"i{n}", "Kime?", f"Kişi{n}'e devredildi") for n in range(5)]
    seen_batches: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["temperature"] == 0.0
        user = body["messages"][-1]["content"]
        ids = [it.item_id for it in items if f'"{it.item_id}"' in user]
        seen_batches.append(ids)
        content = json.dumps({i: f"Kişi{i[1:]}" for i in ids}, ensure_ascii=False)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "model": "deepseek-v4.1-flash",
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    proposals, meta = asyncio.run(
        propose_minimal_spans(
            items,
            base_url="http://evren.test/v1",
            api_key="k",
            batch_size=2,
            transport=httpx.MockTransport(handler),
        )
    )
    assert sorted(len(b) for b in seen_batches) == [1, 2, 2]
    assert proposals == {it.item_id: f"Kişi{it.item_id[1:]}" for it in items}
    assert meta["model_revision"] == "deepseek-v4.1-flash"
    assert meta["calls"] == 3
    assert meta["tokens_in"] == 30
    assert meta["tokens_out"] == 15


REPO_ROOT = Path(__file__).resolve().parents[2]
V3_SHA256 = "26989d6196e03b58018bb5d47418aa38cf2b78c9e98ab38ebdbfbc97863350c7"


def _jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln]


def test_v1_draft4_dataset_integrity_and_split_preservation() -> None:
    """Real v1_draft4 changes only extraction golds, per the fix list, and keeps the splits."""
    import hashlib

    import yaml

    from scripts.build_routebench_v1_draft4 import (
        MANUAL_CORRECTIONS,
        SPAN_OVERRIDES,
        GoldFix,
        is_valid_minimal_span,
    )

    rb = REPO_ROOT / "data/routebench"
    v3_path, v4_path = rb / "v1_draft3.jsonl", rb / "v1_draft4.jsonl"
    assert hashlib.sha256(v3_path.read_bytes()).hexdigest() == V3_SHA256
    raw_v4 = v4_path.read_bytes()
    assert b"\r\n" not in raw_v4

    fixes = {
        f.item_id: f
        for f in (
            GoldFix.model_validate_json(ln)
            for ln in (rb / "extraction_gold_fixes_v1_draft4.jsonl").read_text("utf-8").splitlines()
        )
    }
    assert len(fixes) == 816
    methods: dict[str, int] = {}
    for fix in fixes.values():
        methods[fix.method] = methods.get(fix.method, 0) + 1
    assert methods == {
        "unchanged": 484,
        "minimal_span_llm": 312,
        "manual_text_correction": 3,
        "manual_span_override": 17,
    }

    v3_lines = v3_path.read_text(encoding="utf-8").splitlines()
    v4_lines = raw_v4.decode("utf-8").splitlines()
    assert len(v3_lines) == len(v4_lines) == 2944
    changed = 0
    for ln3, ln4 in zip(v3_lines, v4_lines, strict=True):
        d3, d4 = json.loads(ln3), json.loads(ln4)
        if d3["package"] != "extraction" or ln3 == ln4:
            assert ln3 == ln4
            continue
        changed += 1
        fix = fixes[str(d3["item_id"])]
        assert {k: v for k, v in d4.items() if k != "gold_answer"} == {
            k: v for k, v in d3.items() if k != "gold_answer"
        }
        assert (fix.old_gold, fix.new_gold) == (d3["gold_answer"], d4["gold_answer"])
        assert str(d4["gold_answer"]) in str(d4["prompt"])
        if fix.method != "manual_text_correction":
            assert is_valid_minimal_span(fix.old_gold, fix.new_gold, prompt=str(d4["prompt"]))
    assert changed == 332

    for item_id, correction in (MANUAL_CORRECTIONS | SPAN_OVERRIDES).items():
        assert fixes[item_id].new_gold == correction.new_gold

    m3 = json.loads((rb / "split_manifest_v1_draft3.json").read_text(encoding="utf-8"))
    m4 = json.loads((rb / "split_manifest_v1_draft4.json").read_text(encoding="utf-8"))
    assert m4["counts"] == m3["counts"] == {"train": 1456, "val": 312, "test": 1176}
    assert m4["membership_sha256"] == m3["membership_sha256"]
    assert m4["dataset_sha256"] == hashlib.sha256(raw_v4).hexdigest()

    tv3 = _jsonl(rb / "train_val_1768_v1_draft3.jsonl")
    tv4_path = rb / "train_val_1768_v1_draft4.jsonl"
    assert b"\r\n" not in tv4_path.read_bytes()
    tv4 = _jsonl(tv4_path)
    assert [it["item_id"] for it in tv4] == [it["item_id"] for it in tv3]
    v4_by_id = {d["item_id"]: d for d in map(json.loads, v4_lines)}
    assert all(it == v4_by_id[it["item_id"]] for it in tv4)

    cfg_path = REPO_ROOT / "configs/experiments/routebench-v1-draft4-trainval-think.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    old_cfg_path = REPO_ROOT / "configs/experiments/routebench-v1-draft3-trainval-think.yaml"
    old_cfg = yaml.safe_load(old_cfg_path.read_text(encoding="utf-8"))
    assert cfg["data_path"] == "data/routebench/train_val_1768_v1_draft4.jsonl"
    assert cfg["experiment_id"] == "routebench-v1-draft4-trainval-think"
    assert cfg["data_version"] == "tr-routebench-v1-draft4-trainval1768"
    unchanged_keys = set(cfg) - {"experiment_id", "data_version", "data_path"}
    assert {k: cfg[k] for k in unchanged_keys} == {k: old_cfg[k] for k in unchanged_keys}
