"""Deterministic builder for the Faz 0.9 micro-pilot (100 items, 3 packages).

Packages map one-to-one onto the existing scorers:
- ``extraction`` (``em_f1``): fictional passages; the gold span is inserted verbatim.
- ``numeric`` (``numeric``): word problems whose gold value is computed in code.
- ``classification`` (``label``): curated, unambiguous Turkish sentences with a closed label set.

All entities are fictional. Gold answers are never written by an evaluated model tier.
Usage: ``uv run python scripts/build_pilot.py --seed 42 --out data/pilot/route_pilot.jsonl``.
"""

import argparse
import hashlib
import json
import logging
import random
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PACKAGE_SIZES: dict[str, int] = {"extraction": 34, "numeric": 33, "classification": 33}

NUMERIC_INSTRUCTION = (
    "Yalnızca sonucu sayı olarak yaz; birim, açıklama veya binlik ayırıcı kullanma."
)
EXTRACTION_INSTRUCTION = "Yalnızca cevabı yaz; cümle kurma."

LABEL_SETS: dict[str, tuple[str, ...]] = {
    "cls_sentiment": ("olumlu", "olumsuz", "nötr"),
    "cls_intent": ("iade", "kargo", "fatura", "şikayet", "bilgi"),
    "cls_topic": ("ekonomi", "spor", "sağlık", "teknoloji", "kültür"),
}

# --- Pure gold-answer calculators -------------------------------------------------


def discounted_total(
    price: float,
    discounts_pct: Sequence[float],
    *,
    vat_pct: float = 0.0,
    quantity: int = 1,
) -> float:
    """Apply successive percentage discounts, then VAT, then multiply by quantity."""
    value = price
    for pct in discounts_pct:
        value *= 1.0 - pct / 100.0
    value *= 1.0 + vat_pct / 100.0
    return value * quantity


def production_total(
    rate_a: int,
    hours: int,
    *,
    rate_b: int = 0,
    delay_b_h: int = 0,
    maintenance_a_h: int = 0,
) -> int:
    """Total parts from machine A (minus maintenance) and machine B (started late)."""
    return rate_a * (hours - maintenance_a_h) + rate_b * (hours - delay_b_h)


def average_speed_kmh(segments: Sequence[tuple[float, float]]) -> float:
    """Average speed over `(distance_km, duration_min)` segments: total km / total hours."""
    total_km = sum(km for km, _ in segments)
    total_h = sum(minutes for _, minutes in segments) / 60.0
    return total_km / total_h


def original_value(final: float, changes_pct: Sequence[float]) -> float:
    """Invert successive percentage changes to recover the starting value."""
    value = final
    for pct in reversed(changes_pct):
        value /= 1.0 + pct / 100.0
    return value


# --- Formatting helpers -----------------------------------------------------------

_MONTHS = (
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)  # fmt: skip


