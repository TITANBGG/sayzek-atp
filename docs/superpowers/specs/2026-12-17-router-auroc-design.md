# Faz 1.4 yönlendirici ayrımı için seçim protokolü · 17 Aralık 2026

## Veri ve değerlendirme

- Başlangıç sürümü `29ebe83`. Önceki iki aşamalı modelin tek doğrulama bakışı var. Araştırma sorusu, küçük katmanın yeterliliğini daha iyi sıralarken kalite ve maliyet koşullarını koruyabilmek.
- Yalnızca v1_draft4 eğitim üyeliği ve kayıtlı çıktılar kullanılır. Önce 1 numaranın beş katındaki ilk aşama amaç değeri, son güncellemelerdeki değişim, katsayı normu, paket AUROC'ları ve doğru tekrar sayıları incelenir.
- `build_grouped_folds` tüm eğitim öğelerinde, 5 kat, tohum 42. Şablon ve kaynak bileşenleri birlikte tutulur. Her katın çözümü olan ve puanlanabilen eğitim satırları o katın tüm dönüşümlerini, sınıf ağırlıklarını ve modellerini belirler. Girdi yalnızca önbellekteki istem embedding'i ve yetenek denetimi için istek bağlamıdır.
- `comparison` ertelenir. `unsolvable` yalnız değerlendirmede yer alır. Değerlendirme hedefi her zaman resmi v1.4 oracle etiketinin `small` olmasıdır. Üç tekrarda başarı oranı yumuşak eğitim hedefidir. `em_f1` için en az 80, diğer puanlanan görevlerde 100 gerekir. Ağırlıklı lojistik kayıpta pozitif ve negatif kütle ayrı ayrı dengelenir.
- İkinci aşama koşullu orta/büyük ayrımını sert etiketlerle öğrenir. `tier_l2=0.1`, iki aşama aynı dönüşümü ve optimizasyon ayarlarını kullanır. Küçük katman eşiği her adayda 0,50. Sayısal kütüphaneler tek iş parçacığı kullanır.
- Havuzlanmış kat dışı AUROC, kat AUROC'larının aritmetik ortalaması ve anakütle standart sapması raporlanır. Değişmez depodan bir kez okunan öğe × katman × üç tekrar tablosunda ajanlar `first_step` ile puanlanır. Ana analizle aynı şekilde yönlendirme kararı öğenin kayıtlı tekrar indeksinde değerlendirilir. Makro skor geçici olarak kalan paketlere ölçeklenir. Yanıt maliyeti toplam CR'dir. Karşılaştırma aynı örneklerde hep büyük modelle yapılır.

## Önceden belirlenen 40 yapılandırma

L2 birim uzunlukta embedding'dir. Z, L2'den sonra sütunları standartlaştırır ve boyut sayısının kareköküne böler. P, L2'den sonra ortalamayı çıkarır ve belirtilen sayıda temel bileşene izdüşürür. k belirtilen satırlarda ilk aşama skoru, lojistik skor ile kosinüs benzerliğine göre en yakın k örneğin sıcaklıklı, sınıf dengeli yeterlilik skorunun aritmetik ortalamasıdır. Bu seçim tek istek üzerinde de çalışır. Eşit benzerlikte eğitim sırası korunur.

