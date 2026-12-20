# Faz 1.7 · T02 çevrimiçi ve çevrimdışı doğrulama (19 Aralık 2026)

**Koşu hata sınırında erken durdu. Üç yapılandırma için de uyum kararı açık kaldı.** İlk 20 ölçüm isteğinin 2’si başarısız oldu (%10). Önceden belirlenen %5 sınırı aşıldığında yeni istek gönderimi durdu. Devam eden 5 istek de tamamlandığında 25 isteğin 21’i başarılı, 4’ü hatalıydı (%16). Başarısız istekler ve koşu tekrarlanmadı.

## Soru ve kapsam

Canlı ağ geçidinin seçtiği son katmanda alınan puan, aynı öğenin değişmez depodaki üç tekrarının ortalamasına ne kadar yakın? [19 Aralık’ta onaylanan T02 protokolü](../../../superpowers/specs/2026-12-17-t02-design.md) uyarınca birincil fark, çevrimiçi puan eksi bu ortalamadır. Uyum için birincil %95 güven aralığının tamamı [−3, +3] puan içinde kalmalıdır. Erken duruşta bu ölçütle karar verilmez.

TR-RouteBench `v1_draft4` doğrulama bölümünde her yapılandırma için 244 öğe hedeflendi. Bunların 84’ü çıkarım, 72’si sayısal, 52’si sınıflandırma ve 36’sı ajan göreviydi. Ertelenen 68 `comparison` öğesi kapsam dışında kaldı. T02 için test bölümü açılmadı. B1 her isteği büyük modele gönderdi. B3c [iki aşamalı yönlendiriciyi](../2026-12-17-1.4-yonlendirici-auroc/README.md), B4 [kalibre edilmiş cascade zincirini](../2026-12-17-1.5-cascade-kalibrasyon/README.md) kullandı.

- Koşu tarihi **19 Aralık 2026**, Git commit’i `11ebaf567c34a21e010aa4118c9c2fb41caebeaa`.
- Canlı kayıtlar `runs/t02-online-20261217/`, analiz `runs/t02-analysis-20261219/t02_analysis.json` içinde yer alıyor.
- `responses.jsonl` SHA-256 değeri `5314048b7f7f1d460c7b85369329633460844d5315c1993f172df9b8b90fdadb`. Dosyadan yeniden hesaplanan değer analizdeki `inputs.responses_sha256` ile eşleşti.

## Koşu özeti

| Yapılandırma | Tamamlanan | Başarılı | Hatalı | Başlatılmayan | Hedef | Başarılı öğelerde bağlı bileşen |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 4 | 2 | 2 | 240 | 244 | 2 |
| B3c | 8 | 6 | 2 | 236 | 244 | 6 |
| B4 | 13 | 13 | 0 | 231 | 244 | 11 |
| Toplam | 25 | 21 | 4 | 707 | 732 | — |

Her satırda başarılı, hatalı ve başlatılmayan isteklerin toplamı 244’tür. Üç revizyon denemesi başarılı oldu. Durma nedeni `stop=errors`. Dört hatanın tamamı büyük katmanda HTTP 503 olarak döndü. Telemetri bu hataları `upstream_overloaded` olarak kaydetti. HTTP 429, embedding hatası ve başarılı yedek yanıt sayıları sıfırdı.

## Kalite farkı ve tekrar 0 duyarlılığı

Yalnızca başarılı ve eşleşen yanıtlar puanlandı. Puanlayıcı v1.4, ajanlarda `first_step` kullanıldı. Paket ağırlıkları çıkarım, sayısal, sınıflandırma ve ajan sırasıyla 250, 200, 150 ve 100 birimdir. Analiz her yapılandırmada mevcut paketlerin ağırlıklarını yeniden ölçekledi. %95 güven aralıkları bağlı bileşenlere göre eşleştirilmiş 10.000 bootstrap tekrarıyla hesaplandı (tohum 42).

| Yapılandırma | Başarılı / hedef | Birincil fark (puan) | %95 GA | Durum | Tekrar 0 farkı (puan) | Tekrar 0 %95 GA |
| --- | ---: | ---: | --- | --- | ---: | --- |
| B1 | 2 / 244 | 0,00 | [0,00 – 0,00] | Değerlendirilmedi (`not_evaluated`) | 0,00 | [0,00 – 0,00] |
| B3c | 6 / 244 | 0,00 | [0,00 – 0,00] | Betimsel (`descriptive`) | 0,00 | [0,00 – 0,00] |
| B4 | 13 / 244 | 0,00 | [0,00 – 0,00] | Betimsel (`descriptive`) | 0,00 | [0,00 – 0,00] |

