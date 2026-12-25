# Kayıtlı yanıtlardan gecikme

25 Aralık 2026'da, politikaların süreleri hesaplanmadan önce yazıldı. Katmanların ayrı ayrı süreleri önceki raporlardan biliniyordu.

## Neden kayıttan?

Plan (3.3) gecikmeyi vLLM üzerinde, 5–10 eşzamanlı istekle ölçmek istiyor. Bu, eldeki sunucularla yapılamıyor: büyük model Kaggle'ın iki T4'üne sığmıyor, EVREN anahtar başına en çok iki eşzamanlı istek kabul ediyor. Depodaki her yanıtın süresi ise kayıtlı. Bu hesap planlanan ölçümün yerini tutmaz.

## Kurallar

- **Veri:** 239 val sorusu, RQ1 tablolarındaki politikalar ve kararlar. Politika ya da eşik seçilmez, test açılmaz, yeni model çağrısı yok.
- **Süre:** bir isteğin denediği katmanların kayıtlı sürelerinin toplamı. Embedding kullanan politikalara ADR-003'te ölçülen ortalama 0,35 saniye eklenir.
- **Yanıtlar:** soru başına üç yanıtın üçü de ayrı bir istek sayılır. Cascade'in yolu ilk yanıta bağlı olduğu için orada yalnızca ilk yanıt kullanılır.
- **Ağırlık:** yüzdelikler ön kaydın trafik ağırlıklarıyla hesaplanır.
- **Ölçüt (plan):** yükseltilmeyen isteklerin P95'i, "hep büyük"ün P95'inden yüksek olmasın. Yükseltme, bir yanıt beğenilmeyip üst katmana yeniden sorulmasıdır. Tek çağrılı politikalarda bütün istekler yükseltilmemiş sayılır.
- **Aralık:** P95 farkı için kaynak gruplarına göre kümeli bootstrap, 10.000 örnekleme, tohum 42. Ölçüt, farkın %95 aralığının üst sınırı 0'ı aşmıyorsa "tutuyor", alt sınırı 0'ın üstündeyse "tutmuyor", arada kalırsa "belirsiz" yazılır.
