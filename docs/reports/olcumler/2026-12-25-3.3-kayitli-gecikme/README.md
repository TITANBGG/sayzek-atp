# Politikaların gecikmesi, kayıtlı yanıtlardan (val)

**Tarih:** 25 Aralık 2026. **Görev:** 3.3 ön adımı. [Kurallar](../../../superpowers/specs/2026-12-25-recorded-latency-design.md) hesaptan önce yazıldı. 239 val sorusu, soru başına üç yanıt, yeni model çağrısı yok, test açılmadı.

**Sonuç:** Yükseltilmeyen isteklerin P95'i bütün politikalarda "hep büyük"ten kısa. Görev türü kuralında ortanca 1,7, P95 63 saniye; büyük modelde 10,0 ve 137 saniye. Bu, planlanan yük ölçümünün yerini tutmaz.

| Politika | Ortanca (sn) | P95 (sn) | P95 farkı, politika − B1 (sn) | Ölçüt |
| :--- | ---: | ---: | ---: | :--- |
| B1, hep büyük | 10,0 | 136,5 | – | – |
| Hep orta (düşünen küçük model) | 8,9 | 67,1 | −69,4 [−108,7; −24,0] | tutuyor |
| Görev türü kuralı | 1,7 | 62,6 | −74,0 [−119,0; −27,9] | tutuyor |
| B3c, iki aşamalı | 2,0 | 67,5 | −69,1 [−115,6; −23,3] | tutuyor |
| B4, cascade: yükseltilmeyen 221 istek | 1,0 | 4,4 | −132,1 [−163,8; −85,5] | tutuyor |
| B4, cascade: yükseltilen 18 istek | 44,0 | 382,1 | 245,6 [−82,7; 277,4] | belirsiz |

Hep küçük model 0,7 ve 4,4 saniye, ama kalite ölçütünü karşılamıyor. Bütün politikalar [tabloda](tablolar/latency.csv).

- **Yönlendirmenin kazancı ortancada.** Kural isteklerin çoğunu düşünmeyen küçük modele gönderdiği için ortanca, "hep orta"nın beşte birine iniyor. P95 neredeyse aynı kalıyor, çünkü yavaş isteklerin çoğu ikisinde de düşünen modele giden sayısal sorular.
- **Cascade'in bedeli yükseltilen isteklerde.** Kullanıcı önce küçük modeli, sonra ortayı, bazen büyüğü de bekliyor. 18 istek kesin bir sayı vermeye yetmiyor.

## Sınırlar

- **Yanıtlar farklı günlerde toplandı:** küçük 7 Aralık, büyük 8–10 Aralık, orta 22–24 Aralık. Süreye paylaşımlı sunucunun o günkü yoğunluğu da giriyor. Büyük model sınıflandırmada 1.000 token'ı ortalama 104, orta model 36 saniyede yazdı; bunun ne kadarının modelden, ne kadarının yoğunluktan geldiği ayrılamıyor.
- **Eşzamanlı yük ölçülmedi.** Plan 5–10 eşzamanlı istek istiyor. Büyük model Kaggle'a sığmıyor, EVREN en çok iki istek kabul ediyor. [14. karar](../../../proje-sahibi/21-ertelenen-kararlar.md) bunun için.
- İlk token süresi kayıtlı değil. Ağ geçidinin kendi payı eklenmedi.
- Karşılaştırma soruları yok, yargıç puanı bekliyor.
- Tahminli görev türü kuralının satırı, val'de etiketli kuralla aynı kararları verdiği için onun süresine embedding eklenerek hesaplandı.