B1’de yalnızca bir çıkarım ve bir ajan görevi başarıyla tamamlandı. Sayısal ve sınıflandırma paketleri eksik kaldığı için tam makro uyumu değerlendirilemedi. B3c ve B4’te dört paket de temsil edildi. Başarılı 21 eşleşmenin her birinde fark sıfırdı. Bu nedenle yeniden örneklemede de tüm farklar sıfır kaldı. Aralıklar gözlenmeyen öğelerin belirsizliğini yansıtmıyor.

## Makro puanlar ve son katmanlar

| Yapılandırma | Çevrimiçi | Aynı katmanda çevrimdışı referans | Simülatörün kendi yolu | Çevrimiçi son katman | Çevrimdışı son katman (3 tekrar) |
| --- | ---: | ---: | ---: | --- | --- |
| B1 | 100,00 | 100,00 | 100,00 | 2 büyük | 6 büyük |
| B3c | 100,00 | 100,00 | 100,00 | 6 küçük | 18 küçük |
| B4 | 92,86 | 92,86 | 95,24 | 13 küçük | 38 küçük, 1 büyük |

B4’te 13 canlı yanıtın tamamı küçük katmanda sonlandı. Simülatör kendi kararlarıyla 39 tekrarın birinde büyük katmana çıktı. Bu yolda makro puan 95,24 oldu. Birincil karşılaştırmada canlı son katman sabit tutulduğunda her iki puan da 92,86 idi.

## Maliyet ve kota

Aynı başarılı öğelerde tüm sohbet basamaklarının maliyeti, simülatörün kendi yolundaki üç tekrarın ortalamasıyla karşılaştırıldı. CR hesabında `configs/models.yaml` fiyatları kullanıldı. Farklar çevrimiçi değerden çevrimdışı değer çıkarılarak hesaplandı.

| Yapılandırma | Çevrimiçi CR | Çevrimdışı CR | Fark (CR) | Çevrimiçi sohbet tokenı | Çevrimdışı sohbet tokenı | Sohbet farkı | Çevrimiçi embedding tokenı |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B1 | 0,009703 | 0,010052 | −0,000349 | 1.306,00 | 1.327,00 | −21,00 | 0,00 |
| B3c | 0,000702 | 0,000702 | 0,000000 | 595,64 | 771,53 | −175,89 | 1.224,00 |
| B4 | 0,001209 | 0,002109 | −0,000900 | 2.876,96 | 1.743,65 | +1.133,31 | 0,00 |

Tüm token değerleri ağırlıklıdır. Koşunun doğrulanmış toplamı **6.314,60** oldu. Bunun 4.778,60’ı sohbet, 1.489’u embedding ve 47’si revizyon denemeleriydi. Embedding toplamı, sohbet aşamasında hata alan iki B3c isteğinin 265 tokenını da içeriyor. Dört hatalı sohbet çağrısı için **23.193** tokenlık onaylanmamış rezerv (`unconfirmed`) kullanıma eklenmedi. Koşu sonunda etkin rezerv sıfırdı.

**Ağırlıklı token farkları önbellek kaynaklıdır, kaliteyle veya kararlarla ilgili değildir.** B4'ün 13 başarılı öğesinin her birinde canlı girdi ve çıktı token sayıları, depodaki küçük katman kayıtlarıyla birebir aynıdır. Örneğin `rb1-cls-024-02` her iki tarafta 184 girdi ve 3 çıktı token'ı verdi. Farkı EVREN'in önek önbelleği yaratıyor. Depodaki 1. ve 2. tekrarlarda aynı istem art arda gönderildiği için önbellek isabeti oluştu. Bu token'lar kotada %3 ağırlıkla sayıldı. Canlı koşuda B4 istekleri çoğunlukla soğuk önbellekle çalıştı. B4'teki +1.133,31 fark bu yüzden çıktı. B3c'deki −175,89 fark ise muhtemelen ters yönlü aynı etkidir. B3c ve B4 aynı küçük katman gövdesini birbirine yakın zamanda gönderdiği için B3c ısınmış önbellekten yararlanmış olabilir. Bu ikinci açıklama zamanlamadan çıkarılmıştır, doğrulanmadı. CR sütunları önbellek indirimini içermez ve bu etkiden bağımsızdır. CR'daki B4 farkı (−0,000900), simülatörün 39 tekrarın birinde büyük katmana çıkmasından kaynaklanıyor.

