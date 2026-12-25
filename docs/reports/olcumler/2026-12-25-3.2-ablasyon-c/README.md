# Ablasyon C: yönlendirici ile cascade birlikte (train, çapraz doğrulama)

**Tarih:** 25 Aralık 2026. **Görev:** 3.2 ön adımı. [Kurallar](../../../superpowers/specs/2026-12-25-router-cascade-design.md) hesaptan önce yazıldı. 1.119 train sorusu, depodaki ilk yanıtlar, beş kat. Val sonucu hesaplanmadı, test açılmadı, yeni model çağrısı yok.

**Sonuç: C yararlı sayılmadı, iki koşul da tutmadı.** Görev türü kuralının üstüne cascade eklemek puanı 0,47 artırdı [0,00; 1,20], ama maliyeti "hep orta"nın üstüne çıkardı. Bu birleşim ağ geçidine yazılmıyor.

| Politika | Makro puan | Maliyet (CR) | B1'e göre düşüş |
| :--- | ---: | ---: | ---: |
| A = B1, hep büyük | 87,75 | 9,422 | – |
| Hep orta | 88,23 | 0,735 | %92,2 |
| B = görev türü kuralı | 87,96 | 1,362 | %85,6 |
| B4, yalnız cascade | 85,33 | 0,530 | %94,4 |
| **C = kural + cascade** | **88,42** | **1,674** | **%82,2** |

| Koşul | Ölçülen | Tuttu mu? |
| :--- | :--- | :--- |
| C − kural aralığının alt sınırı 0'ın üstünde | 0,47 [0,00; 1,20], alt sınır tam 0 | Hayır |
| C, "hep orta"dan ucuz | 1,674'e karşı 0,735 CR | Hayır |

## Cascade ne yapıyor?

Seçilen eşik her katta 0,50. Bu eşikte 1.119 sorunun yalnızca 8'i üst katmana geçti. Aşağıdaki sayılar sonuçtan sonra bakılan, betimleyici hesaplardır:

- **Sekizi de kesilmiş yanıt.** Hepsi sayısal soru ve orta model düşünürken 4.096 token sınırına takılmış. Güven, burada zorluğu değil yanıtın yarım kaldığını yakalıyor. Büyük model sekizinden beşini doğru yanıtladı.
- **Sekiz soru 0,312 CR tuttu.** Bu, "hep orta"nın 1.119 soruluk maliyetinin %42'si.
- **Eşik yükselince** puan farkı 0,98'e kadar çıkıyor [0,11; 1,96], maliyet de 1,987 CR oluyor ([eğri](tablolar/curve.csv)). Hiçbir eşik "hep orta"dan ucuz değil.

## Kural neden burada pahalı?

Kural, iki katta ajan sorularını büyük modele gönderdi. Tüm train'de büyük model ajan sorularında küçüğün 2,92 puan üstünde (76,25'e karşı 73,33), sınır ise 3 puan. Yani küçük modelin seçilmesi sınırda bir karar ve verinin beşte biri çıkınca değişebiliyor.

- Testte kullanılacak kural tüm train'den öğrenildi ve sabit: ajan sorularında küçük model. Maliyeti train'de 0,424 CR.
- C aynı sabit kuralla 0,7361 CR tutuyor, "hep orta" 0,7351. Maliyet koşulu bu durumda da tutmuyor, ama fark çok küçük.

## Sınırlar

- "Yönlendirici" burada yalnızca görev türü kuralı. B3c ile cascade denenmedi.
- Karşılaştırma soruları yargıç puanı beklediği için yok.
- [Fikir havuzundaki](../../../../IDEAS.md) türev denenmedi: sayısal sorularda önce küçük modeli deneyen cascade.
- Embedding ve cascade'in ek gecikmesi hesaba katılmadı. Cascade çağrıları sıraya dizdiği için gecikme artar.

**Dosyalar:** [politikalar](tablolar/policies.csv), [eşik eğrisi](tablolar/curve.csv), betik `scripts/router_cascade.py`.
