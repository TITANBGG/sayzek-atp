"""Selection, writing rules and blind check of the RQ3 paraphrases."""

import json
from pathlib import Path

import pytest
from scripts import rq3_paraphrases as rq3

from sayzek.sim.b0_b1 import RouteItem

NUM_TAIL = "Yalnızca sonucu sayı olarak yaz; birim, açıklama veya binlik ayırıcı kullanma."
PROMPTS = {
    "numeric": "Bir kutuda {n} kalem var. 3 kutuda kaç kalem olur?\n" + NUM_TAIL,
    "extraction": "Metin: Depoyu {n} kişi sayıyor.\nSoru: Kaç kişi sayıyor?\nYalnızca cevabı yaz.",
    "classification": f"Notu etiketle. {rq3.LABEL_ONLY}\nSeçenekler: 1) A  2) B\nMetin: Not {{n}}",
}
SCORERS = {"numeric": "numeric", "extraction": "em_f1", "classification": "label"}


def item(package: str, n: int, *, prompt: str | None = None) -> RouteItem:
    return RouteItem(
        item_id=f"{package}-{n:03d}",
        package=package,
        prompt=prompt or PROMPTS[package].format(n=n + 10),
        gold_answer="gizli-altın",
        scorer_type=SCORERS[package],
        template_id=f"{package}-t{n // 4}",
        source_group_id=f"{package}-g{n // 4}",
        difficulty="easy",
    )


def pool() -> list[RouteItem]:
    sizes = {"numeric": 40, "extraction": 40, "classification": 20}
    return [item(package, n) for package, size in sizes.items() for n in range(size)]


