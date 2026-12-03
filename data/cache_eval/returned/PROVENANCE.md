# Gelen Görev B Dosyaları — Köken Kaydı

| Dosya | SHA-256 | Geliş | Etiketleyen kodu | Köken |
| :--- | :--- | :--- | :--- | :--- |
| `D1_gorev_b.pdf` | `1f0cd13a3cf0f7a1e427fa3253ee87a29caba8a1f3383754eb0eeb38f9195e7f` | `2026-12-03` | `D1` | `insan_etiketi` (D1 kararı, biçim proje sahibinden) |
| `D2_gorev_b.pdf` | `1b87471602149723cb7614a81dd3758964945b97f02ecf4e5a69e4073f858a0e` | `2026-12-03` | `D2` | `insan_etiketi` (D2 kararı, biçim proje sahibinden) |
| `D1_gorev_b_labels.csv` | `fc64ee8d48a804b6d84dcf3be6df294c0dea4fe0854dbf0cd0906ab950055d91` | `2026-12-03` | `D1` | PDF'ten mekanik türev |
| `D2_gorev_b_labels.csv` | `73b0d912feb12b139127587e590f929d302aea1dbef11f2321ab6eb5ec31295a` | `2026-12-03` | `D2` | PDF'ten mekanik türev |

## Beyan
- **Proje sahibi (`2026-12-03`):** D1 ve D2 Görev B'yi kendileri yaptı. Gelen dosyalar dağınık olduğu için proje sahibi bunları **içeriği değiştirmeden** yapay zekâ ile düzenletip PDF'e çevirdi.
- PDF meta verisinde kişi adı yok (`Creator = Chromium`, `Producer = Skia/PDF m136`, oluşturma `2026-12-02T23:48:56Z` / `23:49:07Z`). PDF'ler bayt bayt korunur.

## Doğrulama
- Kör sayfalardaki (`data/cache_eval/blind/{D1,D2}_gorev_b.xlsx`) 60 satırın **her iki cümlesi de** ilgili PDF'te birebir (boşluk normalleştirmesi dışında) ve aynı sırada bulundu: D1 `0` eksik / `0` sıra hatası, D2 `0` / `0`. Düzenleme sırasında cümle değişmediği ve satırların kaymadığı böylece doğrulandı.
- PDF'lerdeki özet satırlarıyla çıkarılan etiket sayıları örtüşüyor: D1 `19 evet / 41 hayir`, D2 `17 evet / 43 hayir` (D2 özetindeki `evet` sıra listesi de birebir aynı). `emin_degilim` ve boş etiket yok.

## Türev CSV'ler
- `*_gorev_b_labels.csv` (UTF-8, LF): `sira, cumle_a, cumle_b` kör sayfadan; `etiket, not` PDF'te ilgili satırdaki metinden mekanik olarak alındı. Etiket ya da not elle değiştirilmedi.
- `scripts/cache_eval.py ingest-labels` bu CSV'leri okur ve `data/cache_eval/labels/{D1,D2}.jsonl` üretir.
