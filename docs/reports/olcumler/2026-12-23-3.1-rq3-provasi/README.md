# Faz 3 hazırlığı — RQ3 deneyinin provası (3.1)

**Tarih:** 2026-12-23. **Kapsam:** Araçsız 959 eğitim sorusunun saklanan yanıtları. Val ve test kullanılmadı, model çağrılmadı, `PREREG.md` değişmedi. Bu bir RQ3 sonucu değildir.

RQ3, önbellek ile yönlendirici birlikte çalışınca kazançlarının toplanıp toplanmadığını soruyor. Hipotez şöyle: önbellek kolay soruları yutar, yönlendiriciye kazanacak az iş kalır, bu etki tekrar oranıyla büyür. Deney 29 Mart'ta başlayacak. Kayıtlı tasarım (`PREREG.md` §7) koşulsa bir şey öğrenir miydik diye önceden 1.000 yapay istek akışıyla denendi. Kurallar benzetimden önce [protokole](../../../superpowers/specs/2026-12-23-cache-router-interaction-design.md) yazıldı.

**Deney bu hâliyle hipotezi "doğrular" ama bir şey kanıtlamaz.** Önbellek açılınca yönlendiricinin CR kazancı her tekrar oranında azalıyor, çünkü modele giden istek azalıyor. Oransal kazancı ise yerinde duruyor: önbelleksiz %66, önbellekli %66–67.

**Hipotezin açıklaması bu düzende oluşamıyor.** Yönlendirici açıkken kolay soruları küçük model yanıtlıyor. [ADR-006](../../../adr/0006-cache-key-eligibility-lifecycle.md) kural 4 ise küçük modelin yanıtını önbelleğe yazdırmıyor. Yani önbellek kolay soruları yutmuyor: kolayların isabetlerdeki payı (%61), isteklerdeki payının (%79) altında.

**Tek akış yetmiyor.** Kayıtlı plan tek tohum (42) kullanıyor. Aynı ayar farklı tohumlarla koşulunca oransal etkileşim −16 ile +9 puan arasında oynuyor. ±1 puan kesinlik için 200 akış gerekiyor. Yanıtlar saklı olduğu için bunun ek ücreti yok.

**Önbellek yönlendiriciden sonra da kazandırıyor.** Az tekrar varsa kazancının yarıya yakınını kendi masrafı yiyor ve maliyet net %8 düşüyor. Tekrar %60 olunca net düşüş %37.

## 1. Dört hücre

Yönlendirici öğrenilmiş iki aşamalı yönlendirici (B3c), cascade kapalı, parafraz isabeti %60 (RQ2 hedefi). Değerler 1.000 istek başına CR, 1.000 akışın ortalaması.

| Tekrar oranı | İkisi de kapalı | Yalnız yönlendirici | Yalnız önbellek | İkisi de açık |
| ---: | ---: | ---: | ---: | ---: |
| %20 | 7,66 | 2,60 | 6,62 | 2,23 |
| %40 | 7,66 | 2,61 | 5,59 | 1,87 |
| %60 | 7,68 | 2,61 | 4,56 | 1,49 |

| Tekrar oranı | Yönlendiricinin kazancı, önbelleksiz → önbellekli | CR etkileşimi | Oransal etkileşim (tek akışta %95 aralık) |
| ---: | ---: | ---: | ---: |
| %20 | %66,1 → %66,3 | 0,67 | −0,2 puan (−7,0; 4,4) |
| %40 | %65,9 → %66,6 | 1,33 | −0,4 puan (−11,8; 7,2) |
| %60 | %66,0 → %67,3 | 2,00 | −0,8 puan (−16,2; 8,9) |

Artı değer hipotezin yönüdür: önbellek açılınca yönlendiricinin kazancı azalır. Oransal etkileşim, kazanç yüzdelerinin farkıdır.

