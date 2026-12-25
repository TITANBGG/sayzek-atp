# 26 — İnsan formlarını oluştur ve dağıt

> **Senden şunu yapmanı istiyorum:** Hazır betiği Google hesabında bir kez çalıştır, çıkan bağlantıları dağıt, yanıtları geri getir. Senin işin yaklaşık 30 dakika.

| Form | Kaç kişi? | Kişi başına | Son gün |
| :--- | :--- | :--- | :--- |
| Mesaj karşılaştırma 1–5 | Form başına 5 dolu yanıt. Her bağlantıyı 7–8 kişiye yolla, toplam 35–40 | 20–25 dk | 30 Aralık |
| Tuzak yazma | 6 kişi, her birine ayrı kod (`D1`–`D6`) | 45–60 dk, 20 çift | 29 Aralık |

Formları dağıtman, [21 numaralı dosyadaki](21-ertelenen-kararlar.md) 8. kararda A'yı kabul ettiğin anlamına gelir, çünkü sorular o kurala göre yazıldı.

## Oluştur

1. `runs/rater_forms-20261225/formlar.gs.txt` dosyasını aç, tamamını kopyala. **Yanındaki `blind_key.jsonl` cevap anahtarı, kimseye gönderme.**
2. script.google.com → **Yeni proje**. Ekrandaki kodu sil, kopyaladığını yapıştır, kaydet.
3. Üstteki listeden `formlariOlustur` işlevini seç, **Çalıştır**'a bas ve izin ver. "Google bu uygulamayı doğrulamadı" uyarısı çıkarsa Gelişmiş bölümünden projeye git: betik senin hesabında çalışıyor.
4. Altı bağlantı "Yürütme günlüğü"nde yazar. Süre sınırına takılırsa aynı işlevi yeniden çalıştır, kaldığı yerden sürer.
5. **Her bağlantıyı gizli pencerede aç.** Oturum açmanı isterse formun düzenleme sayfasındaki yayın ayarlarından yanıtlayanları "Bağlantıya sahip olan herkes" yap.

## Yanıtları getir

1. Aynı projede `etiketleriDisaAktar` işlevini çalıştır. Drive'ında oluşan `etiketler.csv` dosyasını `runs/rater_forms-20261225/gelen/` klasörüne koy.
2. `tuzaklariDisaAktar` işlevini çalıştır. `D1.csv` … `D6.csv` dosyalarını **bana gösterme**, [06 numaralı dosyadaki](06-bagimsiz-negatifler.md) gibi içe aktar ve sabitle. Bu dosyaları proje klasörünün dışında tut.
3. Bana "26 numaralı dosyayı tamamladım" de. Dikkatsiz yanıtları eler, uyumu hesaplar ve insanların onaylamadığı çiftleri havuzdan çıkarırım; araç hazır.

Değerlendirme kuralları [yanıtlardan önce yazıldı](../superpowers/specs/2026-12-25-rater-forms-design.md).

## Durum

- [ ] Formlar oluştu ve gizli pencerede açıldı
- [ ] Etiketleme bağlantıları dağıtıldı
- [ ] Tuzak formu dağıtıldı
- [ ] Yanıtlar geldi
