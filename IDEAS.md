# Fikir Havuzu (Kapsam Dışı / İleri Çalışma)

Yeni özellikler, optimizasyonlar veya kapsam dışı fikirler aktif faza eklenmeden önce buraya yazılır. İlgili fazın kapısı tamamlanmadan ve ihtiyaç kanıtlanmadan koda geçirilmez.

## RQ4 sonrası
- `2026-12-17` — T09 kararı uygun olursa adım çıkarımını ağ geçidine bağlamayı değerlendir. İkinci bir ajan mimarisinde aktarılabilirlik çalışması ayrı örneklem ve mimari kararı gerektirir.

## Yönlendirme ve cascade
- `2026-12-23` — **Görev türü kuralı içinde cascade (Faz 1.5):** Aynı tür içinde zor soruyu ayırdığı gösterilen tek sinyal cascade'in güveni (+2,86 puan [1,03; 4,69]). Sayısal sorularda önce küçük modeli deneyip güven düşükse büyüğe geçen, öteki türlerde küçükte kalan bir politika kuralın maliyetini düşürebilir. Val beş kez kullanıldığı için yalnızca train'de çapraz doğrulamayla denenmeli. 4. aşamadan sonra üst basamak büyük model değil, düşünen küçük model olmalı: aynı model, 13 kat ucuz ve puanı büyükle aynı düzeyde.
- `2026-12-23` — **Düşünme sınırını kısaltma (Faz 1.5):** Düşünen küçük model soru başına ortalama 442 token yazıyor, ortanca süresi 15,8 saniye. Sınır 4.096 yerine 1.024 ya da 2.048 olursa süre ve ücret düşebilir. Yeni bir yapılandırma ve toplama gerektirir.
- `2026-12-23` — **Ajan adımlarında düşünmeyi kapatma (RQ4):** İlk adımda büyük model düşünmeden 88,3, düşünerek 77,7 puan alıyor, çünkü düşününce bazen hiç araç çağırmıyor. T09 pilotundan sonra adım başına kip seçimi denenebilir.
- `2026-12-17` — Yönlendiriciyle ilk basamağı seçip cascade ile yükseltmenin kalite ve maliyet etkisi ayrı bir deneyde incelenebilir. T02 üç düzeni ayrı tutar.

## Önbellek
- `2026-12-23` — **Çok dilli NLI modeli (Faz 2.4, B5b):** Planda B5b için düşünülen cross-encoder/NLI modeli EVREN'de yok. Kaggle'da küçük bir model, doğrulayıcı çağrısının süresini ve ücretini düşürebilir. Aynı 862 çiftte ölçülmeli.
- `2026-12-23` — **Benzerlik tabanı (Faz 2.5):** Talimatlı embedding'de 0,70 tabanı uzak parafrazların %96'sını tutuyor ama yeni soruların %70'i yine doğrulayıcıya gidiyor. Taban, depo büyüdükçe yeniden ölçülmeli.
- `2026-12-23` — **İmzada -ma/-me isim-fiili (Faz 2.4, Sert Kapı 6 açıldıktan sonra):** İmza "yedekleme", "ödeme" ve "kartıma" gibi sözcükleri olumsuz sayıyor. Havuzda olumsuzluk farkı görülen 53 parafrazın 46'sında gerçek bir olumsuzluk yok. Düzeltme bir guard kuralı değişikliği olduğu için bağımsız negatifler sabitlenmeden yapılmaz.