## B3c karar uyumu ve embedding sağlığı

| Sabit kararla aynı katman | Embedding hatası | Başarılı yedek | Kosinüs örnek sayısı | Ortalama kosinüs | En düşük kosinüs |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 6 / 6 | 0 | 0 | 6 | 0,999894 | 0,999878 |

Kosinüs değerleri 1’e yakındı. Karşılaştırılabilen altı kararın tamamı küçük katmandaydı. Büyük katmanda HTTP 503 alan iki B3c isteği karar ve kosinüs özetine girmedi.

## Sonraki adım

Bu koşu, aynı protokolle tekrarlanmayacak. Dört hatanın tamamı büyük katmanda kapasite kaynaklıydı (HTTP 503). Büyük katmana giden 6 isteğin 4'ü başarısız oldu. B1'in tüm istekleri büyük katmana gidiyor. Büyük katmanda aynı anda 4 istek çalışabiliyor. Aynı koşullarda yeni koşu da büyük olasılıkla erken durur. Tam küme için yeni bir koşu gerekir. Bu koşu yeni bir dizinde yapılmalı ve mevcut kayıtların üzerine yazılmamalı. Koşudan önce tasarıma yazılı bir protokol değişikliği eklenmelidir. Değişikliğin gerekçesi erişilebilirliktir, kalite sonucu değildir. Görülen 21 farkın tamamı sıfırdır. Değişiklik, kısmi koşudan sonra yapıldığı açıkça belirtilerek kaydedilir. Aday değişiklikler şunlardır.

- HTTP 503 ve 429 kapasite yanıtları hata sayılmaz. Bunlar sınırlı beklemeyle yeniden denenir ve her deneme kaydedilir.
- Büyük katmana aynı anda en çok bir istek gönderilir.
- Yapılandırmaların ortak istemlerle birbirinin önbelleğini ısıtması ağırlıklı token karşılaştırmasını etkiler. Bu durum ya sıralamayla engellenir ya da raporda ayrıca belirtilir.

Değişikliğin kabulü proje sahibinin kararıdır. Bu karar verilene kadar Faz 1.7 açık kalır.

## Uyarılar

- Erken duruş nedeniyle Faz 1.7 açık kaldı. Üç yapılandırmanın da 244 öğelik doğrulama kümesi üzerindeki uyumu henüz belirlenemedi. Başarılı alt kümeler farklı olduğundan bu tablolardan yapılandırmalar arası üstünlük çıkarılamaz.
- Çevrimiçi ve çevrimdışı ağırlıklı token farkları önek önbelleği isabetlerinden kaynaklanıyor (bkz. Maliyet ve kota). Ham token sayıları B4'ün 13 öğesinde birebir aynıdır.
- Ön kontroller geçti. Pilot bölünme denetiminde bileşen sayısı, payı ve bölünme oranlarıyla ilgili 9 uyarı vardı. RouteBench sıkı denetiminde uyarı ve ihlal yoktu. Testlerde `AUD-RES-01` beklenen başarısızlık olarak kaldı. Zemberek 57 `notifyAll()` kullanımdan kaldırma uyarısı verdi. Betiklerin mypy kontrolü `sayzek.cli` bölümünün kullanılmadığını bildirdi.

## Doğrulayamadıklarım

- B3c'nin önbellek isabetlerinin B4 isteklerinden geldiği doğrulanmadı. Bu açıklama yalnızca zamanlamaya ve ortak gövdeye dayanıyor.
- HTTP 503 dönen dört çağrının gerçek token kullanımı ve embedding birim fiyatı `TODO(ölçülecek)`. Embedding için CR tutarı eklenmedi.

## Test edilmeyen varsayımlar

- Başarılı yanıtların 244 öğenin tamamını temsil ettiği ve B3c karar uyumunun diğer katmanlarda da sürdüğü sınanmadı.
