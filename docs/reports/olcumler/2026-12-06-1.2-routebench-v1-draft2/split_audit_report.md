# T03 · Bölünme Bütünlüğü ve Veri Sızıntısı Denetim Raporu

- **Durum:** `GEÇTİ (0 sızıntı)`
- **Denetim modu:** `strict`
- **Gerçekleşen oran (train/val/test):** `49.5% / 10.6% / 40.0%` (hedef `%50.0 / %10.0 / %40.0`)
- **Karakter n-gram eşiği:** `0.85`

## Bölünme Dağılımı (50 / 10 / 40 Hedefi)

| Bölünme | Adet | Oran | Paket Dağılımı |
| :--- | ---: | ---: | :--- |
| `train` | 1456 | 49.5% | agent=160, classification=244, comparison=324, extraction=408, numeric=320 |
| `val` | 312 | 10.6% | agent=36, classification=52, comparison=68, extraction=84, numeric=72 |
| `test` | 1176 | 40.0% | agent=132, classification=196, comparison=260, extraction=324, numeric=264 |

## Paket Bağımsız Bileşenleri ve En Büyük Pay (Hedef ≥ 25 bileşen, pay ≤ %8)

| Paket | Bağımsız Bileşen | En Büyük Bileşen Payı |
| :--- | ---: | ---: |
| `agent` | 82 | %1.2 |
| `classification` | 123 | %0.8 |
| `comparison` | 163 | %0.6 |
| `extraction` | 204 | %0.5 |
| `numeric` | 82 | %1.2 |

## Sızıntı Kontrolleri

- `template_id` kesişimi: **0**
- `source_group_id` kesişimi: **0**
- Normalize birebir kopya: **0**
- Yakın kopya (char 3–5 gram TF-IDF): **0**
- Embedding yakın kopya (eşik `0.90`): **0**
