# Faz 1.7 · T02 ikinci canlı doğrulama (19–20 Aralık 2026)

> **Güncelleme (23 Aralık 2026):** Aynı canlı yanıtlar düzeltilmiş altınlarla yeniden puanlanınca B1, B3c ve B4'ün **üçü de uyumlu** çıktı. Aşağıdaki sayılar eski altınlara ait; güncel tablo [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).

**B4 uyumlu. B1 ve B3c için ±3 puanlık eşdeğerlik gösterilemedi.** Üç yapılandırmanın da ortalama farkı birincil marjın içinde kaldı. Ancak B1’in %95 güven aralığı −3 puan sınırını 0,2679 puan, B3c’ninki 0,0199 puan aştı. İkinci koşu erken durmadan tamamlandı. 732 ölçüm isteğinin 727’si puanlandı.

## Soru ve kapsam

Canlı ağ geçidinin seçtiği son katmandaki puan, aynı öğenin aynı katmanda saklanan üç tekrarının ortalamasına ne kadar yakın? B1 her zaman büyük modeli, B3c iki aşamalı yönlendiriciyi (aday 26), B4 ise kalibre edilmiş cascade zincirini kullandı.

[İlk koşu](../2026-12-19-1.7-t02-online/README.md) 25 istekte dört HTTP 503 hatasıyla durdu. Kısmi sonuçlar görüldükten sonra, ikinci koşudan önce [Değişiklik 1 · Kapasite hataları](../../../superpowers/specs/2026-12-17-t02-design.md#değişiklik-1--kapasite-hataları-19-aralık-2026-sahip-onaylı) onaylandı. Büyük katmanda aynı anda tek çağrı çalıştı. Betik yalnızca sohbet çağrılarındaki 503 ve 429 kapasite yanıtlarını sınırlı beklemeyle yeniden denedi. Ham token karşılaştırması eklendi. İki koşunun kayıtları ayrı tutuldu. Bu raporda yalnızca ikinci koşu değerlendirildi.

TR-RouteBench `v1_draft4` doğrulama bölümünden 84 çıkarım, 72 sayısal, 52 sınıflandırma ve 36 ajan görevi seçildi. Çözülemezler dahil 244 öğe kullanıldı. Ertelenen 68 `comparison` öğesi dışarıda kaldı. T02 için test bölümü açılmadı. Gövdeler, öğeler, tohumlar, eşikler, uyum ölçütü ve %5 hata kuralı korundu.

- Koşu başlangıcındaki Git commit’i `e5e932f8a5eee3d4d91909e08c7f4c0c8704e9cd`. Koşu sırasında eklenen günlük eşitleme commit’i `5b77429` aynı dosya ağacına sahip.
- Canlı kayıtlar `runs/t02-online-r2-20261219/`, analiz `runs/t02-analysis-r2-20261220/t02_analysis.json` içinde.
- `responses.jsonl` için hesaplanan SHA-256 değeri `116f4f6cb15803836a11178b83468ca90f2f49c432e1e1a8d5eb56cc57d0b545`. Bu değer analizdeki `inputs.responses_sha256` ile eşleşti.

## Koşu özeti

19 Aralık 17.24.33’te başlayan süreç 20 Aralık 02.23.00’te özet dosyasını yazdı (TSİ). Toplam süre **8 saat 58 dakika 27 saniye**. Koşu `stop=null` ile tamamlandı. Revizyon denemelerinin üçü de başarılıydı. Beş ölçüm isteği büyük katmanda HTTP 504 ile sonlandı (%0,68). Bu hatalar yeniden denenmedi.

| Yapılandırma | Başarılı | Hatalı | Başlatılmayan | Hedef | Kapasite denemesi | Bekleme (sn) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 240 | 4 | 0 | 244 | 193 | 9.675 |
| B3c | 244 | 0 | 0 | 244 | 10 | 210 |
| B4 | 243 | 1 | 0 | 244 | 17 | 1.035 |
| Toplam | 727 | 5 | 0 | 732 | 220 | 10.920 |

Her yapılandırmada başarılı, hatalı ve başlatılmayan isteklerin toplamı 244. B1’de iki sınıflandırma ve iki sayısal görev, B4’te bir sayısal görev puanlanamadı. Başarılı eşleşmelerin her yapılandırmada 52 bağlı bileşeni ve dört paketi de kapsadığı doğrulandı.

Tüm kapasite denemeleri büyük katmandaydı. Toplam bekleme 3 saat 2 dakika, tek çağrı için en yüksek birikimli bekleme 825 saniyeydi. Tablodaki sayılar hatalı istekleri de kapsıyor. Analiz JSON’unda başarılı öğeler için sayılan 210 yeniden denemeye, sonunda HTTP 504 alan iki B1 isteğinin 10 denemesi eklenince koşu özetiyle aynı toplam elde ediliyor.

## Birincil fark ve tekrar 0 duyarlılığı

Fark, çevrimiçi puan eksi canlı son katmanın çevrimdışı puanıdır. Birincil referans üç tekrarın ortalaması, duyarlılık referansı yalnızca tekrar 0’dır. Puanlar 0–100 ölçeğindedir. Çıkarım, sayısal, sınıflandırma ve ajan paketlerinin ağırlıkları sırasıyla 250, 200, 150 ve 100 birimdir. İki taraflı %95 güven aralıkları bağlı bileşenler üzerinden 10.000 eşleştirilmiş bootstrap tekrarıyla hesaplandı (tohum 42).

| Yapılandırma | Birincil fark | %95 GA | Birincil durum | Tekrar 0 farkı | Tekrar 0 %95 GA | Tekrar 0 durumu |
| --- | ---: | --- | --- | ---: | --- | --- |
| B1 | −0,7967 | [−3,2679 / +1,5040] | Uyumsuz (`disagree`) | +0,0634 | [−2,5329 / +2,4972] | Uyumlu |
| B3c | −1,0857 | [−3,0199 / +0,2920] | Uyumsuz (`disagree`) | −1,2057 | [−3,1709 / 0,0000] | Uyumsuz |
| B4 | −0,2564 | [−0,9418 / +0,5023] | Uyumlu (`agree`) | 0,0000 | [0,0000 / 0,0000] | Uyumlu |

Köşeli parantezler alt ve üst sınırı gösterir. Uyum için birincil aralığın tamamı [−3, +3] içinde kalmalıdır. B1 yalnızca tekrar 0 karşılaştırmasında bu koşulu sağladı. Duyarlılık sonucu birincil kararı değiştirmedi. Uyumsuzluk, gerçek kaybın 3 puandan büyük olduğunu kanıtlamaz.

## Makro puanlar ve son katmanlar

| Yapılandırma | Çevrimiçi | Çevrimdışı aynı katman | Simülatörün kendi yolu | Canlı küçük / orta / büyük | Çevrimdışı küçük / orta / büyük (3 tekrar) |
| --- | ---: | ---: | ---: | ---: | ---: |
| B1 | 85,2116 | 86,0082 | 86,0082 | 0 / 0 / 240 | 0 / 0 / 720 |
| B3c | 84,5206 | 85,6064 | 85,6064 | 158 / 32 / 54 | 477 / 102 / 153 |
| B4 | 79,2707 | 79,5271 | 80,0636 | 226 / 2 / 15 | 678 / 3 / 48 |

Çevrimdışı dağılımlar simülatörün her tekrarda kendi seçtiği son katmanı gösterir. B4’te bu yolun makro puanı 80,0636 iken canlı katmanlar sabit tutulduğunda çevrimdışı puan 79,5271 oldu.

Ajan görevleri puanlayıcı v1.4 ile `first_step` kuralına göre değerlendirildi. Üç yapılandırmanın her birinde 36 yanıtın tamamında `tool_calls` vardı. İlk adımda 100 puan alan yanıt sayısı B1’de 29, B3c’de 33 ve B4’te 30 oldu. Sistematik sıfır puan gözlenmedi.

## B3c karar uyumu ve embedding sağlığı

| Sabit kararla aynı katman | Embedding hatası | Başarılı yedek | Kosinüs örnek sayısı | Ortalama kosinüs | En düşük kosinüs |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 240 / 244 (%98,36) | 4 | 4 | 240 | 0,999897 | 0,999531 |

Dört embedding zaman aşımının tamamında büyük model yanıt verdi. Sabit karar iki öğede küçük, birinde orta, birinde zaten büyüktü. Böylece dört karar farkının üçü yedeklemeyle açıklandı.

**Dördüncü farkta embedding başarılıydı.** Sabit karar orta, canlı karar küçük katmandı. Küçük modelin yeterlilik puanı kayıtta 0,499300, canlıda 0,500811 idi. Puanlar 0,50 eşiğinin iki tarafında kaldı. O öğede kosinüs benzerliği 0,999864’tü.

## Maliyet ve kota

Yalnızca başarılı eşleşmelerde bütün sohbet basamakları toplandı. Çevrimdışı sütunlar aynı öğelerde simülatörün kendi yolundaki üç tekrarın ortalamasıdır. Farklar çevrimiçi değerden çevrimdışı değer çıkarılarak hesaplandı. CR tutarları `configs/models.yaml` fiyatlarıyla hesaplandı ve önek önbelleği indirimi içermiyor.

| Yapılandırma | Çevrimiçi CR | Çevrimdışı CR | CR farkı | Canlı ham token | Çevrimdışı ham token | Ham fark | Göreli fark |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 2,293000 | 2,039893 | +0,253107 | 187.939 | 172.723,67 | +15.215,33 | +%8,81 |
| B3c | 1,008576 | 0,749596 | +0,258980 | 128.609 | 113.410,67 | +15.198,33 | +%13,40 |
| B4 | 0,384673 | 0,379914 | +0,004758 | 93.124 | 92.949,00 | +175,00 | +%0,19 |

Ham token, girdi ve çıktının toplamıdır. B1’de iki tarafta da 73.476 girdi tokenı vardı. Farkın tamamı çıktıdan geldi (114.463 ve 99.247,67). B3c’de canlı girdiler 170 token daha az, çıktılar 15.368,33 token daha fazlaydı. B4’te toplam ham fark %0,19 ile sınırlı kaldı.

| Yapılandırma | Canlı ağırlıklı sohbet | Çevrimdışı ağırlıklı sohbet | Ağırlıklı fark | Canlı ağırlıklı embedding |
| --- | ---: | ---: | ---: | ---: |
| B1 | 187.939,00 | 172.723,67 | +15.215,33 | 0,00 |
| B3c | 127.119,08 | 91.661,97 | +35.457,11 | 50.906,00 |
| B4 | 91.727,20 | 59.136,09 | +32.591,11 | 0,00 |

Ağırlıklı token kota hesabında kullanılır. Önek önbelleğinden gelen girdi %3 ağırlık taşır. Ham farkın üzerindeki ek fark B3c’de 20.258,77 ve B4’te 32.416,11 tokendir. B1’de iki tarafta da önbellekten girdi yoktu. Bu nedenle B1’in ham ve ağırlıklı farkı aynıdır. Yuvarlama öncesi değerler kullanıldı.

**Doğrulanmış toplam 458.047,28 ağırlıklı token** oldu. Başarılı sohbetler 406.785,28, başarısız B4 isteğinin ilk iki basamağı 309, embedding çağrıları 50.906 ve üç revizyon denemesi 47 token kullandı. Onaylanmamış 35.639 tokenlık rezervin 29.328’i beş büyük model çağrısına, 6.311’i dört embedding zaman aşımına aitti. Bu rezerv tüketime eklenmedi.

## Yorum

B1 ve B3c için eşdeğerlik gösterilemedi. **Hipotezler** arasında tek canlı örneğin üç tekrarlık ortalamadan örnekleme varyansı nedeniyle ayrılması ve kapasite denemelerinin çağrı zamanlamasını değiştirmesi var. B4’te canlı araç şeması denetiminin bazı katman seçimlerini değiştirmiş olması ayrı bir hipotezdir. Bu koşu bu etkileri birbirinden ayırmıyor.

## Uyarılar

- B1’de 4, B4’te 1 HTTP 504 yanıtı kalite ve maliyet karşılaştırmasının dışında kaldı. Yapılandırmalara göre başarılı öğe kümeleri farklıdır.
- B3c’de bir karar farkı embedding hatası olmadan oluştu. B1 ve B3c’de ham token sayıları beklenenden fazla ayrıştı. Bu bulgular üzerine kod, eşik veya ölçüt değiştirilmedi.
- Ön kontrollerde pilot bölünme denetimi 9 uyarı verdi. Sıkı RouteBench denetiminde ihlal ve uyarı yoktu. `AUD-RES-01` beklenen başarısızlık olarak kaldı. Zemberek 57 `notifyAll()` kullanımdan kaldırma uyarısı verdi. Betiklerin mypy kontrolü kullanılmayan `sayzek.cli` bölümünü bildirdi.

## Doğrulayamadıklarım

- Kullanım bilgisi alınamayan çağrıların gerçek tüketimi ve embedding birim fiyatı `TODO(ölçülecek)`. Embedding için CR tutarı eklenmedi.
- Kapasite denemeleri için 429 ve 503 ayrımı kayıtlarda bulunmuyor. Önek önbelleği isabetlerini hangi önceki çağrının sağladığı doğrulanamadı.

## Test edilmeyen varsayımlar

- Sonuçların ertelenmiş `comparison` paketine veya test bölümüne genellenebilirliği sınanmadı.