def test_selection_keeps_the_shares_of_the_pool_and_spreads_over_components() -> None:
    chosen = rq3.select(pool(), paraphrases=15, traps=5, seed=42)
    assert len(chosen) == len({t.item_id for t in chosen}) == 20
    assert sum(t.kind == "tuzak" for t in chosen) == 5
    assert abs(sum(t.kind == "yakin" for t in chosen) - sum(t.kind == "uzak" for t in chosen)) <= 1
    packages = [t.item_id.split("-")[0] for t in chosen]
    assert {p: packages.count(p) for p in set(packages)} == {
        "numeric": 8,
        "extraction": 8,
        "classification": 4,
    }
    # 10 components of 4 numeric questions: 8 choices need 8 different components.
    numeric = {int(t.item_id.split("-")[1]) // 4 for t in chosen if t.item_id.startswith("num")}
    assert len(numeric) == 8
    assert chosen == rq3.select(list(reversed(pool())), paraphrases=15, traps=5, seed=42)


def test_selection_skips_questions_that_the_cache_or_the_scorer_cannot_use() -> None:
    late = item("numeric", 90, prompt="Bugün 5 kalem aldım, kaç oldu?\n" + NUM_TAIL)
    rubric = item("extraction", 91).model_copy(update={"scorer_type": "rubric"})
    seen = item("numeric", 92)
    usable = rq3.usable([*pool(), late, rubric, seen], exclude={seen.item_id})
    assert {it.item_id for it in usable} == {it.item_id for it in pool()}


@pytest.mark.parametrize("package", sorted(PROMPTS))
def test_only_the_request_line_changes(package: str) -> None:
    source = item(package, 1)
    old = rq3.request_line(source)
    new = {
        "numeric": "Her kutuda 11 kalem bulunuyorsa 3 kutudaki toplam kalem nedir?",
        "extraction": "Soru: Sayımı yapanların sayısı nedir?",
        "classification": f"Bu nota uygun etiketi seç. {rq3.LABEL_ONLY}",
    }[package]
    prompt = rq3.rewrite(source, new, kind="uzak")
    assert prompt == source.prompt.replace(old, new)


@pytest.mark.parametrize(
    ("package", "line", "reason"),
    [
        ("numeric", "Bir kutuda 11 kalem var. 3 kutuda kaç kalem olur", "same"),
        ("numeric", "Her kutuda 12 kalem varsa 3 kutuda kaç kalem olur?", "numbers"),
        ("numeric", "Her kutuda 11 kalem varsa\n3 kutuda kaç kalem olur?", "line"),
        ("numeric", "Bugün 11 kalemlik 3 kutu aldım, kaç kalemim oldu?", "cache"),
        ("extraction", "Sayımı kaç kişi yapıyor?", "Soru:"),
        ("classification", "Bu nota uygun etiketi seç.", "Yalnızca etiketi"),
    ],
)
def test_a_line_that_breaks_the_writing_rules_is_refused(
    package: str, line: str, reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        rq3.rewrite(item(package, 1), line, kind="yakin")


def test_a_trap_may_change_a_number() -> None:
    assert "12 kalem" in rq3.rewrite(
        item("numeric", 1), "Her kutuda 12 kalem varsa 3 kutuda kaç kalem olur?", kind="tuzak"
    )


def drafted(tmp_path: Path) -> tuple[list[RouteItem], dict[str, Path]]:
    """Six written rows: two paraphrases and one trap for numbers, three paraphrases of texts."""
    items = [item("numeric", n) for n in range(3)] + [item("extraction", n) for n in range(3)]
    kinds = ["yakin", "uzak", "tuzak", "yakin", "uzak", "yakin"]
    rows = [
        {
            "item_id": it.item_id,
            "kind": kind,
            "line": f"{3 if kind != 'tuzak' else 4} kutu var, her birinde {n + 10} kalem. Toplam?"
            if it.package == "numeric"
            else "Soru: Sayımı yapanların sayısı nedir?",
        }
        for n, (it, kind) in enumerate(zip(items, kinds, strict=True))
    ]
    paths = {name: tmp_path / name for name in ("drafts", "sheet", "key", "answers", "out.jsonl")}
    paths["drafts"].write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return items, paths


def test_the_sheet_hides_ids_kinds_and_golds(tmp_path: Path) -> None:
    items, paths = drafted(tmp_path)
    rq3.write_sheet(items, paths["drafts"], paths["sheet"], paths["key"], seed=42)
    text = paths["sheet"].read_text(encoding="utf-8")
    assert len(json.loads(paths["key"].read_text(encoding="utf-8"))) == 6
    for hidden in ("tuzak", "yakin", "uzak", "gizli-altın", "numeric-0", "extraction-0"):
        assert hidden not in text
    # The shared document is shown once per pair, not twice.
    assert text.count("Metin: Depoyu 10 kişi sayıyor.") == 1


def answer(paths: dict[str, Path], **by_item: str) -> None:
    key = json.loads(paths["key"].read_text(encoding="utf-8"))
    listed = {
        name: [row for row, item_id in enumerate(key, 1) if by_item.get(item_id, "evet") == name]
        for name in ("evet", "hayir", "belirsiz")
    }
    paths["answers"].write_text(json.dumps(listed), encoding="utf-8")


def test_only_confirmed_paraphrases_are_kept(tmp_path: Path) -> None:
    items, paths = drafted(tmp_path)
    rq3.write_sheet(items, paths["drafts"], paths["sheet"], paths["key"], seed=42)
    answer(paths, **{"numeric-001": "belirsiz", "numeric-002": "hayir"})
    meta = rq3.build(
        items, paths["drafts"], paths["key"], paths["answers"], paths["out.jsonl"], (4, 1)
    )
    rows = [json.loads(x) for x in paths["out.jsonl"].read_text(encoding="utf-8").splitlines()]
    assert [r["item_id"] for r in rows] == [
        "numeric-000",
        "extraction-000",
        "extraction-001",
        "extraction-002",
    ]
    assert rows[0]["paraphrase"].endswith(NUM_TAIL)
    assert meta["valid"] is True
    assert (meta["kept"], meta["traps_caught"]) == (4, 1)


def test_a_check_that_skips_a_row_is_refused(tmp_path: Path) -> None:
    items, paths = drafted(tmp_path)
    rq3.write_sheet(items, paths["drafts"], paths["sheet"], paths["key"], seed=42)
    answer(paths, **{"numeric-002": "atlandı"})
    with pytest.raises(ValueError, match="exactly once"):
        rq3.build(
            items, paths["drafts"], paths["key"], paths["answers"], paths["out.jsonl"], (4, 1)
        )
    assert not paths["out.jsonl"].exists()


def test_a_check_that_misses_traps_is_not_valid(tmp_path: Path) -> None:
    items, paths = drafted(tmp_path)
    rq3.write_sheet(items, paths["drafts"], paths["sheet"], paths["key"], seed=42)
    answer(paths)
    with pytest.raises(ValueError, match="0 of 1 traps"):
        rq3.build(
            items, paths["drafts"], paths["key"], paths["answers"], paths["out.jsonl"], (4, 1)
        )
    assert not paths["out.jsonl"].exists()
