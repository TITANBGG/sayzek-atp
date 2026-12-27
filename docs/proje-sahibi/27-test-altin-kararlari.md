# 27. Test altınlarından 79'una karar ver

Senden şunu yapmanı istiyorum: test sorularının 79'unda kayıtlı doğru cevap (altın) şüpheli çıktı. Her birinde hangisinin doğru olduğuna bir insan karar versin. **Son tarih 3 Ocak 2027**, çünkü test 4 Ocak'ta dondurulacak. Yaklaşık 2–3 saat sürer.

**Neden:** Soruları altınları görmeyen ayrı ajanlar cevapladı ([rapor](../reports/olcumler/2026-12-28-1.2-test-altin-denetimi/README.md)). Yanlış altınla puanlanan test, doğru yanıt veren modeli haksız yere düşürür.

**Kim:** Sen ya da D1. Yönlendirici kodunu yazan kişi olmamalı.

1. `runs/human_validation/test_altin_kararlari.xlsx` dosyasını aç. 37 sayısal, 2 sınıflandırma, 19 ajan ve 21 karşılaştırma sorusu var.
2. Önce yalnızca soruyu oku ve kendi cevabını düşün. Sonra "Şu anki altın" ve "Önerilen cevap" sütunlarına bak.
3. Sarı "Kararın" hücresinde listeden seç: `altın doğru`, `öneri doğru`, `ikisi de olur` ya da `hiçbiri`. `hiçbiri` dersen doğrusunu yanındaki sütuna yaz.
4. Ajan satırlarında yalnızca **ilk adıma** karar ver. "Önerilen cevap"ta ` || ` işareti birden çok olası cevabı ayırır.
5. Dosyayı aynı adla `runs/human_validation/gelen/` klasörüne kaydet ve bana "27 numaralı dosyayı doldurdum" de.

Dosya test cevaplarını içeriyor. İnternete yükleme, form gönüllülerine gönderme.

- [ ] Dolduran kişi ve tarih: …
