# Faz 1.4 — Temel çizgiler ve tek komutla yeniden üretim

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı, `PREREG.md` değişmedi. Bütün puanlar kayıtlı yanıtlardan hesaplandı; yalnızca embedding fiyatını görmek için altı kısa deneme çağrısı yapıldı. Politikalar ve okuma kuralları, sayılar görülmeden [protokolde](../../../superpowers/specs/2026-12-23-baselines-reproduce-design.md) sabitlendi.

**Yönlendiricinin (B3c) kazancının çoğu görev türünü bilmekten geliyor.** B3c, modelleri aynı sıklıkta ama rastgele kullanan bir politikadan 8,61 puan iyi [3,06; 14,36]. Rastgele seçim her görev türünün kendi içinde yapılınca fark 1,86 puana iniyor ve aralık sıfırı içeriyor [−2,05; 5,16].

**Aynı tür içinde zor soruyu ayırdığı gösterilen tek politika cascade (B4):** +2,86 puan [1,03; 4,69]. Cascade önce küçük modeli dener, cevabına güvenmezse üst modele geçer. Toplam puanı yine de görev türü kuralının 5,54 puan altında.

**Görev türü kuralı artık uygulanabilir.** Türü istekten tahmin eden sürüm, val'deki 239 sorunun hepsinde etikete bakan kuralla aynı kararı verdi. 89,23 puanla iki ölçütü de karşılıyor: B1 ile farkı −1,14 [−4,73; 2,17] (üst sınır 3'ün altında), maliyeti %63,7 düşük.

**Tablolar tek komutla üretiliyor.** Yalnızca kodun ve listelenen girdilerin bulunduğu ayrı bir klasörde komut aynı tabloları yaklaşık 7 dakikada üretti. Bir girdi ya da tek bir hücre değişirse hata veriyor.

## 1. Bütün politikalar

239 val sorusu, 52 bağımsız bileşen, ilk yanıt. 68 `comparison` sorusu hâlâ puansız olduğu için kalan dört paketin ağırlıkları geçici olarak yeniden ölçeklendi. "K / O / B" soruların küçük, orta ve büyük modele giden yüzdesi. AUROC, küçük modelin yeteceği soruları ayırma gücü. Maliyet, yanıtların ve varsa embedding çağrısının toplamı.

| Politika | Puan | Çıkarım / sayısal / sınıflandırma / ajan | Maliyet (CR) | B1'e göre düşüş | K / O / B | AUROC |
| :--- | ---: | :--- | ---: | ---: | :--- | ---: |
| B0, hep küçük | 77,72 | 95,1 / 53,7 / 76,9 / 83,3 | 0,028 | %98,6 | 100 / 0 / 0 | — |
| Hep orta | 76,20 | 94,8 / 41,8 / 80,8 / 91,7 | 0,051 | %97,5 | 0 / 100 / 0 | — |
| B1, hep büyük | 88,09 | 91,9 / 94,0 / 78,8 / 80,6 | 2,018 | — | 0 / 0 / 100 | — |
| B3a, hazır RouteLLM | `TODO(ölçülecek)` | | | | | |
| B3b, kNN | 81,13 | 95,1 / 65,7 / 76,9 / 83,3 | 0,209 | %89,6 | 93 / 0 / 7 | 0,727 |
| B3c, anahtar kelime kuralı | 85,95 | 91,9 / 85,1 / 80,8 / 80,6 | 1,427 | %29,3 | 15 / 8 / 76 | 0,406 |
| B3c, tek aşamalı doğrusal model | 77,72 | 95,1 / 53,7 / 76,9 / 83,3 | 0,030 | %98,5 | 100 / 0 / 0 | 0,733 |
| **B3c, iki aşamalı (ana yönlendirici)** | **88,19** | 94,9 / 85,1 / 76,9 / 94,4 | **0,558** | **%72,3** | 69 / 12 / 20 | **0,767** |
| **Görev türü kuralı, tahminli** | **89,23** | 95,1 / 94,0 / 76,9 / 83,3 | **0,732** | **%63,7** | 72 / 0 / 28 | **0,738** |
| B4, cascade | 83,69 | 95,1 / 74,6 / 76,9 / 83,3 | 0,385 | %80,9 | 92 / 0 / 8 | — |
| B6, oracle (üst sınır) | 95,49 | 96,6 / 97,0 / 90,4 / 97,2 | 0,722 | %64,2 | 76 / 6 / 18 | — |

