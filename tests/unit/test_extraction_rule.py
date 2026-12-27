"""Tests for the proposed content rule of the extraction package."""

import pytest
from scripts.extraction_rule import sibling_answers

from sayzek.scoring.content_rule import content_match

PASSAGE = (
    "Uzman Yardımcısı Emre Yalçın, soğutma ünitesindeki basınç sensörünün 14 Mart 2025'te "
    "değiştirileceğini bildirdi. Teslimat 21 Mart'a ertelendi, süre 15 iş günüdür. Onay süreci "
    "tamamlanmadığı için 2.000 adet parça iki gün bekledi. Deniz Yıldırım izinliydi. Salon "
    "tahsisinin iptal edildiği ve atama yapılamadığı yazıldı. 30 Mart'a kadar 5.000 adetten fazla "
    "eksik olursa ceza kesilir, itiraz 3 Nisan'da biter. Kaza, üretim hatasından kaynaklandı. "
    "Hat 12-14 Mart arası kapalı kalır, amaç bekleme sürelerini azaltmaktır."
)


@pytest.mark.parametrize(
    ("question", "gold", "answer"),
    [
        ("Görev kime devredildi?", "Emre Yalçın", "Uzman Yardımcısı Emre Yalçın'a"),
        ("Hangi parça değişecek?", "basınç sensörü", "Soğutma ünitesindeki basınç sensörünü"),
        ("Neden bekledi?", "onay süreci tamamlanmadığı için", "Onay sürecinin tamamlanmaması"),
        ("Süre kaç iş günüdür?", "15 iş günü", "15"),
        ("Kaç gün bekledi?", "iki gün", "2 gün"),
        ("Kaç adet parça bekledi?", "2.000 adet", "2000"),
        ("Sensör ne zaman değişecek?", "14 Mart", "14 Mart 2025"),
        ("Ne yazıldı?", "salon tahsisinin iptal edildiği", "Salon tahsisinin iptali"),
        (
            "Ceza ne zaman?",
            "5.000 adetten fazla eksik",
            "30 Mart'a kadar 5.000 adetten fazla eksik",
        ),
        ("Kaza neden oldu?", "üretim hatasından kaynaklandığı", "Üretim hatası"),
        ("Neye çalışılıyor?", "bekleme sürelerini azaltmaya", "Bekleme sürelerinin azaltılması"),
    ],
)
def test_same_content_counts(question: str, gold: str, answer: str) -> None:
    assert content_match(passage=PASSAGE, question=question, gold=gold, answer=answer)


@pytest.mark.parametrize(
    ("question", "gold", "answer"),
    [
        ("Görev kime devredildi?", "Emre Yalçın", "Deniz Yıldırım"),
        ("Kim izinliydi?", "Deniz Yıldız", "Deniz Yıldırım"),
        ("Hangi parça değişecek?", "basınç sensörü", "sensör"),
        ("Süre nedir?", "15 iş günü", "15"),
        ("Süre kaç iş günüdür?", "15 iş günü", "2"),
        ("Hangi parça değişecek?", "basınç sensörü", "nem ve basınç sensörü"),
        ("Sensör ne zaman değişecek?", "14 Mart", "14 Mart, 21 Mart"),
        ("Sensör ne zaman değişecek?", "14 Mart", "14 Mart, 3 Nisan"),
        ("Sensör ne zaman değişecek?", "14 Mart", "12-14 Mart arası"),
        ("Neden bekledi?", "onay süreci tamamlanmadığı için", "Onay süreci tamamlandığı için"),
        ("Ne yazıldı?", "atama yapılamadığı", "Atama"),
        ("Ne yazıldı?", "atama yapılamadığı", "Atama yapıldığı"),
        ("Kim bildirdi?", "Emre Yalçın", "Deniz Yıldırım veya Emre Yalçın"),
        ("Kim bildirdi?", "Emre Yalçın", PASSAGE),
        ("Kim bildirdi?", "Emre Yalçın", ""),
    ],
)
def test_other_content_does_not_count(question: str, gold: str, answer: str) -> None:
    assert not content_match(passage=PASSAGE, question=question, gold=gold, answer=answer)


def test_sibling_answers_come_from_the_other_questions_of_the_passage() -> None:
    groups = {"q1": "g1", "q2": "g1", "q3": "g2"}
    golds = {"q1": "Emre Yalçın", "q2": "14 Mart", "q3": "21 Mart"}

    assert sibling_answers("q1", groups, golds) == ["14 Mart"]
    assert sibling_answers("q3", groups, golds) == []
