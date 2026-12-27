# Faz 1.4 — Temel çizgiler ve tek komutla yeniden üretim

> **Önceki katman tanımı (25 Aralık 2026).** Buradaki orta katman düşünmeyen `qwen3.8-flash-next`. RQ1'in orta katmanı artık düşünen `gemma-4-31b`; güncel tablolar [yeni raporda](../2026-12-24-1.4-orta-katman/README.md).

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench` train ve val. Test bölümü açılmadı, `PREREG.md` değişmedi. Bütün puanlar kayıtlı yanıtlardan hesaplandı; yalnızca embedding fiyatını görmek için altı kısa deneme çağrısı yapıldı. Düşünen küçük ve orta model ile düşünmeyen büyük modelin yanıtları 4. aşamada toplandı. Politikalar ve okuma kuralları, sayılar görülmeden [protokolde](../../../superpowers/specs/2026-12-23-baselines-reproduce-design.md) sabitlendi.

**En güçlü rakip bir yönlendirici değil: her soruyu düşünen küçük modele göndermek.** Bu satır 4. aşamada eklendi. 89,40 puan alıyor, B1'den %91,5 ucuz ve iki ölçütü de karşılıyor. Bugünkü yönlendiricilerden puanı bundan yüksek olan yok, bundan ucuz olan tek yönlendirici ise 11,7 puan geride. Ne anlama geldiği [1.3 raporunda](../2026-12-23-1.3-dusunme-kipi/README.md).

**Yönlendiricinin (B3c) kazancının çoğu görev türünü bilmekten geliyor.** B3c, modelleri aynı sıklıkta ama rastgele kullanan bir politikadan 8,61 puan iyi [3,06; 14,36]. Rastgele seçim her görev türünün kendi içinde yapılınca fark 1,86 puana iniyor ve aralık sıfırı içeriyor [−2,05; 5,16].

**Aynı tür içinde zor soruyu ayırdığı gösterilen tek politika cascade (B4):** +2,86 puan [1,03; 4,69]. Cascade önce küçük modeli dener, cevabına güvenmezse üst modele geçer. Toplam puanı yine de görev türü kuralının 5,54 puan altında.

**Görev türü kuralı artık uygulanabilir.** Türü istekten tahmin eden sürüm, val'deki 239 sorunun hepsinde etikete bakan kuralla aynı kararı verdi. 89,23 puanla iki ölçütü de karşılıyor: B1 ile farkı −1,14 [−4,73; 2,17] (üst sınır 3'ün altında), maliyeti %63,7 düşük.

**Tablolar tek komutla üretiliyor.** Yalnızca kodun ve listelenen girdilerin bulunduğu ayrı bir klasörde komut aynı tabloları yaklaşık 9 dakikada üretti. Bir girdi ya da tek bir hücre değişirse hata veriyor.

## 1. Bütün politikalar

239 val sorusu, 52 bağımsız bileşen, ilk yanıt. 68 `comparison` sorusu hâlâ puansız olduğu için kalan dört paketin ağırlıkları geçici olarak yeniden ölçeklendi. "K / O / B" soruların küçük, orta ve büyük modele giden yüzdesi. AUROC, küçük modelin yeteceği soruları ayırma gücü. Maliyet, yanıtların ve varsa embedding çağrısının toplamı. Satırda aksi yazmıyorsa küçük ve orta model düşünmeden, büyük model düşünerek yanıt veriyor.

| Politika | Puan | Çıkarım / sayısal / sınıflandırma / ajan | Maliyet (CR) | B1'e göre düşüş | K / O / B | AUROC |
| :--- | ---: | :--- | ---: | ---: | :--- | ---: |
| B0, hep küçük | 77,72 | 95,1 / 53,7 / 76,9 / 83,3 | 0,028 | %98,6 | 100 / 0 / 0 | — |
| **Hep küçük, düşünerek** | **89,40** | 95,6 / 94,0 / 78,8 / 80,6 | **0,171** | **%91,5** | 100 / 0 / 0 | — |
| Hep orta | 76,20 | 94,8 / 41,8 / 80,8 / 91,7 | 0,051 | %97,5 | 0 / 100 / 0 | — |
| Hep orta, düşünerek | 89,36 | 96,8 / 91,0 / 76,9 / 86,1 | 0,230 | %88,6 | 0 / 100 / 0 | — |
| B1, hep büyük | 88,09 | 91,9 / 94,0 / 78,8 / 80,6 | 2,018 | — | 0 / 0 / 100 | — |
| B1, düşünmeden | 67,73 | 92,0 / 37,3 / 51,9 / 91,7 | 0,470 | %76,7 | 0 / 0 / 100 | — |
| B3a, hazır RouteLLM | `TODO(ölçülecek)` | | | | | |
| B3b, kNN | 81,13 | 95,1 / 65,7 / 76,9 / 83,3 | 0,209 | %89,6 | 93 / 0 / 7 | 0,727 |
| B3c, anahtar kelime kuralı | 85,95 | 91,9 / 85,1 / 80,8 / 80,6 | 1,427 | %29,3 | 15 / 8 / 76 | 0,406 |
| B3c, tek aşamalı doğrusal model | 77,72 | 95,1 / 53,7 / 76,9 / 83,3 | 0,030 | %98,5 | 100 / 0 / 0 | 0,733 |
| **B3c, iki aşamalı (ana yönlendirici)** | **88,19** | 94,9 / 85,1 / 76,9 / 94,4 | **0,558** | **%72,3** | 69 / 12 / 20 | **0,767** |
| **Görev türü kuralı, tahminli** | **89,23** | 95,1 / 94,0 / 76,9 / 83,3 | **0,732** | **%63,7** | 72 / 0 / 28 | **0,738** |
| Görev türü kuralı, kipi de seçen | 89,23 | 95,1 / 94,0 / 76,9 / 83,3 | 0,105 | %94,8 | 100 / 0 / 0 | — |
| B4, cascade | 83,69 | 95,1 / 74,6 / 76,9 / 83,3 | 0,385 | %80,9 | 92 / 0 / 8 | — |
| B6, oracle (üst sınır) | 95,49 | 96,6 / 97,0 / 90,4 / 97,2 | 0,722 | %64,2 | 76 / 6 / 18 | — |

- **Orta model düşünmeden işe yaramıyor.** Küçük modelden pahalı ama 1,5 puan düşük, sayısal sorularda da ondan zayıf.
- **Kipi de seçen kural** sayısal soruları büyük model yerine düşünen küçük modele gönderiyor. Hangi türde düşünüleceği train'de seçildi.
- **İki basit yönlendirici başarısız.** Tek aşamalı doğrusal model her soruyu küçük modele gönderiyor. Anahtar kelime kuralının AUROC'u yazı turanın (0,5) altında.
- **Embedding ücreti ilk kez dahil ve küçük.** kNN, iki doğrusal yönlendirici ve tahminli kural her istek için bir embedding çağrısı yapar. EVREN'in liste fiyatı 1 milyon token'a 0,037 CR, soru başına ortalama 300 token gidiyor. Bu, tasarrufu 0,1 puan azaltıyor. Önceki raporlardaki %72,5 ve %63,8 yalnızca yanıt maliyetiydi.

**Kalite–maliyet eğrisi.** Eğriyi üç politika oluşturuyor: B0, kipi de seçen kural ve hep küçük, düşünerek. Bugünkü yönlendiricilerin hepsi ve B1 eğrinin altında: aynı ya da daha yüksek puanı daha ucuza veren bir seçenek var. Eğrinin altındaki alan 87,95 (en fazla 100), düşünen satırlar eklenmeden önce 86,21'di. Soru ve bileşen sayıları [packages.csv](tablolar/packages.csv), özet sayılar [summary.csv](tablolar/summary.csv) dosyasında. GPU-saniye görünümü [ayrı raporda](../2026-12-23-1.6-gpu-gorunumu/README.md).

![Fiyat ile kalite. Yatayda B1'in maliyetinin yüzdesi, dikeyde B1'e göre puan farkı ve %95 güven aralığı](tablolar/quality_cost_price.svg)

İki ölçütü birden dört politika karşılıyor: hep küçük ve hep orta (ikisi de düşünerek), kipi de seçen kural ve tahminli kural. Dördünün de aralığının tamamı −3 puanın üstünde, maliyeti B1'in %60'ının altında.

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
| Hep küçük, düşünerek | **−1,31 [−5,48; 2,54]** | [−5,73; 3,11] | +0,17 [−2,64; 3,17] |
| Hep orta | 11,89 [2,54; 21,23] | [7,20; 16,59] | −13,04 [−22,44; −3,43] |
| Hep orta, düşünerek | **−1,27 [−4,71; 2,25]** | [−4,96; 2,42] | +0,13 [−4,58; 4,79] |
| B1, düşünmeden | 20,37 [10,22; 30,58] | [13,87; 26,87] | −21,51 [−31,66; −11,53] |
| B3b, kNN | 6,96 [−0,98; 15,21] | [−0,66; 14,59] | −8,10 [−15,59; −1,35] |
| B3c, anahtar kelime kuralı | 2,15 [−1,23; 6,12] | [−1,84; 6,14] | −3,29 [−7,82; 0,91] |
| B3c, iki aşamalı | −0,10 [−5,12; 5,68] | [−5,64; 5,44] | −1,04 [−6,34; 3,31] |
| Görev türü kuralı, tahminli | **−1,14 [−4,73; 2,17]** | [−4,95; 2,67] | — |
| Görev türü kuralı, kipi de seçen | **−1,14 [−5,36; 2,65]** | [−5,52; 3,24] | 0,00 [−1,76; 2,23] |
| B4, cascade | 4,40 [−2,09; 10,44] | [−1,47; 10,27] | −5,54 [−10,60; −0,47] |
| B6, oracle | −7,40 [−11,04; −4,33] | [−10,71; −4,09] | +6,26 [3,03; 10,11] |

Kalite ölçütü, ilk sütundaki üst sınırın en fazla 3 olmasıdır. Kalın yazılan dört politika geçiyor. Hep küçük, düşünerek ile kipi de seçen kural sınıra yakın: t aralığıyla üst sınırları 3,11 ve 3,24 oluyor. B3c'nin geçememesi kötü olduğunu göstermez: 239 soruyla kaybın 3 puanı aşmadığı gösterilemiyor. Test bölümünün bunu gösterme gücü [test tasarımı raporunda](../2026-12-23-1.1-test-tasarimi/README.md).

**Kesilen yanıtlar sonucu değiştirmiyor.** B1'in 239 yanıtından 3'ü düşünürken 4.096 token sınırına takıldı, boş kaldı ve 0 puan aldı. Bu sorular çıkarılınca B1'in tür kuralıyla farkı −1,13 [−4,75; 2,21], iki aşamalı B3c ile farkı −0,01 [−5,14; 5,90]. Düşünen küçük modelin 3 kesilen yanıtı da çıkarılınca B1'in onunla farkı −1,76 [−5,92; 2,12]. Bu ayrım oracle etiketleri için 8 Aralık'ta [sabitlenmişti](../2026-12-08-1.3-oracle-etiketleri/README.md). Öteki politikalar [differences.csv](tablolar/differences.csv) dosyasında (`b1_minus_policy_untruncated`), kesilen yanıt oranları [policies.csv](tablolar/policies.csv) dosyasında (`truncated_pct`).

## 4. Türü tahmin eden kural

Kural basit: sayısal sorular büyük modele, kalanı küçük modele. Türü artık veri etiketinden okumuyor. 1.119 train sorusunun embedding'iyle eğitilen doğrusal model, sorunun hangi tarafa gideceğini tahmin ediyor. Ayar aranmadı.

| Bölüm | Etikete bakan kuralla aynı karar |
| :--- | ---: |
| Train | %99,73 |
| Val | %100 |

Protokoldeki sınır %98'di, bu yüzden tablolarda taban çizgisi olarak tahminli sürüm kullanıldı. İki sürümün puanı ve maliyeti aynı.

Bu sonucu gerçek trafiğe genellemeyin. Setteki paketler birbirinden çok farklı biçimlerle üretildi, bu da türü tahmin etmeyi kolaylaştırıyor.

## 5. B1'in iki kipi ve eksik satır

**B1, düşünme kapalı.** `PREREG.md` §2 (K4) bu satırı ve maliyet asimetrisi notunu istiyor. Bugünkü katmanlarda yalnızca büyük model düşünüyor, bu da B1'i pahalı gösterip %40 ölçütünü kolaylaştırıyor. Düşünmeyen B1 4,3 kat ucuz, ama 20 puan düşük. Maliyeti ona göre ölçseydik B3c %19, tahminli kural %56 pahalı çıkardı; cascade %18, düşünen küçük model %64 ucuz kalırdı. Sütun: [policies.csv](tablolar/policies.csv), `saving_vs_b1_off_pct`.

**Eksik satır: B3a, hazır RouteLLM.** Model yerelde koşulamıyor (ADR-004), Kaggle'da bir kez çalıştırılması gerekiyor. Kit hazır, adımlar [23 numaralı dosyada](../../../proje-sahibi/23-routellm-kaggle.md). Eşik train'de seçilecek, val'e bir kez bakılacak.

## 6. Yeniden üretim

```powershell
uv run python scripts/reproduce.py --plan configs/reproduce/faz1-trainval.yaml --out-dir runs/<yeni-klasör>
```

`runs/` altındaki girdiler Git'te değil. Elinde kod varsa ama girdiler yoksa, proje sahibinden girdi paketini alıp depo köküne açman gerekir. Paketi üreten komut:

```powershell
uv run python -m scripts.l1_inputs export --plan configs/reproduce/faz1-trainval.yaml --root . --out-dir <yeni-klasör>
```

Komut sırayla şunları yapar:

1. 13 girdinin SHA-256 özetini [plandaki](../../../../configs/reproduce/faz1-trainval.yaml) değerlerle karşılaştırır. Eksik ya da değişmiş girdinin adını yazar ve durur.
2. Depodaki 16.296 yanıtın ortak özetini denetler: 1.358 soru ve üç model, bugünkü düşünme kipinde üç, öteki kipte bir tekrar.
3. Test boyutunu, 40 yönlendirici adayının train sonuçlarını, val kararlarını, cascade kalibrasyonunu, maliyet modelini, iki düşünme kipinin karşılaştırmasını ve canlı–simülasyon karşılaştırmasını yeniden hesaplar.
4. [Tabloları ve iki eğriyi](tablolar/) yazar, yayımlanmış sürümle karşılaştırır.

Kanıt, 23 Aralık: `git archive` ile çıkarılan kod, dört veri dosyası ve girdi paketi ayrı bir klasöre kondu. Test dosyaları o klasörde yoktu.

| Deneme | Sonuç | Süre |
| :--- | :--- | ---: |
| **Son sürüm (düşünen satırlar ve eğrilerle)** | Bütün hücreler ve iki şekil aynı | 545 sn |
| Embedding sütunu eklenmeden önceki sürüm | Bütün hücreler aynı | 428 sn |
| O sürüm, daha eski bir işlemcinin hesap çekirdekleriyle (`OPENBLAS_CORETYPE=Haswell`) | Bütün hücreler aynı | 441 sn |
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
- Val bu çalışmada beşinci kez, düşünen satırlarla altıncı kez kullanıldı. Bu tablodan yönlendirici seçilmedi, ama val artık hiç görülmemiş veri sayılamaz. Son söz test bölümünde.
- Bölüm 2'deki "tür içinde rastgele" sütununda dört uygulanabilir politika sınandı ve çoklu karşılaştırma düzeltmesi yapılmadı. Cascade'in alt sınırı 1,03 olduğu için sonucu sınıra yakın değil, yine de keşifsel bir bulgu sayılmalı.
- Cascade'in rastgele karşılığı yalnızca puanı karşılaştırıyor. Cascade denediği her model için ücret ödüyor, rastgele politika ise yalnızca son model için.
- Maliyet liste fiyatıyla hesaplandı. EVREN gerçekte her embedding çağrısına en az 0,0001 CR yazıyor; bu tabanla B3c'nin tasarrufu %71,3, kuralınki %62,6 olur.
- [Fiyat oranı tablosu](tablolar/price_ratio.csv) yalnızca yanıt maliyetidir. Embedding eklenince B3c satırları oran 14'te 0,1 puan, oran 1'de 1,7 puan düşer.
- Sayılar resmî altınlar ve puanlayıcıyla. İkisi için de [bekleyen bir karar](../../../proje-sahibi/21-ertelenen-kararlar.md) var; değişirse girdi listesi ve tablolar yenilenir.

## Uyarılar

- `make reproduce` boş bir kopyada artık hata koduyla çıkıyor. Bu davranışa güvenen bir betik varsa güncellenmeli.
- Bugünkü yönlendiricilerden yalnızca görev türü kuralı kalite ölçütünü geçti ve düşünen küçük model ondan da ucuz. Bunun ana iddiaya etkisi [21 numaralı dosyadaki](../../../proje-sahibi/21-ertelenen-kararlar.md) 12. ve 1. kararlar.
- Girdi paketi (16.305 dosya) Git'te değil. Kaybolursa tablolar yeniden üretilemez; `runs/` klasörünün yedeği gerekli.

## Doğrulayamadıklarım

- RouteLLM satırı. Kaggle koşusu yapılmadı.
- Embedding çağrısının yanıt süresine etkisi. Bu tablo yalnızca puan ve maliyeti karşılaştırıyor.
- Komutun başka bir bilgisayarda aynı sonucu vermesi. Denemeler aynı bilgisayarda yapıldı, yalnızca işlemci farkı taklit edildi.

## Test edilmeyen varsayımlar

- Tür tahmininin gerçek kullanıcı isteklerinde de doğru çalışması.
- `comparison` puanları gelince sıralamanın değişmemesi.
- Oracle'ın tür içi payının (12,73 puan) ne kadarının şans olduğu.
