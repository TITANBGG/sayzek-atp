# Karşılaştırma paketinin tam denetimi: protokol

23 Aralık 2026'da, sorular bu denetim için okunmadan önce yazıldı. [Altın kontrolü protokolünün](2026-12-23-gold-check-design.md) 2. kuralı, rastgele örneklemde kusurlu payı %5'i geçen paketin bütün altınlarının okunmasını istiyor. Karşılaştırma paketi bu sınırı geçti ve okunmayan tek paket olarak kaldı.

## Neden altından çok maddeler önemli

Bu paketin puanı, cevabın karşıladığı puanlama maddelerinin payıdır. Geçme sınırı 80'dir ([`PREREG.md`](../../../PREREG.md) §2). Yargıç ve insan değerlendirici puanı maddelere göre verir, yargıç altın cevabı hiç görmez. Soruların çoğunda dört veya daha az madde var. Böyle bir soruda tek kusurlu madde, doğru ve eksiksiz bir cevabı bile sınıfta bırakır. Bu yüzden yalnızca altınlar değil, 1.507 maddenin her biri okunur.

## Kapsam

Eğitim ve doğrulama bölümündeki 392 karşılaştırma sorusu: 98 kaynak grubu, her grupta aynı üç kaynağa sorulan dört soru. Test bölümü kapsam dışıdır ve açılmaz.

## Adımlar

1. **Kör okuma.** Her grubun üç kaynağı ve dört sorusu, altın ve maddeler gösterilmeden okunur. Her soru için sorunun istediği her şeyi veren en kısa cevap, varsa savunulabilir başka cevap ve gerekirse not yazılır. Rastgele örneklemdeki 44 sorunun cevabı `5b72dcd` commit'inden aynen alınır.
2. **Dondurma.** Cevaplar altın ve maddeler açılmadan önce commit'lenir.
3. **Karşılaştırma.** Altınlar ve maddeler ancak bundan sonra okunur, sınıflar aşağıdaki kurallarla verilir.

Model yanıtlarına ve puanlara hiçbir adımda bakılmaz. Okuyan yapay zekâdır (Claude). Sonuç insan doğrulaması yerine geçmez, isabeti D1 ve D2'nin [kitteki](../../proje-sahibi/22-altin-kontrol-kiti.md) 44 karşılaştırma sorusuyla ölçülür.

## Altın sınıfları

| Sınıf | Anlamı |
| :--- | :--- |
| `dogru` | Sorunun istediği her şeyi veriyor ve kaynaklarla uyuşuyor |
| `eksik` | Yazdığı doğru, ama sorunun açıkça istediği bir bilgiyi atlıyor |
| `belirsiz` | Birden çok cevap savunulabilir, altın bunlardan biri |
| `yanlis` | Kaynaklarla ya da sorunun tek cevabıyla çelişiyor |

Kusurlu, önceki protokoldeki gibi `belirsiz` ve `yanlis` demektir. `eksik` ayrı sayılır.

## Madde sınıfları

| Sınıf | Anlamı |
| :--- | :--- |
| `gerekli` | Soru bu bilgiyi istiyor, madde de kaynaklarla uyuşuyor |
| `destek` | Soru istemiyor, ama istenen sonucun doğrudan dayanağı: kazananın kendi değeri, sorulan farkın iki terimi, "karşılaştırın" denen iki değerin farkı |
| `istenmeyen` | Doğru, ama soru istemiyor: elenen seçeneklerin değeri, istenmemiş kaynak adı, sorulmayan alan, sorudaki bilginin tekrarı |
| `tartismali` | Soru açık uçlu ya da iki türlü okunabiliyor, madde savunulabilir cevaplardan yalnızca birini kabul ediyor |
| `yanlis` | Kaynaklarla ya da doğru cevapla çelişiyor |

Sınır durumları:

1. Bir bilginin istenip istenmediğine sorunun sözüyle karar verilir. Dondurulmuş cevabımda yoksa ama soru açıkça istiyorsa madde `gerekli` sayılır ve benim atladığım not edilir.
2. Maddede birden çok bilgi varsa en sorunlu parça belirler. Sıra: `yanlis`, `tartismali`, `istenmeyen`, `destek`, `gerekli`.
3. "Karşılaştırın" diyen soru her tarafın değerini ister. "Hangisi en …" diyen soru yalnızca kazananı ister.
4. "Değerlendirin" ya da "gerekçelendirin" diyen soruda kaynakta duran asıl gerekçe `gerekli`, benzer ağırlıktaki birkaç gerekçeden birini şart koşan madde `tartismali` sayılır.
5. Kısa ve doğru bir cevabın kendiliğinden karşıladığı madde (örneğin "başka tekliften söz edilmez") `gerekli` sayılır.

## Ölçümler

Sayımlar bütün soruları kapsadığı için güven aralığı verilmez.

1. Altın ve madde sınıflarının dağılımı, zorluk düzeyine göre.
2. **Kısa doğru cevap geçebiliyor mu?** İki varsayımsal cevap puanlanır: yalnızca `gerekli` maddeleri karşılayan ve `gerekli` ile `destek` maddelerini karşılayan. Puanı 80'in altında kalan soru, doğru cevabı da sınıfta bırakıyor demektir. Bu ana ölçümdür, hiçbir model yanıtı gerektirmez.
3. **Kart N2 kuralının tek doğrulama ölçümü.** 68 doğrulama sorusunda etiket, en az bir `istenmeyen` madde olmasıdır. Kural değişmez, sonuç ne çıkarsa çıksın bir daha ölçülmez.
4. **Kendi tutarlılığım.** Eğitim bölümünden daha önce etiketlediğim 60 sorunun eski etiketi, bu denetimin etiketiyle karşılaştırılır. Eski etiketlere yeni sınıflar dondurulduktan sonra bakılır.

## Sonuçla ne yapılacak

- Var olan veri dosyaları değişmez. Sınıflar ayrı bir denetim dosyasına, önerilen madde ağırlıkları (`gerekli` için 1, diğerleri için 0) da oraya yazılır. Yargıç kodu ağırlıkları zaten destekliyor.
- Ağırlıkların kullanılması [21 numaralı dosyadaki](../../proje-sahibi/21-ertelenen-kararlar.md) 3. karara bağlıdır.
- İnsan kalibrasyonu maddeleri tek tek puanladığı için `istenmeyen`, `destek` ve `tartismali` maddeler sonradan ağırlıkla çıkarılabilir, sayfaların yeniden doldurulması gerekmez. Metni değişmesi gereken `yanlis` maddeler ise sayfalar gönderilmeden önce belirlenmelidir.
