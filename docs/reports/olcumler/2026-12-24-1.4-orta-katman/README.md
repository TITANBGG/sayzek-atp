# Faz 1.4 — RQ1 tabloları, orta katman düşünen küçük model

**Tarih:** 24–25 Aralık 2026. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı, tablolar için yeni model çağrısı yapılmadı. [12. karar](../../../proje-sahibi/21-ertelenen-kararlar.md) uygulandı: `medium` artık düşünen `gemma-4-31b`. Kurallar yanıtlar toplanmadan [yazıldı](../../../superpowers/specs/2026-12-23-middle-tier-design.md), `PREREG.md` §2 notu da bu sonuçlar hesaplanmadan eklendi.

**Basit görev türü kuralı iki karşılaştırmayı da geçen tek yönlendirici.** Sayısal soruları düşünen küçük modele, kalanını düşünmeyen küçük modele gönderiyor. 89,23 puan alıyor ve B1'den %94,7 ucuz. Her soruyu düşünen küçük modele göndermekten de %37 ucuz, puan farkı −0,17 [−2,27; 2,03].

**Öğrenen yönlendirici (B3c) bu hâliyle işe yaramıyor.** B1'den %80 ucuz, ama "hep orta"dan 2,3 kat pahalı ve 1,05 puan düşük. Maliyetinin %76'sı büyük modele gönderdiği 19 sorudan geliyor.

**Büyük modele neredeyse gerek kalmadı.** Val'de 239 sorunun yalnızca 7'sinde en ucuz yeterli katman büyük model. Önceki katman tanımıyla da düşünen küçük model B1'e denkti; şimdi bu, tablonun bir katmanı.

**Testin gücü düştü.** Politikalar B1 ile eşitse kuralın testi geçme olasılığı %80'den %68'e, B3c'ninki %79'dan %75'e indi (bölüm 4).

## 1. Bütün politikalar

239 val sorusu, 52 bağımsız bileşen, ilk yanıt. 68 `comparison` sorusu hâlâ puansız, kalan dört paketin ağırlıkları geçici olarak yeniden ölçeklendi. Maliyet 239 sorunun toplamı ve embedding ücretini içeriyor. "K / O / B" soruların küçük, orta ve büyük modele giden yüzdesi.

| Politika | Puan | Çıkarım / sayısal / sınıflandırma / ajan | Maliyet (CR) | B1'e göre düşüş | "Hep orta"ya göre maliyet | K / O / B | AUROC |
| :--- | ---: | :--- | ---: | ---: | ---: | :--- | ---: |
| B0, hep küçük | 77,72 | 95,1 / 53,7 / 76,9 / 83,3 | 0,028 | %98,6 | 0,16 kat | 100 / 0 / 0 | — |
| **Hep orta** | **89,40** | 95,6 / 94,0 / 78,8 / 80,6 | 0,171 | %91,5 | 1 | 0 / 100 / 0 | — |
| B1, hep büyük | 88,09 | 91,9 / 94,0 / 78,8 / 80,6 | 2,018 | — | 11,8 kat | 0 / 0 / 100 | — |
| B1, düşünmeden | 67,73 | 92,0 / 37,3 / 51,9 / 91,7 | 0,470 | %76,7 | 2,8 kat | 0 / 0 / 100 | — |
| B3a, hazır RouteLLM | `TODO(ölçülecek)` | | | | | | |
| B3b, kNN | 81,56 | 95,1 / 67,2 / 76,9 / 83,3 | 0,053 | %97,4 | 0,31 kat | 93 / 7 / 0 | 0,705 |
| B3c, anahtar kelime kuralı | 86,84 | 95,6 / 85,1 / 78,8 / 80,6 | 0,137 | %93,2 | 0,81 kat | 24 / 76 / 0 | 0,406 |
| B3c, tek aşamalı doğrusal model | 77,72 | 95,1 / 53,7 / 76,9 / 83,3 | 0,030 | %98,5 | 0,18 kat | 100 / 0 / 0 | 0,739 |
| B3c, iki aşamalı (ana yönlendirici) | 88,35 | 95,1 / 89,6 / 76,9 / 86,1 | 0,399 | %80,2 | 2,3 kat | 69 / 23 / 8 | 0,761 |
| **Görev türü kuralı, tahminli** | **89,23** | 95,1 / 94,0 / 76,9 / 83,3 | **0,108** | **%94,7** | **0,63 kat** | 72 / 28 / 0 | 0,738 |
| B4, cascade | 83,26 | 95,1 / 73,1 / 76,9 / 83,3 | 0,176 | %91,3 | 1,03 kat | 92 / 7 / 1 | — |
| B6, oracle (üst sınır) | 93,66 | 96,1 / 97,0 / 86,5 / 91,7 | 0,509 | %74,8 | 3,0 kat | 76 / 14 / 10 | — |

