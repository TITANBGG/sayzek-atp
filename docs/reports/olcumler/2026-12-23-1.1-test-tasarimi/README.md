# Faz 1 — Test tasarımı: güç, boyut ve güven aralığı (1.1)

> **Önceki katman tanımı (25 Aralık 2026).** Orta katman değişince test aynı protokolle yeniden benzetildi. Güç düştü (kuralda %80'den %68'e, B3c'de %79'dan %75'e) ve soru başına üç yanıt artık öneriliyor: [yeni rapor, bölüm 4](../2026-12-24-1.4-orta-katman/README.md).

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı, model çağrısı yapılmadı, `PREREG.md` değişmedi.

Test bölümü tek kez koşulacak, bu yüzden tasarımının yeterli olup olmadığı önceden bilinmeli. Test koşusu, train ve val'in puanlanan 1.358 sorusundan şablon grupları çekilerek 20.000 kez benzetildi. Kurallar simülasyondan önce [protokole](../../../superpowers/specs/2026-12-23-test-design-design.md) yazıldı.

**Mevcut test bölümü RQ1 iddiası için yaklaşık %80 güç veriyor.** Yönlendirici gerçekte büyük model (B1) kadar iyiyse, testteki 916 puanlanan soru bunu %79 olasılıkla gösterir. 3.154 soruluk eski öneri RQ1'in sınamadığı bir farktan, küçük–büyük model farkından geliyordu.

**Altınları düzeltmek, testi iki katına çıkarmak kadar güç kazandırıyor.** Savunulabilir her cevap doğru sayılınca (T senaryosu) aynı test %98 güç veriyor. Resmî altınlarla bunun için soru sayısının iki katı gerekiyor.

**Ön kayıttaki aralık yöntemi kalabilir.** Sınanan üç yöntemden ikisi ölçütleri geçti. Kayıtlı yöntem bunlardan biri ve diğeri ona göre en fazla 1,2 puan daha güçlü.

## 1. Eski hesap neden 3.154 diyordu?

RQ1 iddiası (`PREREG.md` §1), B1 − yönlendirici farkının iki yönlü %95 aralığına bakıyor ve üst sınırın 3 puanı geçmemesini istiyor. Boyut formülü (§4c) ise küçük–büyük farkını ve daha gevşek olan tek yönlü %5 hata payını kullanıyor.

| Hesap | Karşılaştırma | Hata payı | Gereken test sorusu |
| :--- | :--- | :--- | ---: |
| §4c, kayıtlı hâli | Küçük – büyük | Tek yönlü %5 | 3.154 |
| §4c, §1'in aralığıyla | Küçük – büyük | İki yönlü %5 | 4.004 |
| Aynı formül, RQ1'in farkıyla | Yönlendirici – büyük | Tek yönlü %5 | 1.311 |
| Aynı formül, RQ1'in farkı ve aralığıyla | Yönlendirici – büyük | İki yönlü %5 | 1.664 |
| Simülasyon | Yönlendirici – büyük | §1'deki ölçütün kendisi | 916 soruyla güç %79 |

Son iki satırın farkı formülün temkinli olmasından geliyor. Formül kısmi puanları doğru/yanlış uyuşmazlığına çeviriyor, aynı şablondan gelen soruların benzerliğini en az 0,25 sayıyor ve paketlerin sabit ağırlığını hesaba katmıyor. Simülasyon bu varsayımların hiçbirine gerek duymuyor.

## 2. Mevcut testin gücü

Güç, ölçütün tutma olasılığıdır. Her hücrede önce resmî altınların, sonra T senaryosunun sonucu var. Tablo hızlı hesaplanan M2 aralığıyla üretildi (bölüm 3). Görev türü kuralının (sayısal sorular büyük, kalanı küçük modele) değerleri en fazla 1,5 puan farklı.

| Puanlanan test sorusu | Yönlendirici B1'den 1 puan iyi | B1 ile eşit | B1'den 1 puan kötü |
| :--- | ---: | ---: | ---: |
| Mevcut boyut | %95 / %100 | **%79 / %98** | %48 / %78 |
| 1,5 katı | %99 / %100 | %92 / %100 | %64 / %92 |
| 2 katı | %100 / %100 | %97 / %100 | %76 / %97 |
| 3 katı | %100 / %100 | %100 / %100 | %90 / %100 |

- **Beklenen durum iyi.** Yönlendirici train ve val'de B1'den 0,7 puan iyi çıktı. Gerçek fark buysa güç %90'ın üzerinde.
- **Kötümser durum.** Testteki yayılım yalnızca val'deki gibi çıkarsa, resmî altınlarla ve fark sıfırken yönlendiricinin gücü %72'ye iniyor. Görev türü kuralınınki aynı durumda %96'ya çıkıyor.
- **Bağımsız sınama (sonradan eklendi).** Projenin kodunu kullanmayan ayrı bir hesap, görev türü kuralı için aynı gücü buldu (%80, ±1). Üç tekrarın yayılımı yerine yalnızca ilk tekrarınki kullanılınca güç %75–76'ya iniyor, yani tahmin birkaç puan oynayabilir.
- **Eşik.** Resmî altınlarla güç %80'in hemen altında. Protokoldeki katlardan %80'i açıkça geçen ilki 1,5 kat. T'de mevcut boyut yetiyor.
- **Belirsizliğin kaynağı ajan paketi.** Trafik ağırlığı %14, varyanstaki payı %46. Daha çok güç istenirse en ucuz yol buraya soru eklemek: 29 ajan ve 2 sınıflandırma şablonu (124 soru) gücü %79'dan %87'ye çıkarıyor.

## 3. Aralık yöntemi

Kabul koşulu: iki politikanın ve iki altın türünün dört birleşiminde de kapsama en az %93,5, yanlış geçme en fazla %3,5. **Yanlış geçme**, yönlendirici gerçekte tam 3 puan kötüyken ölçütün yine de tutmasıdır.

| Yöntem | Kapsama (beklenen %95) | Yanlış geçme (beklenen %2,5) | Güç, resmî / T | Sonuç |
| :--- | ---: | ---: | ---: | :--- |
| M0, kayıtlı: bütün şablon grupları tek havuzdan | %94,7–95,5 | %2,3–3,0 | %79–80 / %97 | Kabul |
| M1: her paket kendi içinden | %93,49–94,4 | %3,1–4,0 | %80–82 / %97–98 | Ret |
| M2: paket içinde küme dayanıklı t aralığı | %95,1–95,3 | %2,6–2,9 | %80 / %97–98 | Kabul |

M2'nin güç kazancı 0,2–1,2 puan. Kurala göre 2 puandan az kazanç için yöntem değişmiyor, yani M0 kalıyor. İki ek gözlem:

- **M0'ın üst sınırı rastgele tohumla oynuyor.** Yönlendiricinin val sonucunda 200 tohum 5,44 ile 5,96 arasında üst sınır verdi. Test sonucu 3'e çok yakın çıkarsa hükmü tohum belirler. Tohum (42) ön kayıtta sabit, ama tabloda hesabı tohuma bağlı olmayan M2 aralığını da vermek iyi olur.
- **Val aralıkları biraz dar.** 52 şablon grubuyla M0'ın kapsaması %93–94. M2 ile val aralıkları yönlendiricide [−5,64; 5,44], kuralda [−4,95; 2,67]. 3. aşamanın hükümleri değişmiyor.

## 4. Soru başına kaç yanıt?

Üç yanıtın ortalaması alınırsa güç resmî altınlarla 3,5–4,4 puan, T ile 1,3–1,9 puan artıyor. Önceden konan 5 puanlık sınırın altında kaldığı için kayıtlı kural (ilk yanıt) kalıyor.

## 5. Yönlendirici eğitimi ne kadar oynak?

Aday 26, train'in beş kata bölünüşü değiştirilerek 20 kez eğitildi. Her soru, onu görmemiş bir yönlendiriciyle karara bağlandı (1.119 soru).

| Ölçü | Resmî altınlar: ortalama ± SS (aralık) | T: ortalama ± SS (aralık) |
| :--- | ---: | ---: |
| Puan | 88,53 ± 0,49 (87,54–89,28) | 95,64 ± 0,30 (94,90–96,18) |
| B1 − yönlendirici | −0,78 ± 0,49 (−1,53–0,21) | −0,41 ± 0,30 (−0,95–0,33) |
| AUROC | 0,742 ± 0,007 (0,731–0,756) | 0,883 ± 0,005 (0,869–0,890) |
| Büyük modele giden soru | %22,3 ± 0,5 | %23,0 ± 0,5 |
| 20 eğitimde de aynı karar | %79,2 | %87,9 |

Her beş sorudan birinde karar eğitime göre değişiyor, ama puan yarım puan kadar oynuyor. Testin kendi örneklem hatası yaklaşık 1 puan, yani belirsizliğin asıl kaynağı soru sayısı. Adayın resmî altınlarla geçemediği seçim sınırı (AUROC 0,758) 20 eğitimin hiçbirinde aşılmadı.

## 6. Kararlara etkisi

Kayıtlı kural değişmeden kalırsa 1.176 soruluk test 3.154'ün altında kaldığı için "kalite kaybı en fazla 3 puan" iddiası, aralık tutsa bile kurulamaz (`PREREG.md` §4). Bu yüzden iki dosyada önerimi değiştirdim:

- **[19 numaralı karar](../../../proje-sahibi/19-test-boyutu-karsilastirma-karari.md): önerim C'den B'ye döndü.** Boyut, iddianın kendi ölçütüyle değerlendirilsin ve bu, test açılmadan önce tarihli bir sapma olarak yazılsın. Küçük test yanlış iddiayı kolaylaştırmıyor: gerçek kayıp 3 puanken geçme olasılığı bu boyutta en fazla %3,0.
- **[16 numaralı karar](../../../proje-sahibi/16-test-boyutu-karari.md): büyütme gerekli görünmüyor.** 4.941 yeni soru yerine istenirse 124 hedefli soru yeter.

**Sıra önemli.** Önce puanlayıcı ve altın kararı ([21](../../../proje-sahibi/21-ertelenen-kararlar.md), 3. madde), sonra `comparison` puanları, sonra bu simülasyonun yeni veriyle tekrarı. Boyut ancak ondan sonra ön kayda işlenmeli.

## 7. Yeniden üretim

Depo kökünde, PowerShell ile. Girdiler [3. aşama](../2026-12-23-1.4-yeniden-hesap/README.md) ve [2. aşama](../2026-12-23-1.2-altin-kontrolu/README.md) raporlarındaki komutlardan gelir. `decisions` yaklaşık 4, `simulate` 2–3 dakika sürer.

```powershell
$env:OPENBLAS_NUM_THREADS='1'; $env:OMP_NUM_THREADS='1'; $env:MKL_NUM_THREADS='1'
$in = 'runs/numfix2-inputs-20261223'; $out = 'runs/test-design'
$common = '--data', 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl', '--release-items-dir', "$in/items", '--split-manifest', 'data/routebench/split_manifest_v1_draft4_numfix2.json'
$labels = 'runs/oracle-labels-v1draft4-numfix2-20261223/oracle_labels.jsonl'

uv run python -m scripts.power_simulation decisions @common --labels $labels --embeddings "$in/embeddings.jsonl" --embedding-manifest "$in/embedding_manifest.json" --out-dir "$out/official-decisions"
uv run python -m scripts.power_simulation simulate @common --labels $labels --out-of-fold "$out/official-decisions/out_of_fold.json" --finalist runs/numfix2-auroc-val-20261223/finalist.json --out-dir "$out/official"
```

T için `--labels runs/gold-scenarios-20261223/T/oracle_labels.jsonl` ve `--finalist runs/gold-scenarios-20261223/T-auroc-val/finalist.json` kullanılır.

| Çıktı (`runs/test-design-20261223/`) | SHA-256 |
| :--- | :--- |
| `official-decisions/out_of_fold.json` | `915d45ca7c4308a956777a3b2372190fa6dc3523390f8e1ee65e669909b265f8` |
| `T-decisions/out_of_fold.json` | `11cbb9801d80a839ee3c73201be0653e698e6c1d28980accbfc2014e0e4e7561` |
| `official-run2/design.json` | `82bde930b688f5041d2d88f7948fa7c6f48cb6306c43166de4a7692808e2d818` |
| `T-run2/design.json` | `d1668061bb7b4ca9385c838c081ca8c394fef1f9e9a267688c6bed282ee885e9` |

## Uyarılar

- **`comparison` paketi hesapta yok** (trafik ağırlığının %22'si). Puanları gelince güç değişir, hesap yinelenmeli.
- **Öneri val sonuçları görüldükten sonra geliyor.** Test açılmadığı için geçerli bir sapma olabilir, ama raporda böyle yazılmalı.
- **Simülasyon iki kez koşuldu.** 4.000 tekrarlı ilk koşuda M0'ın yanlış geçme oranı bir durumda tam sınıra oturdu (%3,50). Daha hassas ikinci koşunun geçerli olacağı ikinci koşudan önce kaydedildi (`6942a3c`). Orada aynı değer %3,00 çıktı. İki koşunun hükümleri aynı.
- **Yönlendiricinin val aralığı beklenenden geniş.** Yarı genişliği 5,4 puan, simülasyonun val boyutunda beklediği ortalama 4,0. Bu kadar geniş bir aralığın olasılığı yaklaşık %5.

## Doğrulayamadıklarım

- Test bölümündeki gerçek yayılım. Yalnızca T03 raporundaki şablon grubu sayıları kullanıldı.
- T senaryosunun altınları tek bir yapay zekâ okumasına dayanıyor. D1 ve D2 kitleri dolunca netleşecek.

## Test edilmeyen varsayımlar

- Testteki şablonların train ve val'dekilerle aynı dağılımdan geldiği.
- Yönlendiricinin testte, train'deki kat dışı kararlarına benzer davranacağı.
