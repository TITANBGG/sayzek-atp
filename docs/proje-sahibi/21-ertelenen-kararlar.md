# 21 — Ertelediğim önemli kararlar

> **Karar (28 Aralık 2026).** Proje sahibi, açık kararlarda Claude'un önerilerinin topluca uygulanmasını onayladı ("Evet, devam et"). Kutular bu onaya göre Claude tarafından işaretlendi: 1D, 2A, 3A, 4B, 6A, 7A, 8A, 9A, 10A, 11A, 13A, 14A. 4. kararda takvimden sonraki güncel öneri (B) geçerli. Onay, testin dondurulmasını ve ücretli yargıcı (17) kapsamıyor. Ön kayıt notları: `PREREG.md` §8.

**23 Aralık 2026.** Sormadan devam etmemi istediğin için, önemli ama acil olmayan kararları burada biriktiriyorum. Hiçbiri şu anki işi durdurmuyor. Uygun olduğunda kutuları işaretle ve bana "21 numaralı dosyayı doldurdum" de.

Bu kararların hepsi **test bölümü koşulmadan önce** verilmeli. 12. karar 24 Aralık'ta A olarak uygulandı. 13. karar 25 Aralık'ta eklendi.

## 1. RQ1'in ana yönlendiricisi hangisi olacak?

Altınlar düzeltilince yönlendiricinin (B3c) "kalite kaybı en fazla 3 puan" iddiası val'de tutmadı: fark −0,10 puan, ama aralık [−5,12; 5,68]. Sayısal soruları büyük, kalanını küçük modele gönderen basit kural iki ölçütü de karşıladı: −1,14 [−4,73; 2,17] ve %63,8 daha ucuz. [Rapor](../reports/olcumler/2026-12-23-1.4-yeniden-hesap/README.md)

- [ ] **A.** B3c ana yönlendirici kalsın, basit kural da aynı tabloda taban çizgisi olarak yayımlansın.
- [ ] **B.** Ana iddia basit kurala geçsin. Ağ geçidinin görev türünü istekten tahmin etmesi gerekir.
- [ ] **C.** Önce yönlendirici geliştirilsin, ana iddia sonra seçilsin. Val'e bir kez daha bakmak gerekir.
- [x] **D (önerim).** İkisi sırayla sınansın: önce basit kural, o tutarsa B3c. Sıra, test açılmadan `PREREG.md`'ye yazılır. İkinci sınama yalnızca ilki geçerse yapıldığı için yanlış iddia riski artmaz. Politikalar gerçekte B1 ile aynı düzeydeyse ve altınlar bugünkü gibi kalırsa, testte kuralın geçme olasılığı %79–96, B3c'nin %72–79 ([rapor](../reports/olcumler/2026-12-23-1.1-test-tasarimi/README.md)). Bedeli: kural tutmazsa B3c için de kesin bir iddia kurulamaz.

**Sonradan eklenen bilgi (23 Aralık):** [Altın denetiminde](../reports/olcumler/2026-12-23-1.2-altin-kontrolu/README.md) basit kural iki ölçütü de her hesapta karşıladı. B3c'nin kalite sonucu ise altınların kalitesine göre değişti. 3 ve 4 numaralı kararlar bunu etkiler, istersen önce onları ver.

**6. aşamadan sonra (23 Aralık):** Önerim A'dan D'ye döndü. Kuralın türü etiketten bilmesi gerekmiyor: istekten tahmin eden sürüm val'deki bütün sorularda aynı kararı verdi. B3c'nin rastgeleye göre kazancının çoğu da görev türünü bilmekten geliyor. [Rapor](../reports/olcumler/2026-12-23-1.4-temel-cizgiler/README.md) Planda RQ1 "en iyi yönlendirici" için yazılı ve val'de en iyisi basit kural, yani D plana da uyuyor.

**4. aşamadan sonra (23 Aralık):** Önerim yine D. 12. kararda A'yı seçersen basit kural sayısal soruları büyük model yerine düşünen küçük modele gönderir, B3c de yeni etiketlerle yeniden eğitilir.

**Yeni katmanlardan sonra (25 Aralık):** Önerim yine D, ama iki sayı değişti. Basit kural iki ölçütü de karşılıyor ve her soruyu düşünen küçük modele göndermekten %37 ucuz. B3c ise ondan 2,3 kat pahalı ve puanı 1,05 düşük, yani bu hâliyle işe yaramıyor. Testte geçme olasılıkları, politikalar B1 ile eşitse, kuralda %68, B3c'de %75 ([rapor](../reports/olcumler/2026-12-24-1.4-orta-katman/README.md)). Gerçek fark train ve val'deki kadarsa kuralınki %90 dolayında.

