"""Deterministic generator for the Faz 0.12 60-pair Turkish morphology pilot."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

Category = Literal[
    "paraphrase",
    "ascii_mixed",
    "negation",
    "person",
    "tense_mood",
    "ability_permission",
    "question",
]


class CachePair(BaseModel):
    """Schema for RQ2 morphology pilot query pairs (Hard Gate 4)."""

    pair_id: str = Field(min_length=1)
    category: Category
    label: Literal["positive", "hard_negative"]
    query_a: str = Field(min_length=1)
    query_b: str = Field(min_length=1)
    template_id: str = Field(min_length=1)
    source_group_id: str = Field(min_length=1)


_PARAPHRASES: tuple[tuple[str, str], ...] = (
    ("Toplantı saat kaçta başlıyor?", "Toplantı kaçta?"),
    ("Raporu bugün gönderdin mi?", "Raporu bugün yolladın mı?"),
    ("Sunucu şu an çalışıyor mu?", "Sunucu aktif durumda mı?"),
    ("Bu faturayı onaylayabilir misin?", "Bu faturaya onay verebilir misin?"),
    ("Dosyayı silme lütfen.", "Bu dosyayı sakın silme."),
    ("Proje teslim tarihi nedir?", "Proje ne zaman teslim edilecek?"),
    ("Kalan bütçeyi hesapladık.", "Kalan bütçeyi biz çıkardık."),
    ("Kullanıcı hesabını kapatma.", "Kullanıcı hesabını açık bırak."),
    ("Sevkiyat yarın gelecek mi?", "Kargo yarın ulaşacak mı?"),
    ("Yedekleme işlemi tamamlandı.", "Yedek alma işi bitti."),
    ("Sisteme giriş yapamıyorum.", "Sisteme oturum açamıyorum."),
    ("Fatura tutarını kontrol ettim.", "Fatura meblağına baktım."),
    ("Müşteri talebini ileteceğim.", "Müşteri isteğini aktaracağım."),
    ("Erişim yetkisi verilmedi.", "Giriş izni tanımlanmadı."),
    ("Yeni sürümü yayınlayalım mı?", "Yeni versiyonu devreye alalım mı?"),
)

_ASCII_MIXED: tuple[tuple[str, str], ...] = (
    ("Dosyayı silme.", "dosyayi silme."),
    ("Toplantı ne zaman başlıyor?", "Toplanti ne zaman basliyor?"),
    ("Raporu gönderebilir misin?", "Raporu gonderebilir misin?"),
    ("Ödeme işlemi onaylandı mı?", "Odeme islemi onaylandi mi?"),
    ("Şifre sıfırlama bağlantısı gönder.", "Sifre sifirlama baglantisi gonder."),
)

_NEGATIONS: tuple[tuple[str, str], ...] = (
    ("Dosyayı sil.", "Dosyayı silme."),
    ("Siparişi onayla.", "Siparişi onaylama."),
    ("Stokta ürün var.", "Stokta ürün yok."),
    ("Bu modül etkin.", "Bu modül etkin değil."),
    ("Toplantıyı iptal et.", "Toplantıyı iptal etme."),
    ("Raporu müşteriye gönder.", "Raporu müşteriye gönderme."),
    ("Hesabı hemen aç.", "Hesabı hemen açma."),
    ("Talep kabul edildi.", "Talep kabul edilmedi."),
)

_PERSONS: tuple[tuple[str, str], ...] = (
    ("Raporu gönderdim mi?", "Raporu gönderdin mi?"),
    ("Faturayı onayladım.", "Faturayı onayladın."),
    ("Toplantıya katılacağım.", "Toplantıya katılacaksın."),
    ("Sunumu hazırladık.", "Sunumu hazırladınız."),
    ("Sözleşmeyi imzaladım.", "Sözleşmeyi imzaladı."),
    ("Müşteriyi aradım mı?", "Müşteriyi aradın mı?"),
    ("Loglara baktım.", "Loglara baktınız."),
    ("Paketi teslim ettim.", "Paketi teslim ettin."),
)

_TENSE_MOODS: tuple[tuple[str, str], ...] = (
    ("Sevkiyat geldi mi?", "Sevkiyat gelecek mi?"),
    ("Yedekleme tamamlandı.", "Yedekleme tamamlanacak."),
    ("Toplantı başladı.", "Toplantı başlıyor."),
    ("Bütçe onaylandı.", "Bütçe onaylanmalı."),
    ("Fatura ödendi.", "Fatura ödenir."),
    ("Rapor gönderildi.", "Rapor gönderilmeli."),
    ("Oturum kapandı.", "Oturum kapanmış."),
    ("Servis çalıştı.", "Servis çalışıyor."),
)

_ABILITY_PERMS: tuple[tuple[str, str], ...] = (
    ("Kapıyı açar mısın?", "Kapıyı açabilir miyim?"),
    ("Dosyayı gönderir misin?", "Dosyayı gönderebilir miyim?"),
    ("Metni okur musun?", "Metni okuyabilir miyim?"),
    ("Tabloyu düzenler misin?", "Tabloyu düzenleyebilir miyim?"),
    ("Kaydı iptal eder misin?", "Kaydı iptal edebilir miyim?"),
    ("Mesajı siler misin?", "Mesajı silebilir miyim?"),
    ("Notu ekler misin?", "Notu ekleyebilir miyim?"),
    ("Raporu indirir misin?", "Raporu indirebilir miyim?"),
)

_QUESTIONS: tuple[tuple[str, str], ...] = (
    ("Onay çıktı.", "Onay çıktı mı?"),
    ("Toplantı iptal edildi.", "Toplantı iptal edildi mi?"),
    ("Ödeme yapıldı.", "Ödeme yapıldı mı?"),
    ("Rapor hazır.", "Rapor hazır mı?"),
    ("Kargo ulaştı.", "Kargo ulaştı mı?"),
    ("Sistem aktif.", "Sistem aktif mi?"),
    ("Sözleşme imzalandı.", "Sözleşme imzalandı mı?"),
    ("Bütçe onaylandı.", "Bütçe onaylandı mı?"),
)


def build_cache_pilot_pairs() -> list[CachePair]:
    """Construct the deterministic 60-pair Faz 0.12 RQ2 morphology pilot dataset."""
    groups: list[tuple[Category, Literal["positive", "hard_negative"], tuple[tuple[str, str], ...]]]
    groups = [
        ("paraphrase", "positive", _PARAPHRASES),
        ("ascii_mixed", "positive", _ASCII_MIXED),
        ("negation", "hard_negative", _NEGATIONS),
        ("person", "hard_negative", _PERSONS),
        ("tense_mood", "hard_negative", _TENSE_MOODS),
        ("ability_permission", "hard_negative", _ABILITY_PERMS),
        ("question", "hard_negative", _QUESTIONS),
    ]

    pairs: list[CachePair] = []
    for category, label, entries in groups:
        for idx, (query_a, query_b) in enumerate(entries, start=1):
            pairs.append(
                CachePair(
                    pair_id=f"cache-pilot-{category}-{idx:03d}",
                    category=category,
                    label=label,
                    query_a=query_a,
                    query_b=query_b,
                    template_id=f"tpl_{category}_v1",
                    source_group_id=f"grp_{category}_{idx:03d}",
                )
            )
    return pairs


def render_jsonl(pairs: Sequence[CachePair]) -> str:
    """Serialize pairs to deterministic UTF-8 JSONL."""
    return "\n".join(pair.model_dump_json() for pair in pairs) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint writing `data/pilot/cache_pilot.jsonl`."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Generate Faz 0.12 60-pair cache pilot JSONL.")
    parser.add_argument("--out", type=Path, default=Path("data/pilot/cache_pilot.jsonl"))
    args = parser.parse_args(argv)

    pairs = build_cache_pilot_pairs()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_jsonl(pairs), encoding="utf-8")
    logger.info("Wrote %d cache pilot pairs to %s", len(pairs), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
