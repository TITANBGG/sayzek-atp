# Faz 1 — Altın cevapların kontrolü ve sonuçların altınlara duyarlılığı (1.2)

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı, yeni model çağrısı yapılmadı. Resmî puanlayıcı (`v1.4`), veri dosyası, etiketler ve `PREREG.md` değişmedi.

Sayısal pakette 55 yanlış altın çıkınca diğer paketlerin altınları da ilk kez kontrol edildi. Kontrolü Claude yaptı: sınıflandırma ve ajan sorularını altını ve model yanıtlarını görmeden cevapladı, cevaplar kaydedildikten sonra altınla karşılaştırdı. **Bu bir yapay zekâ okumasıdır, insan doğrulamasının yerine geçmez.** D1 ve D2 için 200 soruluk kör kit hazır ([22 numaralı dosya](../../../proje-sahibi/22-altin-kontrol-kiti.md)). Kurallar [protokolde](../../../superpowers/specs/2026-12-23-gold-check-design.md) önceden yazıldı.

**Sınıflandırma ve ajan altınlarının önemli bir kısmı tek doğru cevap değil.** Sınıflandırma sorularının %36'sında, ajan sorularının %26'sında altın ya yanlış ya da savunulabilir birkaç cevaptan yalnızca biri. Düpedüz yanlış olanlar az: 296 soruda 6, 196 soruda 4.

**Bilgi çıkarma altınları sağlam, puanlayıcı fazla katı.** Reddettiği yanıtların %98'i doğru bilgiyi veriyor. Örneğin soru "kaç iş günü" dediği hâlde `15 iş günü` yerine `15` yazan yanıt yanlış sayılıyor.

**Bu gürültü temizlenince üç katman yalnızca sayısal sorularda ayrışıyor.** Öteki üç pakette küçük model büyük kadar başarılı. Yani bu soru setinde yönlendirmenin kazandırabileceği tek yer sayısal sorular ve bunu görev türüne bakan basit kural zaten alıyor.

**3. aşamanın dört hükmünden ikisi altın kalitesine bağlı çıktı.** Maliyet sonucu ve "yönlendiricinin basit kuraldan üstün olduğu gösterilemedi" sonucu sağlam. Kalite ve AUROC sonuçları düzeltilmiş altınlarla yeniden bakılmadan ana iddiada kullanılmamalı.

## 1. Altınların durumu

| Paket | Soru | Nasıl okundu | Doğrulandı | Belirsiz | Yanlış | Kusurlu |
| :--- | ---: | :--- | ---: | ---: | ---: | ---: |
| Sınıflandırma | 296 | Hepsi, altın görülmeden | 189 | 101 | 6 | %36,1 |
| Ajan (ilk adım) | 196 | Hepsi, altın görülmeden | 146 | 46 | 4 | %25,5 |
| Bilgi çıkarma | 492 | 56 rastgele soru ve en az bir yanıtı reddedilen 100 soru | 141 | 2 | 4 | Rastgele örneklemde 0/56 |
| Sayısal | 374 | [1. aşamada](../2026-12-23-1.3-sayisal-altin-duzeltme/README.md) hepsi | 330 | 44 | Düzeltildi | %11,8 |
| Karşılaştırma | 392 | Hepsi, altın görülmeden ([ayrı rapor](karsilastirma.md)) | 346, ayrıca 7 eksik | 28 | 11 | %9,9 |

**Belirsiz**, altının savunulabilir olduğu ama tek cevap olmadığı anlamına gelir. **Kusurlu**, belirsiz ile yanlışın toplamıdır. Bu geniş bir ölçü. Dar ölçü altının benim ilk tercihim olmamasıdır ve sınıflandırmada %15,9 (47 soru), ajanda %15,8 (31 soru) çıkıyor.

Rastgele örneklemde kusurlu payı sınıflandırmada 18/34 (%95 GA 37–69), ajanda 8/22 (20–57) çıktı ve ikisi de protokoldeki %5 sınırını aştı. Bu yüzden iki paketin bütün soruları okundu. Çıkarımda 0/56 (0–6) çıktı, sınır aşılmadı.

Test bölümü aynı hatta üretildi. Oradaki 196 sınıflandırma ve 132 ajan sorusunda da benzer oranlar beklenir: şablon kümeli aralıklar %31–42 ve %17–34.

