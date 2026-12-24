# Faz 1.3 — Büyük modelin farkı modelden mi, düşünme kipinden mi geliyor?

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` train ve val bölümlerinin puanlanabilir 1.358 sorusu. Test bölümü açılmadı. Kollar, farklar ve okuma kuralları yanıtlar toplanmadan [protokolde](../../../superpowers/specs/2026-12-23-thinking-modes-design.md) sabitlendi.

**Fark düşünme kipinden geliyor.** Küçük model (`gemma-4-31b`) düşünerek yanıt verince büyük modelden (`glm-5.3`) 0,87 puan iyi [−1,04; 2,70], yani %95 güvenle en çok 1 puan geride. İstek başına ücreti büyük modelinkinin %8'i. Büyük model düşünmeden yanıt verince 65,0 puana iniyor ve altı kolun sonuncusu oluyor.

**RQ1'in iki ölçütü yönlendirici olmadan da karşılanıyor.** Val'de her soruyu düşünen küçük modele göndermek B1'den 1,31 puan iyi [−2,54; 5,48] ve %92 ucuz. Bugünkü yönlendiricilerin hiçbiri hem bundan ucuz hem de bunun kadar iyi değil.

**Yönlendirmenin kazandırabileceği yer, ne zaman düşünüleceğini seçmek.** Görev türü kuralı kipi de seçtiğinde yalnızca sayısal sorular düşünerek yanıtlanıyor. Puan 89,23'te kalıyor, yanıt maliyeti B1'in %36'sından %5'ine iniyor.

**Önerim: orta katman, düşünen küçük model olsun.** Protokol, bu sonuç çıkarsa sana yazılı bir öneri sunulmasını istiyordu. Seçenekler [21 numaralı dosyada, 12. kararda](../../../proje-sahibi/21-ertelenen-kararlar.md).

## 1. Neden sorduk?

Bugüne kadarki bütün karşılaştırmalarda küçük ve orta model düşünmeden, büyük model düşünerek yanıt verdi (`PREREG.md` §2, Karar K4). İki şey birlikte değiştiği için büyük modelin üstünlüğünün nereden geldiği bilinmiyordu. Bu ölçümde üç modelin de öteki kipi toplandı. İstemler, araçlar, sıcaklık ve tohum aynı kaldı.

## 2. Altı kol

| Model | Düşünme | Puan | Çıkarım / sayısal / sınıflandırma / ajan | CR / 1.000 istek | Çıktı token | Süre, ortanca / P95 (sn) | Boş ya da kesilen |
| :--- | :--- | ---: | :--- | ---: | ---: | :--- | ---: |
| Küçük | kapalı (bugünkü) | 78,79 | 94,5 / 59,4 / 81,0 / 75,2 | 0,114 | 13 | 0,8 / 5,4 | %0,0 |
| **Küçük** | **açık** | **88,44** | 94,7 / 95,5 / 79,7 / 71,9 | **0,672** | 442 | 15,8 / 72,6 | %0,8 |
| Orta | kapalı (bugünkü) | 74,05 | 93,5 / 39,7 / 78,5 / 87,4 | 0,203 | 18 | 1,0 / 13,0 | %0,0 |
| Orta | açık | 88,65 | 94,7 / 89,0 / 79,7 / 86,2 | 0,969 | 430 | 4,3 / 51,7 | %2,7 |
| Büyük | kapalı | 65,02 | 90,9 / 27,5 / 56,4 / 88,3 | 1,887 | 18 | 1,2 / 8,1 | %0,3 |
| **Büyük** | **açık (bugünkü, B1)** | **87,57** | 91,9 / 93,3 / 79,3 / 77,7 | **8,776** | 431 | 9,6 / 140,2 | %2,9 |

Train ve val birlikte. Puan, dört paketin trafik ağırlıklı ortalaması. Süreye paylaşımlı sunucudaki bekleme de giriyor.

- **Düşünürken üç model birbirine yakın:** 87,6 ile 88,7 arasında. Düşünmeden en iyisi küçük model.
- **Bedeli süre.** Düşünen küçük modelin ortanca süresi 0,8 saniyeden 15,8 saniyeye çıkıyor ve büyük modelinkinden (9,6 saniye) uzun. Düşünen orta model 4,3 saniyeyle daha hızlı, ücreti küçüğünkinin 1,4 katı.

## 3. Farklar

| Fark | Train ve val, 1.358 soru | Val, 239 | Train, 1.119 |
| :--- | :--- | :--- | :--- |
| **Küçük açık − büyük açık** (birincil) | **+0,87 [−1,04; 2,70]** | +0,75 [−2,78; 4,22] | +0,90 [−1,25; 2,96] |
| Küçükte düşünmenin etkisi | +9,66 [6,51; 12,94] | +11,43 [3,64; 19,39] | +9,27 [5,91; 12,78] |
| Ortada düşünmenin etkisi | +14,61 [10,72; 18,49] | +15,72 [6,85; 24,36] | +14,37 [10,15; 18,62] |
| Büyükte düşünmenin etkisi | +22,55 [17,87; 27,24] | +20,93 [11,09; 30,91] | +22,90 [17,66; 27,99] |
| Düşünme kapalıyken büyük − küçük | −13,76 [−17,10; −10,37] | −10,24 [−16,94; −3,89] | −14,52 [−18,28; −10,70] |
| Düşünme kapalıyken büyük − orta | −9,02 [−11,29; −6,73] | −5,92 [−11,94; 0,01] | −9,70 [−12,17; −7,29] |
| Düşünme açıkken büyük − orta | −1,08 [−2,57; 0,39] | −0,70 [−3,49; 2,22] | −1,17 [−2,86; 0,49] |

Köşeli parantez içindeki %95 güven aralığı. Okuma kuralı birincil farkın train ve val aralığına bakıyor: alt sınır −3'ün üstünde ve maliyet %60'ın altındaysa küçük model düşünerek yeterli sayılıyor.

**Paketlere göre** (train ve val, betimsel):

| Fark | Çıkarım | Sayısal | Sınıflandırma | Ajan |
| :--- | ---: | ---: | ---: | ---: |
| **Küçük açık − büyük açık** (birincil) | +2,8 | +2,1 | +0,5 | −5,8 |
| Küçükte düşünmenin etkisi | +0,2 | **+36,1** | −1,2 | −3,2 |
| Ortada düşünmenin etkisi | +1,1 | **+49,4** | +1,2 | −1,2 |
| Büyükte düşünmenin etkisi | +1,0 | **+65,8** | **+22,9** | −10,5 |
| Düşünme kapalıyken büyük − küçük | −3,6 | −31,8 | −24,5 | +13,1 |
| Düşünme kapalıyken büyük − orta | −2,7 | −12,1 | −22,1 | +0,9 |
| Düşünme açıkken büyük − orta | −2,8 | +4,3 | −0,5 | −8,5 |

- **Küçük modelde düşünmek yalnızca sayısal sorularda işe yarıyor.** Öteki üç pakette değişim −3,2 ile +0,2 puan arasında.
- **Ajan sorularında düşünmek büyük modele zarar veriyor.** Düşününce yanıtların %4,9'unda hiç araç çağırmıyor (kapalıyken %0,5), %17,3'ünde ilk adımı beklenenden farklı (kapalıyken %11,2). Birincil farkın tek eksi paketi de bu, ama aralığı geniş: −5,8 [−15,0; 3,6].
- **İki model neredeyse aynı soruları çözüyor.** 1.358 sorunun 1.113'ünü ikisi de, 61'ini yalnızca büyük, 71'ini yalnızca düşünen küçük model çözüyor. İkisi arasında seçim yapan bir yönlendiricinin kazanabileceği en çok bu 61 soru.

**Kesilen yanıtlar çıkarılınca sonuç değişmiyor:**

| Fark (train ve val) | Bütün yanıtlar | Kesilenler çıkarılınca | Kalan soru |
| :--- | :--- | :--- | ---: |
| **Küçük açık − büyük açık** (birincil) | +0,87 [−1,04; 2,70] | −0,67 [−2,53; 1,11] | 1.340 |
| Küçükte düşünmenin etkisi | +9,66 [6,51; 12,94] | +10,08 [6,81; 13,47] | 1.347 |
| Ortada düşünmenin etkisi | +14,61 [10,72; 18,49] | +16,43 [12,16; 20,73] | 1.322 |
| Büyükte düşünmenin etkisi | +22,55 [17,87; 27,24] | +24,72 [19,87; 29,57] | 1.345 |
| Düşünme kapalıyken büyük − küçük | −13,76 [−17,10; −10,37] | −13,72 [−17,07; −10,33] | 1.354 |
| Düşünme kapalıyken büyük − orta | −9,02 [−11,29; −6,73] | −9,06 [−11,34; −6,76] | 1.354 |
| Düşünme açıkken büyük − orta | −1,08 [−2,57; 0,39] | −1,24 [−2,38; −0,14] | 1.316 |

Büyük model 4.096 token sınırına daha sık takılıyor ve o yanıtlar 0 alıyor. Bunlar çıkarılınca birincil fark −0,67 oluyor, alt sınırı yine −3'ün üstünde. Birincil farkın işareti bu seçime bağlı, büyüklüğü iki durumda da 1 puanın altında. Ajan paketinde ise fark −5,8'den −9,6'ya açılıyor [−19,2; 0,0]. Büyük model yanıtını bitirdiğinde ajan sorularında daha iyi olabilir, aralık sıfıra dayanıyor.

## 4. Düşük puan biçimden mi, bilgi eksikliğinden mi?

| Model | Düşünme | Sayısal: resmî / üst sınır | Sınıflandırma: resmî / üst sınır |
| :--- | :--- | :--- | :--- |
| Küçük | kapalı | 59,4 / 59,4 | 81,0 / 81,0 |
| Küçük | açık | 95,5 / 95,5 | 79,7 / 79,7 |
| Orta | kapalı | 39,7 / 39,7 | 78,5 / 78,5 |
| Orta | açık | 89,0 / 89,0 | 79,7 / 79,7 |
| Büyük | kapalı | 27,5 / 27,8 | 56,4 / 58,8 |
| Büyük | açık | 93,3 / 93,4 | 79,3 / 79,3 |

Üst sınır, doğru cevap yanıtın herhangi bir yerinde geçiyorsa puan veriyor. Düşünmeyen kollarda da neredeyse hiç artmıyor. Yani bu yanıtlar yanlış biçimde yazılmış doğru cevaplar değil, gerçekten yanlış.

## 5. RQ1 tablosunda ne değişti?

Val, 239 soru, ilk yanıt; maliyet bu soruların toplamı. Ölçütler `PREREG.md` §1'den: farkın üst sınırı en çok 3 puan, maliyet en az %40 düşük.

| Politika | Puan | B1 − politika | Maliyet (CR) | B1'e göre düşüş | İki ölçüt |
| :--- | ---: | :--- | ---: | ---: | :--- |
| B1, hep büyük, düşünerek | 88,09 | — | 2,018 | — | — |
| **Hep küçük, düşünerek** (yeni) | **89,40** | **−1,31 [−5,48; 2,54]** | **0,171** | **%91,5** | karşılıyor |
| Hep orta, düşünerek (yeni) | 89,36 | −1,27 [−4,71; 2,25] | 0,230 | %88,6 | karşılıyor |
| **Görev türü kuralı, kipi de seçen** (yeni) | **89,23** | **−1,14 [−5,36; 2,65]** | **0,105** | **%94,8** | karşılıyor |
| Görev türü kuralı, tahminli | 89,23 | −1,14 [−4,73; 2,17] | 0,732 | %63,7 | karşılıyor |
| B3c, iki aşamalı (ana yönlendirici) | 88,19 | −0,10 [−5,12; 5,68] | 0,558 | %72,3 | kalite gösterilemedi |
| B4, cascade | 83,69 | 4,40 [−2,09; 10,44] | 0,385 | %80,9 | kalite gösterilemedi |
| B1, hep büyük, düşünmeden (yeni) | 67,73 | 20,37 [10,22; 30,58] | 0,470 | %76,7 | kalite tutmuyor |

![Fiyat ile kalite. Yatayda B1'in maliyetinin yüzdesi, dikeyde B1'e göre puan farkı ve %95 güven aralığı](../2026-12-23-1.4-temel-cizgiler/tablolar/quality_cost_price.svg)

- **Düşünen küçük modelden iyi bir yönlendirici yok.** B3c ona göre 1,21 puan geride [−6,58; 4,09] ve 3,3 kat pahalı. Tahminli kural 0,17 puan geride [−3,17; 2,64] ve 4,3 kat pahalı. Cascade (−5,71 [−10,40; −1,18]) ve kNN (−8,27 [−15,00; −2,01]) belirgin biçimde kötü.
- **Kipi de seçen kural, her soruda düşünmekten %39 ucuz** ve puanı aynı düzeyde: −0,17 [−2,27; 2,03]. Ortanca yanıt süresi 15 saniyeden 2 saniyeye iniyor. Bu satır görev türünü etiketten okuyor. Türü istekten tahmin eden sürüm val'de aynı ayrımı yapıyor, yalnızca 0,003 CR embedding ücreti ekler.
- **Kazanılabilecek pay hâlâ var.** Oracle, düşünen küçük modelin 6,09 puan üstünde [2,61; 10,27]. Ama oracle yanıtların doğru olup olmadığına bakarak seçiyor.
- **Kesilen yanıtlar çıkarılınca üç yeni seçenek de iki ölçütü karşılıyor:** hep küçük −1,76 [−5,92; 2,12], hep orta −2,11 [−4,95; 0,88], kip seçen kural −1,59 [−5,87; 2,20].

**B1'in iki kipi (`PREREG.md` §2, K4 notu).** Büyük modelin hem üstünlüğü hem pahalılığı düşünmekten geliyor. Düşünmeden 4,3 kat ucuz, ama 20 puan daha düşük. Maliyeti düşünmeyen B1'e göre ölçseydik B3c %19, tahminli kural %56 **pahalı** çıkardı; cascade %18, düşünen küçük model %64, kipi de seçen kural %78 ucuz kalırdı. Yani B3c'nin "%72 ucuz" sonucu yalnızca düşünen B1'e göre geçerli.

## 6. Ne yapmalı?

- **Katman tanımı** (12. karar). Orta katman düşünen küçük model olursa yönlendirici "ne zaman düşünmeli?" sorusunu çözer ve en güçlü basit seçenek, "hep orta" satırı olarak her tabloda görünür. Bugünkü orta model (`qwen3.8-flash-next`, düşünmeden) train'de hiçbir pakette seçilmiyor.
- **Zor soru denemesi** (4. karar). Yeni sorular modelleri ayırsın isteniyorsa karşılaştırma düşünen küçük modelle yapılmalı. Düşünmeyen küçük modeli geçmek için büyük modele gerek yok, düşünmek yetiyor.
- **Ajan pilotu** ([15](../../../proje-sahibi/15-t09-pilot.md)) bugünkü modellerle kalmalı. İlk adımda en ucuz iyi seçenek düşünmeyen orta model: 87,4 puan.

## 7. Nasıl ölçüldü?

- **Kollar.** Küçük ve orta model bu kez düşünerek (en çok 4.096 token), büyük model düşünmeden (en çok 256 token) yanıt verdi. Yeni kollarda soru başına bir, eskilerde üç yanıt var.
- **Toplama.** 4.074 yanıt 23 Aralık'ta 01.33 ile 17.38 arasında toplandı, eksik yok. Toplam 2,44 milyon ağırlıklı token gitti. Puanlar bütün yanıtlar gelince bir kez hesaplandı. Kesilen yanıtlarla ilgili ek, puanlara bakılmadan yazılıp GitHub'a gönderildi.
- **30 eski yanıt.** Büyük modelin düşünmeden verdiği 30 yanıt 6 Aralık duman koşusundan. Depo aynı isteğe ikinci kayıt kabul etmediği için tablolar ilk kaydı kullanıyor. İki kaydın 15'i aynı, 15'i farklı. Yeni kayıtlarla bu kolun puanı 65,02 yerine 65,10 oluyor, birincil fark değişmiyor.
- **Aynı sunucular.** Üç modelin sürümü ve sunucu imzası, 5–10 Aralık'ta toplanan eski yanıtlarınkiyle aynı.
- **Kayırma yok.** Soruları yazan model `deepseek-v4.1-flash`, karşılaştırılan modellerden biri değil.
- **Puanlama.** Resmî puanlayıcı ve düzeltilmiş altınlar (`numfix2`). Boş ve kesilen yanıtlar 0 alır.
- **Aralıklar.** 295 bağımsız bileşen 10.000 kez yeniden örneklendi.
- **Yeniden üretim.** `uv run python scripts/reproduce.py --out-dir runs/<yeni-klasör>` bu sayıları da üretir: [kollar](../2026-12-23-1.4-temel-cizgiler/tablolar/thinking_arms.csv), [farklar](../2026-12-23-1.4-temel-cizgiler/tablolar/thinking_contrasts.csv), [politikalar](../2026-12-23-1.4-temel-cizgiler/tablolar/policies.csv).

## 8. Sonradan toplanan yanıtlar (24 Aralık eki)

### Karşılaştırma paketi

Karşılaştırma paketinin 392 train ve val sorusunda öteki kipin yanıtları da tamamlandı. **Puanları henüz yok**, yargıcı bekliyorlar (dosya [17](../../../proje-sahibi/17-comparison-yargic-kararlari.md)). Yukarıdaki sonuçların hiçbiri bu yanıtlarla değişmedi.

| Kol | Yanıt | Token sınırı | Sınırda kesilen | Boş | Ortalama çıktı token |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Küçük, düşünerek | 392 / 392 | 4.096 | 0 | 0 | 461 |
| Orta, düşünerek | 392 / 392 | 4.096 | 2 | 1 | 588 |
| Büyük, düşünmeden | 392 / 392 | 1.024 | 1 | 0 | 298 |

- **1.024 token sınırı yetti.** 256 token sınırıyla ilk 116 yanıtın 56'sı kesilmişti, yeni sınırla 392 yanıtın 1'i kesildi.
- **Yargıç adımı bu yanıtlarla çevrimdışı denendi.** Kör sayfalar eksiksiz çıktı: büyük model için 392, küçük ve orta için 784 satır. Büyük modelin sayfasını Mistral Large 4'e puanlatmanın tek denemelik üst sınırı 1,31 $. Yargıca çağrı yapılmadı.

### Düşünen küçük modelin tekrarları

12\. karar için hazırlık olarak düşünen küçük model 1.750 train ve val sorusunun hepsine ikişer kez daha yanıt verdi. Soru başına artık üç, toplam 5.250 yanıt var, eksik yok. Token sınırında 35 yanıt kesildi, hepsi puanlanabilir dört pakette (4.074 yanıtın %0,9'u; ilk, ikinci ve üçüncü tekrarda 11, 13 ve 11). Bu yanıtlardan puan ya da etiket **hesaplanmadı**, önce 12. karar verilecek. Yukarıdaki tablolar hâlâ yalnızca ilk yanıtı kullanıyor.

## Uyarılar

- **Bu sonuç bu soru setine ait.** Dört paketin cevapları kısa ve denetlenebilir. Karşılaştırma paketi (trafik ağırlığının %22'si) hesapta yok, puanlarını yargıç verecek. Büyük model orada ya da daha zor sorularda öne geçebilir.
- Sınıflandırma altınlarının %36'sı, ajan altınlarının %26'sı kusurlu ([altın denetimi](../2026-12-23-1.2-altin-kontrolu/README.md)). Bu iki pakette kollar arasındaki fark altın hatasını da ölçüyor.
- Süreler EVREN'in paylaşımlı sunucularına ait, başka bir yerde sıralama değişebilir.
- Val'deki "iki ölçütü karşılıyor" sonucu sınıra yakın: ön kayıttaki aralık yerine t aralığı kullanılsaydı düşünen küçük modelin üst sınırı 3,11, kipi de seçen kuralınki 3,24 olurdu.
- "%92 ucuz" fiyat listesine göre. Düşünen küçük model büyük model kadar çok token yazıyor (442 ve 431), bu yüzden yoğun yükteki GPU tasarrufu tamamen token başına maliyet oranına bağlı ([1.6 raporu](../2026-12-23-1.6-gpu-gorunumu/README.md)).

## Doğrulayamadıklarım

- Yeni kolların tekrar oynaklığı. Tablolar soru başına tek yanıt kullanıyor; aralıklar bunu içeriyor ama ayrı ölçülmedi. Düşünen küçük modelin üç yanıtı artık var, oynaklığı 12. karardan sonra hesaplanabilir.
- Düşünen küçük modelin karşılaştırma paketindeki başarısı. Yanıtlar toplandı (8. bölüm), puanlar yargıcı bekliyor.

## Test edilmeyen varsayımlar

- Yalnızca iki ayar denendi: kapalı ve 256 token, açık ve 4.096 token. Daha kısa ya da uzun bir düşünme sınırı başka sonuç verebilir.
- Görev türü kuralının kip seçimi train'de yapıldı ve soru başına tek yeni yanıta dayanıyor. Ajan paketinde sınıra çok yakın: düşünmeyen küçük model train'de B1'in 2,9 puan gerisinde, sınır 3.
