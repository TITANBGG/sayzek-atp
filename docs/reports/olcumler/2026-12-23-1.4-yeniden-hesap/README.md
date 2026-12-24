# Faz 1 — Sonuçların düzeltilmiş altınlarla yeniden hesabı (1.1, 1.4–1.7)

> **Önceki katman tanımı (25 Aralık 2026).** Orta katman değişti; güncel tablolar [yeni raporda](../2026-12-24-1.4-orta-katman/README.md).

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı, yeni model çağrısı yapılmadı, `PREREG.md` değişmedi.

17–20 Aralık sonuçları, 55 yanlış sayısal altın içeren `v1_draft4` ile hesaplanmıştı. Aynı hesaplar [düzeltilmiş sürümle](../2026-12-23-1.3-sayisal-altin-duzeltme/README.md) (`numfix2`) yinelendi. Adımlar ve ölçütler, sayılar görülmeden [protokolde](../../../superpowers/specs/2026-12-23-numfix2-recompute-design.md) sabitlendi.

**Yönlendiricinin (B3c) kalite iddiası artık tutmuyor, maliyet iddiası tutuyor.** B3c, her soruyu büyük modele göndermekten (B1) %72,5 ucuz ve val'de aynı düzeyde: 88,19 puana karşı 88,09. Ancak farkın %95 güven aralığı 5,68 puanlık bir kaybı da içeriyor; ölçüt en fazla 3 puana izin veriyor. Bu, kalitenin düştüğünü göstermez. 239 soruyla düşmediği gösterilemiyor.

**Basit bir kural iki ölçütü de karşılıyor.** Sayısal soruları büyük, kalanını küçük modele gönderen görev türü kuralı val'de 89,23 puan aldı ve B1'den %63,8 ucuz. B3c'nin bu kuraldan iyi olduğu gösterilemedi.

## 1. İddiaların durumu

| İddia ve ölçüt | 17–22 Aralık | Yeni sonuç | Durum |
| :--- | ---: | ---: | :--- |
| Küçük modelin yeteceği soruları ayırma: AUROC ≥ 0,80 | 0,7702 | 0,7671 | Tutmadı (aynı) |
| Kalite kaybı: B1 − B3c aralığının üst sınırı ≤ 3 puan | −1,09 [−5,28; 2,99] | −0,10 [−5,12; 5,68] | **Artık tutmuyor** |
| Yanıt maliyeti B1'den en az %40 düşük | %68,3 | %72,5 | Tuttu (aynı) |
| Görev türü kuralından iyi: B3c − kural aralığı 0'ı içermez | −0,06 [−3,58; 3,46] | −1,04 [−6,34; 3,31] | Gösterilemedi (aynı) |
| Canlı ölçüm simülasyonla uyumlu (T02): aralık [−3; 3] içinde | Yalnızca B4 | B1, B3c ve B4 | **Artık tutuyor** |
| Gereken test boyutu (`comparison` gelene kadar geçici) | 2.816 | 3.154 | **Büyüdü** |

Kalite sonucunu değiştiren, yeniden eğitim değil altınlardır. 17 Aralık'ta kaydedilen kararlar hiç değiştirilmeden yeni altınlarla puanlanınca fark +0,31 [−5,06; 6,96] çıkıyor. Eski altınlar büyük modelin doğru cevaplarını yanlış sayıyordu: B1'in val'deki sayısal puanı 81,94 görünüyordu, doğrusu 94,03. Bu yüzden sayısal soruları küçük modele göndermenin bedeli de olduğundan az görünüyordu.

## 2. Val sonuçları

239 soru, 52 bağımsız bileşen, ilk tekrar. 68 `comparison` sorusu hâlâ puansız, kalan dört paketin ağırlıkları geçici olarak yeniden ölçeklendi. Eski sütun aynı politikanın 244 soruluk `v1_draft4` puanıdır. İki `B3a` satırı bizim yönlendiricilerimizdir; [6. aşamadan](../2026-12-23-1.4-temel-cizgiler/README.md) itibaren `B3c` ile anılıyorlar, `B3a` adı plandaki gibi hazır RouteLLM'e ayrıldı.

