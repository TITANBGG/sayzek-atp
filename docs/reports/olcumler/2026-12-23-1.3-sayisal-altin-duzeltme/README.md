# Faz 1.3 — Sayısal altın cevapların denetimi ve düzeltilmesi (train + val)

**Tarih:** 2026-12-23. **Kapsam:** `TR-RouteBench v1_draft4` train ve val bölümlerindeki 392 sayısal soru. Test bölümü açılmadı, model çağrısı yapılmadı, `PREREG.md` değişmedi.

392 sorunun tamamı soru metninden yeniden çözüldü. **55'inin altın cevabı yanlıştı (%14).** Yeni geliştirme sürümünde (`numfix2`) 56 altın değişti, 18 soru çıkarıldı:

- 39 altın kesin yanlıştı, düzeltildi.
- 35 soruda cevap, sorunun nasıl okunduğuna bağlıydı. 17'sinin altını [20 numaralı dosyada](../../../proje-sahibi/20-sayisal-altin-kararlari.md) önerilen okumaya göre belirlendi. Kalan 18 sorunun metni düzelmeden tek cevabı yok; bunlar çıkarıldı.

> **Bu kararları kim verdi?** Proje sahibi 20 numaralı dosyayı doldurduğunu bildirdi, ama işaretli bir kopya bulunamadı. Sormadan devam edilmesini istediği için dosyadaki **öneriler** uygulandı. Kararla belirlenen 17 altının hepsi train'de, yani val puanlarını etkilemiyor; val'den yalnızca 5 soru çıktı. Başka bir seçenek istenirse `scripts/fix_numeric_golds.py` içindeki `DECISIONS` tablosu değiştirilip §7'deki komutlar yeniden çalıştırılır.

Kalan 374 sorunun 48'inde oracle etiketi değişti. Hiçbir modelin çözemediği (`unsolvable`) sayısal soru sayısı 72'den 11'e indi; aradaki 61 sorunun 17'si çıkarılanlardandı.

Test boyutu önerisi (1.1) ile yönlendirici, cascade ve maliyet sonuçları (1.4, 1.5, 1.6) eski altınlarla hesaplandı. Bunlar düzeltilmiş altınlarla [yeniden hesaplandı](../2026-12-23-1.4-yeniden-hesap/README.md); eski sayılar kullanılmamalı.

## 1. Denetim sonucu

| Durum | Train | Val | Toplam |
| :--- | ---: | ---: | ---: |
| Altın doğru | 262 | 56 | 318 |
| Altın kesin yanlıştı, düzeltildi | 28 | 11 | 39 |
| Cevap okumaya bağlı, önerilen okuma uygulandı | 17 | 0 | 17 |
| Tek cevabı yok, çıkarıldı | 13 | 5 | 18 |
| **Toplam** | **320** | **72** | **392** |

Son iki satırdaki 35 sorunun 16'sında eski altın hiçbir okumaya uymuyordu (39 ile birlikte 55 yanlış altın), 19'unda ise olası cevaplardan biriydi.

Doğru sayılan 318 altının 25'inde daha zayıf bir okuma başka bir cevap veriyor: `004-06`–`08`, `014-04`, `014-06`, `035-06`–`08`, `037-07`, `049-03`–`05`, `050-03`–`05`, `057-01`, `061-03`–`08`, `068-06`–`08`. Altın en doğrudan okumaya uyduğu için bunlara dokunulmadı; insan doğrulamasında önce bunlara bakılmalı. `008-01` ve `008-05`'te hesap yarım eser veriyor (212,5 ve 237,5); altın tam sayıyı koruyor ve fark ±%1 içinde.

Önceki denetimin 29 hata adayının tamamı gerçekten yanlış çıktı: 26'sının tek doğru cevabı vardı, 3'ü (`082-06`, `082-07`, `082-08`) kararla belirlendi. Bunlara 26 yeni hata eklendi: 13'ünün tek doğru cevabı vardı, 13'ü karara kaldı. Yeni hataların dördünü (`022-01`, `022-08`, `034-06`, `034-07`) puanlayıcının ±%1 toleransı gizliyordu. Yanlış 55 altının 51'i bu toleransın dışında, yani puanları gerçekten bozuyordu.