- `2026-12-23` — **Önce yönlendirici, sonra önbellek (Faz 3):** Yönlendirici küçük modeli seçtiğinde yanıt önbelleğe yazılmıyor, yani o isteklerin önbelleğe bakması boşuna (bakışların %69'u). Önbelleğe yalnızca orta ya da büyük modele gidecek istekler bakarsa bakış masrafının üçte ikisi kalkar. Plandaki sırayı değiştirdiği için ayrı karar gerekir.

## Plan v3'ten Bilerek Kapsam Dışı Bırakılanlar
- Çok turlu konuşmalarda anlamsal önbellekleme (v1'de bypass edilir; ablasyon olarak yalnızca son N mesaj hash'i denenebilir).
- Yeni bir LLM eğitmek veya ince ayar (fine-tuning) yapmak.
- Çok kiracılı SaaS, faturalandırma, kullanıcı yönetimi arayüzü.
- Platform düzeyinde tam gözlemlenebilirlik yığını (OTel/Langfuse yalnızca Faz 3'te demo için gerekirse).
- Özel frontend arayüzü (demo Faz 3'te en fazla 1 günlük tek dosya Streamlit).
- İngilizce için performans iddiası (İngilizce yalnızca karşılaştırma referansıdır).
- Medium vaka yazısı ve YouTube mimari anlatımı (11 Haziran 2027 sonrası).

## Yeni Öneriler
- `2026-12-17` — Faz 1.4 sonrasında küçük model yeterliliğini ayırt etmek için farklı bir embedding modelini ve çapraz kodlayıcıyı ayrı deneylerde karşılaştırmak. Yeni çıkarım maliyetini de hesaba katarak yönlendirici ile cascade'in birlikte kullanıldığı politikayı incelemek.
*(Buraya tarih ve kısa gerekçe ile ekleyin.)*
- `2026-12-28` — **Ağ geçidini açılışta ısıtma (Faz 3.3):** Yeni başlayan ağ geçidinin ilk embedding çağrısı 730 ms sınırını aşabiliyor ve ilk istek önbelleksiz ya da büyük modelden yanıtlanıyor. Açılışta tek bir deneme çağrısı bağlantıyı önceden kurabilir.
- `2026-12-03` — **Deasciifier kolu (ADR-009 / Faz 2):** Dev kümesinde `zeyrek` ve `zemberek`, ASCII yazılmış cümlelerin (`yazim_farki`) 3/4'ünü yanlışlıkla engelledi. Bir Türkçe deasciifier eklenirse sözlük tabanlı analizörler bu çiftleri çözümleyebilir. Yeni bağımlılık gerektirdiği için 0.12'de koşulmadı; Faz 2'de yeni bir yapılandırma olarak ve yeni bir test kümesiyle denenmeli.
- `2026-12-03` — **Guard + embedding birleşimi (Faz 2):** Morfoloji guard'ı yeniden ifadelerin çoğunu engelliyor. Bu yüzden guard'ın yalnızca embedding benzerliği yüksek çiftlerde ve yalnızca belirli özellik farklarında (olumsuzluk, kişi, soru) veto vermesi değerlendirilmeli.
- `2026-12-03` — **CI action sürümlerini yükseltme (bakım):** GitHub Actions, `actions/checkout@v4`, `astral-sh/setup-uv@v5` ve `gitleaks/gitleaks-action@v2` için Node.js 20 desteğinin kalktığını bildiriyor; şimdilik Node.js 24 ile zorla çalışıyorlar ve CI yeşil (koşu `47073649065`). Node.js 24 hedefleyen sürümler çıktığında `.github/workflows/` içindeki sürümler yükseltilmeli ve CI yeşil kaldığı doğrulanmalı.
- `2026-12-03` — **Akışta upstream süresini ayrı ölçme (Faz 1, denetim Y5):** Akışlı isteklerde `stage_ms.upstream`, istemcinin chunk'ları tüketme süresini de içeriyor; yavaş bir istemci upstream'i yavaş gösteriyor. Faz 1 gecikme raporlarından önce `ttft` ve saf `upstream_wait` alanlarının telemetri şemasına eklenmesi değerlendirilmeli (şema sürümü artar). **Uygulandı (`2026-12-05`):** şema `1.1`, `upstream_wait` + `ttft`.
- `2026-12-03` — **Chunk başına kopma kontrolünü seyreltme (performans, denetim Y5):** `request.is_disconnected()` akış üretecindeki işin yaklaşık %70'ini alıyor. Uvicorn ASGI `2.3` altında Starlette kopmayı zaten kendi görevinde dinliyor. Darboğaz kanıtlanırsa kontrol her N chunk'ta bir yapılabilir; G1–G3 testleri yeşil kalmalı.
- `2026-12-03` — **Upstream bağlantı havuzu yapılandırması (denetim Y6):** `httpx` varsayılan `100` bağlantı sınırı ve tek zaman aşımı, havuzda bekleyen istekleri `504 upstream_timeout` olarak raporluyor. `max_connections` ve havuz zaman aşımı yapılandırılabilir olmalı, `PoolTimeout` ise ayrı bir hata koduyla raporlanmalı. **Uygulandı (`2026-12-05`):** `upstream_max_connections`, `upstream_pool_timeout_s`, `503 gateway_pool_exhausted`.
- `2026-12-04` — **Önbellek yazma gecikmesi (Faz 2.2/2.8):** PR #21'in ilk CI koşusunda yazdıktan sonra isabet bekleyen iki güvenlik testi kırıldı; yerelde 15 tekrarda ve CI'da 2 yeniden koşuda hata tekrarlanmadı. En olası neden, CI diskinde SQLite commit/fsync süresinin `store_timeout_ms = 50` sınırını aşması ve yazmanın (ardından aynı kilidi bekleyen aramanın) fail-open olması; bu **doğrulanmadı**. Testler artık geniş zaman aşımıyla koşuyor ve başarısızlıkta önbellek izini yazıyor. Üretim için: hedef makinede yazma P95'i ölçülmeli (`TODO(ölçülecek)`); gerekirse SQLite `journal_mode=WAL` + `synchronous=NORMAL` ya da yazmanın yanıt yolundan çıkarılması değerlendirilmeli.
- `2026-12-23` — **Etkisiz sayıları şablonda işaretleme (Faz 1.2):** Üretici istemi her değişkenin formülde kullanılmasını zorunlu tutuyor. Bu kural, sonucu etkilememesi gereken sayıların (mola, hız) altın cevaba karışmasını teşvik etmiş olabilir. Yeni sayısal şablon üretilirse böyle değişkenler şemada işaretlenmeli ve formülde kullanılmadıkları denetlenmeli.
- `2026-12-23` — **Sayısal olmayan zor sorular (Faz 1.2):** Temiz altınlarla küçük model çıkarım, sınıflandırma ve ajan sorularında büyük kadar başarılı. Zorluk temelli yönlendirmeyi sınamak için çok belgeli çıkarım, uzun ve çelişkili metin sınıflandırma ve bağımlı adımlı ajan soruları gerekebilir. Paket başına 40 soruluk deneme 21 numaralı dosyadaki 4. karara bağlı.
- `2026-12-23` — **Birden çok kabul edilen sayısal cevap (Faz 1.3):** Bazı sorular iki okumaya da açık. Tek `gold_answer` yerine kabul edilen cevapların listesi, soruyu çıkarmadan puanlamayı sağlayabilir. Puanlayıcı sürümünü ve ön kaydı etkilediği için ayrı karar gerekir.
- `2026-12-28` — **Düşünme kipini de yönlendirme (Faz 1.4):** `deepseek-v4.1-flash` düşünmeden çıkarım, sınıflandırma ve ajan sorularında daha yüksek puan alıyor, sayısalda çok düşüyor. Yönlendiricinin modeli değil düşünme kipini seçmesi daha iyi bir politika olabilir. Val görüldükten sonra ortaya çıktığı için RQ1'e girmedi, sınamak için yeni bir ön kayıt gerekir.
