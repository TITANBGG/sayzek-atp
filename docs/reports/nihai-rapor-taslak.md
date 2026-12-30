# SAYZEK-ATP: Türkçe sorgularda model yönlendirme ve anlamsal önbellek

**Nihai rapor taslağı, 28 Aralık 2026.** Teslim 15 Ocak 2027.

> **Taslağın durumu.** Aşağıdaki bütün sayılar eğitim (train) ve doğrulama (val) bölümlerinden ya da geliştirme verisinden geliyor. Test bölümleri açılmadı. Testten gelecek yerlerde `TODO(ölçülecek)` yazıyor. Teslimden önce bu kutu silinir, özet ve tartışma test sonucuna göre yeniden yazılır.

## Özet

Büyük dil modelleri pahalı ve yavaş, küçükler ise bazı sorularda yetersiz. Bu çalışma, Türkçe isteklerde her soruyu yeterli olan en ucuz modele göndermenin ve tekrar eden soruları önbellekten yanıtlamanın ne kadar kazandırdığını ölçüyor. Bunun için OpenAI uyumlu bir ağ geçidi, 2.944 soruluk `TR-RouteBench` ve 862 çiftlik bir önbellek geliştirme havuzu hazırlandı.

Deneyin ortasında sunucu iki modeli kaldırdı, bu yüzden ölçümler bugünkü modellerle baştan yapıldı. Doğrulama bölümünde üç bulgu öne çıktı:

1. **Hiçbir yönlendirici iki hedefi birden gösteremedi.** En yakını basit bir kural: sayısal soruları büyük modele, kalanını küçük modele gönderiyor. Kural 90,4, büyük model 91,6 puan aldı ve kural %42 ucuzdu. Kalite kaybının 3 puanı aşmadığı ise gösterilemedi. Öğrenen yönlendirici hem kuraldan düşük puan aldı hem büyük modelden pahalıydı.
2. **Yönlendirmenin kazancı modellerin fiyat farkına bağlı.** Önceki deneyde büyük modelin çıktı fiyatı küçüğünkinin 13 katıydı ve aynı yöntemle seçilen kural %95 ucuzdu. Bugünkü modellerde oran 1,8 kat.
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

- **Üç katman.** Küçük: `gemma-4-26b-moe`. Orta: aynı modelin düşünen hâli. Büyük: `deepseek-v4.1-flash`, düşünerek. Modeller EVREN üzerinden çağrılır. 25 Aralık'a kadarki ölçümlerde küçük ve orta katman `gemma-4-31b`, büyük katman `glm-5.3` idi. EVREN bu ikisini kaldırdı.
- **Yönlendirici.** Sorunun embedding'inden görev türünü ya da zorluğu tahmin eder. Embedding zamanında gelmezse istek büyük modele gider.
- **Cascade.** Önce ucuz modeli dener, yanıta güvenmezse üst katmana geçer. İstemciye yarım ya da şemaya uymayan yanıt gitmez.
- **Önbellek.** Yalnızca tek mesajlı ve araçsız isteklerde çalışır. Kayıtlar kullanıcıya özeldir, başkasına dönmez. Önbellek hatası isteği durdurmaz. Şu anda kapalı: anlam denetimi, bağımsız test tuzakları sabitlenmeden yazılmıyor.