Notun: …

## 2. Test bölümündeki altınları kim denetlesin?

Train ve val'deki 392 sayısal altının 55'i yanlıştı. Sınıflandırma altınlarının %36'sı, ajan altınlarının %26'sı, karşılaştırma altınlarının %10'u da yanlış ya da tek cevap değil. Test bölümündeki 264 sayısal, 196 sınıflandırma, 132 ajan ve 260 karşılaştırma sorusu aynı hattan geldi ve hiç denetlenmedi. Denetlenmeden dondurulursa test sonucu da aynı hatayı taşır. Denetim için test bölümünün açılması gerekiyor, bu yüzden senin iznin olmadan yapmıyorum.

- [x] **A (önerim).** Yönlendirici geliştirmeyen ayrı bir oturum, altınları ve model yanıtlarını görmeden bu 852 soruyu cevaplasın, karşılaştırmada puanlama maddelerini de okusun. Farklı çıkan altınlara sen ya da D1/D2 baksın.
- [ ] **B.** Denetimi yalnızca insanlar yapsın.
- [ ] **C.** Denetim yapılmasın, risk raporda yazılsın.

Notun: …

## 3. Kusurlu altınlar ve katı puanlayıcı nasıl düzeltilsin?

Resmî puanlayıcı doğru bilgiyi veren çıkarım yanıtlarının %11'ini reddediyor. Belirsiz sorularda da savunulabilir birkaç cevaptan yalnızca birini kabul ediyor. 3. aşamanın kalite ve AUROC sonuçları buna bağlı. `PREREG.md` çıkarım eşiğini adıyla yazdığı için değişiklik ön kayda not düşmeyi gerektirir, onu da senin onayınla yaparım.

- [x] **A (önerim).** Yeni puanlayıcı ve veri sürümü: çıkarımda içerik kuralı, ajanda serbest metin ve sıra aranmaması, belirsiz sorularda birden çok kabul edilen cevap. Koşulu: kitteki ([22](22-altin-kontrol-kiti.md)) sınıflandırma ve ajan sorularında D1 ve D2 benim kararımla en fazla %10 oranında çelişsin. Çelişki, seçtikleri etiketin kabul listemde olmaması ya da kabul ettiğim bir ajan adımına `hatali` demeleridir. Oran, ikisinin bu iki sekmedeki cevapları birlikte sayılarak hesaplanır. Daha yüksek çıkarsa listeyi önce onların cevaplarıyla düzeltirim.
- [ ] **B.** Belirsiz ve yanlış sorular çıkarılsın. Train ve val'de 1.358 soru 1.151'e iner, test de benzer oranda küçülür. Daha basit, ama geriye daha kolay sorular kalır.
- [ ] **C.** Hiçbir şey değişmesin, gürültü raporda yazılsın. Bu hâliyle kalite iddiası kurulamaz.

**24 Aralık:** Yanlış sayılan 50 eğitim yanıtını okudum. Ağırlıklandırınca yaklaşık üçte biri model hatası değil, puanlayıcı ya da soru kusuru ([rapor](../reports/olcumler/2026-12-24-3.2-hata-taksonomisi/README.md)). Önerim değişmedi.

Notun: …

## 4. Soru seti yalnızca sayısal sorularda ayrıştırıyor, ne yapalım?

Altınlar temizlenince çıkarım, sınıflandırma ve ajan sorularında küçük model büyük kadar başarılı. Zorluk temelli yönlendirmenin kazandırabileceği tek yer sayısal sorular kalıyor. Bu veriyle öğrenen yönlendiricinin basit kuraldan üstünlüğünü göstermek neredeyse imkânsız.

- [ ] **A (önerim).** Önce küçük bir deneme: bu üç paket için 40'ar yeni zor soru üret, küçük ve büyük modeli koş (720 çağrı, bir günlük kotanın %10'undan az). Küçük model en az bir pakette büyükten 10 puan ya da daha fazla geride kalırsa soru seti test dondurulmadan genişletilsin. Kalmazsa B.
- [x] **B.** Soru seti aynı kalsın. RQ1'in sonucu "kazancın tamamı görev türünü bilmekten geliyor" olsun. Beklenenin tersi ama yayımlanabilir bir bulgu.
- [ ] **C.** RQ1 yalnızca sayısal sorulara daraltılsın.

