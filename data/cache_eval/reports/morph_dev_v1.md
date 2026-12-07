# ADR-009 analizör ölçümü — `dev` (31 çift)

> [!NOTE]
> **Normalleştirme notu (`2026-12-06`):** Bu `dev` ölçüm raporu (`2026-12-03`), `AUD-ENG-07` düzeltmesiyle normalleştirici `NORMALIZER_VERSION = "v1.1"` sürümüne geçmeden **önce** üretilmiştir; normalleştirme değiştiği için (`turkish_casefold` ve para birimi küçültme) mevcut kodla yeniden üretilecek `dev` sonuçları bu rapordaki değerlerle birebir karşılaştırılmadan önce bu sürüm farkı gözetilmelidir.

| Analizör | Tuzak yakalama (%95 GA) | Yanlış veto, aynı anlam (%95 GA) | P50 ms | P95 ms |
| :--- | ---: | ---: | ---: | ---: |
| `lightweight_rule` | 20/20 (%100.0, [83.9, 100.0]) | 7/11 (%63.6, [35.4, 84.8]) | 0.0703 | 0.1107 |
| `zeyrek` | 20/20 (%100.0, [83.9, 100.0]) | 10/11 (%90.9, [62.3, 98.4]) | 5.578 | 9.3013 |
| `zemberek` | 20/20 (%100.0, [83.9, 100.0]) | 9/11 (%81.8, [52.3, 94.9]) | 28.4706 | 105.5903 |

## Kategori bazında tuzak yakalama

| Kategori | lightweight_rule | zeyrek | zemberek |
| :--- | ---: | ---: | ---: |
| `kisi` | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) |
| `olumsuzluk` | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) |
| `soru` | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) |
| `yeterlilik_izin` | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) |
| `zaman_kip` | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) | 4/4 (%100.0, [51.0, 100.0]) |

## Kategori bazında yanlış veto

| Kategori | lightweight_rule | zeyrek | zemberek |
| :--- | ---: | ---: | ---: |
| `yazim_farki` | 0/4 (%0.0, [0.0, 49.0]) | 3/4 (%75.0, [30.1, 95.4]) | 3/4 (%75.0, [30.1, 95.4]) |
| `yeniden_ifade` | 7/7 (%100.0, [64.6, 100.0]) | 7/7 (%100.0, [64.6, 100.0]) | 6/7 (%85.7, [48.7, 97.4]) |

## Karar (önceden kayıtlı kural)

```json
{
  "leader": "lightweight_rule",
  "candidates": [
    "lightweight_rule",
    "zeyrek",
    "zemberek"
  ],
  "chosen": "lightweight_rule",
  "adequate": true,
  "chosen_trap_catch_ci95_low_pct": 83.9
}
```
