# Test altınlarının kör denetimi: protokol

28 Aralık 2026'da, test soruları okunmadan önce yazıldı. Dayanağı [21 numaralı dosyadaki](../../proje-sahibi/21-ertelenen-kararlar.md) 2. karar ve [`PREREG.md`](../../../PREREG.md) §8'in 4. notudur. Eğitim ve doğrulama bölümünde aynı işi [altın kontrolü](2026-12-23-gold-check-design.md) ve [karşılaştırma denetimi](2026-12-23-comparison-check-design.md) yaptı; sınıflar ve sınır kuralları onlardan aynen alınır.

## Kapsam

`v1_draft4` test bölümünden 852 soru: 264 sayısal, 196 sınıflandırma, 132 ajan, 260 karşılaştırma. Bilgi çıkarma dışarıdadır, çünkü eğitim ve doğrulama bölümündeki rastgele örneklemde kusur çıkmadı (0/56) ve %5 sınırı aşılmadı.

## Kim, neyi görüyor

- **Okuyucular**, bu iş için açılan ayrı yapay zekâ ajanlarıdır. Her biri tek paketi okur (karşılaştırmayı iki okuyucu bölüşür), yönlendirici geliştirmez. İnsan doğrulaması sayılmazlar.
- **Geliştirmeyi yürüten oturum** test sorularını, altınları ve okuyucu cevaplarını okumaz. Yalnızca sayıları görür.
- Model yanıtlarına ve puanlara kimse bakmaz. Yeni model yanıtı toplanmaz.

## Adımlar

1. **Dışa aktarma.** `scripts/blind_test_reading.py export` yalnızca soru metnini, ajan sorularında ayrıca araç tanımlarını yazar. Altın, puanlama maddesi, beklenen adımlar, zorluk düzeyi ve şablon bilgisi yazılmaz.
2. **Kör okuma.** Her soru için en doğrudan cevap, varsa savunulabilir başka cevaplar (` || ` ile ayrılır) ve gerekirse not yazılır.
3. **Dondurma.** Cevaplar commit'lenir. Betik, commit'lenmemiş cevap dosyasıyla altınları açmaz.
4. **Karşılaştırma.** Sayısal, sınıflandırma ve ajan paketlerinde betik yapar:

| Sonuç | Anlamı |
| :--- | :--- |
| `ayni` | Okuyucunun bütün cevapları altınla uyuşuyor |
| `belirsiz` | Altın, okuyucunun savunulabilir bulduğu birkaç cevaptan biri |
| `farkli` | Altın, okuyucunun cevapları arasında yok |

Sayısal cevapta resmî ±%1 toleransı, sınıflandırmada resmî etiket eşlemesi kullanılır. Ajanda ilk adım birebir karşılaştırılır.

5. **İkinci bakış.** Okuyucu `farkli` çıkan sorulara altını görerek döner. Altın yanlışsa `yanlis`, savunulabiliyorsa `belirsiz` der ve gerekçe yazar. Dondurulmuş cevaplar değişmez.
6. **Karşılaştırma paketi.** Okuyucu altınları ve maddeleri 3. adımdan sonra görür, iki sınıflamayı karşılaştırma protokolünün kurallarıyla yapar.

## Sonuçla ne yapılacak

- `farkli` çıkan bütün altınlara insan bakar. Karar insanındır, okuyucunun görüşü yanında durur.
- Var olan veri dosyaları değişmez. Kabul edilen düzeltmeler, test dondurulmadan önce yeni bir veri sürümüne yazılır.
- Paket başına oranlar eğitim ve doğrulama oranlarının yanında raporlanır. Yönlendirici, eşik ve hedefler bu sayılara göre değişmez.
