# RQ3 provası, bugünkü modellerle: önceden yazılan kurallar

30 Aralık 2026 · Benzetim koşulmadan önce yazıldı

[23 Aralık provası](2026-12-23-cache-router-interaction-design.md) eski modellerin yanıtlarını kullandı. Modeller değiştiği için yinelenmesi gerekiyor (Sert Kapı 8). Bu kez `PREREG.md` §8 not 9'un düzeni de uygulanıyor: üç popülerlik düzeyi, düzey başına 200 akış, önbelleğin masrafı maliyetin içinde. **Bu yine bir prova, RQ3 sonucu değil.** Parafrazlar yerine sabit bir isabet olasılığı kullanılıyor, çünkü kör denetim bitmedi. Yazılan kod asıl deneyde de kullanılacak.

Bu not yazılırken bilinenler: eski provanın sonuçları, yeni modellerin RQ1 tabloları (büyük modelin ucuzladığı, orta katmanın ondan pahalı olduğu) ve doğrulayıcının çağrı başına yaklaşık 0,00008 CR tuttuğu. Yeni modellerle hiçbir RQ3 hücresi hesaplanmadı.

## 1. Sorular

1. Bugünkü modellerle oransal etkileşim hangi yönde ve ne büyüklükte?
2. Önbellek, yönlendirici açıkken ve kapalıyken kendi masrafını çıkarıyor mu?
3. 200 akış hâlâ yeterli mi?

## 2. Düzen

| Parça | Değer |
| :--- | :--- |
| Sorular | Yalnızca eğitim bölümü, `numfix2`, araçsız ve puanlı sorular. Üç katmanın saklanan üçer yanıtı (`configs/models-2026-12-28.yaml`) |
| Yönlendirici | Ana: görev türü kuralı (RQ1'de önce sınanan). İkinci: B3c, kat dışı kararlarla |
| Cascade | Ana düzende kapalı. Açık hâli yalnızca `ρ = 0` için, ayrı analiz |
| Tekrar oranı | 0,20 / 0,40 / 0,60; öteki iş yükü parametreleri `PREREG.md` §7 |
| Popülerlik–zorluk bağı | `ρ = −0,5; 0; +0,5` |
| Akışlar | Düzey başına 200, tohumlar 42–241 |
| Parafraz isabeti | 0,60 (RQ2 hedefi); uçlar 0 ve 1 yalnızca kural, `ρ = 0` |

**Önbelleğin masrafı.** Önbelleğe bakan her istek bir embedding öder. Harfi harfine tekrar olup isabet alanlar dışında her bakış bir de doğrulama öder ([ADR-011](../../adr/0011-cache-verifier.md)). Ücret sorunun kendi uzunluğuyla hesaplanır: embedding `n × 0,037`, doğrulama `(2n + 110) × 0,567 + 2 × 1,776` CR / 1 milyon token. `n`, sorunun küçük modelde saklanan girdi token sayısı. 110, sabit istemin yaklaşık uzunluğu. Bu üst tahmindir: her bakışta sorulacak bir aday bulunduğunu ve adayın aynı uzunlukta olduğunu varsayar.

**Yönlendiricinin masrafı.** B3c yönlendirilen her istekte bir embedding öder. Kural görev türünü bilir ve bir şey ödemez.

**Duyarlılık.** EVREN çağrı başına en az 0,0001 CR yazıyor. Bir satırda bütün çağrılar, modellerinki de, en az bu kadar sayılır.

## 3. Ölçüler ve belirsizlik

Ana ölçü oransal etkileşimdir: `100 · [(1 − C01/C00) − (1 − C11/C10)]` puan. Artı değer, önbellek açıkken yönlendiricinin oransal kazancının düştüğünü gösterir. CR etkileşimi yanında verilir. Maliyetlere iki masraf da dahildir.

- **Akış belirsizliği:** 200 akış ortalamasının yarı genişliği, `1,96 × ss / √200`.
- **Soru belirsizliği:** Bağlı bileşenler 500 kez yeniden örneklenir, her örnekte 20 akış ortalanır. %95 aralık bu 500 ortalamadan okunur. 20 akış 200'den gürültülü olduğu için aralık biraz geniş çıkar.

## 4. Okuma kuralları

1. Soru belirsizliğinin %95 aralığı üç tekrar düzeyinde de sıfırın üstündeyse "etki hipotezin yönünde", üçünde de altındaysa "ters yönde", başka her durumda "bu düzende gösterilemiyor" denir. Her `ρ` için ayrı okunur.
2. Akış yarı genişliği bir düzeyde 1 puanı aşarsa 200 akış yetmiyor demektir. Gereken sayı yazılır, `PREREG.md` değiştirilmez.
3. Önbelleğin net tasarrufu (masraf düşüldükten sonra) bir düzeyde `≤ 0` ise açıkça yazılır.
4. Sonuç ne çıkarsa çıksın hedefler, modeller ve iş yükü değişmez.

## 5. Sınırlar

- Sabit parafraz isabeti sorudan soruya değişmez, gerçekte değişir. Asıl deneyde kör denetimden geçen parafrazların gerçek yanıtları ve doğrulayıcı kararları kullanılacak.
- Karşılaştırma soruları puansız olduğu için yok.
- Benzetim süreyi ölçmez.
