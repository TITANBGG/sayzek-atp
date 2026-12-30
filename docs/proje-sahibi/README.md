# Proje Sahibi Görevleri

Bu klasörde senden beklediğim işler var. Her dosya tek bir iş; sırayla git. Bir işi bitirince dosyadaki boşlukları doldur ve bana "X numaralı dosyayı doldurdum" de, gerisini ben yaparım.

## Şu an sıradaki işlerin

28 Aralık 2026 itibarıyla. Süreç 15 Ocak 2027'de bitiyor, bütün günler [25 numaralı dosyadaki](25-ocak-takvimi.md) takvimden. Tarihler, sonraki işi bekletmemek için gereken son günler.

| Son gün | İş | Dosya |
| :--- | :--- | :--- |
| Hemen | D1 ve D2'ye altın kontrol kitini ve kalibrasyon sayfalarını ayrı ayrı gönder | [22](22-altin-kontrol-kiti.md), [18](18-comparison-kalibrasyon-gonderimi.md) |
| Hemen | `runs/` klasörünü harici diske kopyala. Model yanıtlarının başka kopyası yok | [24](24-yedek.md) |
| 30 Aralık | T09 pilotunun eşikleri, bütçesi ve kör etiketleyicisi | [15](15-t09-pilot.md) |
| 31 Aralık | Form yanıtlarını dışa aktar | [26](26-formlar.md) |
| 31 Aralık | Tuzakları içe aktar ve sabitle | [06](06-bagimsiz-negatifler.md) |
| 30 Aralık | RouteLLM'i Kaggle'da bir kez çalıştır | [23](23-routellm-kaggle.md) |
| 31 Aralık | Önbelleğin doğrulayıcısı ve RQ2 testinin boyutu (6. ve 7. kararlar) | [21](21-ertelenen-kararlar.md) |
| 1 Ocak | Yargıcın κ kapısı, sağlayıcısı, bütçesi. Karşılaştırma maddeleri (10. karar) | [17](17-comparison-yargic-kararlari.md), [21](21-ertelenen-kararlar.md) |
| 3 Ocak | 1–4., 11. ve 13. kararlar, test boyutu | [21](21-ertelenen-kararlar.md), [16](16-test-boyutu-karari.md), [19](19-test-boyutu-karsilastirma-karari.md) |
| 4 Ocak | Test dosyasının dondurulmasına izin ver, ön kayıt notunu onayla, git etiketini koy | [Test koşusu kılavuzu](../runbooks/rq1-test-kosusu.md) |
| 7 Ocak | RouteLLM'i test istemleriyle ikinci kez çalıştır, yargıcın test koşusunu başlat | [Test koşusu kılavuzu](../runbooks/rq1-test-kosusu.md) |
| 8 Ocak | RQ3'ün tasarımı ve gecikme ölçümü (9., 14. ve 16. kararlar) | [21](21-ertelenen-kararlar.md) |
| Benden haber bekle | Hugging Face yayını ve 46 sınıflandırma sorusu | [12](12-hf-trainval-yayini.md), [13](13-classification-altin-adaylari.md) |

## Bütün dosyalar