| No | Hedef | Dönüşüm | small_l2 | Adım | Öğrenme hızı | k | Sıcaklık |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | sert | L2 | 0.1 | 200 | 0.5 | — | — |
| 2 | sert | L2 | 0.001 | 600 | 1.0 | — | — |
| 3 | sert | L2 | 0.01 | 200 | 0.5 | — | — |
| 4 | sert | L2 | 1 | 200 | 0.5 | — | — |
| 5 | sert | L2 | 10 | 200 | 0.05 | — | — |
| 6 | sert | Z | 0.001 | 600 | 1.0 | — | — |
| 7 | sert | Z | 0.01 | 200 | 0.5 | — | — |
| 8 | sert | Z | 0.1 | 200 | 0.5 | — | — |
| 9 | sert | Z | 1 | 200 | 0.5 | — | — |
| 10 | sert | P32 | 0.001 | 600 | 1.0 | — | — |
| 11 | sert | P32 | 0.01 | 200 | 0.5 | — | — |
| 12 | sert | P128 | 0.001 | 600 | 1.0 | — | — |
| 13 | sert | P128 | 0.01 | 200 | 0.5 | — | — |
| 14 | sert | P256 | 0.001 | 600 | 1.0 | — | — |
| 15 | sert | P256 | 0.01 | 200 | 0.5 | — | — |
| 16 | sert | L2 | 0.01 | 200 | 0.5 | 8 | 0.03 |
| 17 | sert | L2 | 0.01 | 200 | 0.5 | 32 | 0.03 |
| 18 | sert | L2 | 0.01 | 200 | 0.5 | 32 | 0.1 |
| 19 | sert | L2 | 0.01 | 200 | 0.5 | 128 | 0.03 |
| 20 | sert | L2 | 0.01 | 200 | 0.5 | 128 | 0.1 |
| 21 | yumuşak | L2 | 0.1 | 200 | 0.5 | — | — |
| 22 | yumuşak | L2 | 0.001 | 600 | 1.0 | — | — |
| 23 | yumuşak | L2 | 0.01 | 200 | 0.5 | — | — |
| 24 | yumuşak | L2 | 1 | 200 | 0.5 | — | — |
| 25 | yumuşak | L2 | 10 | 200 | 0.05 | — | — |
| 26 | yumuşak | Z | 0.001 | 600 | 1.0 | — | — |
| 27 | yumuşak | Z | 0.01 | 200 | 0.5 | — | — |
| 28 | yumuşak | Z | 0.1 | 200 | 0.5 | — | — |
| 29 | yumuşak | Z | 1 | 200 | 0.5 | — | — |
| 30 | yumuşak | P32 | 0.001 | 600 | 1.0 | — | — |
| 31 | yumuşak | P32 | 0.01 | 200 | 0.5 | — | — |
| 32 | yumuşak | P128 | 0.001 | 600 | 1.0 | — | — |
| 33 | yumuşak | P128 | 0.01 | 200 | 0.5 | — | — |
| 34 | yumuşak | P256 | 0.001 | 600 | 1.0 | — | — |
| 35 | yumuşak | P256 | 0.01 | 200 | 0.5 | — | — |
| 36 | yumuşak | L2 | 0.01 | 200 | 0.5 | 8 | 0.03 |
| 37 | yumuşak | L2 | 0.01 | 200 | 0.5 | 32 | 0.03 |
| 38 | yumuşak | L2 | 0.01 | 200 | 0.5 | 32 | 0.1 |
| 39 | yumuşak | L2 | 0.01 | 200 | 0.5 | 128 | 0.03 |
| 40 | yumuşak | L2 | 0.01 | 200 | 0.5 | 128 | 0.1 |

## Durma ve seçim

Havuzlanmış AUROC en az 0,758 olmalı. Bu sınırı geçen aday yoksa yeni doğrulama bakışı yapılmaz. Makro skoru B1 − 3'e ulaşan ve yanıt maliyeti B1'in en çok %60'ı olan adaylar arasından bu sınırı geçen en iyi üçü seçilir. Sıralama azalan havuzlanmış AUROC, artan maliyet ve artan numara sırasındadır. Uygun aday yoksa önceki model korunur.

Finalist listesi ayrı bir commit ile sabitlendikten sonra her finalist bir kez değerlendirilir. Kalite ve maliyet koşullarını koruyan ve önceki doğrulama AUROC'unu aşan finalistlerden en yüksek AUROC'lu olanı ana analize girer. Eşitlikte eğitim sırası kullanılır. Aksi durumda önceki model kullanılır. 0,80 hedefi ayrıca raporlanır. Ana analiz önceki sabit Pareto ve AUC serisini korur. Yeni politika ek satırdır. Aynı kararlar maliyet görünümünde ve duyarlılık alt kümesinde yeniden kullanılır. Mevcut politikanın dosya özeti denetimi teknik yeniden üretimdir.

## Doğrulama öncesi sabitlenen finalist listesi

Yalnızca **26 numaralı aday** doğrulamaya girecek. Yumuşak hedef, Z dönüşümü, `small_l2=0.001`, 600 adım, öğrenme hızı 1 ve eşik 0,50 kullanıyor. Beş katın havuzlanmış AUROC'u 0,76000033, makro skoru 84,6397 ve maliyeti 2,75555 CR. B1 eğitim referansı 83,4466 puan ve 10,05764 CR. Diğer 39 aday 0,758 sınırının altında kaldı. Bu listede önceki modele ek bir doğrulama bakışı planlandı.

Eğitim sonucu `runs/auroc-train-20261217/cv.json` SHA-256 özeti `a436cfb1ed7f665ec81ac03da2d66afd71e4af65dbef30163b11ffce4d89d19c`.