- **CR etkileşimi yanıltıyor.** Tekrar oranıyla düzenli büyüyor ama bu, isabet oranının büyümesinden ibaret. Önbellek her tür isteği aynı oranda azaltsaydı da aynı sonuç çıkardı.
- **Oransal etkileşim üç düzeyde de ±2 puanın içinde.** Protokoldeki 1. kurala göre kayıtlı iş yükü hipotezin açıklamasını sınayamıyor.
- **Doğruluk değişmiyor.** Önbellek ortalama puanı en fazla 0,02 oynatıyor.
- **Görev türü kuralı da aynı resmi veriyor:** oransal etkileşim −0,4, −0,7 ve −1,2 puan.

## 2. Kolay sorular daha popüler olsaydı?

Kayıtlı üreteçte bir sorunun ne kadar tekrar edildiği zorluğundan bağımsız. Gerçek trafikte kolay sorular daha sık gelebilir. Aynı sorular, kolaylar (ya da zorlar) öne geçecek biçimde yeniden sıralandı (`ρ = ±0,5`).

| Tekrar oranı | Kolaylar popüler | Bağ yok (kayıtlı) | Zorlar popüler |
| ---: | ---: | ---: | ---: |
| %20 | +0,8 | −0,2 | −2,9 |
| %40 | +1,6 | −0,4 | −4,9 |
| %60 | +2,2 | −0,8 | −6,3 |

Tablo oransal etkileşimi puan olarak verir. Kolaylar popülerken bile hipotez yönündeki etki en çok 2,2 puan. Nedeni yine kural 4. Onu gevşetmek de pek bir şey kazandırmaz: küçük modelin bir yanıtı ortalama 0,00008 CR, yani önbelleğe bir bakıştan (en az 0,0002 CR) ucuz.

## 3. "Cascade sabit" ne demek?

`PREREG.md` §7 "Cascade sabit" diyor, açık mı kapalı mı olduğunu yazmıyor. İki okuma farklı deneyler:

| Tekrar %40 | Yönlendirici kapalı | Yönlendirici açık | Yönlendirici açıkken isabet |
| :--- | ---: | ---: | ---: |
| Cascade kapalı | 7,66 CR, 89,0 puan | 2,61 CR, 89,7 puan | %8 |
| Cascade açık | 1,42 CR, 87,1 puan | 2,81 CR, 90,1 puan | %26 |

Cascade açıkken "yönlendirici kapalı" demek, her isteğin küçük modelden başlaması demek. Bu çok ucuz bir başlangıç, bu yüzden yönlendirici maliyeti düşürmüyor, iki katına çıkarıyor ve puanı 3 artırıyor. Oransal etkileşim orada anlamını yitiriyor. İsabet oranındaki fark 5 puanı aştığı için 4. kurala göre okumanın deneyden önce yazılması gerekiyor.

## 4. Önbellek kendi masrafını çıkarıyor mu?

[7. aşamanın](../2026-12-23-2.4-onbellek-parafraz/README.md) önerdiği düzende her bakış bir embedding ve bir doğrulayıcı çağrısı ister. EVREN çağrı başına en az 0,0001 CR aldığı için bir bakış 0,0002 CR. 1.000 isteğin 802'si önbelleğe bakıyor. Kalanı "bugün" gibi bir zaman ifadesi içerdiği ya da çok uzun olduğu için ADR-006'ya göre önbelleği atlıyor.

| Tekrar oranı (yönlendirici açık) | Tasarruf | Bakış masrafı | Net | Yönlendiricinin tek başına maliyetine oranı |
| ---: | ---: | ---: | ---: | ---: |
| %20 | 0,37 | 0,16 | 0,21 | %8 |
| %40 | 0,74 | 0,16 | 0,58 | %22 |
| %60 | 1,12 | 0,16 | 0,96 | %37 |

Her bakışta üç aday sorulursa masraf 0,32 CR olur, %20 tekrarda net kazanç 0,05 CR'ye iner. Yani en yakın tek adayı sormak daha akıllıca.

