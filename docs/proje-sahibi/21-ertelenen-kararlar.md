# 21 — Ertelediğim önemli kararlar

**23 Aralık 2026.** Sormadan devam etmemi istediğin için, önemli ama acil olmayan kararları burada biriktiriyorum. Hiçbiri şu anki işi durdurmuyor. Uygun olduğunda kutuları işaretle ve bana "21 numaralı dosyayı doldurdum" de.

Bu kararların hepsi **test bölümü koşulmadan önce** verilmeli.

## 1. RQ1'in ana yönlendiricisi hangisi olacak?

Altınlar düzeltilince yönlendiricinin (B3c) "kalite kaybı en fazla 3 puan" iddiası val'de tutmadı: fark −0,10 puan, ama aralık [−5,12; 5,68]. Sayısal soruları büyük, kalanını küçük modele gönderen basit kural iki ölçütü de karşıladı: −1,14 [−4,73; 2,17] ve %63,8 daha ucuz. [Rapor](../reports/olcumler/2026-12-23-1.4-yeniden-hesap/README.md)

- [ ] **A.** B3c ana yönlendirici kalsın, basit kural da aynı tabloda taban çizgisi olarak yayımlansın.
- [ ] **B.** Ana iddia basit kurala geçsin. Ağ geçidinin görev türünü istekten tahmin etmesi gerekir.
- [ ] **C.** Önce yönlendirici geliştirilsin, ana iddia sonra seçilsin. Val'e bir kez daha bakmak gerekir.
- [ ] **D (önerim).** İkisi sırayla sınansın: önce basit kural, o tutarsa B3c. Sıra, test açılmadan `PREREG.md`'ye yazılır. İkinci sınama yalnızca ilki geçerse yapıldığı için yanlış iddia riski artmaz. Politikalar gerçekte B1 ile aynı düzeydeyse ve altınlar bugünkü gibi kalırsa, testte kuralın geçme olasılığı %79–96, B3c'nin %72–79 ([rapor](../reports/olcumler/2026-12-23-1.1-test-tasarimi/README.md)). Bedeli: kural tutmazsa B3c için de kesin bir iddia kurulamaz.

**Sonradan eklenen bilgi (23 Aralık):** [Altın denetiminde](../reports/olcumler/2026-12-23-1.2-altin-kontrolu/README.md) basit kural iki ölçütü de her hesapta karşıladı. B3c'nin kalite sonucu ise altınların kalitesine göre değişti. 3 ve 4 numaralı kararlar bunu etkiler, istersen önce onları ver.

**6. aşamadan sonra (23 Aralık):** Önerim A'dan D'ye döndü. Kuralın türü etiketten bilmesi gerekmiyor: istekten tahmin eden sürüm val'deki bütün sorularda aynı kararı verdi. B3c'nin rastgeleye göre kazancının çoğu da görev türünü bilmekten geliyor. [Rapor](../reports/olcumler/2026-12-23-1.4-temel-cizgiler/README.md) Planda RQ1 "en iyi yönlendirici" için yazılı ve val'de en iyisi basit kural, yani D plana da uyuyor.

Notun: …

## 2. Test bölümündeki altınları kim denetlesin?

Train ve val'deki 392 sayısal altının 55'i yanlıştı. Sınıflandırma altınlarının %36'sı, ajan altınlarının %26'sı da yanlış ya da tek cevap değil. Test bölümündeki 264 sayısal, 196 sınıflandırma ve 132 ajan sorusu aynı hattan geldi ve hiç denetlenmedi. Denetlenmeden dondurulursa test sonucu da aynı hatayı taşır. Denetim için test bölümünün açılması gerekiyor, bu yüzden senin iznin olmadan yapmıyorum.

- [ ] **A (önerim).** Yönlendirici geliştirmeyen ayrı bir oturum, altınları ve model yanıtlarını görmeden bu 592 soruyu cevaplasın. Farklı çıkan altınlara sen ya da D1/D2 baksın.
- [ ] **B.** Denetimi yalnızca insanlar yapsın.
- [ ] **C.** Denetim yapılmasın, risk raporda yazılsın.

Notun: …

## 3. Kusurlu altınlar ve katı puanlayıcı nasıl düzeltilsin?