`PREREG.md` §1'in AUROC hedefini (en az 0,80) hiçbir politika tutmuyor. Bütün sütunlar [policies.csv](tablolar/policies.csv) dosyasında.

![Fiyat ile kalite. Yatayda B1'in maliyetinin yüzdesi, dikeyde B1'e göre puan farkı ve %95 güven aralığı](tablolar/quality_cost_price.svg)

Kalite–maliyet eğrisinin altındaki alan 87,95. GPU-saniye görünümünde (tahmin, [yöntemi](../2026-12-23-1.6-gpu-gorunumu/README.md)) kuralın düşüşü %89,4, "hep orta"nınki %80,7, B3c'ninki %78,7.

## 2. İki karşılaştırma

Birinci karşılaştırma RQ1'in ön kayıtlı ölçütü: B1 − politika farkının üst sınırı en fazla 3 puan, maliyet en az %40 düşük. İkincisi bu katmanlarla birlikte geldi: yönlendirici "hep orta"dan ucuz olmalı ve ona göre kaybı 3 puanı aşmamalı. İkincide de birincideki ölçüyü kullandım, yani farkın alt sınırı −3'ün üstünde olmalı.

| Politika | B1 − politika | RQ1 ölçütü | Politika − hep orta | "Hep orta"dan ucuz mu? | İkinci ölçüt |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Hep orta | −1,31 [−5,48; 2,54] | **Geçti** | — | — | — |
| **Görev türü kuralı, tahminli** | −1,14 [−5,36; 2,65] | **Geçti** | −0,17 [−2,27; 2,03] | Evet | **Geçti** |
| B3c, iki aşamalı | −0,26 [−5,19; 4,92] | Kalite gösterilemedi | −1,05 [−4,85; 2,65] | Hayır | Kaldı |
| B3c, anahtar kelime kuralı | 1,25 [−4,29; 6,63] | Kalite gösterilemedi | −2,56 [−5,97; 0,39] | Evet | Gösterilemedi |
| B3b, kNN | 6,53 [−1,40; 14,87] | Kaldı | −7,84 [−14,64; −1,59] | Evet | Kaldı |
| B4, cascade | 4,83 [−1,84; 11,14] | Kaldı | −6,14 [−10,95; −1,48] | Hayır | Kaldı |

- **Sınıra yakınlık.** Hesabı tohuma bağlı olmayan t aralığıyla kuralın B1 farkının üst sınırı 3,24, "hep orta"nınki 3,11. Yani RQ1 ölçütü bu iki satırda aralık yöntemine bağlı.
- **Ortalama ile okuma.** İkinci ölçütte aralık yerine ortalama farka bakılsaydı anahtar kelime kuralı da geçerdi (−2,56).
- **Kesilen yanıtlar sonucu değiştirmiyor.** Token sınırına takılan sorular çıkarılınca kuralın B1 farkı −1,59 [−5,87; 2,20].

## 3. Yönlendirme soruları ayırabiliyor mu?

Rastgele karşılık, modelleri aynı sıklıkta ama rastgele kullanıyor. "Tür içinde rastgele" bunu her görev türünde ayrı yapıyor.

| Politika | Aynı oranda rastgeleye göre | Tür içinde rastgeleye göre |
| :--- | :--- | :--- |
| B3b, kNN | +3,01 [−0,60; 8,40] | +0,92 [−2,64; 5,66] |
| B3c, anahtar kelime kuralı | +0,23 [−2,31; 2,57] | +1,32 [−1,12; 3,77] |
| B3c, iki aşamalı | **+7,12 [2,45; 12,12]** | +1,50 [−1,19; 3,86] |
| Görev türü kuralı | **+8,24 [3,00; 13,62]** | 0 (tanımı gereği) |
| B4, cascade | **+4,67 [1,69; 7,83]** | **+2,61 [0,73; 4,61]** |
| B6, oracle | **+13,24 [7,50; 19,21]** | **+10,49 [6,31; 14,79]** |