## 2. Altınlar neden yanlıştı?

Altınları kod hesaplıyor, ama formülü soru şablonuyla birlikte dil modeli yazmıştı. Üretim hattı formülün çalıştığını denetliyor, soruyu yanıtladığını denetlemiyordu. Asıl formüllerin dosyası test şablonlarını da içerdiği için açılmadı; hatalı 23 şablon varyantının formülü altınlardan geriye doğru kuruldu. Bu formüller, varyantlardaki 65 altının 65'ini de aynen üretiyor. 65 altının 10'u, hatalı formüle rağmen seçilen sayılarda doğru çıkmış.

Soru numaraları kısaltıldı: `016-03`, `rb1-num-016-03` demek.

| Hata türü | Şablon | Formülün yaptığı | Düzeltilen altınlar (eski → yeni) | Karara kalanlar |
| :--- | :--- | :--- | :--- | :--- |
| Birim hatası | 082 kolay, orta, zor | Süre yerine gidilen yolu (km) 60 ile çarpıyor | `082-01` 9650 → 170; `082-02` 19240 → 280; `082-03` 14430 → 180; `082-04` 22250 → 240; `082-05` 16830 → 240 | `082-06`, `082-07`, `082-08`: 20.1 |
| Başka soruyu yanıtlıyor | 018 orta, zor | Günlük ürün sayısı yerine gereken üretim hattı sayısını veriyor | `018-03` 32 → 400; `018-04` 29 → 300; `018-05` 2 → 100; `018-06` 49 → 600; `018-07` 43 → 400; `018-08` 24 → 200 | — |
| Başka soruyu yanıtlıyor | 078 orta | Gereken günlük kapasite yerine plana göre artışı veriyor | `078-03` 37 → 72; `078-04` 26.90 → 41.90; `078-05` 15.45 → 25.45 | — |
| Etkisiz sayı sonucu değiştiriyor | 042 zor | Günlük toplamdan belli olan vardiya payını ayrıca mola kadar azaltıyor | `042-06` 844 → 900; `042-07` 641 → 675; `042-08` 1110 → 1200 | — |
| Etkisiz sayı sonucu değiştiriyor | 066 orta, zor | "Mola bitiminden itibaren" sorulduğu hâlde mola günlerini ekliyor | `066-05` 13 → 12 | `066-03`, `066-04`: 20.5; `066-06`, `066-07`, `066-08`: çıkarıldı (20.7) |
| Yüzde yanlış tabana uygulanıyor | 039 orta, zor | Fire veren ürünlerin iade oranını sağlam ürünlere uyguluyor | `039-06` 842.40 → 725.40; `039-07` 642.60 → 773.10; `039-08` 718.08 → 753.28 | `039-03`, `039-04`, `039-05`: 20.3 |
| Yüzde yanlış tabana uygulanıyor | 057 zor | İndirimi ek siparişin tutarına değil, modül adedine uyguluyor | — | `057-06`, `057-07`, `057-08`: çıkarıldı (20.10) |
| Yalnız bazı sayılarda doğru | 033 kolay, zor | İndirimli aylar sözleşmeyi aşınca kalan ay sayısını negatif alıyor | `033-01` 10900 → 11100; `033-07` 273060 → 280998 | — |
| Yalnız bazı sayılarda doğru | 065 zor | İkinci eşik birinciden küçük seçilince 50 işi iki kez sayıyor | `065-06` 93360 → 81360 | — |
| Yalnız bazı sayılarda doğru | 067 zor | Tüketim sınırın altındayken negatif ceza hesaplıyor | `067-06` 9675 → 9900 | — |
| Yanlış işaret | 016 orta | Soru azalışı negatif istediği hâlde pozitif yazıyor | `016-03` 8 → -8; `016-04` 1 → -1; `016-05` 5.50 → -5.50 | — |
| Yukarı yuvarlama eksik | 050 zor | Ek araç yerine yaklaşık toplam araç sayısını veriyor | `050-06` 9 → 3; `050-07` 11 → 6; `050-08` 6 → 5 | — |
| Yukarı yuvarlama eksik | 080 kolay | Artan ürünler için gereken rafı saymıyor | `080-01` 9 → 10; `080-02` 9 → 10 | — |
| Yukarı yuvarlama eksik | 014 zor | Süre tam bölününce her gruba fazladan bir oturum ekliyor | — | `014-07`, `014-08`: çıkarıldı (20.8) |
| İstenmeyen yuvarlama | 022 kolay, zor | Sonucu bir ondalığa yuvarlıyor | `022-01` 83.30 → 83.33; `022-06` 3 → 3.04; `022-07` 3.20 → 3.24; `022-08` 8.10 → 8.05 | — |
| İstenmeyen yuvarlama | 034 zor | Yol süresini ara adımda tam dakikaya yuvarlıyor | `034-06` 472 → 468; `034-07` 664 → 660 | — |