Tasarım kararları [ADR'lerde](../adr/README.md), 26 tehdit ve her birinin testi [tehdit modelinde](../threat-model.md).

## 4. Veri

`TR-RouteBench` beş görev türünde 2.944 sorudan oluşur. Soruları ve doğru cevapları `deepseek-v4.1-flash` yazdı. Bu model veri hazırlanırken değerlendirilenler arasında değildi, ama bugünkü büyük katman o (bölüm 12). Aynı şablondan ya da kaynaktan gelen sorular hep aynı bölümde tutuldu, bölümler arasında sızıntı bulunmadı.

| Görev | Soru | Puanlama | Karışımdaki ağırlık |
| :--- | ---: | :--- | ---: |
| Belgeden bilgi çıkarma | 816 | Doğru cevapla sözcük örtüşmesi | %27,8 |
| Çok kaynaklı karşılaştırma | 652 | Madde listesiyle dil modeli yargıç | %22,2 |
| Sayısal akıl yürütme | 656 | Sonucun eşleşmesi | %22,2 |
| Sınıflandırma | 492 | Etiketin eşleşmesi | %16,7 |
| Ajan, ilk adım | 328 | Doğru araç ve argümanlar | %11,1 |

Eğitim, doğrulama ve test bölümlerinde 1.456, 312 ve 1.176 soru var. Eğitim ve doğrulama sorularının her biri her modele üç kez soruldu, testte de öyle yapılacak. Bir model üç yanıtın en az ikisinde doğruysa o soru için "yeterli" sayılır.

**Doğru cevapların kalitesi.** Denetimde 392 sayısal cevabın 55'i yanlış çıktı. Bunlar düzeltildi, tek cevabı olmayan 18 soru çıkarıldı. Sınıflandırma sorularının %36'sında, ajan sorularının %26'sında kayıtlı cevap ya yanlış ya da birkaç savunulabilir cevaptan yalnızca biri. Denetimi bir yapay zekâ yaptı. İnsan etiketleyicilerin uyumu: `TODO(ölçülecek)`. Ayrıntı: [altın kontrolü](olcumler/2026-12-23-1.2-altin-kontrolu/README.md).

Test bölümünde aynı denetim, model yanıtı toplanmadan yapıldı. 264 sayısal cevabın 33'ü yanlış görünüyor ([test denetimi](olcumler/2026-12-28-1.2-test-altin-denetimi/README.md)). Test, bu cevaplara insan bakmadan dondurulmayacak.

## 5. Yöntem

- **Kalite ölçütü.** Büyük model ile politika arasındaki puan farkının %95 güven aralığı 3 puanı aşmamalı. Yani "fark bulunamadı" demek yetmiyor, kaybın küçük olduğu gösterilmeli.
- **Güven aralığı.** Şablon grupları 10.000 kez yeniden örneklendi. Aynı şablondan gelen sorular birbirine benzediği için tek tek soru örneklemek aralığı haksız yere daraltırdı.
- **Maliyet.** EVREN'in liste fiyatlarıyla kredi (CR) olarak hesaplandı. Yönlendiricinin embedding ücreti dahil.
- **Puanlanan yanıt.** Ana sonuç, soru başına üç yanıtın ortalaması. Cascade ve düşünmeyen büyük model yalnızca ilk yanıtla verilir.
- **İki ayrı deney.** Modeller değişince eğitim ve doğrulama yanıtları baştan toplandı, yönlendiriciler yeni eğitim bölümünde yeniden seçildi. Kurallar yeni puanlar hesaplanmadan [yazıldı](../superpowers/specs/2026-12-28-new-models-rq1-design.md). İki deneyin yanıtları hiçbir hesapta birleştirilmedi. RQ1'in test iddiası yeni deneyle sınanacak.
- **İkinci karşılaştırma.** Bir yönlendirici, her soruyu orta katmana göndermekten de ucuz olmalı ve ona göre 3 puandan fazla kaybetmemeli. Bu ölçüt olmazsa seçim yapmayan bir politika bile başarılı görünür.
- **Test.** Yalnızca bir kez, bütün ayarlar sabitlendikten sonra koşulur. Önce görev türü kuralı sınanır. Öğrenen yönlendirici ancak kural iki ölçütü de geçerse sınanır.

## 6. RQ1: yönlendirme

### 6.1 Bugünkü modellerle sonuç

Doğrulama bölümü, 239 soru. Karşılaştırma soruları yargıç puanını beklediği için tabloda yok. Son iki sütun RQ1'in iki ölçütü: kalite kaybı en çok 3 puan, maliyet en az %40 düşük. Kalitede "gösterilemedi", ortalama kaybın 3 puanın altında kaldığı ama aralığın bu sınırı aştığı anlamına gelir. "Kaldı" satırlarında ortalama kayıp da 3 puanın üstünde.

| Politika | Puan | Maliyet (CR) | Büyük modele göre düşüş | Büyük model − politika | Kalite | Maliyet |
| :--- | ---: | ---: | ---: | :--- | :--- | :--- |
| Hep büyük | 91,59 | 0,136 | – | – | – | – |
| Hep orta | 86,61 | 0,231 | −%69,3 | 4,97 [0,55; 9,64] | Kaldı | Kaldı |
| Hep küçük | 72,24 | 0,027 | %80,1 | 19,35 [9,24; 29,29] | Kaldı | Geçti |
| **Görev türü kuralı** | **90,43** | **0,079** | **%41,9** | 1,16 [−1,87; 4,28] | **Gösterilemedi** | **Geçti** |
| Öğrenen yönlendirici, iki aşamalı | 86,31 | 0,155 | −%13,4 | 5,28 [1,03; 9,58] | Kaldı | Kaldı |
| En yakın komşu (kNN) | 78,63 | 0,077 | %43,4 | 12,96 [4,61; 21,94] | Kaldı | Geçti |
| Hazır RouteLLM | `TODO(ölçülecek)` | | | | | |
| Kusursuz seçim | 94,38 | 0,105 | %23,2 | – | – | – |
| *Yalnızca ilk yanıtla:* | | | | | | |
| Cascade | 81,76 | 0,110 | %18,5 | 10,45 [4,18; 17,31] | Kaldı | Kaldı |
| Hep büyük, düşünmeden | 80,75 | 0,060 | %55,6 | 11,46 [2,38; 20,76] | Kaldı | Geçti |

Maliyet 239 sorunun toplamı, embedding ücreti dahil. Eksi düşüş, politikanın büyük modelden pahalı olduğunu gösterir. Son iki satırın farkı, büyük modelin ilk yanıtının puanına (92,21) göre.

![Maliyet ile kalite](olcumler/2026-12-28-1.4-yeni-modeller/tablolar/quality_cost_price.svg)

- **Kural hedeflere yakın, ama ikisinde de sınırda.** Maliyet düşüşü doğrulamada %43,8, eğitimde %39,7 (embedding ücreti hariç). İki bölüme birlikte bakılınca kural büyük modelden 0,44 puan iyi, yani doğrulamadaki kayıp rastlantı olabilir.
- **Kazanç görev türünü bilmekten geliyor.** Küçük model sayısal sorularda 35 puan alıyor, büyük model 99. Kural fiilen "sayısalsa büyük model" demek. Aynı görev türü içinde zor soruyu ayırabildiği gösterilen tek uygulanabilir politika cascade, onun da toplam puanı düşük.
- **Düşünen küçük model işe yaramıyor.** Uzun yazdığı için büyük modelden pahalı ve puanı daha düşük. Kural, her soruyu ona göndermekten 3,82 puan iyi [0,16; 7,78] ve ucuz. Öğrenen yönlendirici sayısal soruların çoğunu ona gönderdiği için kaybediyor.
- **İyi tahmin, iyi karar demek değil.** Öğrenen yönlendiricinin AUROC değeri 0,81 ile ön kayıttaki 0,80 hedefini geçti. Denenen 40 adayın hiçbiri ise seçim kuralını geçemedi, hepsi maliyet koşulunda kaldı.
- **Kusursuz seçim en ucuz seçim değil.** Bu satır, yeterli olan en alttaki katmanı seçer. Orta katman büyükten pahalı olduğu için basit kural ondan daha çok tasarruf ediyor.

Ayrıntı: [yeni modellerin raporu](olcumler/2026-12-28-1.4-yeni-modeller/README.md).

### 6.2 Önceki modellerle sonuç

Bu ayrı bir deney. Katmanlar `gemma-4-31b`, onun düşünen hâli ve `glm-5.3`. Soru kümesi aynı 239 doğrulama sorusu, puan ilk yanıttan.

| Politika | Puan | Maliyet (CR) | Büyük modele göre düşüş | Büyük model − politika | İki ölçüt |
| :--- | ---: | ---: | ---: | :--- | :--- |
| Hep büyük | 88,09 | 2,018 | – | – | – |
| Hep orta | 89,40 | 0,171 | %91,5 | −1,31 [−5,48; 2,54] | İkisini de geçti |
| Hep küçük | 77,72 | 0,028 | %98,6 | 10,37 [1,04; 19,63] | Geçemedi |
| **Görev türü kuralı** | **89,23** | **0,108** | **%94,7** | −1,14 [−5,36; 2,65] | **İkisini de geçti** |
| Öğrenen yönlendirici, iki aşamalı | 88,35 | 0,399 | %80,2 | −0,26 [−5,19; 4,92] | Kalite gösterilemedi |
| En yakın komşu (kNN) | 81,56 | 0,053 | %97,4 | 6,53 [−1,40; 14,87] | Geçemedi |
| Cascade | 83,26 | 0,176 | %91,3 | 4,83 [−1,84; 11,14] | Geçemedi |
| Kusursuz seçim | 93,66 | 0,509 | %74,8 | – | – |

- **Fark düşünme kipinden geliyordu.** Düşünen küçük model büyük modelden 0,87 puan iyi [−1,04; 2,70] ve istek başına %92 ucuzdu (eğitim ve doğrulama birlikte, 1.358 soru, [rapor](olcumler/2026-12-23-1.3-dusunme-kipi/README.md)). Orta katman bu bulgudan sonra, test açılmadan değiştirildi. Bu yüzden önceki doğrulama puanları iyimser olabilir.
- **Kural o zaman sayısal soruları düşünen küçük modele gönderiyordu.** Bugün büyük modele gönderiyor, çünkü düşünen küçük model artık ondan hem pahalı hem zayıf.
- **Kuralın sonucu sınıra yakındı.** Başka bir aralık yöntemi (t aralığı) üst sınırı 3,24 veriyor, yani 3 puanı aşıyor.
- **Kuralla cascade'i birleştirmek yararlı bulunmadı.** Eğitim bölümünde puanı 0,47 artırdı [0,00; 1,20], ama her soruyu orta katmana göndermekten pahalıydı ([ablasyon C](olcumler/2026-12-25-3.2-ablasyon-c/README.md)).

Ayrıntı: [önceki deneyin raporu](olcumler/2026-12-24-1.4-orta-katman/README.md).

### 6.3 Test sonucu

`TODO(ölçülecek)`. Test bugünkü modellerle koşulacak. Kural gerçekte büyük modelle eşitse kalite ölçütünün tutma olasılığı %86, 1 puan iyiyse %98, 1 puan kötüyse %53. Maliyet ölçütü bu olasılıklara dahil değil ve sınırda. Bu yüzden testin ölçütleri geçmemesi, kuralın kötü olduğunu tek başına göstermez.

### 6.4 Canlı doğrulama

Tablolar kayıtlı yanıtlardan hesaplanıyor. Bunun canlı sistemi yansıtıp yansıtmadığına önceki modellerde öğrenen yönlendiriciyle bakıldı. 239 isteğin 235'i beklenen katmana gitti ve hepsi yanıt aldı. Canlı puan 1,17 düşük çıktı [−3,18; 0,58]. Aralık ±3 sınırını 0,18 puan aştığı için **uyum gösterilemedi** ([rapor](olcumler/2026-12-25-1.7-t02-orta-katman/README.md)). Bugünkü modellerle ağ geçidinin çalıştığı 109 istekle [denendi](olcumler/2026-12-28-3.3-canli-deneme/README.md), uyum ölçümü: `TODO(ölçülecek)`.

### 6.5 Yanıt süresi

Bu süreler **önceki modellerin** kayıtlı yanıtlarından.

| Politika | Ortanca (sn) | P95 (sn) |
| :--- | ---: | ---: |
| Hep büyük | 10,0 | 136,5 |
| Hep orta | 8,9 | 67,1 |
| Görev türü kuralı | 1,7 | 62,6 |

Kuralın P95'i büyük modelinkinden 74 saniye kısa [27,9; 119,0]. Yanıtlar paylaşımlı bir sunucuda, farklı günlerde toplandı. Bu yüzden farkın ne kadarının sunucu yoğunluğundan geldiği bilinmiyor ([rapor](olcumler/2026-12-25-3.3-kayitli-gecikme/README.md)). Bugünkü modellerle, aynı gün yapılacak ölçüm: `TODO(ölçülecek)`.

## 7. RQ2: Türkçede anlamsal önbellek

Hedef iki parçalı: benzer görünen ama farklı isteklerde (*tuzak*) yanlış isabetin üst sınırı en çok %2, aynı isteğin başka sözcüklerle yazılmış hâlinde (*parafraz*) isabet en az %60. Geliştirme havuzunda 394 tuzak ve 418 parafraz üzerinde ölçüldü.

| Yöntem | Yanlış isabet, üst sınır | Parafraz isabeti | Hedefler |
| :--- | ---: | ---: | :--- |
| Embedding eşiği | 1/394, %1,2 | %1,9 | Tutmuyor |
| Yeniden sıralayıcı (`qwen3-reranker-8b`) | 1/394, %1,2 | %2,9 | Tutmuyor |
| Dil modeli doğrulaması, `gemma-4-31b` (artık sunulmuyor) | 1/394, %1,2 | %68,7 | Tutuyor |
| **Dil modeli doğrulaması, `qwen3.8-flash-next`** | 1/394, %1,2 | **%85,6** | **Tutuyor** |

Her eşik, tuzakları dışarıda bırakacak biçimde seçildi. Bu yüzden yanlış isabet sütunu bütün satırlarda aynı. Yöntemleri ayıran, bu güvenlik düzeyinde kaç parafrazı tanıdıkları.

- **Hipotezin ilk yarısı destekleniyor.** Tek ekle anlamı değişen tuzak, başka sözcüklerle kurulmuş parafrazdan embedding'e daha benzer görünüyor.
- **İkinci yarısı desteklenmiyor.** Eklerin karşılaştırıldığı morfoloji imzası, parafrazların %49'unu reddediyor ve tuzakların %45'ini geçiriyor. Farklı kurulan cümlenin ekleri de farklı oluyor, sayı ya da yer değişince ise ekler aynı kalıyor.
- **Doğrulama ücretsiz değil.** Aday başına ortanca 0,8 saniye ekliyor. Önceki modellerde önbellek bu yüzden yalnızca büyük modelin yanıtlarında para kazandırıyordu. Bugünkü büyük model çok daha ucuz. Eğitim sorularıyla yapılan [provada](olcumler/2026-12-30-3.1-rq3-yeni-modeller/README.md) önbellek, yönlendirici açıkken masrafını çıkaramadı (bölüm 8).
- **Havuzu bir dil modeli yazdı.** İnsanların yazdığı 60 tuzağın hiçbiri geçmedi, ama bu sayı %2 hedefini tek başına kanıtlayamaz.

Bağımsız insan tuzaklarıyla test sonucu: `TODO(ölçülecek)`. Ayrıntı: [önbellek raporu](olcumler/2026-12-23-2.4-onbellek-parafraz/README.md).

## 8. RQ3: önbellek ile yönlendirme birlikte

Deney koşulmadı. Önceki modellerin kayıtlı yanıtlarıyla (orta katman `qwen3.8-flash-next`) yapılan [prova](olcumler/2026-12-23-3.1-rq3-provasi/README.md) tasarımın kendisinde bir sorun gösterdi. Hipotez, önbelleğin kolay soruları alacağını varsayıyor. Sistemde ise küçük modelin yanıtları önbelleğe yazılmıyor, dolayısıyla kolay sorular önbelleğe hiç girmiyor. Yönlendiricinin oransal kazancı önbellek olmadan %66, önbellekle %66–67 çıktı.

Prova bugünkü modellerle, embedding ve doğrulama ücretleri de katılarak [yinelendi](olcumler/2026-12-30-3.1-rq3-yeni-modeller/README.md). Önbellek açılınca görev türü kuralının oransal kazancı 11–22 puan düştü. Bu, hipotezin yönü. Ama düşüşün yalnızca 1–4 puanı önbelleğin istekleri almasından geliyor, kalanı her bakışın sabit ücretinden. Önbellek 1.000 istekte 0,03–0,16 CR kaybettirdi; %60 tekrarda aralık sıfırı içeriyor. Sonradan eklenen keşifsel bir hesapta, önce yönlendirip yalnızca yanıtı saklanabilecek istekleri önbelleğe sormak bu kaybı kapattı.

Deneyin sonucu: `TODO(ölçülecek)`.

## 9. RQ4: ajan adımları

`TODO(ölçülecek)`. 20 görevlik pilot iki düzende koşuldu, insan etiketlerini bekliyor. Kapsam kararı ön kayıttaki eşiklere göre verilecek. Pilot ölçütü karşılamazsa RQ4 keşifsel kalır ve bu bölümde nedeni yazılır.

## 10. Hatalar

Önceki modellerin eğitim bölümünde yanlış sayılan 724 yanıtından 50'si, hangi modelin yazdığı gizlenerek okundu. Ağırlıklandırınca yanlışların yaklaşık %38'i modelin değil ölçümün hatası çıktı. Sayısal sorulardaki 12 yanlışın hepsi gerçek hataydı. Bilgi çıkarmadaki 12 yanlışın 11'i, ajan sorularındaki 13 yanlışın 9'u katı puanlamadan ya da birden çok doğru cevabı olan sorulardan geldi. Okumayı bir yapay zekâ tek başına yaptı ([rapor](olcumler/2026-12-24-3.2-hata-taksonomisi/README.md)). Test hatalarının sınıflandırılması: `TODO(ölçülecek)`.

## 11. Tartışma

**Basit kural neden en iyisi?** İki deneyde de modeller belirgin biçimde yalnızca sayısal sorularda ayrışıyor. Öteki türlerde düşünmeyen küçük model çoğu zaman yeterli. Böyle bir sette görev türünü bilmek kazancın neredeyse tamamını veriyor ve öğrenen yönlendiriciye öğrenecek az şey kalıyor. Daha çeşitli zorluktaki gerçek trafikte sonuç farklı olabilir.

**Kazanç neden küçüldü?** Yönlendirme, pahalı modelden kaçınarak kazandırır. Büyük modelin çıktı fiyatı küçüğünkinin 13 katından 1,8 katına inince kaçınılacak masraf da azaldı. Modeller de değiştiği için iki deneyin farkının tamamı fiyata bağlanamaz.

**Uygulamada ne anlama geliyor?** Yönlendirici kurmadan önce eldeki modellerin fiyat farkına ve düşünme kipinin bedeline bakılmalı. Küçük modeli düşündürmek bir deneyde büyük modelden %92 ucuzdu, ötekinde %69 pahalıya geldi. Model kataloğu değiştiğinde yönlendirici de yeniden ölçülmeli.

**Neyi iddia etmiyoruz?** Öğrenen yönlendiricinin genel olarak işe yaramadığını, sonucun gerçek kullanıcı isteklerine taşındığını ve gecikme kazancının yoğun yük altında sürdüğünü göstermedik.

## 12. Sınırlılıklar

- **Sentetik veri.** Soruları bir dil modeli yazdı. Gerçek kullanıcı trafiği yok.
- **Büyük model, soruları ve doğru cevapları yazan modelle aynı.** Puanı kayırılmış olabilir. Bu, büyük modelle yapılan bütün kalite karşılaştırmalarını etkiler.
- **Fiyat farkı küçüldü.** Büyük modelin çıktı fiyatı küçüğünkinin yalnızca 1,8 katı. Kuralın kazancı %40 hedefinin sınırında, küçük bir fiyat değişikliği sonucu çevirebilir.
- **Doğrulama bölümü iki deneyde de kullanıldı.** Kuralın biçimi önceki deneyde görülen sonuçlardan sonra ana aday oldu. Bu yüzden doğrulama puanları iyimser olabilir. Bağımsız kanıt testten gelecek.
- **Kesilen yanıtlar var.** Düşünen küçük model sayısal yanıtların %9'unu 4.096 token sınırında bitiremedi.
- **Doğru cevaplarda gürültü var** (bölüm 4). Kalite ve AUROC sonuçları buna duyarlı, maliyet sonucu değil.
- **Karşılaştırma görevi eksik.** Karışımın %22'si yargıç puanını bekliyor.
- **Fiyat GPU süresi değildir.** Tek istek için yapılan GPU-saniye tahmininde kuralın düşüşü %59. Yoğun yükteki GPU payı ölçülemedi ([yöntem](olcumler/2026-12-23-1.6-gpu-gorunumu/README.md)).
- **Eşzamanlı yük ölçülmedi.** Sunucu aynı anda en çok iki istek kabul ediyor.

## 13. Yeniden üretim

Model yanıtları değişmez bir depoda tutuluyor. Önceki deneyin RQ1 tabloları bu depodan GPU ve model çağrısı olmadan, yeni indirilen bir kopyada 265 saniyede birebir üretildi. Bugünkü modellerin tabloları da aynı bilgisayarda, ana klasördeki kayıtlardan 339 saniyede birebir üretildi. Adımlar [kılavuzda](../runbooks/yeniden-uretim.md). Başka birinin başka bir bilgisayarda yapacağı deneme: `TODO(ölçülecek)`.

## 14. Sonuç

`TODO(ölçülecek)`. Test açıldıktan sonra yazılacak.
