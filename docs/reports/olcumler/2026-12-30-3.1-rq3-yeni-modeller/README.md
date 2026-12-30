# Faz 3 hazırlığı — RQ3 provası, bugünkü modellerle (3.1)

**Tarih:** 30 Aralık 2026. **Kapsam:** Araçsız ve puanlı 959 eğitim sorusunun bugünkü modellerle saklanan yanıtları. Val ve test kullanılmadı, model çağrılmadı, `PREREG.md` değişmedi. Bu bir RQ3 sonucu değil.

RQ3, önbellek ile yönlendiricinin kazançlarının toplanıp toplanmadığını soruyor. [İlk prova](../2026-12-23-3.1-rq3-provasi/README.md) eski modellerle yapılmıştı. Bu kez bugünkü modeller ve `PREREG.md` §8 not 9'un düzeni kullanıldı. Kurallar koşudan önce [yazıldı](../../../superpowers/specs/2026-12-30-rq3-new-models-rehearsal-design.md).

**Önbellek, yönlendirici açıkken bugünkü fiyatlarla para kaybettiriyor.** Kayıtlı ana düzende (popülerlik bağı yok) kayıp 1.000 istekte 0,03–0,16 CR; %60 tekrarda aralık sıfırı içeriyor. Büyük model ucuzladı, ama her bakış hâlâ bir embedding ve bir doğrulama istiyor.

**Ölçülen etkileşim hipotezin yönünde, ama çoğu hipotezin anlattığı nedenden gelmiyor.** Önbellek açılınca yönlendiricinin oransal kazancı 11–22 puan düşüyor. Bunun yalnızca 1–4 puanı önbelleğin istekleri almasından, kalanı sabit bakış ücretinden geliyor.

**Sırayı değiştirmek kaybı kapatıyor.** Önce yönlendirici karar verip yalnızca yanıtı saklanabilecek istekler önbelleğe bakarsa masraf dörtte birine iniyor ve önbellek %40 ve üstü tekrarda kazandırıyor. Bu satır sonuçlar görüldükten sonra eklendi, keşifsel sayılmalı.

## 1. Dört hücre

Görev türü kuralı, cascade kapalı, popülerlik bağı yok, parafraz isabeti %60 (RQ2 hedefi). 1.000 istek başına CR, embedding ve doğrulama ücretleri dahil, 200 akışın ortalaması.

| Tekrar oranı | İkisi de kapalı | Yalnız yönlendirici | Yalnız önbellek | İkisi de açık |
| ---: | ---: | ---: | ---: | ---: |
| %20 | 0,65 | **0,44** | 0,77 | 0,61 |
| %40 | 0,66 | **0,45** | 0,66 | 0,55 |
| %60 | 0,67 | **0,45** | 0,56 | 0,49 |

En ucuz düzen her tekrar oranında yalnız yönlendirici. Önbellek hücrelerin ortalama puanını en çok 0,1 oynatıyor.

## 2. Etkileşim nereden geliyor?

Artı değer hipotezin yönü: önbellek açıkken yönlendiricinin oransal kazancı azalır. Parantez içi, sorular yeniden örneklenince çıkan %95 aralık. "Yalnız modeller" sütunu, embedding ve doğrulama ücretsiz olsaydı ne çıkacağını gösterir. Bu sütun ilk koşudan sonra eklendi.

| Popülerlik bağı | Tekrar | Oransal etkileşim, puan | Yalnız modeller, puan |
| :--- | ---: | ---: | ---: |
| Zorlar popüler (ρ = −0,5) | %20 | 6,7 (3,8; 11,8) | −2,5 (−3,6; −0,7) |
| | %40 | 7,2 (3,4; 13,3) | −3,2 (−5,8; −0,3) |
| | %60 | 9,3 (4,3; 16,0) | −2,8 (−6,2; 0,5) |
| **Bağ yok (ρ = 0)** | %20 | 11,3 (7,6; 17,2) | 0,9 (−0,04; 2,0) |
| | %40 | 15,5 (10,6; 22,9) | 2,3 (0,5; 4,6) |
| | %60 | 21,5 (15,3; 31,7) | 4,3 (1,6; 8,1) |
| Kolaylar popüler (ρ = +0,5) | %20 | 13,9 (9,3; 19,5) | 2,8 (1,4; 3,8) |
| | %40 | 21,0 (13,9; 28,3) | 6,2 (3,1; 8,0) |
| | %60 | 29,6 (21,3; 40,1) | 9,7 (5,7; 14,1) |

- **Protokolün 1. kuralına göre kuralda sonuç üç `ρ` için de "hipotezin yönünde".** Ama ücret sütunu ayrılınca zorlar popülerken işaret dönüyor.
- **Sabit ücret neden etkileşim yaratıyor?** Bakış ücreti yönlendirici açık da olsa kapalı da olsa yaklaşık 0,2 CR. Yönlendiricili hücre zaten ucuz olduğu için aynı ücret orada daha büyük pay tutuyor.
- **Mekanizmanın kendisi, kolay sorular popülerse görünür oluyor** (9,7 puana kadar) ve tekrar oranıyla büyüyor. İlk provada bu etki en çok 2,2 puandı.
- **Öğrenen yönlendirici (B3c)** ρ = 0 ve +0,5'te aynı yönü veriyor (7–17 ve 10–26 puan), ρ = −0,5'te bir şey göstermiyor.

## 3. Önbellek masrafını çıkarıyor mu?

