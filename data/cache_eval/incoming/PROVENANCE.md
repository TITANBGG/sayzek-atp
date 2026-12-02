# Gelen Görev A Dosyaları — Köken Kaydı

| Dosya | SHA-256 | Geliş | Gönderen kodu | Köken |
| :--- | :--- | :--- | :--- | :--- |
| `gorev_a_cumle_ciftleri.xlsx` | `abdadba57dcc0edbf01c87eafb70053fae73ecdbd6004d95d6039c3c388a8b89` | `2026-12-03` | `D1` | `insan_yazimi` (D1 beyanı) |

## `gorev_a_cumle_ciftleri.xlsx` notları
- Dosya, değerlendiriciden geldiği biçimiyle bayt bayt korunur; üzerinde düzeltme yapılmaz.
- Meta veri: `dc:creator = openpyxl`, `Application = LibreOffice 7.4.7.2 (Linux x86_64)`, `TotalTime = 0`, oluşturma = değiştirme = `2026-12-02T22:32:50Z` (şablonlardan ~6 dk sonra). Proje şablonu kullanılmamış (`Gorev_A` + `Ozet` sayfaları, grafik).
- **D1 beyanı (proje sahibi aracılığıyla, `2026-12-03`):** Çiftlerin tamamı D1 tarafından yazıldı; yapay zekâ yalnızca dosyanın düzenlenmesi/biçimlendirilmesi için kullanıldı. Yukarıdaki meta veri izleri bu biçimlendirmeden kaynaklanır.
- Rehber ihlali (ham dosyada): `soru` kategorisindeki 8 çiftin 8'inde de `?` vardı; türev dosyada mekanik olarak düzeltildi (aşağıda).
- Karar `K7` (`docs/scope.md`): Proje sahibi kararıyla yapay zekâ şüphesi bayrağı kaldırıldı; set normal Görev A seti olarak kullanılır.

## Düzeltilmiş türev: `gorev_a_cumle_ciftleri.duzeltilmis.csv`
- SHA-256: `a7ffb35bc516b90ef7d962fa925755bc0a59611e45261a3f965ec9736b6aaefd`; UTF-8 BOM, `Gorev_A` sayfasından türetildi; ham `.xlsx` değişmedi.
- Uygulanan tek mekanik düzeltme (proje sahibi isteği, `2026-12-03`): `soru` kategorisindeki çiftlerden sıradaki her ikincisinde (`no` = `54, 56, 58, 60`) cümle sonundaki `?` kaldırıldı; `mi` soru eki korunduğundan anlam/tür değişmez. Böylece rehberdeki "en az yarısında `?` olmasın" kuralı sağlandı. Satırlar `duzeltme = soru_isareti_kaldirildi` ile işaretlidir.
- Cümle içeriği ve `tur`/`kategori` etiketleri **elle düzeltilmedi**. Şüpheli `ayni_anlam` çiftleri (`no` = `12`, `13`) Görev B kör etiketlemesinde uyuşmazlık çıkarsa K5 kuralıyla birincil ölçümden zaten dışlanır.
- Aşama 3 içe aktarıcısı bu türev CSV'yi okur ve `PROVENANCE.md`'deki gönderen kodunu (`D1`) taşır.
