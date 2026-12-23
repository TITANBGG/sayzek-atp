# Test tasarımı: güven aralığı, güç ve tekrar sayısı

23 Aralık 2026'da, hiçbir simülasyon çalıştırılmadan önce yazıldı. Test bölümü tek kez koşulacağı için aralık yöntemi, tekrar sayısı ve soru sayısı koşudan önce belli olmalı. Bu çalışma yalnızca train ve val ile yapılır. `PREREG.md` değişmez, çıkan öneriler proje sahibine sunulur.

## Neden gerekiyor?

1. **Ölçüt ile örneklem formülü uyuşmuyor.** `PREREG.md` §1 iki yönlü %95 aralığın üst sınırına bakıyor (tek yönlü α = 0,025). §4c'deki formül tek yönlü α = 0,05 ile hesaplıyor. Bu, gereken soru sayısını yaklaşık 1,27 kat küçük gösterir.
2. **Formül başka bir farkı ölçüyor.** §4c küçük–büyük farkının yayılımını kullanıyor, iddia ise yönlendirici–büyük farkıyla ilgili.
3. **Bootstrap paketleri gözetmiyor.** Makro puan paketleri sabit trafik ağırlıklarıyla birleştiriyor, ama yeniden örnekleme bütün bileşenleri tek havuzdan çekiyor. Her çekilişte paketlerin payı değiştiği için aralık gereksiz genişleyebilir.
4. **Bileşen sayısı az.** Val'de 52, testte puanlanan dört pakette 196 bileşen var. Yüzdelik bootstrap az kümede fazla dar aralık verebilir.
5. **Altın kalitesi yayılımı da belirliyor.** 2. aşamada T senaryosunun aralıkları resmî etiketlerinkinden çok daha dar çıktı.

## Simülasyon

- **Evren:** Train ve val'in puanlanan 1.358 sorusu, bağlı bileşenler hâlinde. Bir simülasyon, her paketten o tasarımdaki sayıda bileşeni yerine koyarak çeker. Gerçek fark evrenin kendisinden bilinir.
- **Politikalar:** görev türü kuralı ve B3c (aday 26). B3c kararları train'de beş katlı kat dışı tahminlerden (tohum 42), val'de kayıtlı kararlardan gelir.
- **Etiketler:** resmî (`v1.4`) ve T senaryosu.
- **Tasarımlar:** val (52 bileşen) ve test (çıkarım 81, sayısal 33, sınıflandırma 49, ajan 33 bileşen). Güç için testin 1,5, 2, 3 ve 4 katı.
- **Tekrar:** soru başına tek yanıt (rastgele tekrar) ya da üç yanıtın ortalaması.

## Aralık yöntemleri

| Kod | Yöntem |
| :--- | :--- |
| M0 | Kayıtlı yöntem: bütün bileşenleri tek havuzdan çeken yüzdelik bootstrap |
| M1 | Her paketin bileşenlerini kendi içinde çeken yüzdelik bootstrap |
| M2 | Paket içinde küme dayanıklı varyans, paketler ağırlıkla birleştirilir, t dağılımı |

## Sabit karar kuralları

1. **Bir yöntem kabul edilir**, eğer test tasarımında kapsama oranı en az %93,5 ve gerçek fark tam 3 puanken ölçütü yanlışlıkla geçme oranı en fazla %3,5 ise (beklenen: %95 ve %2,5). Bu, dört durumun (iki politika × iki etiket) hepsinde sağlanmalı.
2. Kabul edilen yöntemler içinde gerçek fark 0 iken gücü en yüksek olan önerilir. Fark 2 puandan azsa kayıtlı yöntem (M0) kalır.
3. **Tekrar sayısı:** Üç tekrar, aynı soru sayısında gücü en az 5 puan artırıyorsa önerilir.
4. **Soru sayısı:** Gerçek fark 0 iken gücü %80'e çıkaran en küçük kat raporlanır. Paketlerin varyanstaki payı da verilir ki yeni sorular en çok işe yarayan pakete eklensin.
5. Yönlendiricinin eğitim oynaklığı ayrıca ölçülür: aday 26, 20 farklı kat bölünmesiyle yeniden eğitilir. Buradan yeni yönlendirici seçilmez.

Sonuçlar ne çıkarsa çıksın raporlanır. Yöntem değişikliği önerilirse gerekçesi simülasyondur, eldeki sonuçların hangi tarafa döndüğü değil.

## İlk koşudan sonra, ikinci koşudan önce eklenenler

- İlk koşu 4.000 simülasyon ve 1.000 yeniden örnekleme kullandı. M0'ın yanlış geçme oranı dört durumdan birinde tam sınıra geldi: %3,50, simülasyon hatası ±0,3 puan. Karar gürültüye kalmasın diye aynı kurallar 20.000 simülasyon ve kayıtlı yöntemdeki 10.000 yeniden örneklemeyle yeniden uygulanacak. **Sonuç ne çıkarsa çıksın ikinci koşu geçerli.**
- Üç bilgi satırı eklendi, karar kuralı değiller: §4c formülünün aynı karşılaştırmadaki sonucu, yayılım yalnızca val'deki gibi olursa güç ve %90 güç için gereken en az yeni soru.