### Kusurların nedeni

- **Sınıflandırma.** Zor sorular bilerek iki etiketin arasına yazılmış, ama yönerge hangisinin öncelikli olduğunu söylemiyor. Kusurlu 107 sorunun 69'u zor düzeyde. Açıkça yanlış bir örnek: "Toplantı iptal edilmedi, sadece saati değiştirildi" metninin altını `İptal` (`rb1-cls-031-04`).
- **Ajan.** Altın çoğu zaman önce kaydı okumayı bekliyor, görev ise bunu istemiyor. Bazı altınlar görevde geçmeyen bir gerekçe metnini ya da `include_history` değerini kelimesi kelimesine bekliyor. İki soruda altın, görevin "önce uygunluğu kontrol et" sırasına uymuyor.
- **Bilgi çıkarma.** İki parçalı iki soruda altın yalnızca bir parçayı veriyor. İki soruda da tarih değiştiği hâlde altın eski ya da başka bir tarihi gösteriyor.

Bütün kararlar: [`gold_audit_v1_draft4_numfix2.jsonl`](../../../../data/routebench/gold_audit_v1_draft4_numfix2.jsonl), kusurlu bulunan altınların gerekçeleri: [`ikinci_bakis.csv`](ikinci_bakis.csv).

### 13 numaralı dosyayla ilişkisi

[13 numaralı dosya](../../../proje-sahibi/13-classification-altin-adaylari.md) modellerin altına birlikte karşı çıktığı 46 sınıflandırma sorusunu listeliyor. Kör denetim bunların 43'ünü kusurlu buldu, yani liste doğru yere bakıyor. Ama kusurlu 107 sorunun 64'ü o listede yok. Yalnızca listeyi düzeltmek kusurların çoğunu bırakır ve modellerin puanını tek yönde yükseltir.

## 2. Puanlayıcı ne kadar katı?

**Bilgi çıkarma.** Resmî ölçü kelime örtüşmesidir (F1 ≥ 80). Reddettiği 184 farklı yanıtı hangi modelin yazdığını görmeden okudum. Sonra insan okuması gerektirmeyen bir kural yazdım: altındaki her içerik kelimesi yanıtta geçmeli (sorunun zaten söylediği birim hariç), yanıta metin dışından bir şey eklenmemeli, aynı türden ikinci bir sayı bulunmamalı. Kural train yanıtlarıyla yazıldı, val sonucu açılmadan donduruldu (`2c8a026`).

| | Train (3.645 yanıt) | Val (747 yanıt) |
| :--- | ---: | ---: |
| Doğru bilgiyi verdiği hâlde reddedilen, resmî puanlayıcı | 398 (%10,9) | 84 (%11,2) |
| Doğru bilgiyi verdiği hâlde reddedilen, önerilen kural | 43 (%1,2) | 13 (%1,7) |
| Yanlış bilgi verdiği hâlde kabul edilen, resmî → önerilen | 0 → 1 | 0 → 0 |
| Aynı metindeki başka bir sorunun altını, kabul edilen | 0 / 1.196 | 1 / 244 |

Son satırdaki tek kabul bir hata değil: altın `YeşilDönüşüm`, diğer sorunun altını aynı şirketin tam adı. Altını yanlış olan dört soru bu tabloda yok.

**Ajan.** Resmî kural ilk adımı puanlıyor. Ama serbest metin alanlarını birebir istiyor ve modelin aynı yanıtta verdiği sonraki çağrıların da altındaki sırayı izlemesini şart koşuyor. Serbest metin ve sıra aranmadığında resmî kuralın kabul ettiği hiçbir yanıt kaybolmuyor, 13 sorunun etiketi değişiyor. Kusurlu altınlar da hesaba katılınca 22 etiket daha değişiyor.

İki kural da **öneri**. Resmî puanlayıcıya alınmaları [21 numaralı dosyada](../../../proje-sahibi/21-ertelenen-kararlar.md) kararını bekliyor.

## 3. Sonuçlar altınlara ne kadar bağlı?

3. aşamanın hesapları aynı komutlarla iki senaryoda yinelendi. Senaryolar ve hüküm kuralı, hiçbir puan yeniden hesaplanmadan önce protokole yazıldı (`d9238ac`).