**Bakışların %69'u boşuna.** Bu isteklerde yönlendirici küçük modeli seçiyor, kural 4 yüzünden yanıtları önbellekte hiç bulunmuyor. Yönlendirici önce karar verir ve önbelleğe yalnızca orta ya da büyük modele gidecek istekler bakarsa masraf 0,16'dan 0,05 CR'ye iner. %20 tekrarda net düşüş %8 yerine %12 olur. Bu, plandaki sırayı (önce önbellek, sonra yönlendirici) değiştirdiği için koda değil [`IDEAS.md`](../../../../IDEAS.md) dosyasına yazıldı.

## 5. Kayıtlı akışın bir kısmı puanlanamıyor

Kayıtlı havuzda parafrazlar ve zamana duyarlı mesajlar yalnızca CacheBench'ten geliyor. O mesajların altın cevabı yok, dolayısıyla yanıtın doğru olup olmadığı ölçülemiyor.

| Tekrar oranı | Altın cevabı olmayan istek | Bunun parafraz olanı | Parafrazların geldiği farklı mesaj |
| ---: | ---: | ---: | ---: |
| %20 | %28 | %9 | 47 |
| %40 | %36 | %19 | 58 |
| %60 | %44 | %28 | 54 |

Üstüne, `comparison` soruları da yargıç hazır olana kadar puansız. Protokoldeki %10 sınırı aşıldığı için bu bir sahip kararı.

## 6. Önerilen değişiklikler

Hepsi `PREREG.md` §7'ye deneyden önce yazılmalı. Karar [21 numaralı dosyada](../../../proje-sahibi/21-ertelenen-kararlar.md).

1. **Ana ölçü oransal etkileşim olsun.** CR etkileşimi yanında, "tanım gereği artı çıkar" notuyla verilsin.
2. **Popülerlik ile zorluğun bağı** üç düzeyde denensin: −0,5, 0 ve +0,5.
3. **Düzey başına 200 akış** koşulsun. Deney saklanan yanıtlarla yürütülürse akış sayısı ek çağrı getirmez. Gecikme için bir akış canlı koşulur.
4. **Cascade kapalı** ana düzen olsun, açık hâli ayrı bir analiz olarak verilsin.
5. **Önbelleğin masrafı** önbellekli hücrelerin maliyetine yazılsın. `PREREG.md` §1 yardımcı modelleri zaten maliyete katıyor. Sabit bakış ücreti, zaten ucuz olan yönlendiricili hücrede daha çok yer tuttuğu için oransal etkileşim yaklaşık +1 puana kayar, ±2 sınırını yine aşmaz.
6. **Parafrazlar RouteBench sorularına yazılsın** (yaklaşık 150 eğitim sorusu, [7. aşamadaki](../2026-12-23-2.4-onbellek-parafraz/README.md) kör denetimle). Böylece parafraz isteklerinin de altın cevabı olur. Bu soruların yanıtları üç modelden toplanmalı: yaklaşık 1.350 çağrı, bir günlük kotadan az.

Bu prova yapılırken ağ geçidi yönlendiriciyi önbellekle birlikte çalıştırmayı reddediyordu. Birleşim 24 Aralık'ta yazıldı ([ADR-006](../../../adr/0006-cache-key-eligibility-lifecycle.md), Uygulama bölümü), ama gerçek modellerle henüz denenmedi.

## 7. Ajan pilotunun eşikleri (T09)

[15 numaralı dosyada](../../../proje-sahibi/15-t09-pilot.md) araç yanıtları için %90, adım etiketleri için %85 eşik önermiştim. 20 görevlik pilotun bu eşikleri geçme olasılığı, modelin gerçek başarısına göre şöyle. Parantez içi, aynı görevdeki çağrıların birbirine benzeme derecesine göre aralık (korelasyon 0–0,3).

| Gerçek oran | Araç yanıtı ≥ %90 çıkar | Adım etiketi ≥ %85 çıkar |
| ---: | ---: | ---: |
| %80 | %5 (2–15) | %6 (3–12) |
| %85 | %22 (14–42) | %52 (52–52) |
| %90 | %62 (52–78) | %97 (94–99) |
| %95 | %97 (95–99) | %100 |