- **Orta model tek başına işe yaramıyor.** Küçük modelden pahalı ama 1,5 puan düşük. Sayısal sorularda en zayıf model.
- **İki basit yönlendirici başarısız.** Tek aşamalı doğrusal model her soruyu küçük modele gönderiyor. Anahtar kelime kuralının AUROC'u yazı turanın (0,5) altında.
- **Embedding ücreti ilk kez dahil ve küçük.** kNN, iki doğrusal yönlendirici ve tahminli kural her istek için bir embedding çağrısı yapar. EVREN'in liste fiyatı 1 milyon token'a 0,037 CR, soru başına ortalama 300 token gidiyor. Bu, tasarrufu 0,1 puan azaltıyor. Önceki raporlardaki %72,5 ve %63,8 yalnızca yanıt maliyetiydi.

**Kalite–maliyet eğrisi.** Ucuzdan pahalıya B0, kNN, cascade, iki aşamalı B3c ve görev türü kuralı. B1 eğrinin altında kalıyor: kural daha yüksek puanı üçte birinden biraz fazla maliyetle veriyor. Eğrinin altındaki alan 86,21 (en fazla 100). Soru ve bileşen sayıları [packages.csv](tablolar/packages.csv), özet sayılar [summary.csv](tablolar/summary.csv) dosyasında. GPU-saniye görünümü [ayrı raporda](../2026-12-23-1.6-gpu-gorunumu/README.md).

![Fiyat ile kalite. Yatayda B1'in maliyetinin yüzdesi, dikeyde B1'e göre puan farkı ve %95 güven aralığı](tablolar/quality_cost_price.svg)

İki ölçütü birden karşılayan tek uygulanabilir politika görev türü kuralı: aralığının tamamı −3 puanın üstünde ve maliyeti B1'in %60'ının altında.

## 2. Rastgele seçime göre kazanç

"Yönlendirici işe yarıyor mu?" sorusunun iki ayrı karşılaştırması var. İkisi de tek bir çekiliş değil, beklenen değer:

- **Aynı oranda rastgele:** Politikanın her modele gönderdiği pay korunur, hangi soruların gideceği rastgele seçilir. Bunu geçen politika soruları ayırabiliyor demektir.
- **Tür içinde rastgele:** Pay her görev türünde ayrı korunur. Bunu geçen politika, görev türünden fazlasını biliyor demektir.

| Politika | Aynı oranda rastgeleye göre | Tür içinde rastgeleye göre |
| :--- | :--- | :--- |
| B3b, kNN | +2,72 [−0,70; 8,07] | +0,66 [−2,92; 5,58] |
| B3c, anahtar kelime kuralı | +0,45 [−2,43; 3,15] | +1,73 [−1,00; 4,43] |
| B3c, iki aşamalı | **+8,61 [3,06; 14,36]** | +1,86 [−2,05; 5,16] |
| Görev türü kuralı, tahminli | **+8,61 [2,75; 14,76]** | 0 (tanımı gereği) |
| B4, cascade | **+5,20 [2,08; 8,41]** | **+2,86 [1,03; 4,69]** |
| B6, oracle (üst sınır) | **+16,00 [9,92; 22,20]** | **+12,73 [8,24; 17,20]** |

Kalın yazılan farkların aralığı tamamen sıfırın üstünde. B0, B1 ve "hep orta" tek model kullandığı için rastgele karşılıkları kendileridir.