Net tasarruf, 1.000 istekte CR. Eksi değer kayıp demek. Kural, popülerlik bağı yok.

| Tekrar | Yönlendirici kapalı | Önce önbellek (kayıtlı sıra) | Önce yönlendirici (keşifsel) |
| ---: | ---: | ---: | ---: |
| %20 | −0,11 (−0,14; −0,08) | −0,16 (−0,20; −0,12) | 0,00 (−0,02; 0,04) |
| %40 | 0,00 (−0,06; 0,06) | −0,10 (−0,16; −0,03) | +0,06 (0,02; 0,13) |
| %60 | +0,11 (0,03; 0,22) | −0,03 (−0,13; 0,08) | +0,13 (0,05; 0,24) |

- **Bakışların çoğu boşuna.** Kural yalnızca sayısal soruları büyük modele gönderiyor. Küçük modelin yanıtları saklanmadığı için (ADR-006 kural 4) öteki soruların bakışı hiçbir zaman isabet etmiyor.
- **Sıra değişince** bakış masrafı 0,21 yerine 0,04–0,06 CR oluyor. Yanıtlar, isabetler ve puanlar aynı kalıyor.
- **EVREN'in en az ücretiyle** (çağrı başına 0,0001 CR) kayıtlı sıranın kaybı 0,11–0,24 CR'ye çıkıyor.
- **Bütün parafrazlar isabet alsa bile** kayıtlı sıra yalnızca %60 tekrarda başa baş geliyor.
- Yönlendirici açıkken kayıtlı sıranın açıkça kazandırdığı tek kural düzeni: zor sorular popüler ve tekrar %60 (+0,14).

Önbelleğin ikinci yararı, yani büyük modelin yaklaşık 2 saniyelik (ortanca) yanıtını beklememek, bu hesapta yok.

## 4. 200 akış yetiyor mu?

Ana düzende akıştan gelen yarı genişlik %60 tekrarda 1,26 puan, sınır 1 puan. Protokolün 2. kuralına göre 318 akış gerekirdi, B3c için 505–670. **Bunun pratik önemi az:** soru belirsizliğinin aralığı 10–16 puan genişliğinde ve daha çok akış onu azaltmaz. `PREREG.md` değişmedi. Asıl deneyde iki belirsizlik ayrı yazılacak.

## 5. Cascade açıkken (ayrı analiz)

Yönlendirici kapalıyken her istek küçük modelden başladığı için karşılaştırılan taban değişiyor. Oransal etkileşim eksiye dönüyor (kuralda −12 ile −22, B3c'de −36 ile −52) ve kuralda aralıklar sıfırı içeriyor. Kazanç yüzdeleri burada iyi bir ölçü değil, çünkü yönlendirici maliyeti düşürmüyor, artırıyor.

## 6. Bundan sonrası

1. Asıl deney kayıtlı düzenle koşulur. "Yalnız modeller" sütunu yanında verilir, yoksa sabit ücretin etkisi hipotezin kanıtı sanılır.
2. Önce yönlendirici sırasının deneye üçüncü bir kol olarak eklenmesi proje sahibinin kararı ([21 numaralı dosya](../../../proje-sahibi/21-ertelenen-kararlar.md), 16. karar).
3. Sabit %60 yerine gerçek parafrazlar ve doğrulayıcının gerçek kararları kullanılacak. Kör denetim bekleniyor.

## 7. Yeniden üretim

PowerShell, depo kökü. Çoğu süre yanıt deposunu okumakla geçiyor, toplam yaklaşık 2 dakika.

```powershell
$env:OPENBLAS_NUM_THREADS='1'; $env:OMP_NUM_THREADS='1'; $env:MKL_NUM_THREADS='1'
$q = 'runs/rq1-modeller-20261228'
uv run python scripts/rq3_design.py `
  --data data/routebench/train_val_1750_v1_draft4_numfix2.jsonl `
  --release-items-dir $q/inputs/items --split-manifest $q/inputs/split_manifest.json `
  --config configs/experiments/routebench-v1-trainval-models-20261228.yaml `
  --models configs/models-2026-12-28.yaml --labels $q/labels/oracle_labels.jsonl `
  --decisions runs/rq1-modeller-20261228-on-guc/decisions/out_of_fold.json `
  --calibration $q/routing/calibration/calibration_report.json `
  --jobs 12 --out-dir runs/<yeni-klasör>
```

Çıktılar: `runs/rq3-prova-20261230` (ilk koşu) ve `runs/rq3-prova-20261230b` (ek sütun ve sıra kolu). Ortak satırların ortalamaları iki koşuda aynı.

## Uyarılar

- **Doğrulama ücreti üst tahmin.** Her bakışta sorulacak bir aday bulunduğu ve adayın aynı uzunlukta olduğu varsayıldı. Boş önbellekte doğrulama yapılmaz.
- **Kuralın görev türünü bildiği varsayıldı.** Ağ geçidinde tür tahmin ediliyorsa istek başına bir embedding daha eklenir. Bu, doğrulamanın yaklaşık kırkta biri kadar.
- **Karşılaştırma soruları yok.** Neredeyse hepsi zaten önbelleği atlayacak kadar uzun.

## Doğrulayamadıklarım

- Gerçek trafikte tekrar oranı ve kolay soruların popüler olup olmadığı.

## Test edilmeyen varsayımlar

- Parafraz isabetinin sorudan soruya değişmediği.
- Liste fiyatlarının deney gününe kadar aynı kalacağı.