Üretim hattında bu hatalara zemin hazırlayan dört nokta var:

- **İkinci bir çözüm yoktu.** Formül soruyla hiç karşılaştırılmadı.
- **Formül dilinde yukarı yuvarlama işlevi yoktu.** "Kaç araç gerekir?" gibi sorularda model ya aşağı yuvarladı ya da dolambaçlı formüller yazdı.
- **Üretici istemi her sayının formülde kullanılmasını zorunlu tutuyor.** Bu kural, sonucu etkilememesi gereken sayıların (mola, hız) formüle girmesini teşvik etmiş olabilir; doğrudan kanıtı yok.
- **Sayı aralıkları metnin varsayımlarını korumuyor.** Örneğin ikinci indirim eşiği birinciden küçük seçilebiliyor.

## 3. Tartışılabilecek düzeltmeler

Bu maddeler düzeltildi, ama metinlerinde itiraza açık bir nokta var:

| Soru | İtiraz | Neden yine de düzeltildi? |
| :--- | :--- | :--- |
| `082-03`, `082-04`, `082-05` | Mola sayılırsa cevap 210, 290, 270 olur | Soru "kaç dakika **yol almıştır**" diyor |
| `042-06`, `042-07`, `042-08` | "Molalar hariç" ifadesi miktarı azaltıyor gibi okunabilir | Günlük toplam ve vardiya sayısı verilmiş; azaltılırsa vardiyaların toplamı günlük miktarı tutmuyor |
| `039-06`, `039-07`, `039-08` | İadeler ayrıca düşülürse cevap 707.40, 732.60, 726.88 olur | İadeler zaten çıktıya girmeyen firenin parçası; soru ayrıca düşülmelerini istemiyor |
| `065-06` | Eşikler ters sırada; ikinci bir hesap 81720 veriyor | İki değer de ±%1 içinde, puan değişmiyor |
| `067-06` | Soru "6.000 kWh'yi aştığına göre" diyor, tüketim ise 5.500 kWh | Aşım olmadığı için ceza da yok |

## 4. Oracle etiketlerine etkisi

Hesap, saklanan train/val yanıtlarıyla yapıldı. Eski altınlarla resmî etiketler ve tekrar puanları 392/392 yeniden üretildi, ardından yalnızca altınlar değiştirildi. Son iki satır, karara kalan 35 soruyu hem önce hem sonra dışarıda bırakıyor.

| Sayısal sorular | Soru | `small` | `medium` | `large` | `unsolvable` |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Train + val, önce | 392 | 200 | 11 | 109 | 72 |
| Train + val, sonra | 374 | 223 | 9 | 131 | 11 |
| Train, önce | 320 | 165 | 8 | 87 | 60 |
| Train, sonra | 307 | 188 | 6 | 104 | 9 |
| Val, önce | 72 | 35 | 3 | 22 | 12 |
| Val, sonra | 67 | 35 | 3 | 27 | 2 |
| Karara kalan 35 soru hariç, önce | 357 | 200 | 8 | 108 | 41 |
| Karara kalan 35 soru hariç, sonra | 357 | 220 | 9 | 120 | 8 |