`AUROC ≥ 0,80` hedefini, soruya hiç bakmadan yalnızca görev türünü bilen bir puan da geçiyor (0,89). Hedefi değiştirmiyorum, ama ana tabloda bu taban değeri de yanında vereceğim.

**4. aşamadan sonra (23 Aralık):** Sayısal sorulardaki fark da modelden değil, düşünmekten geliyormuş. Küçük model düşününce 95,5 puan alıyor, büyük model 93,3 ([rapor](../reports/olcumler/2026-12-23-1.3-dusunme-kipi/README.md)). Yani soru seti iki modeli hiçbir pakette ayırmıyor. A'daki denemede büyük model, düşünen küçük modelle karşılaştırılmalı ve 10 puanlık koşul bu fark için aranmalı. Deneme böylece 720 yerine 1.080 çağrı olur.

**Yeni katmanlardan sonra (25 Aralık):** Val'de büyük modelin gerçekten gerektiği soru 239'da 7. A önerim güçlendi: soru seti böyle kalırsa RQ1 fiilen "küçük model ne zaman düşünmeli?" sorusuna iner ([rapor](../reports/olcumler/2026-12-24-1.4-orta-katman/README.md)).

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

## 6. Önbellek "aynı istek" kararını neye göre versin?

Bugünkü plan, iki mesajın ekleri farklıysa (morfoloji imzası) isabeti reddediyor. [Ölçüme](../reports/olcumler/2026-12-23-2.4-onbellek-parafraz/README.md) göre imza, aynı isteğin başka sözcüklerle yazılmış hâllerinin yarısını reddediyor ve %60 hedefi tutmuyor. Embedding eşiği hiç ayıramıyor. Adayı kısa bir `qwen3.8-flash-next` çağrısıyla doğrulamak ise 394 tuzağın 1'ini geçirdi, parafrazların %86'sını yakaladı. Bedeli yaklaşık 1 saniye ve küçük modelin bir yanıtı kadar ücret.

- [x] **A (önerim).** [ADR-011](../adr/0011-cache-verifier.md)'i kabul et. Kararı doğrulayıcı verir, imza zorunlu olmaktan çıkar. RQ2 deneyinde imza, embedding eşiği ve doğrulayıcı ayrı kollar olarak karşılaştırılır, yani hipotez yine sınanır.
- [ ] **B.** İmza zorunlu kalsın. %60 parafraz isabeti hedefi büyük olasılıkla tutmaz.
- [ ] **C.** Önce planda yazan çok dilli NLI modelini Kaggle'da dene, sonra karar ver.

31 Aralık'a kadar yeter.

Notun: …

## 7. RQ2 testinde kaç tuzak olsun?

**D1 ve D2 yazmaya başlamadan önce karar ver.** Planlanan 200 tuzakta %2'lik üst sınır yalnızca sıfır hatayla geçiliyor. Yöntem gerçekte tuzakların %0,5'inde yanılıyorsa testi geçme olasılığı %37. Tuzak sayısı ön kayıtta yazmıyor, yani `PREREG.md` değişmez.

- [x] **A (önerim).** 390 tuzak, geçme olasılığı %87. Kılavuzun %30 kuralıyla D1 ve D2 kişi başına 60 çift yazar (30 yerine, yaklaşık 2–3 saat).
- [ ] **B.** 460 tuzak, %92. Kişi başına 70 çift.
- [ ] **C.** 200'de kal. Kişi başına 30 çift.

A'da toplam yazılacak tuzak artmıyor. Kılavuz 500 tuzağın yarısını geliştirmeye ayırıyordu. Denetlenmiş 394 tuzaklık geliştirme havuzu artık var, bu yüzden yazılacakların çoğu teste gidebilir.

Notun: …

## 8. Sınır durumdaki çiftler nasıl etiketlensin?

**Bu da D1 ve D2 yazmaya başlamadan önce.** Kılavuzda bunlar için kural yok. Havuzu kurarken 494 tuzağın 89'u bu yüzden elendi. Örnekler:

- "Hattımı başka bir operatöre taşıyabilir miyim?" / "… taşıyamaz mıyım?"
- "Bu ayın maaş bordromu hazırlayıp bana gönderebilir misin?" / "… gönderecek misin?"
- "Bu dairenin aylık kirası ne kadar?" / "… ne kadar olabilir?"

Kural olmazsa iki etiketleyici böyle çiftlerde ayrışır, `κ ≥ 0,80` hedefi zorlaşır.

