# Önbellekte parafraz sorunu: ölçüm protokolü

- **Tarih:** 2026-12-23. Ölçümden önce yazıldı.
- **Kapsam:** Sekiz aşamalı planın 7. adımı. Faz 2'nin 2.1, 2.4 ve 2.5 görevlerine hazırlık.
- **Veri sınırı:** `data/cache_eval/test/` ve bağımsız negatifler açılmaz. `PREREG.md` değişmez.
- **Kapı:** Sert Kapı 6 kapalı. Bu aşamada guard kuralı yazılmaz, `src/sayzek/guard/` açılmaz. Yalnızca var olan imza (`lightweight_rule`, v2) ve hazır modeller ölçülür.

## 1. Sorun

Önbellek iki mesajı "aynı istek" sayarsa birinin yanıtını ötekine verir. RQ2'nin iki hedefi var: sert negatiflerde yanlış isabet en fazla %2 (tek yönlü %95 üst sınır), gerçek parafrazlarda isabet en az %60.

[ADR-009](../../adr/0009-turkish-morphology-analyzer.md)'daki imza bağımsız testte 60 tuzağın 60'ını yakaladı, ama 17 yeniden ifadenin 17'sini de reddetti. İmza iki cümlenin zaman, kişi ve iyelik özelliklerini toptan karşılaştırıyor. Başka sözcüklerle kurulan bir cümlede bu özellikler zaten farklı oluyor. İmza bu hâliyle zorunlu tutulursa %60 hedefine ulaşılamaz.

