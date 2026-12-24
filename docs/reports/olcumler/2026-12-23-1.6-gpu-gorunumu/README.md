# Faz 1.6 — GPU-saniye görünümü: ne söylenebilir, ne söylenemez?

> **Önceki katman tanımı (25 Aralık 2026).** Yöntem geçerli, ama orta katman değişti. Güncel sayılar [yeni raporun](../2026-12-24-1.4-orta-katman/README.md) `cost_views.csv` dosyasında.

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` val bölümünün puanlanabilir 239 sorusu, kayıtlı ilk yanıtlar. Yeni model çağrısı yapılmadı, test bölümü açılmadı, `PREREG.md` değişmedi.

`PREREG.md` §1, RQ1'in maliyet düşüşünün GPU-saniye olarak da raporlanmasını istiyor. İki görünüm var: tek bir isteğin kullandığı süre (izole) ve yoğun yükte istek başına düşen pay (amorti). Ölçümün Kaggle'da yapılması yazılı, ama büyük model oraya sığmıyor. Bu rapor, yeni bir ölçüm yapmadan ne söylenebileceğini hesaplıyor.

**Tek istekte düşüş %40'ın çok üstünde.** İki aşamalı yönlendirici (B3c) hep büyük modele göre %79, görev türü kuralı %74, cascade (B4) %87 daha az GPU süresi kullanıyor. Her soruyu düşünen küçük modele göndermek %81 azaltıyor.

**Yoğun yükte sayı değil, yalnızca eşik verebiliyoruz.** Büyük modelin token başına GPU süresi küçüğünkinin 1,1 katını aşarsa B3c, 1,4 katını aşarsa görev türü kuralı %40'ı geçer. Düşünen küçük model için eşik 1,9 kat, çünkü büyük model kadar çok token yazıyor. EVREN'in fiyatlarında bu oran 13–14, ama fiyat GPU süresi değildir.

## 1. Sonuçlar

| Politika | Tek istek, GPU-saniye / soru | B1'e göre düşüş | Gereken oran, fiyat listesiyle | Gereken oran, en elverişsiz |
| :--- | ---: | ---: | ---: | ---: |
| B1, hep büyük | 235,8 | — | — | — |
| B0, hep küçük | 2,8 | %98,8 | 0,30 | 0,64 |
| **Hep küçük, düşünerek** | **45,6** | **%80,7** | **1,85** | **1,94** |
| Hep orta, düşünerek | 39,8 | %83,1 | hiçbiri yetmez | hiçbiri yetmez |
| B3b, kNN | 15,5 | %93,4 | 0,70 | 1,50 |
| B3c, anahtar kelime kuralı | 123,4 | %47,7 | hiçbiri yetmez | hiçbiri yetmez |
| **B3c, iki aşamalı** | **48,7** | **%79,3** | **1,08** | **2,54** |
| **Görev türü kuralı, tahminli** | **61,5** | **%73,9** | **1,36** | **2,41** |
| Görev türü kuralı, kipi de seçen | 25,1 | %89,4 | 1,14 | 1,23 |
| **B4, cascade** | **31,4** | **%86,7** | **0,44** | **0,87** |
| B6, oracle (üst sınır) | 74,3 | %68,5 | 0,64 | 1,11 |

"Gereken oran", %40 düşüş için büyük modelin token başına maliyetinin küçüğünkinin en az kaç katı olması gerektiğidir. Cascade'de bu oran 1'in altında: büyük model token başına küçük kadar ucuz olsaydı bile cascade hedefi tutardı. Düşünen orta modele hiçbir oran yetmiyor, çünkü bu hesapta orta model büyük model kadar pahalı sayılıyor (bölüm 3).

Bütün politikalar [cost_views.csv](../2026-12-23-1.4-temel-cizgiler/tablolar/cost_views.csv) dosyasında. Tek istek görünümünün kalite–maliyet eğrisini B0, kNN, kipi de seçen kural ve düşünen orta ile küçük model oluşturuyor. Altındaki alan 87,64 (en fazla 100):

![Tek istekte GPU-saniye ile kalite. Yatayda B1'in GPU-saniyesinin yüzdesi, dikeyde B1'e göre puan farkı ve %95 güven aralığı](../2026-12-23-1.4-temel-cizgiler/tablolar/quality_cost_gpu.svg)

## 2. Tek istek görünümü nasıl hesaplandı?

EVREN'in sunucuları her yanıta bir imza ekliyor. İmza, modelin kaç GPU'ya bölündüğünü de yazıyor ([vLLM belgesi](https://docs.vllm.ai/en/v0.28.0/api/vllm/entrypoints/serve/utils/fingerprint/)): küçük model 2, orta 4, büyük 8. Yanıt süresini bu sayıyla çarptım. Politika, denediği her modelin süresini öder.

Bu bir üst tahmin, çünkü sunucular paylaşımlı ve süreye kuyruk da giriyor. Sonuç buna dayanıklı:

- Büyük model kayıtlı sürenin yarısında yanıt verseydi üç yönlendiricinin düşüşü sırasıyla %77, %73 ve %85, düşünen küçük modelinki %57 olurdu.
- Tek istekte süreyi neredeyse yalnızca yazılan token'lar belirler. Bu durumda gereken oran üç yönlendiricide de en çok 0,13. Yani büyük modelin token başına GPU süresi küçüğünkinin yedide biri olsaydı bile hedef tutardı. Düşünen küçük modelde ise 1,94.

## 3. Yoğun yükte neden yalnızca eşik var?

İstek başına düşen pay, aynı GPU'da kaç isteğin birlikte işlendiğine bağlı ve EVREN bunu bildirmiyor. Eşik hesabı ise yalnızca kayıtlı token sayılarını kullanıyor. Bilinmeyenler politikanın aleyhine sayıldı:

- Orta model büyük kadar, embedding modeli küçük kadar pahalı.
- Girdi token'ı, fiyat listesinde çıktı token'ının 0,3 katı. "En elverişsiz" sütunu, girdinin hiç sayılmadığı ve çıktıyla eşit sayıldığı durumlardan kötü olanı veriyor.

Fiyattaki 13–14 kat farkı GPU farkı saymıyorum. Çok büyük modeller yoğun yükte verimli çalışabiliyor: DeepSeek, V3 ve R1 için 8 GPU'luk düğüm başına saniyede yaklaşık 14.800 çıktı token'ı [yayımladı](https://github.com/deepseek-ai/open-infra-index/blob/main/202502OpenSourceWeek/day_6_one_more_thing_deepseekV3R1_inference_system_overview.md). Bizim iki modelimiz için böyle bir sayı yok.

## 4. Kaggle neden çözmüyor?

EVREN büyük modeli 8 GPU'da sunuyor, Kaggle'da 16 GB'lık iki GPU var. Orada yalnızca başka, daha küçük modeller ölçülebilir ve çıkan sayı bizim katmanlarımıza ait olmaz.

Önerim, raporda bu iki sonucu vermek ve Kaggle ölçümünden vazgeçmek. Bu `PREREG.md`'ye not gerektirdiği için [11. karar](../../../proje-sahibi/21-ertelenen-kararlar.md) olarak sana bıraktım.

## 5. Yeniden üretim

Tabloyu `uv run python scripts/reproduce.py --out-dir runs/<yeni-klasör>` öteki tablolarla birlikte üretir. Test koşusunda aynı tablo test sorularıyla çıkar.

## Uyarılar

- 239 küçük model yanıtının 87'sinde, düşünen küçük modelin 65'inde imza GPU sayısını yazmıyor. Bunları tek GPU saydım. İki GPU sayılsalar yönlendiricilerin düşüşü en çok 0,2 puan azalır, düşünen küçük modelinki %80,7'den %78,5'e, kipi de seçen kuralınki %89,4'ten %88,0'e iner. Bölüm 2'deki yarı süre hesabında iki GPU sayıldılar.
- Embedding çağrısının GPU süresi tek istek tahmininde yok. Eşik hesabında var.
- Bu val bölümü daha önce de kullanıldı. Buradan politika seçilmedi.

## Doğrulayamadıklarım

- GPU'ların türü. Modeller farklı kartlarda çalışıyorsa GPU-saniyeleri eşit değerde değildir.
- İmzadaki sayının gerçekten kopya başına GPU sayısı olduğu. vLLM belgesi "paralellik derecesi" diyor, EVREN'den doğrulamadım.
- Bölüm 2'deki yarı süre denemesi ve GPU sayısı denemesi tek seferlik hesaplar, `reproduce` çıktısında yok.

## Test edilmeyen varsayımlar

- Maliyetin token sayısıyla doğru orantılı artması.
- Test sorularındaki yanıt uzunluklarının val'dekine benzemesi.
