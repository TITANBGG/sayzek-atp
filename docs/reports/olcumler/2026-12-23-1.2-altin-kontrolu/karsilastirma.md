# Karşılaştırma paketinin tam denetimi (1.2)

**Tarih:** 2026-12-23. **Kapsam:** train ve val'deki 392 karşılaştırma sorusu ve 1.507 puanlama maddesi. Test bölümü açılmadı, model çağrısı yapılmadı, model yanıtlarına bakılmadı. Veri dosyası, puanlayıcı ve `PREREG.md` değişmedi.

Bu paketin puanı, cevabın karşıladığı maddelerin payıdır ve geçme sınırı 80'dir. Yargıç ile insan değerlendirici altın cevabı görmez, yalnızca maddelere bakar. Bu yüzden altınlarla birlikte her madde de okundu. Kurallar [protokolde](../../../superpowers/specs/2026-12-23-comparison-check-design.md) önceden yazıldı. **Bu bir yapay zekâ okumasıdır, insan doğrulamasının yerine geçmez.**

**Doğru ve kısa bir cevap her dört sorudan birinde sınıfta kalıyor.** Soruların hepsi "yalnızca madde madde ve öz yanıtla" diye bitiyor. Buna uyup sonucu ve dayanağını yazan bir cevap, 392 sorunun 105'inde (%27) 80 puana ulaşamıyor, çünkü maddeler sorulmayan ayrıntı istiyor ya da savunulabilir cevaplardan yalnızca birini kabul ediyor. Dayanağı da yazmayan cevapta sayı 147'ye (%38) çıkıyor. En kötü durumdakiler kolay sorular: %46 ve %67.

**Altınların %10'u kusurlu.** 28'i savunulabilir birkaç cevaptan yalnızca biri, 11'i yanlış. Yanlışların 7'sinde sorulan sonuç, 4'ünde bir yan cümle hatalı.

**Düzeltme hazır, kararını bekliyor.** 210 soruda değişecek bir şey yok. 122 soru, yalnızca sorunun istediği maddeler sayılınca düzeliyor. Kalan 60 soruda madde metni de değişmeli, yeni metinleri [öneri dosyasına](karsilastirma_oneriler_claude.csv) yazdım. Veriye işlenmeleri [21 numaralı dosyadaki](../../../proje-sahibi/21-ertelenen-kararlar.md) 10. karara bağlı.

**Bu paket düzeltilmeden puanlanmamalı.** Trafik ağırlığının %22'si burada. Bugünkü maddeler uzun yazan modeli kayırabilir: 10 soruluk [duman koşusunda](../2026-12-07-comparison-rubrik-ayrinti-odulu/README.md) büyük modelin yanıtları küçüğünkilerin 2,5 katı uzunluktaydı.

## 1. Sorun neye benziyor?

| Soru | Doğru kısa cevap | Maddeler ne istiyor? | Puan |
| :--- | :--- | :--- | ---: |
| `158-01` Hangi tedarikçi en uzun garanti süresini sunmaktadır? | DenizMekanik, 4 yıl | Üç tedarikçinin de süresini. En uzunun hangisi olduğunu soran madde yok | 33 |
| `139-01` Eski ve yeni yönetmelikte garanti süresi kaç gündür? | İki süre | İki süreyi ve "Kaynak 3'te de teyit edildiğini" | 67 |
| `128-01` Ortak olarak tespit edilen eksiklik hangisidir? | İki ortak eksiklikten biri | İkisini birden | 33 |
| `074-01` Hangi teklif 7/24 müdahale şartını karşılıyor? | Altera | Nordis'in de karşıladığını. Nordis'te 7/24 olan yalnızca çağrı merkezi | 25 |

Yargıca verilen yönerge "kısa ve öz doğru yanıt uzun yanıtla eşit puan alır" diyor. Bu maddelerle yargıç bunu yerine getiremez.

## 2. Altınlar

| Zorluk | Soru | Doğru | Eksik | Belirsiz | Yanlış | Kusurlu |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kolay | 98 | 89 | 2 | 6 | 1 | %7,1 |
| Orta | 98 | 91 | 1 | 5 | 1 | %6,1 |
| Zor | 196 | 166 | 4 | 17 | 9 | %13,3 |
| **Toplam** | **392** | **346** | **7** | **28** | **11** | **%9,9** |

