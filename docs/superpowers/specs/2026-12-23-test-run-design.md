# Tek seferlik test koşusunun yolu (1.11)

23 Aralık 2026'da yazıldı. Test bölümü bu çalışmada açılmadı. Burada yalnızca o gün kullanılacak araçlar, kurallar ve prova var. Adım adım uygulama: [rq1-test-kosusu.md](../../runbooks/rq1-test-kosusu.md).

## Neden şimdi?

Test bir kez koşulacak ve ikinci deneme hakkı yok. Bugünkü araçlarla koşulamazdı:

1. Test dosyasını donduran, özetini alan bir adım yok.
2. `label_oracle.py` test sorularını bilerek reddediyor. Açılışın hangi izinle yapılacağı hiçbir yerde yazmıyor.
3. Yönlendirici istemlerin embedding'ini istiyor, ama onları üreten betik depoda yok.
4. Çıktılar "test okunmadı" bilgisini sabit yazıyor. Test koşusunda bu yanlış olur.

## Temel fikir

Analiz betikleri bugün "train'de eğit, val'de ölç" diye çalışıyor. Bütün eşikler train'de seçiliyor, val'de hiçbir şey seçilmiyor. Bu yüzden test koşusunda **test soruları val'in yerine geçiyor** ve analiz kodu değişmiyor. Böylece test günü ilk kez çalışan bir analiz kalmıyor: aynı kod val'de aylardır koşuyor.

## Kurallar

1. **Dondurma.** `frozen_test.py freeze` test dosyasını bir kez yazar ve özetini verir, var olan dosyanın üstüne yazmaz. Şunlardan biri varsa hiçbir şey yazmadan durur:
   - okunamayan bir satır, iki kez geçen ya da test bölümünden olmayan bir soru,
   - train ya da val ile ortak şablon veya kaynak,
   - kendi puanlayıcısından tam puan alamayan bir altın; yargıcın sayfasında ikiye bölünecek bir madde de buna girer,
   - train ve val'in her sorusunda dolu olup burada boş kalan bir alan. Örneğin ağırlığı unutulan bir karşılaştırma sorusu sessizce başka bir kuralla puanlanırdı.
2. **İzin, proje sahibinin açıklamalı git etiketidir.** `frozen_test.py check` şunları arar:
   - etiketin adı `PREREG.md` içinde yazıyor,
   - etiketten beri yalnızca `docs/` ve `configs/reproduce/` değişmiş,
   - `README.md` tablosundaki özet dosyanınkiyle aynı.
3. **Her açılış deftere yazılır.** `frozen_test.py open` izni denetler ve `docs/reports/test-acilislari.csv` dosyasına bir satır ekler. Aynı etiketle yeniden çalıştırmak yeni satır eklemez. Farklı bir etiket ikinci açılıştır ve raporda yazılır.
4. **Defterde satırı olmayan test dosyası puanlanmaz.** `frozen_test.py inputs` bu satırı arar.
5. **Testte hiçbir şey seçilmez.** Politikalar train'de aynı kodla yeniden eğitilir. Test boyutu hesabı (`test-size`) test sorularıyla çalışmayı reddeder.
6. **Yanıt toplamak sonuç görmek değildir.** Toplama, embedding ve yargıç adımları puan yazdırmaz. Yine de 2. kuraldaki izinden sonra başlarlar, çünkü ayarlar o anda sabitlenmiş olmalı.

## Bilerek yapılmayanlar

- **Hangi politikanın ana iddia olduğu araca yazılmadı.** Bu [1. karar](../../proje-sahibi/21-ertelenen-kararlar.md) ve `PREREG.md`'ye yazılacak.
- **Yeni sorular (4. kararın A seçeneği) dondurma aracına eklenmedi.** Seçilirse yeni soruların bölünmesi önce ayrıca sabitlenmeli.
- **Araç kötü niyete karşı korumaz.** Amaç kazayla açmayı önlemek ve her bakışı görünür kılmak.

## Bitti ölçütü

- Birim testleri yapay veriyle her kuralı ayrı ayrı sınıyor.
- Provada val soruları test yerine geçiyor ve bütün adımlar sırayla çalışıyor. Çıkan tablolar aynı kodla üretilen val tablolarıyla aynı.

## Provanın sonucu (23 Aralık 2026)

Prova, test sorusu içeren hiçbir dosyanın bulunmadığı ayrı bir depoda yapıldı.

| Adım | Sonuç |
| :--- | :--- |
| Dondurma | 307 soru yazıldı. Düşen 5, istemi değişen 0, altını değişen 11 |
| İzin | Etiket, `PREREG.md` notu ve README özeti yokken reddetti ve üç nedeni de yazdı. Üçü de varken izin verdi |
| Açılış defteri | İlk açılışta bir satır. Aynı etiketle ikincisinde yeni satır yok |
| Toplayıcı | Ağ yerine yalnızca sürüm yoklamasını yanıtlayan sahte bir sunucuyla çalıştı. 2.763 yanıtın hepsini depoda buldu, başka istek göndermedi |
| Depo denetimi | 15.750 yanıtın hepsi bulundu |
| Tablolar | Altı CSV dosyası val tablolarıyla bayt bayt aynı. JSON dosyasındaki tek fark `test_split_read` alanı |

Tablo zinciri yaklaşık dört dakika sürdü. Toplayıcı her başlangıçta deponun tamamını okuyor, 16.152 dosyada bu yaklaşık bir dakika.

**Altın denetimi.** Provadan sonra eklendi ve train ile val'in 1.750 sorusunda çalıştırıldı. Hepsi geçti, boş alan çıkmadı.

**Embedding.** 40 train istemi yeniden gömüldü (7.328 token, 0,0005 CR). 17 Aralık'taki vektörlerle en düşük kosinüs benzerliği 0,99985, 19'u birebir aynı. Oynama çok küçük ama sıfır değil. Bu yüzden train, val ve test aynı koşuda gömülecek.

Provanın gösteremediği şey: gerçek test sorularının içeriğinden doğacak sorunlar, örneğin beklenenden uzun yanıtlar ya da puanlanamayan bir altın.
