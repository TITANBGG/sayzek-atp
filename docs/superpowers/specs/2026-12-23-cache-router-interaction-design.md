# Önbellek ile yönlendiricinin etkileşimi: provanın protokolü

23 Aralık 2026 · Sekiz aşamalı planın 8. adımı · Ölçümden önce yazıldı

RQ3 deneyi Faz 3'te (29 Mart – 7 Mayıs 2027) koşulacak. Tasarımı [PREREG §7](../../../PREREG.md) içinde kayıtlı. Bu aşama RQ3 sonucu ilan etmez. Kayıtlı tasarımı eğitim verisiyle, saklanan yanıtlarla prova eder ve şu soruyu cevaplar: **bu tasarım koşulursa hipotez hakkında bir şey öğrenebilir miyiz?** `PREREG.md` değişmez. Çıkan öneriler proje sahibine gider.

Hipotez ([PLAN](../../PLAN.md), RQ3): *"Etkiler toplanabilir değildir: önbellek kolay sorguları yuttuğu için yönlendiricinin marjinal kazancı düşer; etki tekrar oranıyla büyür."*

## 1. Cevaplanacak sorular

1. Kayıtlı ayarla dört hücrede maliyet, doğruluk ve isabet oranı ne kadar? Etkileşim ne yönde?
2. Etkileşim CR farkıyla mı, yüzdeyle mi okunmalı?
3. Kayıtlı iş yükü "önbellek kolay sorguları yutar" açıklamasını sınayabiliyor mu?
4. Tek akış (tohum 42) yeterli mi, değilse kaç akış gerekir?
5. "Cascade sabit" ifadesi açık mı kapalı mı demek? İkisi sonucu değiştiriyor mu?
6. Yönlendirici açıkken önbellek kendi masrafını (embedding ve doğrulayıcı) çıkarıyor mu?
7. Kayıtlı akıştaki isteklerin ne kadarının altın cevabı yok?

## 2. Veri

- `numfix2` etiketli 959 eğitim sorusu, üç katmanın saklanan üçer yanıtı. Kayıtlı havuzda olduğu gibi araçlı sorular alınmaz. Doğrulama ve test bölümleri kullanılmaz.
- Yönlendirici kararları kat dışı kararlardır (`runs/test-design-20261223/official-decisions/out_of_fold.json`): hiçbir soru, onu görmüş bir yönlendiriciyle yönlendirilmez. İkinci politika görev tipi kuralıdır.
- Kayıtlı havuzdan iki fark var. Karşılaştırma soruları puansız olduğu için, CacheBench dev çiftleri saklanan yanıtı olmadığı için havuza girmez. Bu yüzden her soru parafrazlanabilir sayılır ve parafraz isabeti bir olasılıkla temsil edilir.
- Havuz `B = 959` olduğundan PREREG §7'nin tek düzeltme kuralı uygulanır: `n_requests = 100 × ⌊0,95 × 959 / 76⌋ = 1.100`. Diğer parametreler kayıtlı değerlerdir (`repeat_rate` 0,20 / 0,40 / 0,60; `paraphrase_rate` 0,50; `zipf_s` 1,0; `time_sensitive_rate` 0,05).

**Kayıtlı akışın bileşimi (7. soru).** Kayıtlı havuzda parafrazlar ve zamana duyarlı mesajlar yalnızca CacheBench'ten geliyor, o mesajların altın cevabı yok. Kayıtlı üreteç, kayıtlı boyutlarla (araçsız 1.283 eğitim sorusu, PREREG §7'nin üst tahmini olan 250 CacheBench mesajı, 1.500 istek) 100 tohumla koşulur ve altın cevabı olmayan isteklerin payı sayılır. Soru içeriği kullanılmaz.

## 3. Benzetim

Akışın iskeletini kayıtlı üreteç (`generate_workload`) soyut kimliklerle kurar. Bir akışta ilk görülen sorular havuzdan rastgele çekilir. Her istek için saklanan üç yanıttan biri tohumla seçilir ve dört hücrede aynı seçim kullanılır.

| Bileşen | Kapalı | Açık |
| :--- | :--- | :--- |
| Yönlendirici | Her istek büyük modele | Kat dışı B3c kararı (ikinci politika: görev tipi kuralı) |
| Önbellek | Her istek modele gider | Aşağıdaki kurallar |

- **Uygunluk:** `sayzek.cache.eligibility` kodunun kendisi. Zamana duyarlı istekler önbelleği atlar.
- **İsabet:** Birebir tekrar, sorunun yazılmış bir yanıtı varsa isabettir. Parafraz tekrarı `p` olasılıkla isabettir; ana değer `0,60` (RQ2 hedefi), uçlar `0` ve `1`. İsabet, sorunun ilk yazılan yanıtını tekrarlar; o yanıt yanlışsa hata da tekrarlanır.
- **Yanlış isabet:** Yeni soru `q` olasılıkla başka bir sorunun yanıtını alır ve sıfır puan sayılır; ana değer `0`, duyarlılık `0,02`. Aynı sorunun birebir tekrarları da aynı yanlış yanıtı alır, çünkü önbellek yine aynı kaydı bulur.
- **Yazma:** ADR-006 kural 4. Cascade kapalıyken küçük modelin yanıtı yazılmaz. Cascade açıkken her son yanıt ya kabul edilmiştir ya büyük modelden gelir, yani yazılır.
- **Cascade'in iki okuması:** *Kapalı* (ana): yönlendirici kapalıysa büyük model. *Açık*: yönlendirici kapalıysa istek küçük modelden başlar, açıksa yönlendiricinin katmanından başlar. Güven eşiğin altındaysa bir üst katmana geçer. Sıcaklık ve eşik, 3. aşamanın eğitimde seçtiği değerlerdir.
- **Masraf:** Tablodaki maliyetler yalnızca model çağrılarıdır (saklanan token sayıları, liste fiyatı). Önbelleğin kendi masrafı ayrı yazılır: önbelleğe bakan istek sayısı × bir bakışın ücreti. Bir bakışın başa baş ücreti, tasarrufun bakış sayısına bölümüdür. Bu ücret 7. aşamada ölçülen embedding ve doğrulayıcı fiyatıyla karşılaştırılır.
- **Popülerlik ile zorluğun bağı:** Kayıtlı üreteçte popülerlik zorluktan bağımsızdır (`ρ = 0`). Duyarlılıkta, akışa giren soruların **kümesi aynı kalır**, yalnızca görülme sırası `ρ · z + √(1 − ρ²) · gürültü` değerine göre dizilir. `z`, sorunun küçük modele yetip yetmediğinin standartlaştırılmış hâli. `ρ = +0,5` kolay soruların, `ρ = −0,5` zor soruların popüler olduğu durumdur.