**Belirsiz**, savunulabilir birkaç cevaptan yalnızca birinin yazıldığı altındır. **Eksik**, yazdığı doğru olan ama sorunun açıkça istediği bir bilgiyi atlayan altındır. **Kusurlu**, belirsiz ile yanlışın toplamıdır, eksikler buna girmez.

Yanlış altınlar:

| Soru | Hata |
| :--- | :--- |
| `010-03` | Eğitim desteğinde öne çıkan A (ilk yıl ücretsiz), altın C'yi (6 ay) sayıyor |
| `062-03` | Karadeniz'in teklifinde geçmeyen iki hizmeti standart pakete dahil sayıyor |
| `069-02` | İki şubenin oranı eşit (%60), altın Güney diyor |
| `074-01` | 7/24 çağrı merkezini 7/24 müdahale saymış |
| `092-03` | Birbirine benzeyenler Kaynak 1 ve 2, altın 2 ve 3 diyor |
| `110-04` | Toplam maliyet 1.000 kat küçük: 10.000 × 265.000 TL = 2,65 milyar TL |
| `154-04` | İptalde en esnek olan 24 saat isteyen firma, altın 72 saat isteyeni sayıyor |
| `028-04` | *Yan cümle:* işletmenin üretimi durdurma talebine uyduğunu yazıyor, üretim elle sürmüş |
| `069-04` | *Yan cümle:* tam sınırdaki %65'i sınırın üzerinde sayıyor |
| `116-03` | *Yan cümle:* üçüncü çeyreği ikinci çeyrekten erken sayıyor |
| `141-04` | *Yan cümle:* hiçbir kaynağın önermediği bir adımı önerilmiş gibi yazıyor |

## 3. Maddeler

| Zorluk | Madde | Gerekli | Destek | İstenmeyen | Tartışmalı | Yanlış |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kolay | 305 | 179 | 59 | 56 | 10 | 1 |
| Orta | 377 | 328 | 17 | 23 | 9 | 0 |
| Zor | 825 | 715 | 32 | 37 | 31 | 10 |
| **Toplam** | **1.507** | **1.222** | **108** | **116** | **50** | **11** |

Maddelerin %81'i gerekli. **Destek**, sorulmayan ama sonucun doğrudan dayanağı olan değerdir (kazananın kendi süresi gibi). **İstenmeyen**, doğru ama sorulmamış bilgidir (elenen seçeneğin süresi gibi). **Tartışmalı**, açık uçlu bir soruda savunulabilir cevaplardan yalnızca birini kabul eden maddedir.

## 4. Kısa doğru cevap geçebiliyor mu?

İki varsayımsal cevap puanlandı. Birincisi yalnızca gerekli maddeleri karşılıyor, ikincisi destek maddelerini de. Tablodaki sayılar 80'in altında kalan sorulardır.

| Grup | Soru | Yalnızca sorulan | Dayanağıyla birlikte |
| :--- | ---: | ---: | ---: |
| Kolay | 98 | 66 (%67) | 45 (%46) |
| Orta | 98 | 26 (%27) | 18 (%18) |
| Zor | 196 | 55 (%28) | 42 (%21) |
| **Toplam** | **392** | **147 (%38)** | **105 (%27)** |
| Yalnızca val | 68 | 25 (%37) | 15 (%22) |
| Yalnızca altını doğru olanlar | 346 | 115 (%33) | 76 (%22) |

Nedeni maddelerin azlığı: 318 soruda dört ya da daha az madde var, tek madde kaçınca cevap kalıyor. 105 sorunun 60'ı yalnızca bir madde yüzünden kalıyor. Sorudaki bilgiyi tekrar ettiren 14 maddeyi karşılanmış saymak 105'i 96'ya indiriyor, sonucu değiştirmiyor.

## 5. Düzeltme ne içeriyor?

Gerekli maddeler 1, diğerleri 0 ağırlık alıyor. Yargıç kodu bunu destekliyor ve maddeler tek tek puanlandığı için ağırlıklar puanlamadan sonra da uygulanabilir. Ağırlığın yetmediği 60 soru için 69 madde yazdım:

| Sorun | Soru | Madde | Önerilen metin |
| :--- | ---: | ---: | :--- |
| Sonucu soran geçerli bir madde yok. Sonucu yanlış yazan cevap bile tam puan alabiliyor | 30 | 32 | Sonucu soran yeni madde |
| Sorulan bir parçayı yalnızca tartışmalı bir madde soruyor | 18 | 21 | Savunulabilir bütün cevapları kabul eden madde |
| Madde yanlış bilgi istiyor | 11 | 11 | Doğru bilgiyi isteyen madde |
| Madde, doğru bir bilgiyi yazan cevabı cezalandırıyor. `100-01`'de diğer şirketin süresini yazmak yasak | 4 | 5 | Yalnızca yanlış bilgiyi cezalandıran madde |

Üç soru iki satırda birden sayılıyor. Aynı dosyada 11 yanlış ve 7 eksik altının düzeltilmiş hâli de var. Belirsiz 28 altına dokunmadım, çünkü her biri savunulabilir cevaplardan biri.

**Yeni metinleri kendi kör cevaplarımla sınadım.** Bu cevapları altınları ve maddeleri görmeden önce dondurmuştum. İlk taslakta yedi metin bu sınavdan sonra genişledi. Son hâlinde 69 maddenin 67'si karşılanıyor. Kalan ikisinde (`044-04`, `069-04`) sorunun açıkça istediği bir parçayı ben atlamışım.

Bütün sınıflar ve ağırlıklar [denetim dosyasında](../../../../data/routebench/comparison_audit_v1_draft4_numfix2.jsonl).

## 6. Kart N2 kuralı yeterli mi?

Hayır. [Kural](../2026-12-07-comparison-rubrik-ayrinti-odulu/README.md) sorulmayan ayrıntıyı otomatik yakalamak için yazılmıştı. Val'de bir kez ölçüldü ve değiştirilmedi:

| Bölüm | Sorunlu soru | İşaretlediği | Doğru işaret | Kesinlik | Duyarlılık |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Val (68 soru, tek ölçüm) | 13 | 4 | 4 | 1,00 | 0,31 |
| Train (324 soru) | 78 | 21 | 17 | 0,81 | 0,22 |

Val'deki 1,00 yalnızca 4 işarete dayanıyor. Kural tek başına uygulansa dayanağıyla yazılan kısa cevap 105 yerine 86 soruda kalırdı, üstelik 8 gerekli madde de sıfırlanırdı.

## 7. Okumanın güvenilirliği

- **Sıra kayıtlı.** Cevaplarım altınlar açılmadan `d5931d6`, sınıflar ise ana ölçümden ve eski etiketlere bakmadan önce `18c3dfd` commit'iyle donduruldu.
- **Kendi tutarlılığım iyi, ama bu isabet demek değil.** Aynı gün, bu denetimden önce etiketlediğim 60 sorunun 54'ünde aynı sonuca vardım (κ 0,78). Altı farkın üçü tanım değişikliğinden geliyor: örneğin kazananın kendi değeri artık "istenmeyen" değil "destek".
- **105 soruyu önceki işlerde görmüştüm.** Bunların bir kısmı zaten şüpheli diye seçilmişti. Hiç görmediğim 287 soruda kusurlu altın payı %7,3, dayanağıyla yazılan kısa cevabın kalma payı %22.
- **Bazı kurallar okurken netleşti.** Protokolün ekinde, altınlar açıldıktan sonra yazıldığı belirtilerek duruyor.

## 8. Sırada ne var?

1. **D1 ve D2'nin [kalibrasyon sayfaları](../../../proje-sahibi/18-comparison-kalibrasyon-gonderimi.md) geçerli, yenisi gerekmiyor.** Kalibrasyonda insan da yargıç da bugünkü maddeleri puanlar. Ölçülen, aynı maddeye aynı puanı verip vermedikleri, maddenin iyi olması gerekmiyor. Yeni metinler yalnızca asıl puanlamada kullanılır. Sınırı şu: kalibrasyondaki 100 sorunun 16'sında metin değişiyor, bu yeni metinlerde uyum ölçülmemiş olacak.
2. **İki karar** [21 numaralı dosyada](../../../proje-sahibi/21-ertelenen-kararlar.md): düzeltmenin kabulü (10. karar) ve test bölümündeki 260 karşılaştırma sorusunun denetimi (2. karar). Aynı hattan geldikleri için orada da 57–82 soruda aynı sorun beklenir.
3. **Karar, yargıç asıl puanlamaya başlamadan verilmeli.** Metni değişen madde yeniden puanlanmak zorunda kalır.

## Tekrar üretim

Windows PowerShell'de, depo kökünden:

```powershell
$r = 'docs/reports/olcumler/2026-12-23-1.2-altin-kontrolu'; $d = 'data/routebench/train_val_1750_v1_draft4_numfix2.jsonl'
$a = 'data/routebench/comparison_audit_v1_draft4_numfix2.jsonl'; $i = 'runs/numfix2-inputs-20261223/items'; $o = 'runs/comparison-audit-20261223b'

uv run python -m scripts.comparison_audit build --data $d --decisions $r/karsilastirma_kararlar_claude.csv --answers $r/karsilastirma_okuma_claude.csv --out $a
uv run python -m scripts.comparison_audit summary --data $d --audit $a --subset dogrulama=$i/validation.jsonl --subset egitim=$i/train.jsonl --subset kalibrasyon=data/routebench/calibration/comparison_cal100_v1.jsonl --carry-over-to 260 --out $o/summary.json
uv run python -m scripts.comparison_audit rule --data $d --audit $a --measure-on $i/train.jsonl --out $o/n2_rule_train.json
uv run python -m scripts.comparison_audit agreement --audit $a --old-labels docs/reports/olcumler/2026-12-07-comparison-rubrik-ayrinti-odulu/n2_etiketler_inceleyici.csv --out $o/n2_agreement.json
uv run python -m scripts.comparison_fixes --data $d --audit $a --fixes $r/karsilastirma_oneriler_claude.csv --out $o/fixes.json
```

Val ölçümü bir kez yapıldı ve yinelenmemeli. Etiketleri `comparison_audit labels`, sonucu `rubric_detail_bias_rule eval-val --only-val-items` üretti (`n2_val_once.json`).

| Dosya | SHA-256 |
| :--- | :--- |
| Kararlar, `karsilastirma_kararlar_claude.csv` | `f89df13692f89cfdf4431b00ec5135928d6e4a3af92efd00ad4d9b462841acb7` |
| Öneriler, `karsilastirma_oneriler_claude.csv` | `ec73c0c46dc9161baa86fe9322da0e3e4cf33b91efca1b3d57842b40750a453c` |
| Denetim dosyası | `97619d66933275bd01fb8a077ec6cd85ab960baa78868d38861f014c206f73e3` |
| `summary.json` | `42adb30ae53d1dc8393c19ff76c4ea3a1682348de4b4f9d3ec7afa71d4e57898` |
| `n2_rule_train.json` | `b399b8b3f10bb2e0d1a7c2b706a0a05e4feb4b5a5c2f50cae51a331c77117d9f` |
| `fixes.json` | `d936c92578bb780b8c05b58284f1617eb07107ccfb949cf3a7d8fc95e51eca3e` |
| `n2_val_once.json` | `a331cee74a31db3d0c9f9eaca958312322bf5f41693ef7a258e19c55cc9cb0ef` |
| `n2_agreement.json` | `bac609229d7d3158274b9ea9125d56cb4da85d35df45da37c9fb48958236645a` |

Özetler LF satır sonlarıyla hesaplandı.

## Uyarılar

- **Sınıflar tek bir okuyucunun kararı.** D1 ve D2 [kitteki](../../../proje-sahibi/22-altin-kontrol-kiti.md) 44 karşılaştırma sorusunda altını değerlendirecek, sorulmayan ayrıntı isteyen maddeleri de not edecek. İsabetim bu cevaplarla ölçülecek.
- **Önerdiğim metinleri henüz bir insan denetlemedi.**
- Varsayımsal cevaplar gerçek model yanıtı değil. Bugünkü maddelerin hangi modele ne kadar kaybettirdiği yargıç puanları gelince görülecek.
- İki ek adım protokolde yoktu: "sonucu soran madde yok" işareti okurken, tartışmalı maddelerin yeniden yazılması ana ölçümden sonra eklendi. İkisi de ana ölçümü değiştirmiyor.

## Doğrulayamadıklarım

- Test bölümündeki maddelerin durumu. 57–82 tahmini, train ve val'deki payın kaynak gruplarına göre hesaplanan %95 aralığını (%22–32) 260 soruya uyguluyor.
- Düzeltilmiş maddelerle yargıç ve insan uyumunun nasıl değişeceği.

## Test edilmeyen varsayımlar

- Kullanıcı yalnızca sorduğunu bekliyor. Uzun ve ayrıntılı cevabı tercih eden bir değerlendirici, "destek" maddelerini de gerekli sayabilir. O durumda bile %27'lik sorun kalıyor.