- [x] **A (önerim).** Tek soru sorulsun: birinci mesaja verilen yanıt, tek kelimesi değişmeden ikinciye de gönderilebilir mi? Evetse çift "aynı", hayırsa "tuzak". Emin olunamıyorsa çift kullanılmaz, sayısı raporda yazılır.
- [ ] **B.** Emin olunamayan çift tuzak sayılsın. Daha katı, ama doğru bir isabeti hata gibi sayabilir.
- [ ] **C.** Kural yazılmasın.

A ya da B'yi seçersen kılavuza ben eklerim.

Notun: …

## 9. RQ3 deneyi kayıtlı hâliyle mi koşulsun?

RQ3, önbellek ile yönlendiricinin birlikte kazancını ölçecek (9–12 Ocak). [Prova](../reports/olcumler/2026-12-23-3.1-rq3-provasi/README.md) kayıtlı tasarımın hipotezin açıklamasını sınayamadığını gösterdi: sonuç "etki var" çıkar ama bu yalnızca aritmetikten gelir. Değişiklik `PREREG.md` §7'yi etkiliyor, deneyden önce yazılması gerekiyor.

- [x] **A (önerim).** Altı değişikliğin hepsi: ana ölçü oransal kazanç, kolay soruların daha popüler olduğu durum da denensin, tek akış yerine saklanan yanıtlarla 200 akış, cascade kapalı ana düzen, önbelleğin masrafı maliyete dahil, 150 eğitim sorusuna parafraz yazılsın. Ek maliyeti, parafrazlanan sorular için yaklaşık 1.350 model çağrısı, yani bir günlük kotadan az. Parafrazları yazıp kör denetlemem yarım saatten kısa sürer.
- [ ] **B.** Yalnızca ek veri istemeyen beşi. Akıştaki isteklerin %28–44'ünde doğruluk ölçülemez.
- [ ] **C.** Kayıtlı tasarım aynen koşulsun, sınırları raporda yazılsın.

Kabul edersen `PREREG.md`'ye tarihli bir not olarak ben eklerim. 8 Ocak'a kadar yeter.

Notun: …

## 10. Karşılaştırma maddeleri nasıl düzeltilsin?

**Yargıç asıl puanlamaya başlamadan önce karar ver.** [Denetime](../reports/olcumler/2026-12-23-1.2-altin-kontrolu/karsilastirma.md) göre doğru ve kısa bir cevap karşılaştırma sorularının %27'sinde geçme sınırının altında kalıyor, çünkü maddeler sorulmayan ayrıntıya puan veriyor. Paket, trafik ağırlığının %22'si.

- [x] **A (önerim).** Yalnızca sorunun istediği maddeler sayılsın, 60 soruda [yazdığım yeni metinler](../reports/olcumler/2026-12-23-1.2-altin-kontrolu/karsilastirma_oneriler_claude.csv) kullanılsın, 18 altın düzeltilsin. Kit ([22](22-altin-kontrol-kiti.md)) dönünce, D1 ile D2'nin ikisinin de itiraz ettiği maddeleri ayrıca düzeltirim.
- [ ] **B.** Yalnızca sorunun istediği maddeler sayılsın, metni değişmesi gereken 60 soru çıkarılsın. Train ve val'de 392 yerine 332 soru kalır, benim yazdığım hiçbir metin kullanılmaz.
- [ ] **C.** Hiçbir şey değişmesin. Kısa yazan model haksız yere puan kaybeder, bu paketin sonucu yorumlanamaz.

D1 ve D2'nin kalibrasyon sayfaları ([18](18-comparison-kalibrasyon-gonderimi.md)) üç seçenekte de aynı kalır. `PREREG.md` madde ağırlığından söz etmiyor, yalnızca 80 sınırını yazıyor. A ya da B'yi seçersen ağırlığı tarihli bir not olarak ben eklerim.

Notun: …

## 11. GPU-saniye görünümü raporda nasıl verilsin?

`PREREG.md` §1, maliyet düşüşünün Kaggle'da ölçülen GPU-saniye ile de raporlanmasını yazıyor. Büyük model Kaggle'a sığmıyor, EVREN onu 8 GPU'da sunuyor. [Ölçüm yapmadan ne söylenebileceğini](../reports/olcumler/2026-12-23-1.6-gpu-gorunumu/README.md) hesapladım. Tek istekte düşüş B3c'de %79, basit kuralda %74, cascade'de %87. Yoğun yükte ise yalnızca bir eşik verilebiliyor: büyük modelin token başına GPU süresi küçüğünkinin 1,4 katını (en elverişsiz varsayımla 2,6 katını) aşarsa üçü de %40'ı geçer.