| Sıra | Dosya | Ne | Tahmini süre | Durum |
| :--- | :--- | :--- | :--- | :--- |
| 1 | [01-gorev-b-gonder.md](01-gorev-b-gonder.md) | D1 ve D2'ye kör etiketleme dosyalarını gönder | 10 dk (+ onların 30–40 dk'sı) | [x] |
| 2 | [02-kapsam-sorulari.md](02-kapsam-sorulari.md) | Faz 0.1'deki 6 kısa soruyu yanıtla *(2.1–2.4 tamam; 2.5 ve 2.6 bekliyor)* | 10 dk | [ ] |
| 3 | [03-embedding-karari.md](03-embedding-karari.md) | 0.8 ölçümünün nerede ve hangi modelle yapılacağına karar ver | 5 dk | [x] |
| 4 | [05-faz1-veri-uretimi.md](05-faz1-veri-uretimi.md) | Faz 1.2 için soru üretici modeli seç; D1/D2 onayı ve etiketleme saatleri (2.5, 2.6) | 5 dk | [ ] |
| 5 | [06-bagimsiz-negatifler.md](06-bagimsiz-negatifler.md) | 26'daki formla gelen bağımsız önbellek tuzaklarını içe aktar ve hash'i sen sabitle | 10 dk | [ ] |
| 6 | [07-vektor-indeksi-karari.md](07-vektor-indeksi-karari.md) | Önbellek için vektör indeksini seç (ADR-002) | 5 dk | [x] |
| 7 | [08-gece-kararlari.md](08-gece-kararlari.md) | 2026-12-06 gece otonom çalışması sonrası PR birleştirme, Aşama 3, ADR ve `TODO(karar)` onayları | 10 dk | [ ] |
| 8 | [09-comparison-puanlama-secenekleri.md](09-comparison-puanlama-secenekleri.md) | `comparison` paketi (3.528 yanıt) için 4 puanlama seçeneğinin analizi ve yargıç/PREREG kararı *(Karar 4 = Seçenek 3; kalibrasyon + sağlayıcı/bütçe bekliyor)* | 10 dk | [ ] |
| 9 | [10-comparison-kalibrasyon-kilavuzu.md](10-comparison-kalibrasyon-kilavuzu.md) | `comparison_cal100_v1` (100 öğe) kör insan kalibrasyonu puanlama kılavuzu ve hızlı başvuru | — | [ ] |
| 10 | [11-kararlar-2026-12-07.md](11-kararlar-2026-12-07.md) | `2026-12-07` tarihli Karar 2 `(a)`, Karar 3 `A`, Karar 4 `Seçenek 3` ve `#42–#49` PR birleştirme kaydı | — | [x] |
| 11 | [12-hf-trainval-yayini.md](12-hf-trainval-yayini.md) | TR-RouteBench train/val paketini (soru + model yanıtları) Hugging Face'e önce gizli yükle, kontrol et, sonra aç *(bekle: pakette yanlış sayısal altınlar var, önce 20)* | 15–20 dk | [ ] |
| 12 | [13-classification-altin-adaylari.md](13-classification-altin-adaylari.md) | Model yanıtlarının aynı yanlış seçenekte birleştiği `46` `classification` sorusunda altın etiketi doğrula *(şimdilik bekle: 21'deki 3. karara bağlı)* | ~1–1,5 saat | [ ] |
| 14 | [14-gece-raporu-2026-12-17.md](14-gece-raporu-2026-12-17.md) | 2026-12-17 Faz 1 gece çalışması: ölçüm raporları, açık kararlar ve kontrol durumu | 10 dk | [ ] |
| 15 | [15-t09-pilot.md](15-t09-pilot.md) | T09 eşiklerini ve bütçeyi değerlendir, kör etiketleyiciyi belirle, 31 Ocak 2027'ye kadar RQ4 kararını kaydet | 10 dk + etiketleyici için yaklaşık 54–90 dk | [ ] |
| 16 | [16-test-boyutu-karari.md](16-test-boyutu-karari.md) | Test boyutu için A (büyüt) / B (yeniden değerlendir) / C (1.176 ile sınırlı raporla) kararı; nihai sayı comparison etiketlerinden sonra | 15 dk okuma | [ ] |
| 17 | [17-comparison-yargic-kararlari.md](17-comparison-yargic-kararlari.md) | Bağımsız yargıç için κ kapısını, uzunluk ölçütünü, sağlayıcı ve bütçeyi, anahtar oturumunu belirle | — | [ ] |
| 18 | [18-comparison-kalibrasyon-gonderimi.md](18-comparison-kalibrasyon-gonderimi.md) | Kapsamı ve teslim tarihini belirle, kör sayfaları D1 ve D2’ye ayrı gönder | 10 dk + kişi başına 3 sa 45 dk–7 sa 30 dk (r=0 varsayımı) | [ ] |
| 19 | [19-test-boyutu-karsilastirma-karari.md](19-test-boyutu-karsilastirma-karari.md) | Test boyutu küçük–büyük farkından mı, yönlendirici–büyük farkından mı hesaplansın (A / B / C, önerim artık B); 16 numaralı karardan önce yanıtla | 5 dk | [ ] |
| 20 | [20-sayisal-altin-kararlari.md](20-sayisal-altin-kararlari.md) | Cevabı okumaya bağlı 35 sayısal soru için 13 karar. Öneriler uygulandı; yalnızca farklı bir seçenek işaretlediysen bildir | 5 dk | [ ] |
| 21 | [21-ertelenen-kararlar.md](21-ertelenen-kararlar.md) | Ertelediğim önemli kararlar: RQ1'in ana yönlendiricisi, test altınlarının denetimi, puanlayıcı ve kusurlu altınlar, daha zor sorular, önbelleğin doğrulayıcısı, RQ2 testinin boyutu, sınır durumlar, RQ3 tasarımı, karşılaştırma maddeleri, GPU görünümü, orta katmanın modeli ve bekleyen diğer kararların listesi. 12. karardan başla | 30 dk | [ ] |
| 22 | [22-altin-kontrol-kiti.md](22-altin-kontrol-kiti.md) | 200 soruluk kör altın kontrol kitini D1 ve D2'ye ayrı ayrı gönder, dolu hâllerini geri al | 10 dk (+ kişi başına ~5–7 saat) | [ ] |
| 23 | [23-routellm-kaggle.md](23-routellm-kaggle.md) | Hazır RouteLLM yönlendiricisini Kaggle'da bir kez çalıştır, çıkan dosyayı geri getir *(acil değil)* | ~15 dk | [ ] |
| 24 | [24-yedek.md](24-yedek.md) | Model yanıtlarının bulunduğu `runs/` klasörünü bilgisayarın dışına kopyala | 5 dk | [ ] |
| 25 | [25-ocak-takvimi.md](25-ocak-takvimi.md) | 15 Ocak takvimi, projenin durumu ve sıradaki işler | 5 dk okuma | [ ] |
| 26 | [26-formlar.md](26-formlar.md) | İnsan formlarını Google hesabında oluştur, dağıt, yanıtları getir | 30 dk | [ ] |
| 27 | [27-test-altin-kararlari.md](27-test-altin-kararlari.md) | Test sorularında şüpheli çıkan 79 altına karar ver, son tarih 3 Ocak | 2–3 saat | [ ] |
| 28 | [28-durum-raporu-2026-12-28.md](28-durum-raporu-2026-12-28.md) | 28 Aralık durum raporu: yapılanlar, bulgular ve sıradaki adımlar | 5 dk okuma | [ ] |

Bunlar bitince Faz 0'ı benim tarafımda nasıl kapatacağımı [04-faz0-kapanis-plani.md](04-faz0-kapanis-plani.md) dosyasında yazdım; orada senden ayrıca bir şey istemiyorum, yalnızca takip için.