- **T (toleranslı):** 1.358 sorunun hepsi, savunulabilir her cevap doğru sayılıyor.
- **K (kesin küme):** Yalnızca altını tek cevap olarak doğrulanmış 1.151 soru.

| Hüküm (val) | Resmî altınlar | T | K | Altın kalitesine bağlı mı? |
| :--- | :--- | :--- | :--- | :--- |
| Kalite: B1 − yönlendirici aralığının üst sınırı ≤ 3 | −0,10 [−5,12; 5,68], tutmadı | −0,79 [−2,50; 0,80], **tuttu** | 3,30 [−0,61; 7,79], tutmadı | **Evet** |
| Yanıt maliyeti B1'den en az %40 düşük | %72,5, tuttu | %65,8, tuttu | %72,5, tuttu | Hayır |
| AUROC ≥ 0,80 | 0,767, tutmadı | 0,922, **tuttu** | 0,929, **tuttu** | **Evet** |
| Yönlendirici görev türü kuralından üstün | −1,04 [−6,34; 3,31], gösterilemedi | 0,00 [0,00; 0,00], gösterilemedi | −3,28 [−7,42; 0,00], gösterilemedi | Hayır |

Yönlendirici her senaryoda kendi etiketleriyle yeniden arandı ve eğitildi; üçünde de aday 26 birinci oldu. T'de 239 kararın 232'si görev türü kuralıyla aynı.

**Görev türü kuralı üç hesapta da iki ölçütü karşılıyor** (sayısal sorular büyük, kalanı küçük modele):

| Kural, val | Puan | B1 − kural, %95 GA | Maliyet düşüşü |
| :--- | ---: | :--- | ---: |
| Resmî altınlar | 89,23 | −1,14 [−4,73; 2,17] | %63,8 |
| T | 98,34 | −0,79 [−2,50; 0,80] | %63,8 |
| K | 98,39 | 0,02 [−1,92; 1,99] | %52,8 |

## 4. Katmanlar yalnızca sayısal sorularda ayrışıyor

Train ve val birlikte, üç tekrarda doğru yanıt oranı:

| Paket | Küçük: resmî / T / K | Büyük: resmî / T / K | Küçük − büyük, T | Küçük − büyük, K |
| :--- | :--- | :--- | :--- | :--- |
| Bilgi çıkarma | 90,3 / 99,6 / 99,9 | 86,5 / 99,8 / 99,9 | −0,2 [−0,7; 0,3] | 0,0 [−0,4; 0,4] |
| Sınıflandırma | 81,0 / 96,5 / 95,6 | 79,3 / 92,9 / 96,8 | 3,6 [1,1; 6,2] | −1,2 [−3,6; 1,1] |
| Ajan | 75,2 / 92,9 / 92,5 | 77,7 / 88,1 / 88,6 | 4,8 [−1,2; 10,2] | 3,9 [−3,5; 10,9] |
| Sayısal | 59,4 / 61,5 / 63,5 | 93,3 / 94,0 / 95,3 | −32,5 [−39,3; −25,8] | −31,8 [−39,4; −24,0] |

Resmî etiketlerde sayısal paket dışında 70 "hiçbir model çözemiyor" sorusu vardı. T'de 5'e iniyor. Bu soruların zorluğu büyük ölçüde altından ve puanlayıcıdan geliyordu.

**AUROC hedefi bu hâliyle zorluğu ayırt etmeyi ölçmüyor.** Sorunun içeriğine hiç bakmayan, yalnızca görev türünü bilen bir puan bile temiz altınlarla hedefi geçiyor:

| Val AUROC | Resmî | T | K |
| :--- | ---: | ---: | ---: |
| Yönlendirici | 0,767 | 0,922 | 0,929 |
| Yalnızca görev türü | 0,712 | 0,891 | 0,894 |
| Yönlendirici, yalnız sayısal sorularda | 0,646 | 0,677 | 0,690 |

Bundan iki sonuç çıkıyor. Bu soru setiyle öğrenen bir yönlendiricinin basit kuraldan üstünlüğünü göstermek neredeyse imkânsız, çünkü fark yalnızca sayısal soruların içinde doğabilir. Zorluk temelli yönlendirme iddiasını sınamak için sayısal olmayan paketlere küçük modelin gerçekten zorlandığı sorular gerekiyor.