Embedding eşiğinin tuzakları ne kadar ayırdığı da hiç ölçülmedi ([ADR-003](../../adr/0003-embedding-model.md) bunu Faz 2'ye bıraktı).

## 2. Sorular

1. İmza yeniden ifadeleri hangi özellikler yüzünden reddediyor?
2. Tek başına embedding eşiği (B5) iki hedefi birlikte karşılıyor mu?
3. Adayı embedding'le bulup kararı ayrı bir doğrulayıcıya bırakmak (B5b) karşılıyor mu?
4. Doğrulayıcının süresi ve ücreti ne kadar?
5. RQ2 testi için kaç tuzak gerekli?

## 3. Veri

| Kaynak | Çift | Yazan | Rol |
| :--- | :--- | :--- | :--- |
| D1/D2 dev (`data/cache_eval/dev/pairs.jsonl`) | 31: 20 tuzak, 7 yeniden ifade, 4 yazım farkı | İki insan, birbirini kör etiketledi | Dış kontrol |
| Pilot (`data/pilot/cache_pilot.jsonl`) | 60: 40 tuzak, 15 parafraz, 5 ASCII | Ajan | Dış kontrol |
| Geliştirme havuzu (yeni) | en çok 1.050 | `deepseek-v4.1-flash` (K10 üreticisi, sınanan modellerden değil) | Eşik seçimi ve karşılaştırma |

İnsan çiftlerinde yalnızca 7 yeniden ifade var. Bu sayıyla ne eşik seçilir ne de iki yöntem ayrılır. Havuz bunun için.

**Havuzun kuruluşu.** 50 alan × 5 durum = 250 konu. Her konu bir kaynak grubudur ve şunları içerir:

- bir temel mesaj,
- iki parafraz: `yakin` (birkaç sözcük değişir) ve `uzak` (başka fiil, başka cümle yapısı),
- on kategoriden atanan iki ayrı kategoride iki tuzak (kategori başına 50),
- 50 konuda temel mesajın kodla üretilen ASCII yazımı (küçük harf, Türkçe karaktersiz, sonda noktalama yok).

500 tuzak şu yüzden gerekli: eşik 400 tuzakta hiç hata yapmayacak biçimde seçilse bile, görülmemiş 500 tuzakta ortalama 1–2 hata beklenir. 250 tuzakta 2 hata üst sınırı %2'nin üstüne taşır, 500 tuzakta 4 hataya kadar altında kalır.

`time_sensitive` kategorisi alınmaz, çünkü o istekler önbelleğe hiç girmez (ADR-006). Alanlar, durumlar, kategori tanımları, istem ve tohum [`cache-dev-pool-1.yaml`](../../../configs/experiments/cache-dev-pool-1.yaml) içinde. Konular karıştırıldıktan sonra kategori atanır. Biçimi bozuk yanıt en çok üç kez istenir, yine bozuksa konu atlanır.

**Dış kaynaklarla çakışma.** D1/D2 dev ya da pilot çiftlerinden birine çok benzeyen konular havuzdan çıkarılır (karakter n-gram benzerliği 0,85 ve üstü).

**Etiket denetimi.** Çiftler karıştırılır, kategori ve etiket gizlenir. Ajan her çifte "aynı istek mi" sorusuna evet, hayır ya da belirsiz yanıtı verir. Üreticinin amacıyla uyuşmayan her çift havuzdan atılır, elle düzeltme yapılmaz. Atılanların sayısı kategoriye göre raporlanır. Denetim, çiftler puanlanmadan önce biter ve sabitlenir. ASCII çiftleri denetlenmez, etiketleri kesindir.

Bu denetim insan onayı değildir. Kılavuzun istediği sahip onayı ve ikinci kişi etiketi TR-CacheBench v1 için hâlâ gerekli. Havuz yalnızca geliştirme verisidir; v1'e girerse ancak dev bölümüne girebilir.

## 4. Puanlayıcılar

Önbellekte duran mesaj `query_a`, yeni gelen mesaj `query_b` sayılır. Metinler [`cache-verifiers-1.yaml`](../../../configs/experiments/cache-verifiers-1.yaml) içinde, ölçümden önce sabitlendi ve sonuçlara bakılarak değiştirilmez. Hiçbiri tuzak kategorilerini saymaz.

| Ad | Ne yapar |
| :--- | :--- |
| `cos_plain` | `qwen3-embedding-8b`, bugünkü önbellek kodunun yaptığı gibi yalnızca normalleştirilmiş metin |
| `cos_instruct` | Aynı model, iki tarafa da aynı sabit talimat |
| `rerank_default` | `qwen3-reranker-8b`, talimatsız |
| `rerank_instruct` | Aynı model, "tam olarak aynı istek mi" talimatıyla |
| `llm_small` | `gemma-4-31b`, düşünme kapalı, tek sözcüklük evet/hayır |
| `llm_medium` | `qwen3.8-flash-next`, düşünme kapalı, tek sözcüklük evet/hayır |

Dil modellerinin puanı, ilk sözcükteki "evet" ve "hayır" log-olasılıklarının farkıdır. Doğrulayıcılar ham metni görür (ADR-009).

İmza v2 ikili bir karar verir. Tek başına ve her puanlayıcıyla birlikte (ikisi de kabul ederse isabet) raporlanır.

Planda B5b çok dilli bir cross-encoder ya da NLI modeli. EVREN'de NLI modeli yok, reranker bir cross-encoder. Dil modeli doğrulayıcıları aynı rolün ikinci adayı.

## 5. Ölçütler

- **Yanlış isabet:** Kabul edilen tuzak oranı, tek yönlü %95 Clopper–Pearson üst sınırıyla. Genel ve kategori bazında.
- **Parafraz isabeti:** Kabul edilen `yakin` ve `uzak` çiftlerin oranı, kaynak grubu üzerinden bootstrap aralığıyla (10.000 tekrar, tohum 42). `yakin`, `uzak` ve ASCII ayrıca verilir.
- **AUROC:** Parafraz–tuzak ayrımı, aynı bootstrap'la.

**Eşik.** Kaynak grubuna göre 5 kat (tohum 42). Her katta eşik, öteki dört katın en yüksek puanlı tuzağıdır; yalnızca onu geçen çift kabul edilir. Kat dışı kararlar birleştirilip raporlanır. İkinci çalışma noktası, öteki dört katta en fazla %1 yanlış isabet veren eşiktir. Dil modellerinde ayarsız karar ("evet" daha olası) ayrıca verilir.

**Dış kontrol.** Havuzun tamamından seçilen eşik, D1/D2 dev ve pilot çiftlerine bir kez uygulanır. Bu çiftler eşik seçiminde kullanılmaz.

**Uçtan uca deneme.** Çift ölçümü, doğru adayın bulunduğunu varsayar. Gerçekte depoda çok mesaj vardır. Bunun için önce depoya bütün temel mesajlar konur ve parafrazların kendi temel mesajını ilk 1, 3 ve 5 komşu içinde bulma oranı ölçülür. Sonra yalnızca önerilen doğrulayıcıyla, her parafraz ve tuzak için en yakın üç aday sırayla sorulur; ilk kabul isabettir. Başka bir konunun yanıtını veren kabul de yanlış isabet sayılır.

## 6. Okuma kuralları

Bir yöntem havuzda **uygundur** ancak şunların ikisi de sağlanırsa: kat dışı yanlış isabetin üst sınırı %2 ya da altında, kat dışı parafraz isabeti %60 ya da üstünde.

| Sonuç | Öneri |
| :--- | :--- |
| `cos_plain` ya da `cos_instruct` uygun | Ayrı doğrulayıcı gerekmez |
| Embedding uygun değil, bir doğrulayıcı uygun | Embedding adayı bulur, doğrulayıcı karar verir. Birden çok uygun varsa gecikmesi (P95) en düşük olan önerilir |
| Hiçbiri uygun değil | RQ2 hedefi risk altında; seçenekler sahip kararı olarak yazılır |

Önerilen yöntem dış kontrolde 60 tuzaktan ikiden fazlasını geçirir ya da 22 yeniden ifadenin yarısından azını yakalarsa öneri "havuza özgü olabilir" notuyla verilir.

Sonuç ne olursa olsun guard kararı bu aşamada verilmez. RQ2 hipotezi imza ile B5b'yi bağımsız test negatiflerinde karşılaştırır, o da Faz 2'nin işi.

## 7. Süre ve ücret

Her puanlayıcı için 100 çift, kalıcı tek bağlantıyla ve sırayla çağrılır; P50 ve P95 yazılır. Ölçüm hafta içi gündüz yapılır, saati rapora girer. Tek zaman dilimi olduğu için bu bir ön ölçümdür. Ücret liste fiyatıyla ve EVREN'in çağrı başına en az 0,0001 CR tabanıyla iki ayrı sütunda verilir.

Bütün aşama günlük EVREN kotasının yaklaşık %10'unu kullanır. Oracle toplama koşusu olmadığı için `PREREG.md` §5'teki saat kısıtı uygulanmaz.

## 8. RQ2 testinin boyutu

Tuzak sayısına göre %2 üst sınırını geçmek için izin verilen hata sayısı ve gerçek hata oranı %0,1–%1 iken geçme olasılığı tam binom hesabıyla verilir. Planlanan 200 tuzak bu tabloda ayrıca işaretlenir.

## 9. Sınırlar

- Havuzdaki cümleleri bir dil modeli yazdı ve bir ajan denetledi. Gerçek kullanıcı parafrazları daha dağınık olabilir.
- Dil modeli doğrulayıcıları, dil modelinin yazdığı cümlelerde olduğundan iyi görünebilir. Dış kontrol bu yüzden var, ama yalnızca 91 çift.
- Doğrulayıcı istemleri ayarlanmadı. Bu ölçüm en iyi istemi aramaz.
- Aynı konudaki iki tuzak birbirine bağlı. Clopper–Pearson sınırı bunu hesaba katmaz.