## 4. Ölçüler

`C` 1.000 istek başına CR, ilk indis önbellek, ikinci indis yönlendirici.

- **CR etkileşimi:** `(C00 − C01) − (C10 − C11)`. Yönlendiricinin önbelleksiz kazancı eksi önbellekli kazancı.
- **Yüzde etkileşimi:** `100 · [(1 − C01/C00) − (1 − C11/C10)]` puan. Artı işaret, önbellek açıkken yönlendiricinin **oransal** tasarrufunun düştüğünü gösterir; hipotezin açıklamasının aradığı şey budur.
- **Doğruluk etkileşimi:** `(D01 − D00) − (D11 − D10)`, istek ağırlıklı puan.
- İsabet oranı, küçük modele yetecek soruların önbellekten dönen istekler içindeki payı ve bütün istekler içindeki payı.

**Belirsizlik.** (a) Havuz sabit, 1.000 farklı akış (tohum 42–1.041; 42 kayıtlı tohum): tek akışın oynaklığı. (b) Havuz bağlı bileşenler üzerinden yeniden örneklenir ve her örnekte bir akış üretilir (1.000): tek akışlı bir deneyin toplam %95 aralığı.

Ana ayar dört havuzda koşulur (iki yönlendirici × iki cascade okuması). Duyarlılıklar yalnızca B3c ve cascade kapalı için, her seferinde tek değişiklikle koşulur.

## 5. Okuma kuralları

Bu kurallar benzetim koşulmadan önce sabittir.

1. `ρ = 0` iken yüzde etkileşiminin ortalaması üç tekrar oranında da `±2` puan içindeyse kayıtlı iş yükü hipotezin açıklamasını sınayamaz. Öneri: PREREG §7'ye oransal ölçü ve popülerlik–zorluk bağı deney öncesinde eklensin.
2. Gerekli akış sayısı, yüzde etkileşiminde yalnızca akıştan gelen %95 yarı genişliği üç oranda da `≤ 1` puan yapan en küçük değerdir (1, 5, 10, 20, 50, 100, 200, 500).
3. "Etki tekrar oranıyla büyür" ifadesi CR ve yüzde için ayrı ayrı okunur.
4. Cascade'in iki okuması yönlendirici açıkken isabet oranını `5` puandan fazla ayırıyorsa hangisinin geçerli olduğu deneyden önce yazılmalıdır.
5. Önbelleğin net katkısı, yönlendirici açıkken tasarruf eksi bakış masrafıdır. Kayıtlı düzeylerden birinde `≤ 0` ise açıkça yazılır.
6. Altın cevabı olmayan isteklerin payı üç düzeyden birinde `%10`'u aşarsa RQ3'ün doğruluk ölçüsü akışın tamamını temsil etmez. Seçenekler (parafrazların RouteBench sorularına yazılması ya da doğruluğun yalnızca puanlanabilen isteklerde verilmesi) sahip kararı olarak yazılır.

## 6. Ajan pilotu (T09)

Pilotun eşikleri [15 numaralı dosyada](../../proje-sahibi/15-t09-pilot.md) proje sahibinin kararını bekliyor. Bu aşama pilotu koşmaz. Karara yardımcı olmak için şunu hesaplar: modellerin gerçek başarısı bilinseydi, 20 görevlik pilot önerilen eşikleri hangi olasılıkla geçerdi? Araç yanıtında gerçek oran `%80–%99`, adım etiketinde `%75–%98` denenir. Bir düzende 68 araç çağrısı, iki düzende 216 adım satırı var. Geçersiz araç yanıtı görevi bitirir, sonraki çağrılar hiç yapılmaz (`scripts/t09_pilot.py`); hesap bunu da taklit eder. Aynı görevin çağrıları birbirine benzediği için görev içi korelasyon `0`, `0,1` ve `0,3` denenir (beta-binom). "Devam", "daralt" ve "keşifsel" kararlarının olasılığı, üç ölçüm bağımsız sayılarak bu olasılıklardan çarpılır.

## 7. Sınırlar

- Benzetim gecikmeyi ölçmez.
- Yanlış isabet ve parafraz isabeti varsayılan oranlardır; soruya göre değişmezler.
- Ağ geçidi bugün yönlendiriciyi önbellekle ya da cascade ile birlikte çalıştırmayı reddediyor (`gateway/app.py`: *"Routing cannot run with cascade or cache"*). RQ3 çevrimiçi koşulacaksa bu birleşim önce yazılmalıdır. *(24 Aralık 2026: önbellek ile yönlendirici birleşimi yazıldı. Yönlendirici ile cascade hâlâ birlikte çalışmaz.)*
