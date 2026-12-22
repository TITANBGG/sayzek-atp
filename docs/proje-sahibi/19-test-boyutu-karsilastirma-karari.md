# 19. Test boyutu hangi karşılaştırmaya göre hesaplansın?

> **Güncelleme (23 Aralık 2026):** Sayısal altınlar düzeltildi. Aşağıdaki 2.816 artık **3.154**, 1.192 ise **1.311** (yeniden eğitilen yönlendirici) ya da **1.471** (17 Aralık kararları); [rapor](../reports/olcumler/2026-12-23-1.4-yeniden-hesap/README.md). Mevcut 1.176 öğe bunların hepsinin altında. Seçenekler ve öneri değişmedi.

Senden bir karar istiyorum. **Test koşulmadan önce** verilmeli. Bu belge kararı vermez ve `PREREG.md`'yi değiştirmez.

**Sorun:** `PREREG.md` §4c test boyutunu küçük ve büyük model arasındaki farktan hesaplıyor (geçici sonuç **2.816**). RQ1 ise yönlendiriciyi büyük modelle karşılaştırıyor. Aynı formül B3c ile **1.192** veriyor. Mevcut test bölümü 1.176 öğe. [Rapor](../reports/olcumler/2026-12-22-1.4-gorev-turu-taban-cizgisi/README.md)

Bu karar [16 numaralı belgedeki](16-test-boyutu-karari.md) büyütme kararından önce gelir. Buradaki A / B / C, oradaki seçeneklerden ayrıdır.

| Seçenek | Sonuç | Bedeli |
| --- | --- | --- |
| A · §4c aynen kalsın | Ön kayda tam uyum | 2.816 test için veri büyütme ya da yalnızca `fark + GA` raporu |
| B · Tarihli sapma kaydet | Boyut, yönlendirici–B1 farkından hesaplanır, 2.816 da raporda kalır | `val` sonucu görüldükten sonra yapılan bir değişikliktir, raporda açıkça yazılmalı |
| C · §4c birincil, B3c hesabı duyarlılık | Ön kayıt değişmez, `fark + GA` raporlanır ve 1.192 yanında verilir | Aşağı kalmama iddiası kurulmaz |

**Önerim C.** §4c "sonuçlara bakılarak değiştirilemez" diyor ve 1.192 ancak `val` sonucu görülünce ortaya çıktı. Güven aralığı yine yayımlanacağı için bilgi kaybı az. B'yi seçersen önce `comparison` etiketleriyle yeniden hesaplanmalı ve test bölümü 1.176'nın üstüne çıkarılmalı.

- [ ] Seçimim (A / B / C) …
- [ ] Gerekçem …
- [ ] Tarih …

Doldurduğunda bana “19 numaralı dosyanın kararını doldurdum” de.
