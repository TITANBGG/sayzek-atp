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
2. Rastgele örneklemde kusurlu payı **%5'i geçen** paketin eğitim ve doğrulama bölümündeki bütün altınları denetlenir. Geçmeyen pakette yalnızca bulunan kusurlar düzeltilir, oran güven aralığıyla raporlanır. %5 eşiği benim seçimim. Karşılaştırma paketinin tam denetimi [ayrı bir protokolle](2026-12-23-comparison-check-design.md) yapılır.
3. Bir altın hakkında karar verilirken modellerin o soruya ne yanıt verdiğine ve hangi katmanın doğru sayıldığına bakılmaz.
4. Düzeltmeler yeni bir veri sürümüne yazılır. Var olan veri dosyaları ve etiketler değişmez.
5. Test bölümü bu kontrolün dışındadır. Bir paket %5'i geçerse testteki aynı paket de dondurmadan önce denetlenmelidir. Bunu test cevaplarının geliştirmeyi etkilemeyeceği ayrı bir oturum yapar ([21 numaralı dosya](../../proje-sahibi/21-ertelenen-kararlar.md)).

## Puanlama

`score-kappa` iki dolu kiti karşılaştırır. Sayısal cevap resmî puanlayıcının toleransıyla (%1), sınıflandırma cevabı resmî etiket eşlemesiyle altına uyuyorsa `dogru`, uymuyorsa `hatali` sayılır. Boş bırakılıp not yazılan satır `belirsiz`, notsuz boş satır yapılmamış sayılır. Rapor her pakette uyumu, κ'yı ve hata oranının iki sınırını verir: ikisinin de reddettiği altınlar (alt sınır) ve en az birinin onaylamadığı altınlar (üst sınır).

`check-reading` aynı kitlerle Claude'un okumasını sınar. Bu komut ve kuralları 23 Aralık'ta, hiçbir dolu kit gelmeden eklendi:

1. **Çelişki** iki durumda sayılır: sınıflandırma ya da sayısal cevap Claude'un kabul listesinde yoksa ve değerlendirici, Claude'un kabul ettiği bir altına `hatali` dediyse. `belirsiz` çelişki sayılmaz.
2. **21 numaralı dosyadaki 3. kararın %10 sınırı** sınıflandırma ve ajan sekmelerine uygulanır. İki değerlendiricinin bu iki sekmedeki bütün cevapları birlikte sayılır (kit tam dolarsa 112 cevap). Diğer sekmelerin oranı yalnızca raporlanır.
3. Claude'un kendisinin reddettiği bir altını değerlendirici doğru bulursa bu çelişki sayılmaz, ama tabloda ayrıca görünür.
4. Karşılaştırma sekmesindeki notlar, Claude'un gerekli saydığı maddelerin yanında listelenir. Hangi notun hangi maddeyi kastettiğine elle karar verilir.

```powershell
$k = 'runs/human_validation'; $g = "$k/gelen"
uv run python -m scripts.routebench_review score-kappa --key $k/blind_key.jsonl --rater-a $g/altin_kontrol_D1.xlsx --rater-b $g/altin_kontrol_D2.xlsx --out $k/uyum.json
uv run python -m scripts.routebench_review check-reading --key $k/blind_key.jsonl --rater-a $g/altin_kontrol_D1.xlsx --rater-b $g/altin_kontrol_D2.xlsx --reading data/routebench/gold_audit_v1_draft4_numfix2.jsonl data/routebench/comparison_audit_v1_draft4_numfix2.jsonl --out $k/okuma_isabeti.json
```

## Duyarlılık analizi

23 Aralık 2026'da, tam denetim cevapları altınlarla karşılaştırıldıktan sonra, ama hiçbir yeni puan veya etiket hesaplanmadan önce yazıldı. Soru şu: 3. aşamanın sonuçları kusurlu altınlara ve katı puanlamaya ne kadar bağlı?

Resmî puanlayıcı (`v1.4`), veri dosyası ve etiketler değişmez. İki senaryo ayrı klasörlerde hesaplanır ve yalnızca bu soruyu yanıtlar. Senaryolardan yeni yönlendirici, eşik veya hedef seçilmez.

| Senaryo | Sorular | Neyi doğru sayar |
| :--- | :--- | :--- |
| **T (toleranslı)** | 1.358 sorunun hepsi | Savunulabilir her cevabı |
| **K (kesin küme)** | Altını tek cevap olarak doğrulanmış sorular | Aynı kuralları, geriye kalan sorularda |

Kurallar:

1. **Sınıflandırma.** T'de altın, benim ilk tercihim ve önceden yazdığım diğer savunulabilir seçenekler doğrudur. Yanlış bulunan altın listeden çıkar. K'de yanlış ve belirsiz sorular yoktur.
2. **Ajan.** İlk çağrı, kabul edilen ilk adımlardan biri olmalıdır. Sonraki her çağrı altın izdeki ayrı bir adıma uymalıdır, sıra aranmaz. Serbest metin argümanlarının değeri karşılaştırılmaz: `aciklama`, `body`, `description`, `gerekce`, `iade_nedeni`, `iptal_nedeni`, `issue_description`, `mesaj`, `message`, `neden`, `note`, `notes`, `reason`, `resolution_note`, `scope`, `subject`. İsteğe bağlı bir argüman iki taraftan birinde yoksa karşılaştırılmaz. `include_history` hiçbir görevde geçmediği için hiç karşılaştırılmaz. Diğer bütün argümanlar birebir uymalıdır.
3. **Bilgi çıkarma.** Resmî puanı geçen cevap doğrudur. Geçemeyen farklı cevapları katman adını görmeden okurum. Sorulan bilgiyi eksiksiz ve çelişkisiz veren cevap aynı içerik sayılır. Fazladan kelime, metinde geçiyor ve cevabı değiştirmiyorsa kabul edilir. Eksik kelime, soru onu zaten söylüyorsa (örneğin birim) veya yalnızca ek ya da niteleme ise kabul edilir.
4. **Sayısal.** Resmî tolerans kalır. T'de sayısal denetimde kaydedilmiş diğer okumalar da kabul edilir. K'de kararla çözülen 17 ve başka okuması olan 27 soru yoktur.
5. **Karşılaştırma.** Puanlanmadığı için iki senaryoda da yer almaz.

Her senaryo için 3. aşamanın çıktıları aynı komutlarla yeniden üretilir: katmanların paket başarısı, etiket dağılımı, B1, görev türü kuralı, eğitim bölümünde yeniden aranan yönlendirici, maliyet ve AUROC.

3. aşamanın dört hükmü şunlardır: kalite şartı sağlanmıyor (B1 − yönlendirici farkının üst sınırı 3 puanı aşıyor), maliyet şartı sağlanıyor (tasarruf en az %40), AUROC hedefi sağlanmıyor ve yönlendiricinin görev türü kuralından üstün olduğu gösterilemiyor. İki senaryoda da aynı kalan hüküm altın kalitesinden bağımsız sayılır. Değişen hüküm "altın kalitesine bağlı" diye raporlanır ve düzeltilmiş veriyle yeniden bakılmadan ana iddiada kullanılmaz.