## 5. Karşılaştırma paketi

Bu paket hâlâ puansız (yargıç kararı [17](../../../proje-sahibi/17-comparison-yargic-kararlari.md), insan kalibrasyonu [18](../../../proje-sahibi/18-comparison-kalibrasyon-gonderimi.md)). 392 sorunun altını ve 1.507 puanlama maddesi sonradan baştan sona denetlendi ([rapor](karsilastirma.md)):

- **Doğru ve kısa bir cevap soruların %27'sinde sınıfta kalıyor.** Maddeler sorulmayan ayrıntıya puan veriyor ya da savunulabilir cevaplardan yalnızca birini kabul ediyor. Bu, uzun yazan büyük modele avantaj sağlar.
- Altınların %10'u kusurlu: 28'i belirsiz, 11'i yanlış.
- Ayrıntıyı otomatik yakalayan kural ([Kart N2](../2026-12-07-comparison-rubrik-ayrinti-odulu/README.md)) yetmiyor, val'deki 13 sorunlu sorunun 4'ünü buldu.

Paket düzeltilmeden puanlanmamalı. Madde ağırlıkları ve 60 sorunun yeni metinleri hazır, kararını bekliyor ([21](../../../proje-sahibi/21-ertelenen-kararlar.md), 10. karar).

## 6. Sırada ne var?

1. **D1 ve D2 kiti doldurur** ([22](../../../proje-sahibi/22-altin-kontrol-kiti.md)). Benim okumamın isabeti ancak böyle ölçülür. Ölçüm kuralı, kitler dönmeden [protokole](../../../superpowers/specs/2026-12-23-gold-check-design.md) yazıldı ve kodlandı.
2. **Dört karar** [21 numaralı dosyada](../../../proje-sahibi/21-ertelenen-kararlar.md): puanlayıcı ve kusurlu altınlar, daha zor sorular, test altınlarının denetimi, karşılaştırma maddeleri.
3. Karardan sonra yeni veri ve puanlayıcı sürümü çıkarılır, 3. aşama son kez yinelenir. Bugünkü resmî sayılar o zamana kadar geçerli.

## 7. Okumanın güvenilirliği

- **Sıra kayıtlı.** 156 rastgele sorunun cevapları `5b72dcd`, kalan 436 sorununki `071e096` commit'iyle karşılaştırmadan önce donduruldu.
- **20 soru tam kör değildi.** 18 sınıflandırma ve 2 ajan sorusunun altınını önceki işlerde görmüştüm. Kayıtta `blind: false` olarak işaretli.
- **Bir aktarma hatası oldu ve düzeltildi.** Sınıflandırma cevaplarını dosyaya geçirirken 262 satırın 29'u okuma kaydımdan farklı yazılmıştı. Karşılaştırmadan önce fark ettim, 29 soruyu altına bakmadan yeniden okudum, hepsinde ilk kayıt doğru çıktı.

## Tekrar üretim

Windows PowerShell'de, depo kökünden. Model yanıtları `runs/release/…/outputs`, resmî etiketler `runs/oracle-labels-v1draft4-numfix2-20261223` klasöründedir.

```powershell
$r = 'docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu'; $d = 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl'
$a = 'data/routebench/gold_audit_v1_draft4_numfix2.jsonl'; $s = 'runs/gold-scenarios-20261223'
$o = 'runs/release/tr-routebench-v1-draft4-trainval/outputs'; $l = 'runs/oracle-labels-v1draft4-numfix2-20261223/oracle_labels.jsonl'

# Denetim kaydı
uv run python -m scripts.gold_scenarios audit --data $d --answers $r/on_okuma_claude.csv $r/tam_denetim_claude.csv --agent-alternatives $r/on_okuma_ajan_secenekleri.csv --second-look $r/ikinci_bakis.csv --extraction-verdicts $r/cikarma_ayni_icerik.csv --numeric-audit data/routebench/numeric_gold_audit_v1_draft4_numfix2.jsonl --out $a
# Senaryo etiketleri (T ve K için ayrı ayrı), paket farkları ve çıkarım kuralı
uv run python -m scripts.gold_scenarios labels --scenario T --data $d --audit $a --extraction-verdicts $r/cikarma_ayni_icerik.csv --outputs-dir $o --labels $l --out-dir $s/T
uv run python -m scripts.gold_scenarios gaps --data $d --labels $l $s/T/oracle_labels.jsonl $s/K/oracle_labels.jsonl --out $s/gaps.json
uv run python -m scripts.extraction_rule --data $d --audit $a --extraction-verdicts $r/cikarma_ayni_icerik.csv --outputs-dir $o --out runs/extraction-rule-20261223/measure.json
```

