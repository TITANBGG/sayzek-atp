# SAYZEK-ATP: Türkçe sorgularda model yönlendirme ve anlamsal önbellek

**Nihai rapor taslağı, 25 Aralık 2026.** Teslim 15 Ocak 2027.

> **Taslağın durumu.** Aşağıdaki bütün sayılar eğitim (train) ve doğrulama (val) bölümlerinden ya da geliştirme verisinden geliyor. Test bölümleri açılmadı. Testten gelecek yerlerde `TODO(ölçülecek)` yazıyor. Teslimden önce bu kutu silinir, özet ve tartışma test sonucuna göre yeniden yazılır.

## Özet

Büyük dil modelleri pahalı ve yavaş, küçükler ise bazı sorularda yetersiz. Bu çalışma, Türkçe isteklerde her soruyu yeterli olan en ucuz modele göndermenin ve tekrar eden soruları önbellekten yanıtlamanın ne kadar kazandırdığını ölçüyor. Bunun için OpenAI uyumlu bir ağ geçidi, 2.944 soruluk `TR-RouteBench` ve 862 çiftlik bir önbellek geliştirme havuzu hazırlandı.

Doğrulama bölümünde üç bulgu öne çıktı:

1. **Maliyet farkının çoğu modelin boyundan değil, düşünme kipinden geliyor.** Küçük model yanıttan önce düşündüğünde büyük modelin kalitesine ulaştı ve %92 daha ucuza mal oldu.
2. **En iyi yönlendirici basit bir kural.** Sayısal soruları düşünen küçük modele, kalanını düşünmeyen küçük modele gönderen kural 89,2 puan aldı. Büyük model 88,1 puan aldı ve kural ondan %95 ucuzdu. Öğrenen yönlendirici bu kuralı geçemedi.
3. **Embedding benzerliği Türkçede güvenli bir önbellek kurmaya yetmiyor.** Yanlış yanıt vermeyen eşik, aynı isteğin başka sözcüklerle yazılmış hâllerinin yalnızca %2'sini tanıdı. Adayı kısa bir dil modeli çağrısıyla doğrulamak bunu %86'ya çıkardı.

Test sonucu: `TODO(ölçülecek)`.

## 1. Sorun ve araştırma soruları

Bir kurum bütün isteklerini en iyi modele gönderirse kolay sorular için de en yüksek ücreti öder. İki çözüm var. *Yönlendirme*, isteğe bakıp yeterli olan en ucuz modeli seçer. *Anlamsal önbellek*, daha önce yanıtlanmış bir soruyla aynı anlama gelen isteğe eski yanıtı verir. İkisi de ağırlıkla İngilizcede ölçüldü. Türkçede tek bir ek cümlenin anlamını tersine çevirebildiği için ("iptal edebilirim" ile "iptal edemem") önbelleğin yanılma riski ayrıca incelenmeli.

| Soru | Hipotez | Durum |
| :--- | :--- | :--- |
| **RQ1.** Yönlendirme, kaliteyi koruyarak maliyeti ne kadar düşürür? | En iyi yönlendirici, hep büyük modeli kullanmaya göre en çok 3 puan kaybeder ve en az %40 ucuzdur | Doğrulama bitti, test bekliyor |
| **RQ2.** Türkçenin ekleri anlamsal önbellekte yanlış isabeti nasıl etkiler? | Embedding eşiği ek farklarında sık yanılır. Morfoloji denetimi bunu, isabeti çok düşürmeden yarıya indirir | Geliştirme ölçümü bitti, test bekliyor |
| **RQ3.** Önbellek ile yönlendirme birlikte çalışınca kazançları toplanır mı? | Hayır. Önbellek kolay soruları alır, yönlendiriciye az iş kalır | Prova yapıldı, deney bekliyor |
| **RQ4.** Çok adımlı ajan görevlerinde her adımı ayrı yönlendirmek işe yarar mı? | Başarı korunur, maliyet düşer (keşifsel) | 20 görevlik pilot bekliyor |

Ölçütler deneylerden önce [ön kayda](../../PREREG.md) yazıldı ve etiketlendi.

## 2. İlgili çalışmalar