Örüntü önceki katmanlarla aynı. Kazancın büyük kısmı görev türünü bilmekten geliyor. Tür içinde zor soruyu ayırdığı gösterilen tek uygulanabilir politika cascade, ama toplam puanı düşük kalıyor.

**B3c'nin yanlışı nerede?** Büyük modele gönderdiği 19 sorunun 16'sı ajan, 3'ü sınıflandırma. Bu soruları büyük model 13, küçük model 12, orta model 10 tam puanla yanıtladı. Yani 0,303 CR, bir soruluk fark için harcandı.

## 4. Test bölümünün gücü

Test koşusu yeni etiketlerle, [aynı protokolle](../../../superpowers/specs/2026-12-23-test-design-design.md) 20.000 kez benzetildi. Hücreler ölçütün tutma olasılığı, sağdaki sayı önceki katmanlarınki. Tablo, önceki raporda olduğu gibi hızlı hesaplanan M2 aralığıyla üretildi.

| Gerçek fark | Kural, ilk yanıt | B3c, ilk yanıt | Kural, üç yanıtın ortalaması | B3c, üç yanıtın ortalaması |
| :--- | ---: | ---: | ---: | ---: |
| Politika B1'den 1 puan iyi | %89 / %96 | %93 / %95 | %94 / %97 | %97 / %97 |
| B1 ile eşit | **%68 / %80** | **%75 / %79** | %75 / %84 | %83 / %84 |
| B1'den 1 puan kötü | %37 / %47 | %43 / %48 | %43 / %52 | %51 / %54 |

- **Neden düştü?** Kural sayısal sorularda artık B1'in kendi modelini kullanmıyor. İki farklı model farklı sorularda yanılıyor, bu da farkın yayılımını artırıyor. Train ve val'deki fark kuralın 1,2 puan lehine; gerçek fark buysa güç %90 dolayında.
- **Yanlış geçme riski artmadı.** Politika gerçekte 3 puan kötüyken ölçütün tutma olasılığı en fazla %3,0. Kayıtlı aralık yöntemi resmî altınlarla yine kabul koşulunu sağlıyor.
- **Üç yanıtın ortalaması artık öneriliyor.** Protokoldeki kural, gücü en az 5 puan artırırsa üç yanıtı önermekti. Kayıtlı aralıkla artış kuralda 7,8, B3c'de 7,6 puan (önceki katmanlarda 3,5–4,4'tü). Test zaten soru başına üç yanıt topluyor, ek maliyeti yok. Ön kayıt değişikliği olduğu için uygulamadım, [13. karar](../../../proje-sahibi/21-ertelenen-kararlar.md) olarak yazdım.
- **Soru ekleyerek.** Kuralın gücünü yeniden %80'e çıkarmak için 135 hedefli soru gerekiyor (30 ajan ve 2 sayısal şablon). Önceki katmanlarda ek soru gerekmiyordu.

## 5. Önceki katman tanımıyla yan yana

Önceki orta katman düşünmeyen `qwen3.8-flash-next` idi. [O tablolar](../2026-12-23-1.4-temel-cizgiler/README.md) duruyor.

| Politika | Puan, önceki → yeni | B1'e göre düşüş, önceki → yeni |
| :--- | :--- | :--- |
| Hep orta | 76,20 → 89,40 | %97,5 → %91,5 |
| B3b, kNN | 81,13 → 81,56 | %89,6 → %97,4 |
| B3c, anahtar kelime kuralı | 85,95 → 86,84 | %29,3 → %93,2 |
| B3c, iki aşamalı | 88,19 → 88,35 | %72,3 → %80,2 |
| Görev türü kuralı, tahminli | 89,23 → 89,23 | %63,7 → %94,7 |
| B4, cascade | 83,69 → 83,26 | %80,9 → %91,3 |
| B6, oracle | 95,49 → 93,66 | %64,2 → %74,8 |