48 etiket değişti: 22'si `unsolvable` → `small`, 22'si `unsolvable` → `large`, 2'si `medium` → `large`, 1'i `large` → `medium`, 1'i `medium` → `small`. Bunların 34'ü kesin düzeltmelerden, 14'ü kararlardan geliyor. Val'de yalnızca 6 etiket değişti, hepsi `unsolvable` → `large`.

Kesin düzeltilen 39 sorunun beşinde etiket değişmedi. Dördünde fark zaten ±%1 içindeydi. `065-06` ise çözülemez kaldı: `large` katmanının üç yanıtı da boş, diğer iki katmanınkiler yanlış.

Bütün paketlerde `unsolvable` oranı %10,3'ten (142/1.376) %6,0'a (81/1.358) indi. `small` 1.030 → 1.053, `medium` 83 → 81, `large` 121 → 143 oldu.

| Sayısal ortalama puan | `small` | `medium` | `large` |
| :--- | ---: | ---: | ---: |
| Train, önce | 51,1 | 35,7 | 79,2 |
| Train, sonra | 60,7 | 40,3 | 93,4 |
| Val, önce | 49,5 | 33,8 | 81,0 |
| Val, sonra | 53,2 | 36,8 | 93,0 |

Çıkarılan sorular ortalamaları da yükseltiyor. Karara kalan sorular iki tarafta da dışarıda bırakılınca düzeltmenin kendi etkisi görülüyor: train'de `small` 56,3 → 63,1 ve `large` 87,0 → 94,7; val'de `small` 52,7 → 53,2 ve `large` 85,1 → 93,0. Yani train'de iki katman birlikte, val'de neredeyse yalnızca `large` yükseliyor. Bu yüzden her şeyi `large`'a gönderen taban çizgisi (B1) val'de güçlenir ve yönlendiricilerin B1'e göre sonuçları kötüleşebilir. En kırılgan sonuç, [1.4 AUROC raporundaki](../2026-12-17-1.4-yonlendirici-auroc/README.md) "kalite kaybı ≤ 3 puan: Tuttu" satırı: güven aralığının üst sınırı 2,9901, yani 3 puanlık sınırın hemen altında. Bu raporda yönlendirici hesabı yapılmadı.

## 5. Yöntem ve sınırları

1. 49 şablon grubunun kolay, orta ve zor varyantları (147 çözüm) yalnızca soru metninden, kesirli aritmetikle çözüldü. Çözüm dosyası altınlarla karşılaştırılmadan önce donduruldu (SHA-256 `2c1a1a4f…2399`); depodaki çözümler 392 sorunun tamamında onunla aynı sonucu veriyor.
2. Altınlar çözümlerle iki ondalıkta karşılaştırıldı. ±%1 toleransla karşılaştırmak dört hatayı gizliyordu.
3. Metnin izin verdiği başka okumalar da hesaplandı. Cevap okumaya göre değişiyorsa soru 20 numaralı dosyaya kaldı. Tek istisna `082-03/04/05`; gerekçesi §3'te.
4. Modellerin altınla anlaşamadığı sorular değil, bütün sorular incelendi. Düzeltmeler bu yüzden modellerin yanıldığı yere göre seçilmiş değil.

Sınırlar:

- **Çözümleri ve 20 numaralı dosyadaki önerileri aynı yapay zekâ ajanı yazdı.** İnsan doğrulaması (`κ ≥ 0,80`) hâlâ yapılmadı; kararla belirlenen 17 altın doğrulamanın ilk sırasında olmalı.
- **Körlük tam değil.** 14 grupta (016, 018, 022, 033, 039, 042, 049, 050, 051, 067, 073, 078, 080, 082) eski altınlar veya formüller 22 Aralık denetiminde görülmüştü; 35 grup kör çözüldü. `050` zor'un hatalı formülü de o denetimin çıktısından alındı. `014` zor ve `062` için birer ek okuma, eski altınlar ve saklanan model yanıtları görüldükten sonra eklendi; `062-05` bu yüzden "doğru"dan karara kalanlara geçti ve çıkarıldı. Ana çözümler değişmedi.
- **Test bölümü denetlenmedi.** Oradaki 33 sayısal şablon (264 soru) aynı üretici ve aynı kurallarla yazıldı; benzer hatalar beklenmeli. Test dondurulmadan önce, model yanıtı üretilmeden ayrı bir kör denetim gerekiyor. Test şablonlarını da içeren `numeric_specs_v1.jsonl`, 22 Aralık denetiminde yalnızca train/val satırlarına süzülerek okunmuştu; bu çalışmada açılmadı.
- **Metin kusurları düzeltilmedi.** Örneğin `057` sorularında yüzde işareti eksik ("5 kadarı"). Metin değişirse model yanıtlarının yeniden toplanması gerekir.

