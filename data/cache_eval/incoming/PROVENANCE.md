# Gelen Görev A Dosyaları — Köken Kaydı

| Dosya | SHA-256 | Geliş | Gönderen kodu | Köken bayrağı |
| :--- | :--- | :--- | :--- | :--- |
| `gorev_a_cumle_ciftleri.xlsx` | `abdadba57dcc0edbf01c87eafb70053fae73ecdbd6004d95d6039c3c388a8b89` | `2026-12-03` | `TODO(proje sahibi): D1 / D2` | `ai_assisted_suspected` |

## `gorev_a_cumle_ciftleri.xlsx` notları
- Dosya, değerlendiriciden geldiği biçimiyle bayt bayt korunur; üzerinde düzeltme yapılmaz.
- Meta veri: `dc:creator = openpyxl`, `Application = LibreOffice 7.4.7.2 (Linux x86_64)`, `TotalTime = 0`, oluşturma = değiştirme = `2026-12-02T22:32:50Z` (şablonlardan ~6 dk sonra). Proje şablonu kullanılmamış (`Gorev_A` + `Ozet` sayfaları, grafik).
- Bu işaretler yapay zekâ destekli üretimle uyumludur; kesin değildir.
- Rehber ihlali: `soru` kategorisindeki 8 çiftin 8'inde de `?` var (kural: en az yarısında olmamalı).
- Karar `K7` (`docs/scope.md`): Proje sahibi bu dosyanın kullanılmasına karar verdi. Bu çiftlerden türetilen her sonuç `ai_assisted_suspected` bayrağıyla ayrı raporlanır ve "bağımsız insan üretimi" olarak sunulmaz.

## Düzeltilmiş türev: `gorev_a_cumle_ciftleri.duzeltilmis.csv`
- SHA-256: `a7ffb35bc516b90ef7d962fa925755bc0a59611e45261a3f965ec9736b6aaefd`; UTF-8 BOM, `Gorev_A` sayfasından türetildi; ham `.xlsx` değişmedi.
- Uygulanan tek mekanik düzeltme (proje sahibi isteği, `2026-12-03`): `soru` kategorisindeki çiftlerden sıradaki her ikincisinde (`no` = `54, 56, 58, 60`) cümle sonundaki `?` kaldırıldı; `mi` soru eki korunduğundan anlam/tür değişmez. Böylece rehberdeki "en az yarısında `?` olmasın" kuralı sağlandı. Satırlar `duzeltme = soru_isareti_kaldirildi` ile işaretlidir.
- Cümle içeriği ve `tur`/`kategori` etiketleri **elle düzeltilmedi**. Şüpheli `ayni_anlam` çiftleri (`no` = `12`, `13`) Görev B kör etiketlemesinde uyuşmazlık çıkarsa K5 kuralıyla birincil ölçümden zaten dışlanır.
- Aşama 3 içe aktarıcısı bu türev CSV'yi okur; köken bayrağı (`ai_assisted_suspected`) korunur.
