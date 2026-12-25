# 19. Test boyutu hangi karşılaştırmaya göre hesaplansın?

> **Güncelleme (23 Aralık 2026):** Sayısal altınlar düzeltildi. Aşağıdaki 2.816 artık **3.154**, 1.192 ise **1.311** (yeniden eğitilen yönlendirici) ya da **1.471** (17 Aralık kararları); [rapor](../reports/olcumler/2026-12-23-1.4-yeniden-hesap/README.md). Mevcut 1.176 öğe bunların hepsinin altında. Seçenekler ve öneri değişmedi.

> **İkinci güncelleme (23 Aralık 2026): önerim C'den B'ye döndü.** Test koşusu train ve val ile 20.000 kez benzetildi ([rapor](../reports/olcumler/2026-12-23-1.1-test-tasarimi/README.md)). Mevcut 1.176 soruluk test, RQ1'in kendi ölçütüyle yaklaşık %80 güç veriyor, yani B için testi büyütmek gerekmiyor. Yönlendirici gerçekte 3 puan kötüyken testi yanlışlıkla geçme olasılığı da en fazla %3,0. Aşağıdaki tabloda 22 Aralık'ın sayıları duruyor.

> **Üçüncü güncelleme (25 Aralık 2026): önerim yine B.** Orta katman değişince güç düştü: basit kuralda %68, B3c'de %75 ([rapor](../reports/olcumler/2026-12-24-1.4-orta-katman/README.md)). Soru başına üç yanıtın ortalaması puanlanırsa %76 ve %83 oluyor. Bunun için [13. karar](21-ertelenen-kararlar.md) gerekiyor, soru eklemek gerekmiyor.

Senden bir karar istiyorum. **Test koşulmadan önce** verilmeli. Bu belge kararı vermez ve `PREREG.md`'yi değiştirmez.

**Sorun:** `PREREG.md` §4c test boyutunu küçük ve büyük model arasındaki farktan hesaplıyor (geçici sonuç **2.816**). RQ1 ise yönlendiriciyi büyük modelle karşılaştırıyor. Aynı formül B3c ile **1.192** veriyor. Mevcut test bölümü 1.176 öğe. [Rapor](../reports/olcumler/2026-12-22-1.4-gorev-turu-taban-cizgisi/README.md)

Bu karar [16 numaralı belgedeki](16-test-boyutu-karari.md) büyütme kararından önce gelir. Buradaki A / B / C, oradaki seçeneklerden ayrıdır.

| Seçenek | Sonuç | Bedeli |
| --- | --- | --- |
| A · §4c aynen kalsın | Ön kayda tam uyum | 2.816 test için veri büyütme ya da yalnızca `fark + GA` raporu |
| B · Tarihli sapma kaydet | Boyut, yönlendirici–B1 farkından hesaplanır, 2.816 da raporda kalır | `val` sonucu görüldükten sonra yapılan bir değişikliktir, raporda açıkça yazılmalı |
| C · §4c birincil, B3c hesabı duyarlılık | Ön kayıt değişmez, `fark + GA` raporlanır ve 1.192 yanında verilir | Aşağı kalmama iddiası kurulmaz |

**Önerim B** (22 Aralık'ta C idi). C'nin gerekçesi hâlâ geçerli bir itiraz: §4c "sonuçlara bakılarak değiştirilemez" diyor ve bu hesap `val` sonucu görülünce ortaya çıktı. Bu yüzden B seçilirse sapma açıkça yazılmalı. Yine de B'yi öneriyorum, çünkü C'de güven aralığı ölçütü tutsa bile iddia kurulamıyor ve tek engel, başka bir farkı ölçen bir formül. Boyut kuralı yanlış iddiaya karşı değil, testin sonuçsuz kalmasına karşı koruyor. Simülasyon bu riskin yönlendirici B1 kadar iyiyse %20 dolayında olduğunu gösteriyor. Hesap `comparison` etiketleri gelince yinelenmeli.

**B'yi seçersen** `PREREG.md` §4c'ye, test açılmadan önce ve `comparison` puanlarıyla yinelenen hesabın sayılarıyla şu not eklenecek:

> **Sapma kaydı (tarih).** §4c'nin boyut hesabı küçük–büyük farkına ve tek yönlü α = 0,05'e dayanıyor. §1'deki iddia ise yönlendirici–B1 farkının iki yönlü %95 aralığıyla sınanıyor. Bu yüzden testin yeterliliği, `val` sonuçları görüldükten sonra ama test açılmadan önce, §1 ölçütünün simülasyonuyla değerlendirildi. §4c'nin sayısı da raporlanır. `δ_max`, ağırlıklar, aralık yöntemi ve tohum değişmedi.

- [ ] Seçimim (A / B / C) …
- [ ] Gerekçem …
- [ ] Tarih …

Doldurduğunda bana “19 numaralı dosyanın kararını doldurdum” de.