## 6. Tekrarını önleyen değişiklikler

- [`scripts/numeric_gold_solutions.py`](../../../../scripts/numeric_gold_solutions.py): 147 varyantın ikinci çözümü. Çözümü yazılmamış bir şablon hata verir.
- [`scripts/fix_numeric_golds.py`](../../../../scripts/fix_numeric_golds.py): altınları çözümlerle karşılaştırır, kesin hataları düzeltir. Belgelenmiş hatalardan hiçbiriyle açıklanamayan bir uyumsuzlukta durur.
- [`tests/unit/test_numeric_gold_audit.py`](../../../../tests/unit/test_numeric_gold_audit.py): düzeltilen 39 altını, kararla belirlenen 17 altını, çıkarılan 18 soruyu ve hata formüllerini elle yazılmış değerlerle denetler; `make test` içinde çalışır.
- Formül diline ve üretici istemine yukarı yuvarlama işlevi (`ceil`) eklendi. Mevcut şablonlar etkilenmez.

## 7. Dosyalar ve kullanım

| Dosya | İçerik | SHA-256 |
| :--- | :--- | :--- |
| `data/routebench/train_val_1768_v1_draft4.jsonl` | Asıl veri, değişmedi | `4f365674ddfd74f37f4d3b08b28a9e3a6f33c4282af48560bfb4ebe4c582a10e` |
| `data/routebench/train_val_1750_v1_draft4_numfix2.jsonl` | Geliştirme sürümü; 56 `gold_answer` farklı, 18 soru yok | `430d76aeeb8669d5c403b13834dfe1c7c3dec6f9f2ea84fc2908f8e2ca57a13a` |
| `data/routebench/numeric_gold_audit_v1_draft4_numfix2.jsonl` | 392 sorunun denetim kaydı: durum, karar, çözüm, diğer okumalar, neden | `2e3a9142eccffcaee170cfcdb28de79202ffb6d7a27548b9623f762548f5d00e` |

Yalnızca 39 kesin düzeltmeyi içeren ara sürüm (`numfix1`) `47f8231` commit'inde kaldı; kullanılmamalı.

Yeniden üretim (GPU'suz, model çağrısı yok):

```powershell
uv run python scripts/fix_numeric_golds.py build
uv run python scripts/fix_numeric_golds.py labels --labels runs/oracle-labels-v1draft4-scorer14-20261210/oracle_labels.jsonl --outputs-dir runs/release/tr-routebench-v1-draft4-trainval/outputs --out-dir runs/oracle-labels-v1draft4-numfix2-20261223
uv run pytest tests/unit/test_numeric_gold_audit.py -q --no-cov
```

İkinci komut yeni resmî biçimli etiketleri (`oracle_labels.jsonl`, 1.750 satır) ve soru bazlı etkiyi (`label_effect.json`) yazar; `runs/` git'e girmez.

**Bilinen eksik.** Etiketi değişen 48 soruda dosyanın `sensitivity_excl_truncated` alanı eski hâliyle kaldı. Bu alan, kesilen yanıtlar çıkarılınca etiketin ne olacağını yazar. Ana etiketler doğru ve yayımlanan hiçbir `numfix2` tablosu bu alanı kullanmıyor. [`scripts/trainval_labels.py`](../../../../scripts/trainval_labels.py) etiketleri depodaki yanıtlardan baştan üretiyor; bu alan dışında 1.750 satırın hepsi birebir aynı çıktı.