Resmî puanlayıcı doğru bilgiyi veren çıkarım yanıtlarının %11'ini reddediyor. Belirsiz sorularda da savunulabilir birkaç cevaptan yalnızca birini kabul ediyor. 3. aşamanın kalite ve AUROC sonuçları buna bağlı. `PREREG.md` çıkarım eşiğini adıyla yazdığı için değişiklik ön kayda not düşmeyi gerektirir, onu da senin onayınla yaparım.

- [ ] **A (önerim).** Yeni puanlayıcı ve veri sürümü: çıkarımda içerik kuralı, ajanda serbest metin ve sıra aranmaması, belirsiz sorularda birden çok kabul edilen cevap. Koşulu: kitteki ([22](22-altin-kontrol-kiti.md)) sınıflandırma ve ajan sorularında D1 ve D2 benim kararımla en fazla %10 oranında çelişsin. Çelişki, seçtikleri etiketin kabul listemde olmaması ya da kabul ettiğim bir ajan adımına `hatali` demeleridir. Oran daha yüksek çıkarsa listeyi önce onların cevaplarıyla düzeltirim.
- [ ] **B.** Belirsiz ve yanlış sorular çıkarılsın. Train ve val'de 1.358 soru 1.151'e iner, test de benzer oranda küçülür. Daha basit, ama geriye daha kolay sorular kalır.
- [ ] **C.** Hiçbir şey değişmesin, gürültü raporda yazılsın. Bu hâliyle kalite iddiası kurulamaz.

Notun: …

## 4. Soru seti yalnızca sayısal sorularda ayrıştırıyor, ne yapalım?

Altınlar temizlenince çıkarım, sınıflandırma ve ajan sorularında küçük model büyük kadar başarılı. Zorluk temelli yönlendirmenin kazandırabileceği tek yer sayısal sorular kalıyor. Bu veriyle öğrenen yönlendiricinin basit kuraldan üstünlüğünü göstermek neredeyse imkânsız.

- [ ] **A (önerim).** Önce küçük bir deneme: bu üç paket için 40'ar yeni zor soru üret, küçük ve büyük modeli koş (720 çağrı, bir günlük kotanın %10'undan az). Küçük model en az bir pakette büyükten 10 puan ya da daha fazla geride kalırsa soru seti test dondurulmadan genişletilsin. Kalmazsa B.
- [ ] **B.** Soru seti aynı kalsın. RQ1'in sonucu "kazancın tamamı görev türünü bilmekten geliyor" olsun. Beklenenin tersi ama yayımlanabilir bir bulgu.
- [ ] **C.** RQ1 yalnızca sayısal sorulara daraltılsın.

`AUROC ≥ 0,80` hedefini, soruya hiç bakmadan yalnızca görev türünü bilen bir puan da geçiyor (0,89). Hedefi değiştirmiyorum, ama ana tabloda bu taban değeri de yanında vereceğim.

Notun: …

## 5. Kendi dosyası olan kararlar

| Dosya | Karar | Neyi bekletiyor |
| :--- | :--- | :--- |
| [16](16-test-boyutu-karari.md) ve [19](19-test-boyutu-karsilastirma-karari.md) | Test boyutu ve hangi farktan hesaplanacağı. [Simülasyona](../reports/olcumler/2026-12-23-1.1-test-tasarimi/README.md) göre mevcut test yeterli, 19'daki önerim B'ye döndü | Test bölümünün dondurulması |
| [17](17-comparison-yargic-kararlari.md) | `comparison` yargıcı: κ ölçütü, sağlayıcı, bütçe | `comparison` puanları (trafik ağırlığının %22'si) |
| [18](18-comparison-kalibrasyon-gonderimi.md) | D1 ve D2'ye kalibrasyon sayfalarının gönderilmesi | Yargıcın kalibrasyonu |
| [22](22-altin-kontrol-kiti.md) | Altın kontrol kitinin D1 ve D2'ye gönderilmesi | 3. karar ve Faz 1.2'nin insan doğrulaması |
| [13](13-classification-altin-adaylari.md) | 46 sınıflandırma sorusunun altını | Şimdilik doldurma, 3. karara bağlı |
| [12](12-hf-trainval-yayini.md) | Veri setinin Hugging Face'te yayımlanması | Paket yeni altınlarla yeniden hazırlanana kadar bekle |
| [20](20-sayisal-altin-kararlari.md) | 13 sayısal karar; önerilerimi uyguladım | Yalnızca farklı bir seçenek istiyorsan bildir |
