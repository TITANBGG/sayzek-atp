# Altın cevap kontrolü: protokol

23 Aralık 2026'da, hiçbir soru okunmadan önce yazıldı. Faz 1.2'deki "altın cevap insan doğrulaması" işini tanımlar.

## Neden

Sayısal pakette 392 altın cevabın 55'i yanlış çıktı ([rapor](../../reports/olcumler/2026-12-23-1.3-sayisal-altin-duzeltme/README.md)). Diğer dört paketin altınları hiç denetlenmedi. Eldeki inceleme formu bütün sorularda önerilen cevabı gösteriyordu. Bu, değerlendiriciyi önerilen cevaba yaklaştırır, bu yüzden form değişti. Eski form kimseye gönderilmemişti.

## Örneklem

Kaynak `train_val_1750_v1_draft4_numfix2.jsonl`. İçinde test sorusu yok. Toplam 200 soru:

| Paket | Soru | Nasıl seçildi | Değerlendirici ne görüyor |
| :--- | ---: | :--- | :--- |
| Sayısal | 44 | Cevabı okumaya bağlı 17 soru ve altını doğrulanmış ama başka bir okuması da olan 27 soru | Yalnızca soru, cevabı kendisi yazıyor |
| Bilgi çıkarma | 56 | Rastgele, şablonlara yayılmış | Soru ve önerilen cevap |
| Sınıflandırma | 34 | Rastgele, şablonlara yayılmış | Yalnızca soru, seçeneğin numarasını yazıyor |
| Ajan | 22 | Rastgele, şablonlara yayılmış | Görev ve beklenen adımlar (puanı 1. adım belirliyor) |
| Karşılaştırma | 44 | Rastgele, şablonlara yayılmış | Soru, önerilen cevap ve puanlama maddeleri |

Kit şu komutla üretilir (tohum 42):

```powershell
uv run python scripts/routebench_review.py export-blind --input data/routebench/train_val_1750_v1_draft4_numfix2.jsonl --ids docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu/oncelikli_sayisal.txt --n 200 --out-dir <klasör>
```

## Kim okuyor

1. **D1 ve D2.** Aynı 200 soruyu birbirinden bağımsız doldurur. Kabul ölçütü Faz 1.2'deki gibi kalır: `κ ≥ 0,80` veya 200 kör çift.
2. **Claude (ön okuma).** Rastgele seçilen 156 soruyu altını görmeden cevaplar, cevaplar altınla ancak kaydedildikten sonra karşılaştırılır. Bu bir yapay zekâ okumasıdır, insan κ'sı yerine geçmez ve öyle raporlanmaz. İki işe yarar: insan sonuçları gelmeden hata oranını tahmin etmek ve kitin anlaşılır olup olmadığını sınamak.

## Sabit kurallar

1. Bir altın, sorunun tek cevabı varsa ve altın o cevap değilse **yanlış**, birden fazla cevap savunulabiliyorsa **belirsiz** sayılır. İkisine birden **kusurlu** denir.
2. Rastgele örneklemde kusurlu payı **%5'i geçen** paketin eğitim ve doğrulama bölümündeki bütün altınları denetlenir. Geçmeyen pakette yalnızca bulunan kusurlar düzeltilir, oran güven aralığıyla raporlanır. %5 eşiği benim seçimim.
3. Bir altın hakkında karar verilirken modellerin o soruya ne yanıt verdiğine ve hangi katmanın doğru sayıldığına bakılmaz.
4. Düzeltmeler yeni bir veri sürümüne yazılır. Var olan veri dosyaları ve etiketler değişmez.
5. Test bölümü bu kontrolün dışındadır. Bir paket %5'i geçerse testteki aynı paket de dondurmadan önce denetlenmelidir. Bunu test cevaplarının geliştirmeyi etkilemeyeceği ayrı bir oturum yapar ([21 numaralı dosya](../../proje-sahibi/21-ertelenen-kararlar.md)).

## Puanlama

`score-kappa` iki dolu kiti karşılaştırır. Sayısal cevap resmî puanlayıcının toleransıyla (%1), sınıflandırma cevabı resmî etiket eşlemesiyle altına uyuyorsa `dogru`, uymuyorsa `hatali` sayılır. Boş bırakılıp not yazılan satır `belirsiz`, notsuz boş satır yapılmamış sayılır. Rapor her pakette uyumu, κ'yı ve hata oranının iki sınırını verir: ikisinin de reddettiği altınlar (alt sınır) ve en az birinin onaylamadığı altınlar (üst sınır).