- [x] **A (önerim).** Raporda bu iki sonuç verilsin, Kaggle ölçümü yapılmasın. `PREREG.md`'ye test açılmadan tarihli bir not eklerim.
- [ ] **B.** A'ya ek olarak Kaggle'a sığan birkaç küçük model ölçülsün. Sayılar bizim modellerimize ait olmaz. Hazırlığı benden, çalıştırması senden.
- [ ] **C.** Bu görünüm rapordan çıksın, ön kayıttan sapma olarak yazılsın.

Notun: …

## 12. Orta katman hangi model olsun?

[4. aşama](../reports/olcumler/2026-12-23-1.3-dusunme-kipi/README.md) büyük modelin üstünlüğünün düşünme kipinden geldiğini gösterdi. Küçük model düşününce büyük modelin %95 güvenle en çok 1 puan gerisinde kalıyor, ücreti onun %8'i. Bugünkü katmanlarda yalnızca büyük model düşünüyor (`PREREG.md` §2, K4). Testi böyle koşarsak yönlendirici B1'i geçse bile "neden her soruyu düşünen küçük modele sormuyorsunuz?" sorusuna cevabımız olmaz: val'de bu seçenek hem B3c'den hem basit kuraldan daha ucuz ve puanı onlardan düşük değil.

- [x] **A (önerim).** Orta katman `qwen3.8-flash-next` yerine düşünen `gemma-4-31b` olsun. Yönlendirici böylece "ne zaman düşünmeli?" sorusunu çözer. Val'de basit kural aynı 89,23 puanı B1 maliyetinin %36'sı yerine %5'iyle alıyor. Ortanca yanıt süresi 2 saniye, her soruda düşünülürse 15 saniye. Gereken yanıtların hepsi toplandı. Etiketleri, yönlendiricileri ve cascade'i yeniden hesaplarım, `PREREG.md` §2'ye test açılmadan tarihli bir not eklerim. Sana ve D1/D2'ye ek iş çıkmaz. RQ4 pilotu bugünkü modellerle kalır.
- [ ] **B.** Katmanlar aynı kalsın, teste iki satır eklensin: "hep küçük, düşünerek" ve kipi de seçen basit kural. Raporun sonucu büyük olasılıkla "yönlendirici B1'i geçiyor, ama küçük modeli düşündürmek daha ucuz" olur.
- [ ] **C.** Hiçbir şey değişmesin, bu ölçüm raporda sınırlılık olarak yazılsın. En güçlü rakibi ana tabloya koymamış oluruz.

RQ1'in ölçütleri (en çok 3 puan kayıp, en az %40 ucuz) üç seçenekte de aynı kalır. **24 Aralık: A uygulanıyor.** Seçeneği sen adıyla işaretlemedin. Kararı sorduğum mesaja "sormadan devam et diyorum, sen yine de soruyorsun" diye yanıt verdiğin için kendi önerimle ilerledim. Vazgeçersen test dondurulana kadar (10 Şubat) "12. karar B" ya da "12. karar C" yazman yeterli; eski katmanların tabloları ve ayarları duruyor.

10 Ocak'a kadar karar verirsen yargıç asıl puanlamaya başlamadan her şey hazır olur. Zaman kaybetmemek için A'da gereken yanıtları ücretsiz kotadan topladım, 24 Aralık'ta bitti. Kod, ayarlar ve tablo planı da hazır ([kurallar](../superpowers/specs/2026-12-23-middle-tier-design.md)). B'yi seçersen aynı yanıtlar tekrar oynaklığını ölçmeye yarar.

Notun: …

## 13. Testte soru başına bir yanıt mı, üç yanıtın ortalaması mı puanlansın?

Testte her soru üç kez sorulacak, ama tablolar yalnızca ilk yanıtı puanlıyor. Test tasarımının kuralı, üç yanıtın ortalaması gücü en az 5 puan artırırsa bunu önermekti. Önceki katmanlarda artış 3,5–4,4 puandı. Yeni katmanlarda sınırı geçti ([rapor, bölüm 4](../reports/olcumler/2026-12-24-1.4-orta-katman/README.md)):

| Politika B1 ile eşitse testte geçme olasılığı | İlk yanıt | Üç yanıtın ortalaması |
| :--- | ---: | ---: |
| Basit görev türü kuralı | %68 | %76 |
| B3c | %75 | %83 |

