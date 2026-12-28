# RQ3 parafrazları: yazma ve kör denetim kuralları

28 Aralık 2026 · Hiçbir parafraz yazılmadan önce sabitlendi

RQ3 akışındaki parafraz isteklerinin altın cevabı olması için, eğitim sorularına parafraz yazılıyor ([9. karar A](../../proje-sahibi/21-ertelenen-kararlar.md), `PREREG.md` §8 not 9, [provanın 5. ve 6. bölümü](../../reports/olcumler/2026-12-23-3.1-rq3-provasi/README.md)). Parafraz, sorunun altın cevabını olduğu gibi devralır. Bu yüzden anlamı değiştiren tek bir sözcük, doğru yanıtı yanlış saydırır.

## 1. Hangi sorular?

- Yalnızca eğitim bölümü. Doğrulama ve test açılmaz.
- Çıkarım, sayısal ve sınıflandırma. Ajan soruları araç taşıdığı için önbelleğe girmez. Karşılaştırma sorularının hem puanı yok hem neredeyse hepsi önbelleği atlayacak kadar uzun.
- Ağ geçidinin uygunluk kuralını (`assess_eligibility`) geçen ve altını olan sorular: 810 tane.
- **150 soru parafraz, 50 başka soru kontrol tuzağı** alır. Paketlerin payı 810 soruluk havuzdaki gibidir. Aynı şablon ya da kaynaktan gelen sorular olabildiğince seyrek seçilir: her bağlı bileşenden sırayla birer soru. Tohum 42. Zorluğa, modellerin yanıtına ve altına bakılmaz.

## 2. Ne yazılır?

Her soruda yalnızca **isteğin satırı** değişir. Belge, sınıflandırılacak metin, seçenekler ve "yalnızca cevabı yaz" satırı aynen kalır, çünkü kullanıcı aynı belgeyi yeniden gönderir.

| Paket | Değişen satır |
| :--- | :--- |
| Çıkarım | `Soru:` satırı |
| Sayısal | Problemin metni |
| Sınıflandırma | Yönerge. İçindeki "Yalnızca etiketi yaz; başka kelime ekleme." cümlesi aynen kalır |

Soru başına bir parafraz yazılır. Yarısı `yakin` (birkaç sözcük değişir), yarısı `uzak` (başka fiil, başka cümle yapısı). Hangisinin yazılacağını tohum belirler. Kontrol tuzağı da parafraz gibi yazılır, ama doğru yanıtı değiştirecek **tek** bir anlam farkı taşır: başka bir sayı, kişi, yön, olumsuzluk ya da sorulan büyüklük.

Yazan ajan altınları ve model yanıtlarını açmaz. *(Tasarım sırasında istem biçimini görmek için 9 örnek sorunun altını ekrana geldi. Bu sorular seçimden çıkarılır.)*

**Kodun denetledikleri.** Satır tek satırdır, özgün satırdan noktalama dışında farklıdır ve yeni istem önbellek uygunluğunu korur. Parafrazda geçen rakamlı sayılar özgün satırdakilerle aynıdır. Yeni istem havuzdaki başka hiçbir soruyla aynı değildir.

## 3. Kör denetim

Yazan ajan denetleyemez. Ayrı bir oturum, karıştırılmış 200 çifti görür. Çiftlerin hangisinin tuzak olduğu, dosyada kaç tuzak bulunduğu ve soru kimlikleri verilmez. Her çift için tek soru vardır:

> Birinci isteğe verilen doğru yanıt, tek kelimesi değişmeden ikinci isteğin de doğru yanıtı olur mu?

Yanıt `evet`, `hayir` ya da `belirsiz`. Parafraz yalnızca `evet` alırsa kalır. Atılan parafraz düzeltilmez ve yerine yenisi yazılmaz, sayısı pakete göre raporlanır. Denetleyen 200 satırın hepsini yanıtlar; eksik ya da iki kez yazılmış satır varsa kod dosyayı reddeder.

**Denetim ancak iki koşul da sağlanırsa geçerlidir:**

1. 50 tuzaktan en az 45'i `hayir` ya da `belirsiz` alır. Daha azı, denetleyenin farkları kaçırdığını gösterir. O zaman başka bir oturum baştan denetler.
2. 150 parafrazdan en az 120'si kalır. Daha azı kalırsa parafrazlar yeniden yazılır ve yeniden denetlenir.

Tuzaklar RQ3'te kullanılmaz.

## 4. Sonra ne olur?

Kalan her parafraz üç katmana üçer kez sorulur (en çok 1.350 çağrı) ve sorunun altınıyla puanlanır. Bu, denetim bitmeden başlamaz.

## 5. Sınırlar

- Parafrazları bir yapay zekâ yazıyor, bir başkası denetliyor. Gerçek kullanıcının yazdığından daha düzgün olabilirler.
- Belge ve seçenekler aynı kaldığı için özgün ve yeni istem büyük ölçüde aynı metindir. Bu, embedding benzerliğini kısa mesajlardakinden yükseltir. RQ2'nin isabet oranı bu parafrazlardan hesaplanmaz.
