# Gelen Görev A Dosyaları — Köken Kaydı

| Dosya | SHA-256 | Geliş | Gönderen kodu | Köken |
| :--- | :--- | :--- | :--- | :--- |
| `gorev_a_cumle_ciftleri.xlsx` | `abdadba57dcc0edbf01c87eafb70053fae73ecdbd6004d95d6039c3c388a8b89` | `2026-12-03` | `D1` | `insan_yazimi` (D1 beyanı) |
| `D2_gorev_a_ham.md` | `a8c89b3ca50edb1878a5d10804d8106fbea31cf719d076ebbb76e63e05f82fbd` | `2026-12-03` | `D2` | `insan_yazimi` (D2 beyanı) |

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

## `D2_gorev_a_ham.md` notları
- D2 dosyayı biçimlendiremediği için metin olarak gönderdi; proje sahibi metni yapıştırdı. Gizlilik kuralı gereği selamlama ve imza (gerçek ad) ham kayda alınmadı; çift metinleri değiştirilmedi.
- **Beyan (proje sahibi, `2026-12-03`):** Cümlelerin tamamını D2 yazdı. D2'nin karışık sıraladığı metni proje sahibi yapay zekâ ile yeniden sıraladı ve numaralandırdı; metinde değişiklik yapılmadı.
- **Türevler:** `D2_gorev_a.xlsx` (SHA-256 `d3a8f446eb3f5d5912a26d8846097c9ab19c4f86a592cb4cd5ca905f1a544693`, şablondan doldurulmuş) ve `D2_gorev_a.csv` (UTF-8 BOM, SHA-256 `e0a8ef7d9db1dc0099ec842e91dfa083917c86d8150eb98eb497bca4976e6e46`). `tur`/`kategori` ham metindeki bölüm başlıklarından mekanik olarak alındı; hücre metinleri ham metinle birebir karşılaştırılarak doğrulandı.
- **Kural kontrolü:** Adetler hedefe uyuyor (`14 / 6 / 8×5`); `soru` çiftlerinin `5/8`'inde `?` yok (kural sağlandı).
- **Rehber örneğiyle örtüşme (düzeltilmedi, yalnızca kayıt):** `no = 15` rehber/şablon örneğinin birebir aynısı ("Ödemem neden onaylanmadı?" / "odemem neden onaylanmadi"). `no = 21, 29, 37, 53` değerlendirici mesajındaki örneklerin yakın türevleri. Bu çiftler veri kümesinde kalır; analizde `ornek_ortusmesi` olarak işaretlenip duyarlılık için ayrıca sayılır.