Pilot iyi bir modeli neredeyse hiç elemiyor, %80'lik bir modeli de büyük olasılıkla yakalıyor. Zayıf noktası araç yanıtı oranı: geçersiz yanıt görevi bitirdiği için başarısız görevler hesaba az çağrıyla giriyor ve %85'lik bir model %42'ye varan olasılıkla geçebiliyor. **Önerim:** eşikler kalsın, yanına "hiç geçersiz yanıt vermeden biten görev" sayısı (20 üzerinden) da yazılsın.

## 8. Yeniden üretim

Depo kökünde, PowerShell ile. `simulate` yaklaşık 2 dakika, `pilot` birkaç saniye sürer. Girdiler [3.](../2026-12-23-1.4-yeniden-hesap/README.md) ve [5. aşama](../2026-12-23-1.1-test-tasarimi/README.md) raporlarındaki komutlardan gelir.

```powershell
$env:OPENBLAS_NUM_THREADS='1'; $env:OMP_NUM_THREADS='1'; $env:MKL_NUM_THREADS='1'
uv run python scripts/interaction_rehearsal.py simulate `
  --data data/routebench/train_val_1750_v1_draft4_numfix2.jsonl `
  --release-items-dir runs/numfix2-inputs-20261223/items `
  --split-manifest data/routebench/split_manifest_v1_draft4_numfix2.json `
  --labels runs/oracle-labels-v1draft4-numfix2-20261223/oracle_labels.jsonl `
  --decisions runs/test-design-20261223/official-decisions/out_of_fold.json `
  --calibration runs/numfix2-routing-retrained-20261223/calibration/calibration_report.json `
  --out-dir runs/interaction-rehearsal
uv run python scripts/interaction_rehearsal.py pilot --out runs/interaction-rehearsal/pilot.json
```

Bu raporun çıktıları `runs/interaction-rehearsal-20261223b/` klasöründe. Özetleri (sha256): `interaction.json` `1e29df57…`, `pilot.json` `c5b402e9…`.

## Uyarılar

- **Prova kayıtlı deneyin aynısı değil.** Havuz 959 soru (kayıtlı tahmin en çok 1.546), akış 1.100 istek (kayıtlı 1.500). `comparison` soruları puansız olduğu, CacheBench mesajlarının saklanan yanıtı olmadığı için yok.
- **Doğrulayıcının hatası sabit bir oran sayıldı.** %2 yanlış isabet, önbellekli iki hücrede ortalama puanı yaklaşık 1,3 düşürüyor, oransal etkileşimi değiştirmiyor.
- **Yönlendiricinin kendi embedding ücreti tabloda yok.** 1.000 istekte en az 0,1 CR tutar ve yönlendiricili iki hücreye de eklenir. Oransal kazancı 1–2 puan düşürür, oransal etkileşimi en çok 0,6 puan artırır. 1. kuralın sonucu değişmez.
- **Ücretler gece ve hafta sonu tarifesine göre.** EVREN hafta içi gündüz bütün çağrıları iki katına yazıyor. O saatlerde bir bakış 0,0003 CR, büyük modelin yanıtı da iki kat tutuyor, yani önbelleğin net kazancı oran olarak azalmıyor.

## Doğrulayamadıklarım

- Gerçek kullanıcı trafiğinde kolay soruların daha sık tekrar edilip edilmediği. Popülerlik bağı bir varsayım olarak denendi.
- Önbellek isabetinin gecikmeye etkisi. Benzetim süre ölçmüyor.

## Test edilmeyen varsayımlar

- Parafraz isabetinin ve doğrulayıcı hatasının sorudan soruya değişmediği.
- Saklanan yanıtların ve kat dışı yönlendirici kararlarının Faz 3'teki modelleri temsil edeceği. Model revizyonu değişirse prova yinelenmeli (Sert Kapı 8).