- [x] **A (önerim).** Üç yanıtın ortalaması puanlansın, ilk yanıtın sonucu da yanında verilsin. Ek model çağrısı yok. Yanlış geçme riski aynı kalıyor (%3 dolayında). Tablo kodu hazır ve val'de denendi: ölçütü geçen politikalar değişmedi ([rapor](../reports/olcumler/2026-12-25-1.4-uc-yanit/README.md)). `PREREG.md`'ye test açılmadan tarihli bir not eklerim.
- [ ] **B.** İlk yanıt kalsın. Ön kayıt değişmez, ama testin sonuçsuz kalma olasılığı daha yüksek.

3 Ocak'a kadar karar verirsen test dondurulmadan yetişir. Karar gelmezse kayıtlı kural (B) geçerli kalır.

Notun: …

## 14. Gecikme nasıl ölçülsün?

Plan, 5–10 eşzamanlı istekle vLLM üzerinde ölçüm istiyor. Eldeki sunucularla yapılamıyor: büyük model Kaggle'a sığmıyor, EVREN en çok iki eşzamanlı istek kabul ediyor. Kayıtlı yanıtlardan hesaplanan sürelerde ölçüt tutuyor ([rapor](../reports/olcumler/2026-12-25-3.3-kayitli-gecikme/README.md)), ama katmanların yanıtları farklı günlerde toplandı.

- [x] **A (önerim).** Ağ geçidi üzerinden, görev türü kuralı ile büyük model aynı gün sırayla ölçülsün: 1 ve 2 eşzamanlı istek, 20 soru, 5 tekrar, 410 çağrı. Gün farkı ortadan kalkar. 5–10 eşzamanlı yük raporda "ölçülemedi" diye yazılır. Senden iş gerekmez.
- [ ] **B.** Yalnızca kayıtlı süreler verilsin.
- [ ] **C.** Kaggle'a sığan başka modellerle 5–10 eşzamanlı ölçüm. Sayılar bizim modellerimize ait olmaz. Hazırlığı benden, çalıştırması senden.

9 Ocak'a kadar yeter.

Notun: …

## 15. Yeni modellerle maliyet hedefi (%40) değişsin mi?

EVREN'in yeni modelleriyle büyük ve küçük modelin fiyatı birbirine yaklaştı. Görev türü kuralı B1'den val'de %42–44, train'de %40 dolayında ucuz, yani hedefin tam sınırında ([rapor](../reports/olcumler/2026-12-28-1.4-yeni-modeller/README.md)). Ön kayıt, oracle'ın kazancı hedefin altında kaldığı için (val'de %23) hedefi test açılmadan bir kez düşürmene izin veriyor. "Hangi orana" düşeceği ise ön kayıtta yazmıyor.

- [ ] **A (önerim).** %40 kalsın. Sonucu gördükten sonra düşürülen bir hedef zayıf görünür. Hedef testte tutmazsa "bu fiyatlarla gösterilemedi" diye yazarız, bu da geçerli bir bulgudur.
- [ ] **B.** Hedef düşsün. Oranı sen belirlersin, `PREREG.md`'ye tarihli not ve git etiketi gerekir.

Karar gelmezse A geçerli. Test dondurulmadan (4 Ocak) önce gerekir.

Notun: …

## 16. RQ3'e "önce yönlendir, sonra önbelleğe bak" kolu eklensin mi?

30 Aralık provasında önbellek, bugünkü fiyatlarla ve kayıtlı sırayla para kaybettirdi: küçük modelin yanıtları saklanmadığı için bakışların çoğu boşa gidiyor. Önce yönlendirici karar verirse yalnızca büyük modele gidecek istekler bakar, masraf dörtte birine iner ve önbellek kazandırır ([rapor](../reports/olcumler/2026-12-30-3.1-rq3-yeni-modeller/README.md)).

- [ ] **A (önerim).** Kayıtlı sıra ana sonuç olarak kalsın, yeni sıra "keşifsel" etiketiyle ayrı bir satır olsun. Ek model çağrısı yok, `PREREG.md` değişmez, ağ geçidinin kodu da değişmez.
- [ ] **B.** Ana düzen yeni sıra olsun. `PREREG.md` §7'ye tarihli not gerekir. Sonucu gördükten sonra değiştirilen bir düzen zayıf görünür.
- [ ] **C.** Yalnızca kayıtlı sıra verilsin.

Karar gelmezse A geçerli. 8 Ocak'a kadar yeter.

Notun: …