Oracle satırı, tür içinde kazanılabilecek 12,73 puan daha olduğunu gösteriyor. Ancak oracle modeli, puanlanan yanıtların doğru olup olmadığına bakarak seçiyor; bu payın bir kısmı şans ve kusurlu altınlardan geliyor. [Altın denetimine](../2026-12-23-1.2-altin-kontrolu/README.md) göre altınlar temizlenince modeller yalnızca sayısal sorularda ayrışıyor.

Aynı örüntü başka verilerde de bildirildi. [Lee (2026)](https://arxiv.org/abs/2608.23023), Korece, İngilizce ve Hintçe 294 soruda yönlendirmeyle kurtarılabilen 29 sorunun 21'ini tek başına görev türünün kurtardığını buldu. [Hossen ve arkadaşları (2026)](https://arxiv.org/abs/2610.23249) ise güvene dayalı yükseltmenin bazı görevlerde rastgeleyi geçtiğini, bazılarında geçmediğini gösterdi.

## 3. B1 ve görev türü kuralıyla farklar

| Politika | B1 − politika, ön kayıttaki aralık | Aynı fark, t aralığı | Politika − görev türü kuralı |
| :--- | :--- | :--- | :--- |
| B0 | 10,37 [1,04; 19,63] | [2,96; 17,78] | −11,51 [−19,92; −3,47] |
| Hep orta | 11,89 [2,54; 21,23] | [7,20; 16,59] | −13,04 [−22,44; −3,43] |
| B3b, kNN | 6,96 [−0,98; 15,21] | [−0,66; 14,59] | −8,10 [−15,59; −1,35] |
| B3c, anahtar kelime kuralı | 2,15 [−1,23; 6,12] | [−1,84; 6,14] | −3,29 [−7,82; 0,91] |
| B3c, iki aşamalı | −0,10 [−5,12; 5,68] | [−5,64; 5,44] | −1,04 [−6,34; 3,31] |
| Görev türü kuralı, tahminli | **−1,14 [−4,73; 2,17]** | [−4,95; 2,67] | — |
| B4, cascade | 4,40 [−2,09; 10,44] | [−1,47; 10,27] | −5,54 [−10,60; −0,47] |
| B6, oracle | −7,40 [−11,04; −4,33] | [−10,71; −4,09] | +6,26 [3,03; 10,11] |

Kalite ölçütü, ilk sütundaki üst sınırın en fazla 3 olmasıdır. Uygulanabilir politikalardan yalnızca görev türü kuralı geçiyor. Bu, B3c'nin kötü olduğunu göstermez: 239 soruyla kaybın 3 puanı aşmadığı gösterilemiyor. Test bölümünün bunu gösterme gücü [test tasarımı raporunda](../2026-12-23-1.1-test-tasarimi/README.md).

**Kesilen yanıtlar sonucu değiştirmiyor.** B1'in 239 yanıtından 3'ü düşünürken 4.096 token sınırına takıldı, boş kaldı ve 0 puan aldı. Bu sorular çıkarılınca B1'in tür kuralıyla farkı −1,13 [−4,75; 2,21], iki aşamalı B3c ile farkı −0,01 [−5,14; 5,90]. Bu ayrım oracle etiketleri için 8 Aralık'ta [sabitlenmişti](../2026-12-08-1.3-oracle-etiketleri/README.md). Öteki politikalar [differences.csv](tablolar/differences.csv) dosyasında (`b1_minus_policy_untruncated`), kesilen yanıt oranları [policies.csv](tablolar/policies.csv) dosyasında (`truncated_pct`).

## 4. Türü tahmin eden kural

Kural basit: sayısal sorular büyük modele, kalanı küçük modele. Türü artık veri etiketinden okumuyor. 1.119 train sorusunun embedding'iyle eğitilen doğrusal model, sorunun hangi tarafa gideceğini tahmin ediyor. Ayar aranmadı.

| Bölüm | Etikete bakan kuralla aynı karar |
| :--- | ---: |
| Train | %99,73 |
| Val | %100 |

Protokoldeki sınır %98'di, bu yüzden tablolarda taban çizgisi olarak tahminli sürüm kullanıldı. İki sürümün puanı ve maliyeti aynı.

Bu sonucu gerçek trafiğe genellemeyin. Setteki paketler birbirinden çok farklı biçimlerle üretildi, bu da türü tahmin etmeyi kolaylaştırıyor.

## 5. Henüz eksik iki satır

- **B3a, hazır RouteLLM.** Model yerelde koşulamıyor (ADR-004), Kaggle'da bir kez çalıştırılması gerekiyor. Kit hazır, adımlar [23 numaralı dosyada](../../../proje-sahibi/23-routellm-kaggle.md). Eşik train'de seçilecek, val'e bir kez bakılacak.
- **B1, düşünme kapalı.** `PREREG.md` bu satırı RQ1 tablosunda istiyor. Yanıtları 4. aşamada toplanıyor.

## 6. Yeniden üretim

```powershell
uv run python scripts/reproduce.py --out-dir runs/<yeni-klasör>
```

`runs/` altındaki girdiler Git'te değil. Elinde kod varsa ama girdiler yoksa, proje sahibinden girdi paketini alıp depo köküne açman gerekir. Paketi üreten komut:

```powershell
uv run python -m scripts.l1_inputs export --plan configs/reproduce/faz1-trainval.yaml --root . --out-dir <yeni-klasör>
```

Komut sırayla şunları yapar:

1. 13 girdinin SHA-256 özetini [plandaki](../../../../configs/reproduce/faz1-trainval.yaml) değerlerle karşılaştırır. Eksik ya da değişmiş girdinin adını yazar ve durur.
2. Depodaki 12.222 yanıtın (1.358 soru, üç model, üç tekrar) ortak özetini denetler.
3. Test boyutunu, 40 yönlendirici adayının train sonuçlarını, val kararlarını, cascade kalibrasyonunu, maliyet modelini ve canlı–simülasyon karşılaştırmasını yeniden hesaplar.
4. [Tabloları ve iki eğriyi](tablolar/) yazar, yayımlanmış sürümle karşılaştırır.

Kanıt, 23 Aralık: `git archive` ile çıkarılan kod, dört veri dosyası ve girdi paketi ayrı bir klasöre kondu. Test dosyaları o klasörde yoktu.

| Deneme | Sonuç | Süre |
| :--- | :--- | ---: |
| Son sürüm, bu bilgisayar | Bütün hücreler aynı | 420 sn |
| Embedding sütunu eklenmeden önceki sürüm | Bütün hücreler aynı | 428 sn |
| Aynı sürüm, daha eski bir işlemcinin hesap çekirdekleriyle (`OPENBLAS_CORETYPE=Haswell`) | Bütün hücreler aynı | 441 sn |
| Bir etiket değiştirildi, bir dosya silindi | Başlamadan durdu, iki dosyanın adını yazdı | — |
| Tablodaki bir hücre değiştirildi | Dosyayı, satırı ve sütunu gösterdi | — |

Önceki komut boş bir kopyada "yapılacak bir şey yok" deyip başarı koduyla çıkıyordu. Artık hata koduyla çıkıyor. `--runs-dir` seçeneği kaldırıldı; tek bir koşunun telemetri özeti için `--run-dir` duruyor.

Komut resmî etiketleri yeniden üretmiyor, girdi olarak alıyor. `routing` adımı kayıtlı yanıtları yeniden puanlayıp bu etiketlerle karşılaştırıyor: 1.358 sorunun hepsi uyuştu.

## 7. Bu aşamada düzeltilenler

| Sorun | Düzeltme |
| :--- | :--- |
| `B2_random` yalnızca ilk yönlendiricinin oranını kopyalıyordu. 17 Aralık'ın iki raporunda aynı adla iki farklı sayı vardı: 83,68 ve 77,35 | Her politikanın kendi rastgele karşılığı var, tek çekiliş yerine beklenen değer |
| `B3a` adı kendi yönlendiricilerimizdeydi. Planda bu ad hazır RouteLLM'in | Bizimkiler `B3c`. Eski raporlara not düşüldü |
| Görev türü kuralı türü etiketten biliyordu | Türü istekten tahmin eden sürüm |
| "Hep orta" satırı yoktu | Eklendi |
| `make reproduce` RQ1 tablolarını üretmiyordu | Bölüm 6 |
| Embedding ücreti bilinmiyordu, kayıtlarda 0 görünüyordu. EVREN tutarı metin olarak gönderiyor, kod yalnızca sayı kabul ediyordu | Metin de okunuyor. Liste fiyatı tabloya eklendi |
| 17 Aralık maliyet raporunda bozuk Türkçe karakterler vardı | Düzeltildi |

Doğrusal modelin eğitimi ve kNN de hızlandırıldı: `routing` adımı 500 saniyeden 153 saniyeye indi. Çıktıların bütün sayıları eskisiyle aynı.

## 8. Sınırlar

- Trafik ağırlığının %22'si olan `comparison` paketi puansız.
- Val bu çalışmada beşinci kez kullanıldı. Bu tablodan yönlendirici seçilmedi, ama val artık hiç görülmemiş veri sayılamaz. Son söz test bölümünde.
- Bölüm 2'deki "tür içinde rastgele" sütununda dört uygulanabilir politika sınandı ve çoklu karşılaştırma düzeltmesi yapılmadı. Cascade'in alt sınırı 1,03 olduğu için sonucu sınıra yakın değil, yine de keşifsel bir bulgu sayılmalı.
- Cascade'in rastgele karşılığı yalnızca puanı karşılaştırıyor. Cascade denediği her model için ücret ödüyor, rastgele politika ise yalnızca son model için.
- Maliyet liste fiyatıyla hesaplandı. EVREN gerçekte her embedding çağrısına en az 0,0001 CR yazıyor; bu tabanla B3c'nin tasarrufu %71,3, kuralınki %62,6 olur.
- [Fiyat oranı tablosu](tablolar/price_ratio.csv) yalnızca yanıt maliyetidir. Embedding eklenince B3c satırları oran 14'te 0,1 puan, oran 1'de 1,7 puan düşer.
- Sayılar resmî altınlar ve puanlayıcıyla. İkisi için de [bekleyen bir karar](../../../proje-sahibi/21-ertelenen-kararlar.md) var; değişirse girdi listesi ve tablolar yenilenir.

## Uyarılar

- `make reproduce` boş bir kopyada artık hata koduyla çıkıyor. Bu davranışa güvenen bir betik varsa güncellenmeli.
- Uygulanabilir politikalardan yalnızca görev türü kuralı kalite ölçütünü geçti. Bunun ana iddiaya etkisi [21 numaralı dosyadaki](../../../proje-sahibi/21-ertelenen-kararlar.md) 1. karar.
- Girdi paketi (12.231 dosya) Git'te değil. Kaybolursa tablolar yeniden üretilemez; `runs/` klasörünün yedeği gerekli.

## Doğrulayamadıklarım

- RouteLLM satırı. Kaggle koşusu yapılmadı.
- Embedding çağrısının yanıt süresine etkisi. Bu tablo yalnızca puan ve maliyeti karşılaştırıyor.
- Komutun başka bir bilgisayarda aynı sonucu vermesi. Denemeler aynı bilgisayarda yapıldı, yalnızca işlemci farkı taklit edildi.

## Test edilmeyen varsayımlar

- Tür tahmininin gerçek kullanıcı isteklerinde de doğru çalışması.
- `comparison` puanları gelince sıralamanın değişmemesi.
- Oracle'ın tür içi payının (12,73 puan) ne kadarının şans olduğu.