B0 ve B1 değişmedi. Oracle'ın düşmesi beklenir: önceki orta katman farklı bir modeldi ve küçük modelin yanlışlarının bir kısmını o düzeltiyordu.

Yeni etiketler, 1.358 puanlanabilir train ve val sorusunda: 1.053 küçük, 155 orta, 45 büyük, 105 çözülemez.

## 6. Yeniden üretim

```powershell
uv run python scripts/reproduce.py --plan configs/reproduce/faz1-trainval-thinking-middle.yaml --out-dir runs/<yeni-klasör>
```

Komut yayımlanan bütün hücreleri ve iki şekli 309 saniyede birebir üretti. Yalnızca kodun, üç veri dosyasının ve `l1_inputs export` paketinin bulunduğu ayrı bir klasörde çalıştırıldı.

Güç hesabı iki komutla yinelenir. `$t`, yukarıdaki çıktı klasörü:

```powershell
$env:OPENBLAS_NUM_THREADS='1'; $env:OMP_NUM_THREADS='1'; $env:MKL_NUM_THREADS='1'
$ortak = '--data', 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl', '--release-items-dir', "$t/inputs/items", '--split-manifest', 'data/routebench/split_manifest_v1_draft4_numfix2.json', '--labels', "$t/labels/oracle_labels.jsonl"
$katman = '--config', 'configs/experiments/routebench-v1-draft4-thinking-middle.yaml', '--models', 'configs/models-thinking-middle.yaml'

uv run python -m scripts.power_simulation decisions @ortak @katman --embeddings "$t/inputs/embeddings.jsonl" --embedding-manifest "$t/inputs/embedding_manifest.json" --out-dir "$t-guc/decisions"
uv run python -m scripts.power_simulation simulate @ortak --out-of-fold "$t-guc/decisions/out_of_fold.json" --finalist "$t/decisions/finalist.json" --out-dir "$t-guc/official"
```

| Çıktı | SHA-256 |
| :--- | :--- |
| `runs/oracle-labels-v1draft4-orta-katman-20261224/oracle_labels.jsonl` | `e186bffcca83a08b3d18aae57f0a1104e650da73dc56c4eaac190b394a015ac6` |
| `runs/rq1-orta-katman-20261225/decisions/finalist.json` | `2a4f20d747b78c928556c0ec8c1660b69cf7fbd12b12e3700427a76be375145a` |
| `runs/router-orta-katman-20261225/router.json` | `fd06df1793badb43b2b3ff893451a10f6d93f1b9262cca7799007e874687cf32` |

## Uyarılar

- **`comparison` paketi hesapta yok** (trafik ağırlığının %22'si). Yargıç puanları gelince tablolar ve güç yenilenir.
- **Orta katman val sonuçları görüldükten sonra seçildi.** Bu yüzden "hep orta"nın ve kuralın val'deki başarısı iyimser olabilir. Bağımsız kanıt test bölümünden gelecek.
- **İlk iki koşu tablo üretmeden durdu.** Yanıtları kopya bir depodan okuyorlardı. İlkinde eski yanıtlar eksikti. İkincisinde düşünmeyen B1'in 30 ajan yanıtı ana depodakinden farklıydı, çünkü 23 Aralık'ta o kopyada yeniden toplanmışlardı. Yayımlanan tablolar ana depodan üretildi ve plandaki kayıtlı özet tuttu.
- **İkinci ölçütün aralıkla okunması benim yorumum.** Protokol "kaybı 3 puanı aşmıyorsa" diyor, aralık mı ortalama mı olduğunu yazmıyor.

## Doğrulayamadıklarım

- Yönlendiricinin yeni katmanlarla gerçek ağ geçidindeki davranışı. [Kayıtlı canlı koşu](../../../superpowers/specs/2026-12-17-t02-design.md) sürüyor, sonucu ayrı raporda.
- Test bölümündeki gerçek yayılım. Benzetim yalnızca T03 raporundaki şablon grubu sayılarını kullanıyor.
- Düzeltilmiş altınlarla (T senaryosu) yeni katmanların gücü. Bu hesap yalnızca resmî altınlarla yapıldı.

## Test edilmeyen varsayımlar

- Görev türünün gerçek kullanıcı isteklerinde de bu kadar kolay tahmin edilmesi.
- EVREN liste fiyatlarının test gününe kadar değişmemesi.