Yönlendirici sonuçları, [3. aşama raporundaki](../2026-12-23-1.4-yeniden-hesap/README.md) `faz1_router_auroc` ve `faz1_package_baseline` komutlarının senaryo etiketleriyle çalıştırılmış hâlidir. `faz1_router_auroc` komutuna `--scores-from-labels` eklenir. K için girdiler önce `derive_trainval_inputs` ile `K/items.jsonl` dosyasından üretilir.

| Çıktı | SHA-256 |
| :--- | :--- |
| Denetim kaydı | `445ae66fc29cc5471077aaadf5d36853989b3ee1fa4f5efdb1a01ac964904b92` |
| T, `oracle_labels.jsonl` | `3b212fe4c14a13783795ea909e66fd0a4d0e7865aa7921df4adf880fadd2d6da` |
| K, `oracle_labels.jsonl` | `884ee7b52791f2d2d2ac2c10f90b6bded3372ff9a1f799eb0a8ff993b0717ed3` |
| T, yönlendirici kararları `finalist.json` | `aedeebe90625352c2d2fbb45bdcd29cbc608be1c5344e580279442955c2480d3` |
| K, yönlendirici kararları `finalist.json` | `641c743845969da87cecdc147c42c686fe1ec7b96da2f7d2058361951b396198` |
| T, `package_baseline.json` | `d84619fd75fdb4af66ccdd6594b6eba65a08ab3e83fd2c066338addf1d5a9afd` |
| K, `package_baseline.json` | `58304851b197ff21f8535b58e7a8c0d665017a259f7bbb8e8d79336f349ac780` |
| Paket farkları, `gaps.json` | `6d2bb53d8e1685d1633c9c97ed9bb1fb75ca8ce7ee0a3fb2fd17f272610ad7e2` |
| Çıkarım kuralı, `measure.json` | `36315cffba0d116f9f2de6b991d60ab5aaf3633b45e00c74aedf655a7842ec19` |

Senaryo betiği yeni puanı yazmadan önce 12.222 yanıtın içerik hash'ini ve resmî puanını etiket dosyasıyla karşılaştırır. Hepsi uyuştu.

## Uyarılar

- **T ve K tek bir okuyucunun kararlarına dayanıyor.** T, benim savunulabilir bulduğum her cevabı doğru saydığı için bütün katmanların puanını yükseltir. K bunu yapmaz ama kusurlu soruların çoğu zor olduğundan geriye daha kolay bir küme bırakır. İki senaryonun aynı yönü göstermesi önemli, puanların mutlak düzeyi değil.
- **Val'e yeniden bakıldı.** İki senaryoda yalnızca dayanıklılık sınandı, seçim yapılmadı. Val artık bağımsız kanıt sayılmamalı.
- K'nin val bölümünde 197 soru var, aralıkları bu yüzden geniş.
- Çıkarım kuralının val çiftlerini daha önce model adı olmadan okumuştum. Kural train ile yazıldı ama val ölçümü tam kör değil.

## Doğrulayamadıklarım

- Okumamın insan değerlendiricilerle ne kadar uyuştuğu. D1 ve D2 kitleri dolunca ölçülecek.
- Test bölümündeki altınların durumu. Verilen aralıklar aynı üretim hattı varsayımına dayanıyor.

## Test edilmeyen varsayımlar

- Çıkarım kuralının test yanıtlarında ve yeni modellerde de aynı isabeti vereceği.
- Kuralın yanıltıcı yanıtlara dayanıklılığı. Örneğin doğru cevabı ve metinden ilgisiz bir adı birlikte yazan bir yanıt kabul edilir.
- Daha zor sorular eklendiğinde katmanların sayısal olmayan paketlerde de ayrışacağı.
