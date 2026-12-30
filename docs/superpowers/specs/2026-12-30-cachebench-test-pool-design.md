# TR-CacheBench test havuzu: kurallar

- **Tarih:** 2026-12-30. Hiçbir çift üretilmeden yazıldı.
- **Kapsam:** Faz 2.1'in test bölümü. RQ2 testi için formdan gelecek insan tuzaklarının dışındaki çiftler.
- **Sınır:** Bu iş test kümesini **dondurmaz** ve **açmaz**. İkisi de proje sahibinin açık onayını bekler. `PREREG.md` değişmez.

## 1. Neden gerekli?

RQ2 testi 390 sert negatifle planlandı ([PREREG.md](../../../PREREG.md) §8, not 8). Bunların en az %30'u bağımsız insan tuzağıdır, yani 117 çift. Kalan 273 tuzak ve testin bütün parafrazları henüz yok. [Geliştirme havuzu](2026-12-23-cache-paraphrase-design.md) teste giremez, çünkü eşik onunla seçiliyor.

## 2. Üretim

Geliştirme havuzunun yöntemi aynen kullanılır: aynı üretici (`deepseek-v4.1-flash`, düşünme kapalı), aynı istem, aynı on tuzak kategorisi, aynı beş durum. Yalnızca konular değişir.

| | Geliştirme (`cdp1`) | Test (`cbt1`) |
| :--- | ---: | ---: |
| Alan | 50 | 40, hiçbiri ötekiyle ortak değil |
| Konu | 250 | 200 |
| Tuzak taslağı | 500 (kategori başına 50) | 400 (kategori başına 40) |
| Parafraz taslağı | 500 | 400 |
| ASCII yazımı | 50 | 40 |

Geliştirme havuzunda kör denetim tuzakların %80'ini, parafrazların %85'ini tuttu. Aynı oranla yaklaşık 320 tuzak ve 340 parafraz kalır. Gereken 273 tuzak için pay bırakıldı. Kalan tuzak yine de 273'ün altında olursa yeni bir havuz kimliğiyle ek konu üretilir.

Ayarlar [`cache-test-pool-1.yaml`](../../../configs/experiments/cache-test-pool-1.yaml) içindedir.

## 3. Çakışma

D1/D2 dev çiftlerinden, pilot çiftlerinden ya da **geliştirme havuzundaki çiftlerden** birine çok benzeyen konu (karakter n-gram benzerliği 0,85 ve üstü) bütünüyle çıkarılır. Bu, kör denetimden önce yapılır.

Ardından T03'ün embedding taraması da kör denetimden önce koşulur (`qwen3-embedding-8b`, eşik 0,90; geliştirme havuzuna karşı). Bir cümlesi eşiği aşan konu bütünüyle çıkarılır. *(Bu paragraf taslak üretimi sürerken, tarama koşulmadan eklendi.)*

İnsan tuzaklarıyla çakışma, tuzaklar sabitlendikten sonra T03 denetimiyle (yalnızca kimlikler) bakılır.

## 4. Kim neyi görür?

- Çiftleri üreten ve eşiği seçecek olan oturum metinleri **açmaz, yazdırmaz**. Araç yalnızca sayıları gösterir.
- Taslaklar, kör sayfa ve anahtar `runs/` altında durur. Test dondurulana kadar Git'e girmez.
- Kör denetimi **ayrı bir oturum** yapar. Kategorileri, amaçlanan etiketleri ve bu belgeyi görmez.
- Soru, 8. kararın sorusudur: birinci mesaja verilen yanıt, tek kelimesi değişmeden ikinciye de gönderilebilir mi? Yanıtlar `evet`, `hayir`, `belirsiz`.
- Her satır tam bir kez yanıtlanmalıdır. Eksik ya da çift yanıtlanan satır varsa araç durur.
- Amaçlanan etiketle uyuşmayan çift atılır, elle düzeltilmez. Atılanların sayısı kategoriye göre raporlanır.

## 5. Teste hangi çiftler girer?

Bu kural, çiftler ve insan tuzakları görülmeden sabitlendi.

1. Sabitlenen insan tuzaklarının (`h` adet) hepsi girer.
2. Ajan tuzaklarının sayısı `390 − h` ile `⌊7h/3⌋` arasından küçük olanıdır. Böylece insan payı hiçbir durumda %30'un altına inmez. `h < 117` ise test 390'dan küçük kalır ve geçme olasılığı yeniden hesaplanıp yazılır; %30 kuralı gevşetilmez.
3. Ajan tuzakları kategoriler sırayla dolaşılarak seçilir. Her kategoride konu numarası küçük olan önce gelir (konular zaten karıştırılmıştır). Biten kategori atlanır.
4. Denetimden geçen parafrazların ve ASCII çiftlerinin hepsi girer.

Araç: `scripts/cache_test_select.py`. Çıktısı adaydır, dondurma ayrı bir adımdır.

Sonuç tablosunda insan ve ajan tuzakları **ayrı ayrı** da verilir. Eşik aynı üreticinin çiftleriyle seçildiği için ajan tuzaklarındaki sonuç iyimser olabilir; bunu insan tuzakları gösterir.

## 6. İnsan onayı

Kör denetimi yapan oturum da bir dil modelidir, insan onayı yerine geçmez. [Kılavuz](../../cachebench-kilavuz.md) §4 iki yol tanıyor. [Takvimde](../../proje-sahibi/25-ocak-takvimi.md) ikincisi var: D1 ve D2, 1–3 Ocak'ta aynı 200 çifti birbirinden bağımsız etiketler.

- **Çiftler:** kör denetimden geçenlerden 100 parafraz ve 100 tuzak (kategori başına 10), tohum 43. Bir kategoride 10'dan az çift kalırsa hepsi alınır, eksik başka kategoriyle doldurulmaz. ASCII çiftleri alınmaz, etiketleri kesindir. İki kişi aynı çiftleri farklı sırada görür.
- **Uyum:** iki kişinin de `evet` ya da `hayir` dediği satırlarda Cohen κ, hedef 0,80. Altında kalırsa öyle raporlanır; yeni etiket toplanarak yükseltilmez.
- **Eleme:** İki kişinin yanıtı da amaçlanan etiketle aynıysa çift kalır. Birinin bile yanıtı farklıysa ya da `emin_degilim` ise çift atılır ve sayısı yazılır. Bu, §5'teki seçimden önce yapılır.
- Araç: `scripts/cache_human_check.py`.

Etiketler 15 Ocak'a yetişmezse RQ2 sonucu "ajan denetimli test" notuyla verilir ve bu sınır tezde yazılır.