**Yönlendirme.** *FrugalGPT* ucuz modelden başlayıp gerektiğinde pahalı modele geçer. *RouteLLM* ve *Hybrid LLM* hangi modelin yeteceğini önceden tahmin eder. *RouterBench* bu yöntemleri ortak bir kümede karşılaştırır. Hepsi İngilizce. Bize en yakın bulgu Lee'nin 2026 çalışmasında: Korece, İngilizce ve Hintçede yönlendirmeyle kazanılabilecek 29 sorunun 21'ini yalnızca görev türüne bakmak kurtarıyor. Bizim doğrulama sonucumuz aynı yönde. Biz kuralı ayrı bir eğitim bölümünde seçip güven aralığıyla sınıyoruz.

**Önbellek.** *GPTCache* tek bir benzerlik eşiği kullanır. *MeanCache* embedding'i kullanıcıya uyarlar, *vCache* hata oranına istatistiksel sınır koyar. *NevIR*, arama modellerinin olumsuzluğu çoğu zaman göremediğini İngilizcede gösterdi. Türkçe eklerden doğan yanılgılar için incelediğimiz çalışmalarda bir ölçüm bulamadık.

**Ajanlar.** Adım başına model seçmek yeni değil: *AgentRouter*, *TwinRouterBench* ve *TRIM* bunu İngilizcede inceledi. RQ4 bu fikri Türkçe araçlı görevlerde yeniden değerlendirir.

25 çalışmanın künyesi ve farkları [literatür tablosunda](../literature.md).

## 3. Sistem

```text
istek → normalleştirici → [önbellek + doğrulama] → yönlendirici → model → [cascade] → yanıt
```

Ağ geçidi OpenAI arayüzünü kullanır. İstemci yalnızca adresi değiştirir. Her istek tek satırlık bir kayıt bırakır, ham metin varsayılan olarak kaydedilmez.

- **Üç katman.** Küçük: `gemma-4-31b`. Orta: aynı modelin düşünen hâli. Büyük: `glm-5.3`, düşünerek. Modeller EVREN üzerinden çağrılır.
- **Yönlendirici.** Sorunun embedding'inden görev türünü ya da zorluğu tahmin eder. Embedding zamanında gelmezse istek büyük modele gider.
- **Cascade.** Önce ucuz modeli dener, yanıta güvenmezse üst katmana geçer. İstemciye yarım ya da şemaya uymayan yanıt gitmez.
- **Önbellek.** Yalnızca tek mesajlı ve araçsız isteklerde çalışır. Kayıtlar kullanıcıya özeldir, başkasına dönmez. Önbellek hatası isteği durdurmaz. Şu anda kapalı: anlam denetimi, bağımsız test tuzakları sabitlenmeden yazılmıyor.