def tr_amount(value: float, decimals: int = 0) -> str:
    """Format a number the Turkish way: `.` thousands separator, `,` decimal comma."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def gold_number(value: float) -> str:
    """Render a gold number unambiguously: integer if whole, else 2 decimals, no separators."""
    rounded = round(value, 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}"


def _duration_text(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} saat {rest} dakika"
    if hours:
        return f"{hours} saat"
    return f"{rest} dakika"


def _date_text(rng: random.Random, year: int) -> str:
    return f"{rng.randint(1, 28)} {rng.choice(_MONTHS)} {year}"


_DIFFICULTY_CYCLE = ("easy", "medium", "hard")

# --- Extraction package -----------------------------------------------------------

_FIRST_NAMES = (
    "Elif", "Mert", "Zeynep", "Can", "Ayşe", "Emre", "Selin", "Burak",
    "Deniz", "Ece", "Kerem", "İpek", "Onur", "Gizem", "Tolga", "Melis",
)  # fmt: skip
_SURNAMES = (
    "Yıldız", "Kaya", "Demir", "Şahin", "Aydın", "Öztürk",
    "Arslan", "Doğan", "Kılıç", "Çelik", "Koç", "Erdem",
)  # fmt: skip
_COMPANIES = (
    "Mavikanat Lojistik", "Ilgaz Yazılım", "Poyrazlı Enerji", "Toprakaltı Makine",
    "Kuzeyışık Elektrik", "Defneli Tekstil", "Çınaraltı Yapı", "Lodoslu Denizcilik",
)  # fmt: skip
_CITIES = (
    "Ankara", "İzmir", "Bursa", "Konya", "Kayseri", "Trabzon",
    "Eskişehir", "Gaziantep", "Samsun", "Antalya",
)  # fmt: skip
_PRODUCTS = (
    "endüstriyel pompa", "güneş paneli", "dizüstü bilgisayar", "forklift",
    "jeneratör", "su arıtma ünitesi", "ofis koltuğu", "sunucu kabini",
)  # fmt: skip
_TASKS = (
    "bütçe raporu hazırlığı", "tedarikçi görüşmeleri", "eğitim takvimi",
    "müşteri sunumu", "risk analizi güncellemesi", "saha denetimi",
)  # fmt: skip
_CATALOG_NAMES = (
    "Atlas", "Vega", "Orion", "Lyra", "Nova", "Pusula", "Kerevit", "Martı", "Sirius", "Toros",
)  # fmt: skip
_CATALOG_CATEGORIES = ("kahve makinesi", "elektrikli süpürge", "yazıcı", "projeksiyon cihazı")


def _people(rng: random.Random, count: int) -> list[str]:
    firsts = rng.sample(_FIRST_NAMES, count)
    lasts = rng.sample(_SURNAMES, count)
    return [f"{first} {last}" for first, last in zip(firsts, lasts, strict=True)]


def _contract_doc(rng: random.Random) -> tuple[str, list[tuple[str, str, str]]]:
    buyer, contractor = rng.sample(_COMPANIES, 2)
    (responsible,) = _people(rng, 1)
    city = rng.choice(_CITIES)
    product = rng.choice(_PRODUCTS)
    passage = (
        f"{_date_text(rng, 2026)} tarihinde alıcı {buyer} ile yüklenici {contractor} "
        f"arasında imzalanan sözleşmeye göre {rng.randint(5, 400)} adet {product}, en geç "
        f"{_date_text(rng, 2027)} tarihine kadar {city} deposuna teslim edilecektir. "
        f"Sözleşme bedeli {tr_amount(rng.randint(40, 900) * 1000)} TL olup ödeme "
        f"{rng.randint(2, 12)} eşit taksitte yapılacaktır. Sözleşmenin yürütülmesinden "
        f"yüklenici adına {responsible} sorumludur."
    )
    questions = [
        ("Ürünler hangi şehirdeki depoya teslim edilecek?", city, "easy"),
        ("Sözleşmedeki yüklenici firma hangisidir?", contractor, "medium"),
        ("Sözleşmenin yürütülmesinden yüklenici adına kim sorumludur?", responsible, "easy"),
        ("Sözleşme kapsamında teslim edilecek ürün nedir?", product, "easy"),
    ]
    return passage, rng.sample(questions, 2)


def _meeting_doc(rng: random.Random) -> tuple[str, list[tuple[str, str, str]]]:
    a, b, c, d = _people(rng, 4)
    t1, t2, t3 = rng.sample(_TASKS, 3)
    passage = (
        f"{_date_text(rng, 2026)} tarihli proje toplantısına {a}, {b}, {c} ve {d} katıldı. "
        f"{a}, {t1} görevini üstlendi. {b} başlangıçta {t2} görevini almıştı; ancak iş "
        f"yoğunluğu nedeniyle bu görev {c} adlı ekip üyesine devredildi. {d} ise {t3} "
        f"görevinden sorumlu olacak."
    )
    hard = (f"Toplantı sonucuna göre {t2} görevini kim yürütecek?", c, "hard")
    other = rng.choice(
        [
            (f"{t1.capitalize()} görevini kim üstlendi?", a, "easy"),
            (f"{t3.capitalize()} görevinden kim sorumlu olacak?", d, "medium"),
        ]
    )
    return passage, [hard, other]


def _catalog_doc(rng: random.Random) -> tuple[str, list[tuple[str, str, str]]]:
    names = [f"{name} {rng.randint(100, 999)}" for name in rng.sample(_CATALOG_NAMES, 4)]
    warranty_options = rng.sample([12, 18, 24, 30, 36], 3)
    top_warranty = max(warranty_options)
    # Exactly two products share the longest warranty; prices are all distinct.
    warranties = [top_warranty, top_warranty, *sorted(warranty_options)[:2]]
    rng.shuffle(warranties)
    prices = rng.sample(range(30, 160), 4)
    prices = [p * 100 + 50 for p in prices]
    category = rng.choice(_CATALOG_CATEGORIES)
    lines = "; ".join(
        f"{n}: {tr_amount(p, 2)} TL, {w} ay garanti"
        for n, p, w in zip(names, prices, warranties, strict=True)
    )
    passage = f"{rng.choice(_COMPANIES)} kataloğundaki {category} modelleri şöyledir: {lines}."
    cheapest = names[prices.index(min(prices))]
    top_idx = [i for i, w in enumerate(warranties) if w == top_warranty]
    cheapest_top = names[min(top_idx, key=lambda i: prices[i])]
    questions = [
        ("Fiyatı en düşük model hangisidir?", cheapest, "medium"),
        (
            "Garanti süresi en uzun olan modeller arasında en ucuz olanı hangisidir?",
            cheapest_top,
            "hard",
        ),
    ]
    return passage, questions


_EXTRACTION_TEMPLATES: tuple[
    tuple[str, int, Callable[[random.Random], tuple[str, list[tuple[str, str, str]]]]], ...
] = (
    ("ext_contract_v1", 6, _contract_doc),
    ("ext_meeting_v1", 6, _meeting_doc),
    ("ext_catalog_v1", 5, _catalog_doc),
)


def _build_extraction(rng: random.Random) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for template_id, n_docs, make_doc in _EXTRACTION_TEMPLATES:
        seen: set[str] = set()
        doc_idx = 0
        while doc_idx < n_docs:
            passage, questions = make_doc(rng)
            if passage in seen:
                continue
            seen.add(passage)
            group = f"{template_id}_d{doc_idx:02d}"
            for question, gold, difficulty in questions:
                items.append(
                    _item(
                        "extraction",
                        f"Metin: {passage}\nSoru: {question}\n{EXTRACTION_INSTRUCTION}",
                        gold,
                        "em_f1",
                        template_id,
                        group,
                        difficulty,
                    )
                )
            doc_idx += 1
    return items


# --- Numeric package --------------------------------------------------------------


def _numeric_discount(rng: random.Random, difficulty: str) -> tuple[str, float]:
    price = rng.randint(200, 9000) + rng.choice([0.0, 0.5, 0.9])
    if difficulty == "easy":
        pct = rng.choice([10, 15, 20, 25, 30])
        text = (
            f"Fiyatı {tr_amount(price, 2)} TL olan bir ürüne %{pct} indirim uygulanıyor. "
            "İndirimli fiyat kaç TL olur?"
        )
        return text, discounted_total(price, [pct])
    if difficulty == "medium":
        pct = rng.choice([10, 15, 20, 25])
        text = (
            f"Etiket fiyatı {tr_amount(price, 2)} TL olan bir ürüne önce %{pct} indirim "
            "uygulanıyor, ardından indirimli fiyata %20 KDV ekleniyor. Ödenecek tutar kaç TL?"
        )
        return text, discounted_total(price, [pct], vat_pct=20.0)
    first, second = rng.choice([10, 20, 25]), rng.choice([5, 10, 15])
    quantity = rng.randint(2, 6)
    text = (
        f"Birim fiyatı {tr_amount(price, 2)} TL olan bir üründen {quantity} adet alınıyor. "
        f"Birim fiyata önce %{first}, sonra kalan tutar üzerinden %{second} indirim yapılıyor; "
        "en son %20 KDV ekleniyor. Toplam ödenecek tutar kaç TL?"
    )
    return text, discounted_total(price, [first, second], vat_pct=20.0, quantity=quantity)


def _numeric_production(rng: random.Random, difficulty: str) -> tuple[str, float]:
    rate_a, hours = rng.randint(15, 90), rng.randint(6, 12)
    if difficulty == "easy":
        text = f"Bir makine saatte {rate_a} parça üretiyor. {hours} saatte kaç parça üretir?"
        return text, production_total(rate_a, hours)
    rate_b = rng.randint(10, 80)
    if difficulty == "medium":
        text = (
            f"A makinesi saatte {rate_a}, B makinesi saatte {rate_b} parça üretiyor. İki makine "
            f"birlikte {hours} saat çalışırsa toplam kaç parça üretilir?"
        )
        return text, production_total(rate_a, hours, rate_b=rate_b)
    delay, maintenance = rng.randint(1, 3), rng.randint(1, 2)
    text = (
        f"A makinesi saatte {rate_a}, B makinesi saatte {rate_b} parça üretiyor. Vardiya "
        f"{hours} saat sürüyor. B makinesi vardiyaya {delay} saat geç başlıyor; A makinesi ise "
        f"vardiya içinde {maintenance} saat bakım için duruyor. Vardiya sonunda toplam kaç "
        "parça üretilmiş olur?"
    )
    total = production_total(
        rate_a, hours, rate_b=rate_b, delay_b_h=delay, maintenance_a_h=maintenance
    )
    return text, total


def _numeric_speed(rng: random.Random, difficulty: str) -> tuple[str, float]:
    n_segments = {"easy": 1, "medium": 2, "hard": 3}[difficulty]
    segments = [
        (float(rng.randint(20, 240)), float(rng.choice([30, 45, 60, 75, 90, 120, 150])))
        for _ in range(n_segments)
    ]
    if n_segments == 1:
        km, minutes = segments[0]
        text = (
            f"Bir araç {tr_amount(km)} km'lik yolu {_duration_text(int(minutes))} sürede "
            "alıyor. Ortalama hızı saatte kaç km'dir?"
        )
    else:
        legs = ", ".join(
            f"{i + 1}. etapta {tr_amount(km)} km'yi {_duration_text(int(minutes))}"
            for i, (km, minutes) in enumerate(segments)
        )
        text = (
            f"Bir kurye {legs} sürede gidiyor. Molalar hariç tüm yolculuk boyunca ortalama "
            "hızı saatte kaç km'dir?"
        )
    return text, average_speed_kmh(segments)


def _numeric_percent(rng: random.Random, difficulty: str) -> tuple[str, float]:
    if difficulty == "easy":
        old = rng.randint(4, 40) * 50
        pct = rng.choice([5, 10, 12, 15, 20, 25, 40])
        new = old * (1 + pct / 100)
        text = (
            f"Bir ürünün fiyatı {tr_amount(old)} TL'den {tr_amount(new, 2)} TL'ye çıktı. "
            "Fiyat yüzde kaç arttı?"
        )
        return text, float(pct)
    changes = (
        [rng.choice([10, 20, 25]), rng.choice([-10, -20, 5])]
        if difficulty == "medium"
        else [rng.choice([10, 20, 30]), rng.choice([-25, -20, -15]), rng.choice([5, 10, 15])]
    )
    start = rng.randint(4, 60) * 100
    final = float(start)
    for pct in changes:
        final *= 1 + pct / 100
    described = ", ardından ".join(
        f"%{abs(p)} {'değer kazandı' if p > 0 else 'değer kaybetti'}" for p in changes
    )
    text = (
        f"Bir yatırım fonunun birim değeri önce {described} ve son olarak "
        f"{tr_amount(final, 2)} TL oldu. Fonun başlangıçtaki birim değeri kaç TL'dir?"
    )
    return text, original_value(final, changes)


_NUMERIC_TEMPLATES: tuple[
    tuple[str, int, Callable[[random.Random, str], tuple[str, float]]], ...
] = (
    ("num_discount_v1", 9, _numeric_discount),
    ("num_production_v1", 8, _numeric_production),
    ("num_speed_v1", 8, _numeric_speed),
    ("num_percent_v1", 8, _numeric_percent),
)


def _build_numeric(rng: random.Random) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for template_id, count, make in _NUMERIC_TEMPLATES:
        seen: set[str] = set()
        idx = 0
        while idx < count:
            difficulty = _DIFFICULTY_CYCLE[idx % 3]
            text, value = make(rng, difficulty)
            if text in seen:
                continue
            seen.add(text)
            items.append(
                _item(
                    "numeric",
                    f"{text}\n{NUMERIC_INSTRUCTION}",
                    gold_number(value),
                    "numeric",
                    template_id,
                    f"{template_id}_g{idx:02d}",
                    difficulty,
                )
            )
            idx += 1
    return items


# --- Classification package (curated, unambiguous) --------------------------------

_SENTIMENT: tuple[tuple[str, str, str], ...] = (
    ("Ürün çok kaliteli, herkese tavsiye ederim.", "olumlu", "easy"),
    ("Kargo çok geç geldi ve kutu ezilmişti, bir daha sipariş vermem.", "olumsuz", "easy"),
    ("Siparişimi bugün teslim aldım, henüz kutusunu açmadım.", "nötr", "easy"),
    ("Harika bir deneyimdi, satıcı her soruma hemen yanıt verdi.", "olumlu", "easy"),
    ("Ürün iki gün içinde bozuldu, param boşa gitti.", "olumsuz", "easy"),
    ("Fiyatına göre gayet başarılı, beklentimi karşıladı.", "olumlu", "medium"),
    ("Ürün siyah renkte ve 30x40 cm boyutlarında geldi.", "nötr", "medium"),
    ("Paketleme özenliydi ama ürünün kendisi hiç çalışmıyor.", "olumsuz", "medium"),
    ("Hiç de fena değil, açıkçası beklediğimden iyi çıktı.", "olumlu", "hard"),
    ("Beklediğim kadar iyi değildi, bu fiyata daha iyisi alınır.", "olumsuz", "hard"),
    ("Ne kargo hızından ne de ürün kalitesinden şikâyetim var.", "olumlu", "hard"),
    ("Teşekkürler, tam istediğim gibi kırık geldi!", "olumsuz", "hard"),
)
_INTENT: tuple[tuple[str, str, str], ...] = (
    ("Aldığım ayakkabı küçük geldi, ürünü geri gönderip paramı almak istiyorum.", "iade", "easy"),
    ("Siparişim şu an nerede, kargoya verildi mi?", "kargo", "easy"),
    ("Kurumsal fatura kesebiliyor musunuz, vergi numaramı nereye yazmalıyım?", "fatura", "easy"),
    ("Mağazanız hafta sonu kaçta kapanıyor?", "bilgi", "easy"),
    (
        "Çağrı merkezinde yarım saat beklettiniz ve sonunda telefonu kapattınız, "
        "bu kabul edilemez.",
        "şikayet",
        "easy",
    ),
    (
        "Paketim hangi aktarma merkezinde, tahmini teslim tarihini öğrenebilir miyim?",
        "kargo",
        "medium",
    ),
    (
        "Ürünün etiketi üzerinde duruyor, hiç kullanmadım; geri gönderme süreci nasıl işliyor?",
        "iade",
        "medium",
    ),
    ("Ürünleriniz hangi garanti kapsamında satılıyor?", "bilgi", "medium"),
    (
        "Hediye olarak aldığım saat beğenilmedi, açılmamış kutusuyla geri gönderip "
        "ücretini geri almak istiyorum.",
        "iade",
        "hard",
    ),
    (
        "Ödeme yaptıktan sonra e-postama belge gelmedi, KDV'li faturamı nereden indirebilirim?",
        "fatura",
        "hard",
    ),
    ("Satış temsilciniz bana kaba davrandı ve sorumu yanıtsız bıraktı.", "şikayet", "hard"),
)  # fmt: skip
_TOPIC: tuple[tuple[str, str, str], ...] = (
    ("Faiz kararının ardından piyasalar günü yükselişle kapattı", "ekonomi", "easy"),
    ("Milli takım deplasmanda 2-1 kazanarak gruptan çıktı", "spor", "easy"),
    ("Uzmanlar kış aylarında grip aşısının önemine dikkat çekti", "sağlık", "easy"),
    ("Yeni nesil işlemcilerde enerji tüketimi yüzde 30 azaldı", "teknoloji", "easy"),
    ("Şehir tiyatroları yeni sezonda beş yerli oyunu sahneleyecek", "kültür", "easy"),
    ("Yıllık enflasyon beklentilerin altında açıklandı", "ekonomi", "medium"),
    ("Basketbol liginde sezonun ilk derbisi uzatmada sonuçlandı", "spor", "medium"),
    ("Maratonda ilk 10 kilometreyi önde götüren atlet yarışı ikinci tamamladı", "spor", "hard"),
    ("Kronik hastalar için evde bakım hizmetinin kapsamı genişletildi", "sağlık", "hard"),
    ("Restorasyonu tamamlanan tarihi han, sergi alanı olarak ziyarete açıldı", "kültür", "hard"),
)

_CLASSIFICATION_TEMPLATES: tuple[tuple[str, str, tuple[tuple[str, str, str], ...]], ...] = (
    ("cls_sentiment_v1", "Aşağıdaki müşteri yorumunun duygusunu sınıflandır.", _SENTIMENT),
    ("cls_intent_v1", "Aşağıdaki müşteri mesajının talep türünü sınıflandır.", _INTENT),
    ("cls_topic_v1", "Aşağıdaki haber başlığının konusunu sınıflandır.", _TOPIC),
)


def _build_classification(rng: random.Random) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for template_id, instruction, rows in _CLASSIFICATION_TEMPLATES:
        labels = LABEL_SETS[template_id.rsplit("_v", 1)[0]]
        label_text = ", ".join(labels[:-1]) + f" veya {labels[-1]}"
        order = list(range(len(rows)))
        rng.shuffle(order)
        for idx in order:
            text, gold, difficulty = rows[idx]
            items.append(
                _item(
                    "classification",
                    f"{instruction} Yalnızca etiketi yaz: {label_text}.\nMetin: {text}",
                    gold,
                    "label",
                    template_id,
                    f"{template_id}_s{idx:02d}",
                    difficulty,
                )
            )
    return items


# --- Assembly -----------------------------------------------------------------------


def _item(
    package: str,
    prompt: str,
    gold: str,
    scorer_type: str,
    template_id: str,
    source_group_id: str,
    difficulty: str,
) -> dict[str, Any]:
    return {
        "item_id": "",
        "package": package,
        "prompt": prompt,
        "gold_answer": gold,
        "scorer_type": scorer_type,
        "template_id": template_id,
        "source_group_id": source_group_id,
        "difficulty": difficulty,
        "sampling_params": {},
        "repeat_idx": 0,
    }


def build_pilot(seed: int = 42) -> list[dict[str, Any]]:
    """Build the 100-item micro-pilot deterministically from `seed`."""
    rng = random.Random(seed)
    packages = {
        "extraction": _build_extraction(rng),
        "numeric": _build_numeric(rng),
        "classification": _build_classification(rng),
    }
    items: list[dict[str, Any]] = []
    for package, package_items in packages.items():
        if len(package_items) != PACKAGE_SIZES[package]:
            msg = f"{package}: expected {PACKAGE_SIZES[package]} items, got {len(package_items)}"
            raise RuntimeError(msg)
        for n, item in enumerate(package_items, start=1):
            item["item_id"] = f"pilot-{package[:3]}-{n:03d}"
            items.append(item)
    return items


def to_jsonl(items: Sequence[dict[str, Any]]) -> str:
    """Serialize items as UTF-8 JSONL with stable key order."""
    return "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: build the pilot and write it to `--out`."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data/pilot/route_pilot.jsonl"))
    args = parser.parse_args(argv)
    content = to_jsonl(build_pilot(seed=args.seed))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(content, encoding="utf-8", newline="\n")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    logger.info("pilot_written", extra={"path": str(args.out), "sha256": digest})
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