| Politika | Eski puan | Yeni puan | Yanıt maliyeti (CR) | B1'e göre düşüş | Çıkarım / sayısal / sınıflandırma / ajan |
| :--- | ---: | ---: | ---: | ---: | :--- |
| B0, hep küçük | 77,05 | 77,72 | 0,028 | %98,6 | 95,1 / 53,7 / 76,9 / 83,3 |
| B1, hep büyük | 84,64 | 88,09 | 2,018 | — | 91,9 / 94,0 / 78,8 / 80,6 |
| B3a, anahtar kelime kuralı | 82,67 | 85,95 | 1,427 | %29,3 | 91,9 / 85,1 / 80,8 / 80,6 |
| B3a, embedding + LR | 77,05 | 77,72 | 0,028 | %98,6 | 95,1 / 53,7 / 76,9 / 83,3 |
| B3b, embedding + kNN | 79,83 | 81,13 | 0,206 | %89,8 | 95,1 / 65,7 / 76,9 / 83,3 |
| B4, cascade (kalibre) | 79,43 | 83,69 | 0,385 | %80,9 | 95,1 / 74,6 / 76,9 / 83,3 |
| B3c, 17 Aralık kararları | 85,73 | 87,78 | 0,538 | %73,3 | 94,9 / 83,6 / 78,8 / 91,7 |
| **B3c, yeniden eğitilen** | — | **88,19** | **0,556** | **%72,5** | 94,9 / 85,1 / 76,9 / 94,4 |
| **Görev türü kuralı** | 85,78 | **89,23** | **0,730** | **%63,8** | 95,1 / 94,0 / 76,9 / 83,3 |
| B6, oracle (üst sınır) | 91,98 | 95,49 | 0,722 | %64,2 | 96,6 / 97,0 / 90,4 / 97,2 |