Tasarım kararları [ADR'lerde](../adr/README.md), 26 tehdit ve her birinin testi [tehdit modelinde](../threat-model.md).

## 4. Veri

`TR-RouteBench` beş görev türünde 2.944 sorudan oluşur. Soruları, değerlendirilen modellerden farklı bir model yazdı. Aynı şablondan ya da kaynaktan gelen sorular hep aynı bölümde tutuldu, bölümler arasında sızıntı bulunmadı.

| Görev | Soru | Puanlama | Karışımdaki ağırlık |
| :--- | ---: | :--- | ---: |
| Belgeden bilgi çıkarma | 816 | Doğru cevapla sözcük örtüşmesi | %27,8 |
| Çok kaynaklı karşılaştırma | 652 | Madde listesiyle dil modeli yargıç | %22,2 |
| Sayısal akıl yürütme | 656 | Sonucun eşleşmesi | %22,2 |
| Sınıflandırma | 492 | Etiketin eşleşmesi | %16,7 |
| Ajan, ilk adım | 328 | Doğru araç ve argümanlar | %11,1 |

Eğitim, doğrulama ve test bölümlerinde 1.456, 312 ve 1.176 soru var. Eğitim ve doğrulama sorularının her biri her modele üç kez soruldu, testte de öyle yapılacak. Bir model üç yanıtın en az ikisinde doğruysa o soru için "yeterli" sayılır.

**Doğru cevapların kalitesi.** Denetimde 392 sayısal cevabın 55'i yanlış çıktı. Bunlar düzeltildi, tek cevabı olmayan 18 soru çıkarıldı. Sınıflandırma sorularının %36'sında, ajan sorularının %26'sında kayıtlı cevap ya yanlış ya da birkaç savunulabilir cevaptan yalnızca biri. Denetimi bir yapay zekâ yaptı. İnsan etiketleyicilerin uyumu: `TODO(ölçülecek)`. Ayrıntı: [altın kontrolü](olcumler/2026-12-23-1.2-altin-kontrolu/README.md).

## 5. Yöntem

- **Kalite ölçütü.** Büyük model ile politika arasındaki puan farkının %95 güven aralığı 3 puanı aşmamalı. Yani "fark bulunamadı" demek yetmiyor, kaybın küçük olduğu gösterilmeli.
- **Güven aralığı.** Şablon grupları 10.000 kez yeniden örneklendi. Aynı şablondan gelen sorular birbirine benzediği için tek tek soru örneklemek aralığı haksız yere daraltırdı.
- **Maliyet.** EVREN'in liste fiyatlarıyla kredi (CR) olarak hesaplandı. Yönlendiricinin embedding ücreti dahil.
- **İkinci karşılaştırma.** Bir yönlendirici, her soruyu orta katmana göndermekten de ucuz olmalı ve ona göre 3 puandan fazla kaybetmemeli. Bu ölçüt olmazsa seçim yapmayan bir politika bile başarılı görünür.
- **Test.** Yalnızca bir kez, bütün ayarlar sabitlendikten sonra koşulur.

## 6. RQ1: yönlendirme

### 6.1 Fark düşünme kipinden geliyor

Eğitim ve doğrulama bölümlerinin puanlanabilen 1.358 sorusunda her model iki kipte denendi.

| Model | Düşünmeden | Düşünerek | Düşünerek, 1.000 istek (CR) |
| :--- | ---: | ---: | ---: |
| `gemma-4-31b` (küçük) | 78,8 | 88,4 | 0,67 |
| `qwen3.8-flash-next` | 74,1 | 88,7 | 0,97 |
| `glm-5.3` (büyük) | 65,0 | 87,6 | 8,78 |

Düşünen küçük model büyük modelden 0,87 puan iyi [−1,04; 2,70]. Bu bulgudan sonra orta katman, test açılmadan, düşünen küçük model olarak değiştirildi. Ayrıntı: [düşünme kipi raporu](olcumler/2026-12-23-1.3-dusunme-kipi/README.md).

### 6.2 Politikaların karşılaştırması

Doğrulama bölümü, 239 soru. Karşılaştırma soruları yargıç puanını beklediği için tabloda yok.

| Politika | Puan | Maliyet (CR) | Büyük modele göre düşüş | Büyük model − politika | İki ölçüt |
| :--- | ---: | ---: | ---: | :--- | :--- |
| Hep büyük | 88,09 | 2,018 | – | – | – |
| Hep orta | 89,40 | 0,171 | %91,5 | −1,31 [−5,48; 2,54] | İlkini geçti |
| Hep küçük | 77,72 | 0,028 | %98,6 | 10,37 [1,04; 19,63] | Geçemedi |
| **Görev türü kuralı** | **89,23** | **0,108** | **%94,7** | −1,14 [−5,36; 2,65] | **İkisini de geçti** |
| Öğrenen yönlendirici, iki aşamalı | 88,35 | 0,399 | %80,2 | −0,26 [−5,19; 4,92] | Gösterilemedi |
| En yakın komşu (kNN) | 81,56 | 0,053 | %97,4 | 6,53 [−1,40; 14,87] | Geçemedi |
| Cascade | 83,26 | 0,176 | %91,3 | 4,83 [−1,84; 11,14] | Geçemedi |
| Hazır RouteLLM | `TODO(ölçülecek)` | | | | |
| Kusursuz seçim (üst sınır) | 93,66 | 0,509 | %74,8 | – | – |

![Maliyet ile kalite](olcumler/2026-12-24-1.4-orta-katman/tablolar/quality_cost_price.svg)

- **Kazanç görev türünü bilmekten geliyor.** Aynı görev türü içinde zor soruyu ayırabildiği gösterilen tek uygulanabilir politika cascade, onun da toplam puanı düşük.
- **Büyük modele az iş kalıyor.** En ucuz yeterli modelin büyük model olduğu soru 239'da 7.
- **Yeterlilik tahmini hedefin altında.** Ön kayıt AUROC için en az 0,80 istiyordu. En iyi değer 0,76.
- **Kuralla cascade'i birleştirmek yararlı bulunmadı.** Eğitim bölümünde puanı 0,47 artırdı [0,00; 1,20], ama her soruyu orta katmana göndermekten pahalıydı ([ablasyon C](olcumler/2026-12-25-3.2-ablasyon-c/README.md)).

Bütün politikalar ve ayrıntılar: [RQ1 raporu](olcumler/2026-12-24-1.4-orta-katman/README.md).

### 6.3 Test sonucu

`TODO(ölçülecek)`. Kural gerçekte büyük modelle eşitse testin bunu gösterme olasılığı %68, 1 puan iyiyse %89. Bu yüzden testin ölçütü geçmemesi, kuralın kötü olduğunu tek başına göstermez.

### 6.4 Canlı doğrulama

Tablolar kayıtlı yanıtlardan hesaplanıyor. Bunun canlı sistemi yansıtıp yansıtmadığına öğrenen yönlendiriciyle bakıldı. 239 isteğin 235'i beklenen katmana gitti ve hepsi yanıt aldı. Canlı puan 1,17 düşük çıktı [−3,18; 0,58]. Aralık ±3 sınırını 0,18 puan aştığı için **uyum gösterilemedi** ([rapor](olcumler/2026-12-25-1.7-t02-orta-katman/README.md)).

### 6.5 Yanıt süresi

| Politika | Ortanca (sn) | P95 (sn) |
| :--- | ---: | ---: |
| Hep büyük | 10,0 | 136,5 |
| Hep orta | 8,9 | 67,1 |
| Görev türü kuralı | 1,7 | 62,6 |

Kuralın P95'i büyük modelinkinden 74 saniye kısa [27,9; 119,0]. Yanıtlar paylaşımlı bir sunucuda, farklı günlerde toplandı. Bu yüzden farkın ne kadarının sunucu yoğunluğundan geldiği bilinmiyor ([rapor](olcumler/2026-12-25-3.3-kayitli-gecikme/README.md)). Aynı gün yapılacak ölçüm: `TODO(ölçülecek)`.

## 7. RQ2: Türkçede anlamsal önbellek

Hedef iki parçalı: benzer görünen ama farklı isteklerde (*tuzak*) yanlış isabetin üst sınırı en çok %2, aynı isteğin başka sözcüklerle yazılmış hâlinde (*parafraz*) isabet en az %60. Geliştirme havuzunda 394 tuzak ve 418 parafraz üzerinde ölçüldü.

| Yöntem | Yanlış isabet, üst sınır | Parafraz isabeti | Hedefler |
| :--- | ---: | ---: | :--- |
| Embedding eşiği | 1/394, %1,2 | %1,9 | Tutmuyor |
| Yeniden sıralayıcı (`qwen3-reranker-8b`) | 1/394, %1,2 | %2,9 | Tutmuyor |
| Dil modeli doğrulaması, `gemma-4-31b` | 1/394, %1,2 | %68,7 | Tutuyor |
| **Dil modeli doğrulaması, `qwen3.8-flash-next`** | 1/394, %1,2 | **%85,6** | **Tutuyor** |

Her eşik, tuzakları dışarıda bırakacak biçimde seçildi. Bu yüzden yanlış isabet sütunu bütün satırlarda aynı. Yöntemleri ayıran, bu güvenlik düzeyinde kaç parafrazı tanıdıkları.

- **Hipotezin ilk yarısı destekleniyor.** Tek ekle anlamı değişen tuzak, başka sözcüklerle kurulmuş parafrazdan embedding'e daha benzer görünüyor.
- **İkinci yarısı desteklenmiyor.** Eklerin karşılaştırıldığı morfoloji imzası, parafrazların %49'unu reddediyor ve tuzakların %45'ini geçiriyor. Farklı kurulan cümlenin ekleri de farklı oluyor, sayı ya da yer değişince ise ekler aynı kalıyor.
- **Doğrulama ücretsiz değil.** Aday başına ortanca 0,8 saniye ekliyor. Önbellek bu yüzden yalnızca büyük modelin yanıtlarında para kazandırıyor.
- **Havuzu bir dil modeli yazdı.** İnsanların yazdığı 60 tuzağın hiçbiri geçmedi, ama bu sayı %2 hedefini tek başına kanıtlayamaz.

Bağımsız insan tuzaklarıyla test sonucu: `TODO(ölçülecek)`. Ayrıntı: [önbellek raporu](olcumler/2026-12-23-2.4-onbellek-parafraz/README.md).

## 8. RQ3: önbellek ile yönlendirme birlikte

Deney koşulmadı. Kayıtlı yanıtlarla, önceki orta katman kullanılarak yapılan [prova](olcumler/2026-12-23-3.1-rq3-provasi/README.md) tasarımın kendisinde bir sorun gösterdi. Hipotez, önbelleğin kolay soruları alacağını varsayıyor. Sistemde ise küçük modelin yanıtları önbelleğe yazılmıyor, dolayısıyla kolay sorular önbelleğe hiç girmiyor. Yönlendiricinin oransal kazancı önbellek olmadan %66, önbellekle %66–67 çıktı.

Deneyin sonucu: `TODO(ölçülecek)`.

## 9. RQ4: ajan adımları

`TODO(ölçülecek)`. Önce 20 görevlik pilot koşulacak. Pilot ölçütü karşılamazsa RQ4 kapsam dışı bırakılır ve bu bölümde nedeni yazılır.

## 10. Hatalar

Eğitim bölümünde yanlış sayılan 724 yanıttan 50'si, hangi modelin yazdığı gizlenerek okundu. Ağırlıklandırınca yanlışların yaklaşık %38'i modelin değil ölçümün hatası çıktı. Sayısal sorulardaki 12 yanlışın hepsi gerçek hataydı. Bilgi çıkarmadaki 12 yanlışın 11'i, ajan sorularındaki 13 yanlışın 9'u katı puanlamadan ya da birden çok doğru cevabı olan sorulardan geldi. Okumayı bir yapay zekâ tek başına yaptı ([rapor](olcumler/2026-12-24-3.2-hata-taksonomisi/README.md)). Test hatalarının sınıflandırılması: `TODO(ölçülecek)`.

## 11. Tartışma

**Basit kural neden yetiyor?** Bu soru setinde modeller yalnızca sayısal sorularda belirgin biçimde ayrışıyor. Öteki türlerde düşünmeyen küçük model çoğu zaman yeterli. Böyle bir sette görev türünü bilmek kazancın neredeyse tamamını veriyor ve öğrenen yönlendiriciye öğrenecek az şey kalıyor. Daha çeşitli zorluktaki gerçek trafikte sonuç farklı olabilir.

**Uygulamada ne anlama geliyor?** Model seçmeden önce düşünme kipini seçmek denenmeli. Burada maliyetin asıl kaynağı, gerekmediği hâlde büyük modelle düşünmekti.

**Neyi iddia etmiyoruz?** Öğrenen yönlendiricinin genel olarak işe yaramadığını, sonucun gerçek kullanıcı isteklerine taşındığını ve gecikme kazancının yoğun yük altında sürdüğünü göstermedik.

## 12. Sınırlılıklar

- **Sentetik veri.** Soruları bir dil modeli yazdı. Gerçek kullanıcı trafiği yok.
- **Orta katman, doğrulama sonuçları görüldükten sonra seçildi.** Bu yüzden doğrulama puanları iyimser olabilir. Bağımsız kanıt testten gelecek.
- **Sonuç sınıra yakın.** Kuralın kalite ölçütü, başka bir aralık yöntemiyle (t aralığı) 3,24 veriyor ve 3 puanlık sınırı aşıyor.
- **Doğru cevaplarda gürültü var** (bölüm 4). Kalite ve AUROC sonuçları buna duyarlı, maliyet sonucu değil.
- **Karşılaştırma görevi eksik.** Karışımın %22'si yargıç puanını bekliyor.
- **Fiyat GPU süresi değildir.** Tek istek için yapılan GPU-saniye tahmininde kuralın düşüşü %89. Yoğun yükteki GPU payı ölçülemedi ([yöntem](olcumler/2026-12-23-1.6-gpu-gorunumu/README.md)).
- **Eşzamanlı yük ölçülmedi.** Sunucu aynı anda en çok iki istek kabul ediyor.

## 13. Yeniden üretim

Model yanıtları değişmez bir depoda tutuluyor. RQ1 tabloları bu depodan GPU ve model çağrısı olmadan, yeni indirilen bir kopyada 265 saniyede birebir üretildi. Adımlar [kılavuzda](../runbooks/yeniden-uretim.md). Başka birinin başka bir bilgisayarda yapacağı deneme: `TODO(ölçülecek)`.

## 14. Sonuç

`TODO(ölçülecek)`. Test açıldıktan sonra yazılacak.
