# 22 — Altın kontrol kitini D1 ve D2'ye gönder

> **Senden şunu yapmanı istiyorum:** Aşağıdaki iki Excel dosyasını D1 ve D2'ye ayrı ayrı gönder, dolu hâllerini geri al. Senin işin 10 dakika, onların işi kişi başına yaklaşık 5–7 saat (benim tahminim).

## Neden?

Sınıflandırma ve ajan sorularının altınlarını ben kontrol ettim ve önemli bir kısmının tek doğru cevap olmadığını gördüm ([rapor](../reports/olcumler/2026-12-23-1.2-altin-kontrolu/README.md)). Bir yapay zekânın okuması tek başına yetmez. İki kişinin aynı 200 soruyu birbirinden habersiz cevaplaması hem benim okumamı sınar hem de Faz 1.2'nin insan doğrulaması şartını karşılar.

## Ne göndereceksin?

Dosyalar ana proje klasöründe, `runs/human_validation/` içinde:

| Dosya | Kime |
| :--- | :--- |
| `altin_kontrol_D1.xlsx` | Yalnızca D1'e |
| `altin_kontrol_D2.xlsx` | Yalnızca D2'ye |
| `blind_key.jsonl` | **Kimseye.** Cevap anahtarı burada |

Dosyalar repoda yok, e-postayla ya da Drive'dan ayrı ayrı gönder. İkisini aynı mesajda ya da ortak bir klasörde paylaşma.

Gönderebileceğin mesaj:

> Merhaba, tez projem için hazırladığım Türkçe soru setinin cevap anahtarını kontrol edecek birine ihtiyacım var. Ekteki Excel'in ilk sekmesinde yönerge, sonraki beş sekmede sorular var. Soldan sağa git, bölerek yapabilirsin. İlk dört sekme yaklaşık 3–4 saat, son sekme yaklaşık 2 saat sürüyor. Lütfen yapay zekâ kullanma ve sorular hakkında başkasıyla konuşma. Bitiremezsen doldurduğun kadarını gönder, o da işe yarıyor. Cevapların adın geçmeden, "D1" ya da "D2" koduyla açık bir araştırma veri setinde yayımlanabilir. Uygun değilse haber ver. ________ tarihine kadar gönderebilir misin?

## Hangi iş önce gelsin?

D1 ve D2'yi bekleyen bir iş daha var: karşılaştırma kalibrasyonu ([18](18-comparison-kalibrasyon-gonderimi.md), kişi başına 3 sa 45 dk – 7 sa 30 dk). İkisine birden vakitleri yoksa önerim şu sıra:

1. Bu kitin **ilk dört sekmesi** (3–4 saat). Bütün sonuçları etkileyen altın ve puanlayıcı kararı buna bağlı.
2. 18 numaralı dosyadaki kalibrasyon.
3. Bu kitin beşinci sekmesi (karşılaştırma).

## Durum

- [ ] D1'e gönderdim (tarih: ____)
- [ ] D2'ye gönderdim (tarih: ____)
- [ ] D1'den dolu dosya geldi
- [ ] D2'den dolu dosya geldi

Dolu dosyaları adlarını değiştirmeden `runs/human_validation/gelen/` klasörüne koy ve bana "22 numaralı dosyayı doldurdum" de. Uyumu (`κ`), altın hata oranının alt ve üst sınırını ve benim okumamın isabetini ben hesaplarım.
