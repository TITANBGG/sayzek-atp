# 26 — İnsan formlarını oluştur ve dağıt

> **Senden şunu yapmanı istiyorum:** Hazır betiği Google hesabında bir kez çalıştır, çıkan bağlantıyı duyuruyla paylaş, yanıtları geri getir.

| Form | Kime? | Kişi başına | Son gün |
| :--- | :--- | :--- | :--- |
| **Mesaj karşılaştırma** | Yaklaşık 20 gönüllü, hepsine aynı bağlantı | 20–25 dk | 30 Aralık |
| **Tuzak yazma** | Daha çok vakti olan 6 kişi, her birine ayrı kod (`D3`–`D8`) | 45–60 dk, 20 çift | 30 Aralık |

İki formu aynı kişi doldurabilir. Formu dağıtman, [21 numaralı dosyadaki](21-ertelenen-kararlar.md) 8. kararda A'yı kabul ettiğin anlamına gelir, çünkü sorular o kurala göre yazıldı.

## Oluştur

1. `runs/rater_forms-20261227/formlar.gs.txt` dosyasını aç, tamamını kopyala. **Yanındaki `blind_key.jsonl` cevap anahtarı, kimseye gönderme.** 25 Aralık tarihli eski klasörü kullanma.
2. script.google.com → **Yeni proje**. Ekrandaki kodu sil, kopyaladığını yapıştır, kaydet.
3. Üstteki listeden `formlariOlustur` işlevini seç, **Çalıştır**'a bas ve izin ver. "Google bu uygulamayı doğrulamadı" uyarısı çıkarsa Gelişmiş bölümünden projeye git: betik senin hesabında çalışıyor.
4. İki bağlantı "Yürütme günlüğü"nde yazar. Süre sınırına takılırsa aynı işlevi yeniden çalıştır.
5. **Bağlantıyı gizli pencerede aç.** Oturum açmanı isterse formun düzenleme sayfasındaki yayın ayarlarından yanıtlayanları "Bağlantıya sahip olan herkes" yap. Üç doğum günü aralığını da birer kez seçip 1. bölümün açıldığına bak, ama formu gönderme.

## Duyuru metni

> Merhaba, tez araştırmam için gönüllü arıyorum. Bir yapay zekâ asistanına yazılmış kısa mesaj çiftlerine bakıp "aynı yanıt ikisine de uyar mı?" sorusunu yanıtlıyorsunuz. 20–25 dakika sürüyor, telefondan da doldurulabiliyor. Teknik bilgi gerekmiyor, 18 yaşından büyük olmanız yeterli.
>
> Ad ve e-posta sormuyoruz. Yanıtlar isimsiz olarak açık bir araştırma veri setinde yayımlanacak.
>
> Form: [BAĞLANTI]
> Son gün: 30 Aralık Çarşamba
>
> Lütfen formu tek başınıza, yapay zekâ kullanmadan ve bir kez doldurun. 45–60 dakika daha ayırıp kendi cümlelerini yazmak isteyen olursa bana yazsın, ikinci bir form göndereceğim. Teşekkürler!

İkinci formu isteyen kişiye özelden gönder:

> Çok teşekkürler! Form: [TUZAK FORMU BAĞLANTISI]. Kodun: **D3**. Son gün 30 Aralık Çarşamba. Yazdığın çiftleri lütfen kimseyle paylaşma.

Her kişiye sıradaki kodu ver (`D3`, `D4`, … `D8`). Aynı kodu iki kişiye verme. `D1` ve `D2` önceki işlerdeki iki değerlendiricinin kodu: onlar da yazarsa kendi kodlarını kullanır.

## Kim doldurabilir?

Türkçesi ana dili düzeyinde, 18 yaşından büyük herkes. Projede kod yazan ya da soru setini, geliştirme havuzunu veya cevap anahtarını gören biri dolduramaz, sen de doldurma.

## Yanıtları izle

Projede `durum` işlevini çalıştırınca her gruptan kaç yanıt geldiği yazar. 20 kişiden 14'ü doldurursa yaklaşık %31 olasılıkla bir grup 3 yanıtın altında kalır. 29 Aralık akşamı böyle bir grup varsa yeni birkaç kişiye formu gönder ve o grubun aralığını seçmelerini söyle.

## Yanıtları getir

1. Aynı projede `etiketleriDisaAktar` işlevini çalıştır. Drive'ında oluşan `etiketler.csv` dosyasını `runs/rater_forms-20261227/gelen/` klasörüne koy.
2. `tuzaklariDisaAktar` işlevini çalıştır. Kişi koduyla adlandırılan dosyaları (`D3.csv` … `D8.csv`) **bana gösterme**, [06 numaralı dosyadaki](06-bagimsiz-negatifler.md) gibi içe aktar ve sabitle. Bu dosyaları proje klasörünün dışında tut.
3. Bana "26 numaralı dosyayı tamamladım" de. Dikkatsiz yanıtları eler, uyumu hesaplar ve insanların onaylamadığı çiftleri havuzdan çıkarırım; araç hazır.

Değerlendirme kuralları [yanıtlardan önce yazıldı](../superpowers/specs/2026-12-25-rater-forms-design.md).

## Durum

- [x] Formlar oluştu ve oturum açmadan açılıyor *(28 Aralık)*
- [x] Duyuru yapıldı *(28 Aralık)*
- [x] Tuzak formu gönderildi *(28 Aralık, proje sahibinin bildirimi)*
- [ ] Yanıtlar geldi