B1 ile eşleştirilmiş farklar (B1 − politika, 10.000 küme bootstrap'i):

| Politika | Fark | %95 GA |
| :--- | ---: | :--- |
| B0 | 10,37 | [1,04; 19,63] |
| B3c, 17 Aralık kararları | 0,31 | [−5,06; 6,96] |
| B3c, yeniden eğitilen | −0,10 | [−5,12; 5,68] |
| Görev türü kuralı | −1,14 | [−4,73; 2,17] |

Val bu ölçüt için küçük. B3c'nin üst sınırı ortalamanın 5,8 puan üstünde; ölçütü geçmesi için B1'den yaklaşık 2,8 puan **daha iyi** görünmesi gerekirdi. Güç ve aralık yöntemi 5. aşamada ayrıca incelenecek.

## 3. Eğitim ve seçim

17 Aralık'taki 40 aday ve beş kat aynen tekrarlandı. **Hiçbir aday AUROC ≥ 0,758 seçim sınırını geçmedi.** En yüksek değer yine aday 26'da: 0,7435 (17 Aralık'ta 0,7600). Protokol gereği val'de yalnızca aday 26 puanlandı. Eğitimdeki kat dışı makro puanı 88,46, maliyeti 2,527 CR; B1 87,75 puan ve 9,422 CR.

Paket içindeki ayırma gücü, yönlendiricinin ne öğrendiğini gösteriyor (0,5 yazı tura demek):

| Paket | Train, kat dışı AUROC | Val AUROC |
| :--- | ---: | ---: |
| Ajan | 0,519 | 0,800 |
| Sınıflandırma | 0,529 | 0,671 |
| Çıkarım | 0,779 | 0,673 |
| Sayısal | 0,740 | 0,646 |

Ajan ve sınıflandırma sorularında kolay ile zoru ayırmayı öğrenemiyor. Val'deki 0,800 yalnızca 36 ajan sorusuna dayanıyor ve 160 sorulu train ile çelişiyor. Hiçbir modelin çözemediği 14 soru çıkarılırsa val AUROC'u 0,8197 oluyor; hedef kararı bu soruları içeren ana senaryoya dayanıyor. Yönlendiricinin gücünün büyük kısmı görev türlerini birbirinden ayırmaktan geliyor; basit kuralın ona yetişmesinin nedeni bu.

Val'de iki politika 50 soruda farklı karar veriyor:

| Paket (soru) | Kural | Kuralın puanı | B3c: küçük / orta / büyük | B3c'nin puanı |
| :--- | :--- | ---: | ---: | ---: |
| Çıkarım (84) | Küçük | 95,15 | 80 / 3 / 1 | 94,95 |
| Sayısal (67) | Büyük | 94,03 | 21 / 0 / 46 | 85,07 |
| Sınıflandırma (52) | Küçük | 76,92 | 46 / 6 / 0 | 76,92 |
| Ajan (36) | Küçük | 83,33 | 17 / 19 / 0 | 94,44 |

B3c ajan sorularında 4 doğru kazanıyor, sayısal sorularda 6 doğru kaybediyor. Kural, görev türünü veri etiketinden hazır biliyor; gerçek ağ geçidi bunu istekten tahmin etmek zorunda. Türü tahmin eden bir sürüm 6. aşamada taban çizgisi olarak denenecek.

## 4. Eğitim verisine duyarlılık

Altını şıklı kararla belirlenen 17 sorunun hepsi train'de. Yönlendirici bir kez de bu sorular olmadan, yani eğitim verisinin %1,5'i eksik eğitildi. En iyi aday yine 26 (0,7427), ama val sonucu belirgin değişti:

| Eğitim | Makro puan | AUROC | B1 − B3c, %95 GA | Maliyet düşüşü |
| :--- | ---: | ---: | :--- | ---: |
| 1.119 soru (ana sonuç) | 88,19 | 0,7671 | −0,10 [−5,12; 5,68] | %72,5 |
| 1.102 soru (17 karar sorusu yok) | 85,66 | 0,7421 | +2,43 [−3,61; 9,30] | %76,9 |

İki eğitim 239 val sorusunun 18'inde farklı karar veriyor. Farkın büyük kısmı sayısal sorulardan geliyor: büyük modele 46 yerine 39 soru gidiyor ve 5 doğru cevap kaybediliyor. Yani 88,19 tek bir eğitimin sonucu ve küçük veri değişikliklerine duyarlı; "yönlendirici B1 kadar iyi" diye genellenmemeli.

## 5. Cascade, maliyet modeli, test boyutu ve T02

**Cascade (1.5).** Sıcaklık iki katmanda da 0,50 kaldı, train'de seçilen eşik 0,60'tan 0,65'e çıktı. Beklenen kalibrasyon hatası küçük modelde 0,1748 → 0,1630, orta modelde 0,1180 → 0,0957.

**Maliyet modeli (1.6).** Trafik karışımına göre öğe başına yanıt maliyeti ve büyük/küçük fiyat oranına göre B1'den düşüş:

| Politika | CR/öğe | Token/öğe | Oran 1 | Oran 5 | Oran 14 | Oran 25 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| B0 | 0,000114 | 273 | %82,2 | %96,4 | %98,7 | %99,3 |
| B1 | 0,008390 | 711 | — | — | — | — |
| B4, cascade | 0,001637 | 388 | %62,6 | %77,9 | %80,4 | %81,0 |
| B3c, 17 Aralık kararları | 0,002288 | 417 | %53,6 | %70,0 | %72,6 | %73,3 |
| B3c, yeniden eğitilen | 0,002364 | 421 | %52,9 | %69,1 | %71,7 | %72,3 |
| B6, oracle | 0,003040 | 450 | %46,9 | %61,2 | %63,5 | %64,1 |

**Test boyutu (1.1).** `PREREG.md` §4c kuralı aynen uygulandı:

| Ölçü | Eski | Yeni |
| :--- | ---: | ---: |
| Puanlanan val sorusu | 244 | 239 |
| Küme içi benzerlik (ICC): ölçülen / kullanılan | 0,1824 / 0,25 | 0,2766 / 0,2766 |
| Tasarım etkisi | 1,9231 | 1,9946 |
| Uyuşmazlık oranı (küçük–büyük) | 0,2131 | 0,2301 |
| Farkın standart sapması (puan) | 42,58 | 44,02 |
| **Gereken test** / toplam veri | **2.816** / 7.040 | **3.154** / 7.885 |

Kural küçük ve büyük modelin farkına bakıyor. Aynı formül B1 ile yönlendiricinin farkına uygulansaydı gereken test 1.311 (yeniden eğitilen B3c) ya da 1.471 (17 Aralık kararları) olurdu. Hangi farkın kullanılacağı [19](../../../proje-sahibi/19-test-boyutu-karsilastirma-karari.md), test bölümünün büyütülüp büyütülmeyeceği [16](../../../proje-sahibi/16-test-boyutu-karari.md) numaralı dosyada karar bekliyor.

**T02 (1.7).** 20 Aralık'ta kaydedilen canlı yanıtlar yeni altınlarla puanlandı, yeni çağrı yapılmadı:

| Politika | Puanlanan | Eski fark, %95 GA | Yeni fark, %95 GA | Yeni durum |
| :--- | ---: | :--- | :--- | :--- |
| B1 | 236 / 239 | −0,80 [−3,27; 1,50] | −0,56 [−2,67; 1,50] | Uyumlu |
| B3c | 239 / 239 | −1,09 [−3,02; 0,29] | −0,40 [−1,53; 0,54] | Uyumlu |
| B4 | 238 / 239 | −0,26 [−0,94; 0,50] | −0,39 [−1,18; 0,45] | Uyumlu |

## 6. Bundan sonrası

- **RQ1 iddiası.** Val, B3c'nin kaliteyi koruduğunu desteklemiyor. Hangi politikanın ana iddia olacağı testten önce proje sahibinin kararı ([21 numaralı dosya](../../../proje-sahibi/21-ertelenen-kararlar.md)). Eşikler ve `PREREG.md` değişmedi.
- **Ağ geçidi.** Ağ geçidi hâlâ 17 Aralık'ta eğitilen yönlendiriciyi kullanıyor.
- **Diğer kararlar.** 1.3 düzeltmesinin 13 kararından biri değişirse bu rapor aşağıdaki komutlarla yeniden üretilir.

## 7. Yeniden üretim

Depo kökünde, PowerShell ile. Yerelde `runs/store-v1`, 17 Aralık embedding'leri, kayıtlı `finalist.json` ve [1.3 raporundaki](../2026-12-23-1.3-sayisal-altin-duzeltme/README.md) komutlarla üretilen etiketler gerekir. Çıktı klasörleri yeni olmalı. En uzun adım `routing`, yaklaşık 10 dakika.

```powershell
$env:OPENBLAS_NUM_THREADS='1'; $env:OMP_NUM_THREADS='1'; $env:MKL_NUM_THREADS='1'
$data = 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl'
$split = 'data/routebench/split_manifest_v1_draft4_numfix2.json'
$labels = 'runs/oracle-labels-v1draft4-numfix2-20261223/oracle_labels.jsonl'
$in = 'runs/numfix2-inputs'
$common = '--data', $data, '--release-items-dir', "$in/items", '--split-manifest', $split
$routing = $common + ('--labels', $labels, '--embeddings', "$in/embeddings.jsonl", '--embedding-manifest', "$in/embedding_manifest.json")

# Girdileri yeni sürüme indirge
uv run python -m scripts.derive_trainval_inputs --data $data --release-items-dir runs/release/tr-routebench-v1-draft4-trainval/items --split-manifest data/routebench/split_manifest_v1_draft4.json --embeddings runs/faz1.4-router-val-20261217/embeddings.jsonl --embedding-manifest runs/faz1.4-router-val-20261217/embedding_manifest.json --finalist runs/auroc-finalist-20261217/finalist.json --manifest-out "$in/split_manifest.json" --out-dir $in

uv run python -m scripts.faz1_val_analysis test-size @common --out-dir runs/numfix2-test-size
uv run python -m scripts.faz1_router_auroc @routing --out-dir runs/numfix2-auroc-train
uv run python -m scripts.faz1_router_auroc --validate @routing --out-dir runs/numfix2-auroc-val
uv run python -m scripts.faz1_val_analysis routing @routing --two-stage-replay runs/numfix2-auroc-val/finalist.json --out-dir runs/numfix2-routing-retrained
uv run python -m scripts.faz1_val_analysis routing @routing --two-stage-replay "$in/finalist.json" --out-dir runs/numfix2-routing-saved
uv run python -m scripts.t02_analysis --run-dir runs/t02-online-r2-20261219 --corrected-data $data --out-dir runs/numfix2-t02
# Görev türü kuralı ve güven aralıkları
uv run python -m scripts.faz1_package_baseline @common --labels $labels --finalist runs/numfix2-auroc-val/finalist.json --out-dir runs/numfix2-package
```

Duyarlılık hesabında veri dosyası, `numeric_gold_audit_v1_draft4_numfix2.jsonl` içinde `status` değeri `decided` olan 17 soru çıkarılarak elde edilir (SHA-256 `9391d14f…24a7`); aynı komutlar bu dosyayla yinelenir.

| Çıktı | SHA-256 |
| :--- | :--- |
| Eğitim araması, `cv.json` | `d436faa97fcc69499d07271db245ae799fbaaae330c275e9250964528ab0d4d6` |
| Yeniden eğitilen kararlar, `finalist.json` | `873344798fcc6e6ad7866830bc5235ab7b9bd46ece97518d37b17ae6faa16c2b` |
| 17 Aralık kararları (239 soru), `finalist.json` | `7087d0ec9c53ff444d470abd8aee097da35331b3ab31b55a89e210604cf8972e` |
| Duyarlılık kararları, `finalist.json` | `23bfce1b1cc5e23e75f36da0273a51bfed575373370316e41c61affddfd0a471` |
| Test boyutu, `sizing_report.json` | `00e1e81b1e22e64cd7ae1645be93a4715d2fd3887644e7a7730a444de09b581d` |
| T02, `t02_analysis.json` | `0eff8e0a5306580b0dd6a544a69cc00ccbe0e8a3af815e43fba37f23d6061d6e` |

Etiketler depodaki yanıtlarla yeniden karşılaştırıldı: 1.358 sorunun 1.358'i uyumlu. Eski T02 tablosu aynı betikle, eski altınlarla birebir yeniden üretildi.

## Uyarılar

- **Val'e bu aşamada dördüncü kez bakıldı.** Aday 26'nın üç hâli (17 Aralık kararları, yeni eğitim, duyarlılık eğitimi) puanlandı, aralarında seçim yapılmadı. Val artık bağımsız bir kanıt sayılmamalı; son söz test bölümünün.
- Aday 26 kendi seçim sınırını (0,758) geçemedi. Ana satırda kalmasının nedeni protokoldür, başarısı değil.
- Güven aralıkları 52 bileşene dayanıyor; bu kadar az kümede aralıklar olduğundan dar çıkabilir.
- `comparison` paketi (trafik ağırlığının %22'si) bütün puanların dışında.

## Doğrulayamadıklarım

- Test bölümündeki 33 sayısal şablonun altınları. Aynı üretim hattından geldikleri için benzer oranda hata beklenir.
- Embedding ve yönlendirici çalışma maliyeti dahil toplam tasarruf. Buradaki maliyetler yalnızca seçilen modellerin yanıt maliyetidir.

## Test edilmeyen varsayımlar

- `comparison` etiketleri eklendiğinde sonuçların yönünün değişmeyeceği.
- Yönlendirici–B1 farkının testteki oynaklığının val'deki gibi olacağı.
- 18 sorunun çıkarılmasının kalan soruların zorluk dağılımını bozmadığı.
