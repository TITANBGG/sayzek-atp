# 21 — Ertelediğim önemli kararlar

**23 Aralık 2026.** Sormadan devam etmemi istediğin için, önemli ama acil olmayan kararları burada biriktiriyorum. Hiçbiri şu anki işi durdurmuyor. Uygun olduğunda kutuları işaretle ve bana "21 numaralı dosyayı doldurdum" de.

Bu kararların hepsi **test bölümü koşulmadan önce** verilmeli.

## 1. RQ1'in ana yönlendiricisi hangisi olacak?

Altınlar düzeltilince yönlendiricinin (B3c) "kalite kaybı en fazla 3 puan" iddiası val'de tutmadı: fark −0,10 puan, ama aralık [−5,12; 5,68]. Sayısal soruları büyük, kalanını küçük modele gönderen basit kural iki ölçütü de karşıladı: −1,14 [−4,73; 2,17] ve %63,8 daha ucuz. [Rapor](../reports/olcumler/2026-12-23-1.4-yeniden-hesap/README.md)

- [ ] **A (önerim).** B3c ana yönlendirici kalsın, basit kural da aynı tabloda taban çizgisi olarak yayımlansın. Kuralı val'de iyi göründüğü için ana iddia yapmak, sonuca bakarak seçim yapmak olur.
- [ ] **B.** Ana iddia basit kurala geçsin. Ağ geçidinin görev türünü istekten tahmin etmesi gerekir.
- [ ] **C.** Önce yönlendirici geliştirilsin, ana iddia sonra seçilsin. Val'e bir kez daha bakmak gerekir.

Notun: …

## 2. Test bölümündeki 33 sayısal şablonu kim denetlesin?

Train ve val'deki 392 sayısal altının 55'i yanlıştı. Test bölümündeki 264 sayısal soru aynı hattan geldi ve hiç denetlenmedi. Denetlenmeden dondurulursa test sonucu da aynı hatayı taşır. Denetim için test bölümünün açılması gerekiyor, bu yüzden senin iznin olmadan yapmıyorum.

- [ ] **A (önerim).** Yönlendirici geliştirmeyen ayrı bir oturum, model yanıtlarını görmeden yalnızca bu soruları çözsün. Farklı çıkan altınlara sen ya da D1/D2 baksın.
- [ ] **B.** Denetimi yalnızca insanlar yapsın.
- [ ] **C.** Denetim yapılmasın, risk raporda yazılsın.

Notun: …

## 3. Kendi dosyası olan kararlar

| Dosya | Karar | Neyi bekletiyor |
| :--- | :--- | :--- |
| [16](16-test-boyutu-karari.md) ve [19](19-test-boyutu-karsilastirma-karari.md) | Test boyutu ve hangi farktan hesaplanacağı (yeni sayılar dosyaların başında) | Test bölümünün dondurulması |
| [17](17-comparison-yargic-kararlari.md) | `comparison` yargıcı: κ ölçütü, sağlayıcı, bütçe | `comparison` puanları (trafik ağırlığının %22'si) |
| [18](18-comparison-kalibrasyon-gonderimi.md) | D1 ve D2'ye kalibrasyon sayfalarının gönderilmesi | Yargıcın kalibrasyonu |
| [13](13-classification-altin-adaylari.md) | 46 sınıflandırma sorusunun altını | Sınıflandırma puanlarının kesinleşmesi |
| [12](12-hf-trainval-yayini.md) | Veri setinin Hugging Face'te yayımlanması | Paket yeni altınlarla yeniden hazırlanana kadar bekle |
| [20](20-sayisal-altin-kararlari.md) | 13 sayısal karar; önerilerimi uyguladım | Yalnızca farklı bir seçenek istiyorsan bildir |
