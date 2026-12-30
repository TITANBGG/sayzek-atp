# ADR-006: Önbellek Anahtarı, Uygunluk, Yazma Politikası ve Yaşam Döngüsü

## Bağlam
Çok turlu sohbetlerde, araç çağrılı ajan adımlarında veya uzun bağlamlı belge içeren isteklerde ham kullanıcı son mesajına göre önbellek araması yapmak sessiz yanlış isabetlere yol açar. Ayrıca kullanıcılar veya roller arası önbellek paylaşımı veri izolasyonu ihlali (anti-hedef) oluşturur.

## Karar
**Sert Kapı 2:** Bu ADR kabul edilmeden Faz 2 önbellek kodu yazılmaz. Tasarım kuralları:
1. **Uygunluk kuralı:** Önbelleğe yalnızca **tek bir kullanıcı mesajı** içeren (sistem promptu hariç), `tools` tanımsız ve `tool` rolü geçmeyen istekler bakar. Diğer tüm istekler (çok turlu, araçlı) bypass edilir (`%0` isabet hedefi).
2. **Belge içeren tek mesajda embedding kuralı:** Mesaj hem bağlam/belge hem soru içeriyorsa embedding'e yalnızca **soru kısmı** girer, **belge kısmı anahtara hash olarak** girer. Soru kısmı güvenilir biçimde ayrılamıyor ve mesaj **512 token'ı** aşıyorsa istek bypass edilir. *(Son N mesajın hash'iyle çalışan varyant yalnızca ablasyonda denenir.)*
3. **Kapsamlı anahtar:** `kiracı + kullanıcı/rol + sistem promptu hash'i + belge hash'i + örnekleme ve format parametreleri hash'i + model revizyonu`.
4. **Yazma politikası:** Yalnızca `finish_reason: stop` ile biten, `tool_calls` içermeyen, uygunluk kuralından geçmiş ve **(cascade kabulü VEYA orta/büyük katman)** koşulunu sağlayan yanıtlar yazılır. Cascade kapalıyken küçük katmanın yanıtı yazılmaz; istemci kopmasında tamamlanmamış yanıt yazılmaz.
5. **Yaşam döngüsü (T01) ve kaynak izi:** Her kayıt kaynak `request_id`, model, revizyon, zaman, `policy_version`/`schema_version` ve doğrulama durumu taşır. Eşzamanlı özdeş istekler single-flight ile birleşir; tüm önbellek hataları fail-open'dır. Kurallar aşağıda §Yaşam döngüsü kurallarında; her kural Faz 2.3'te ayrı bir otomatik teste bağlanır.

6. **Morfoloji guard (ADR-009, `2026-12-03`; `2026-12-28`'de yerini [ADR-011](0011-cache-verifier.md) aldı: adayı doğrulayıcı onaylar, imza deney kolu olarak kalır):** Embedding araması bir aday bulduğunda `lightweight_rule` (imza v2), ham metin üzerinde iki sorgunun imzalarını karşılaştırır. Uyuşmazlıkta isabet reddedilir, yani istek önbelleği atlar. Guard hatası da fail-open'dır ve isteği önbelleği atlayarak sürdürür. **Açık risk:** Bağımsız test kümesinde guard, yeniden ifade edilen çiftlerin 17/17'sini reddetti. Guard'ın hangi özellik farklarında veto vereceği, Faz 2'de embedding benzerliğiyle birlikte dev kümesinde belirlenecek. **`2026-12-23` notu:** Geliştirme havuzunda imza parafrazların yarısını reddetti ve içerik tuzaklarının %77'sini geçirdi. [ADR-011](0011-cache-verifier.md) bu kuralın yerine bir doğrulayıcı öneriyor. ADR-011 kabul edilene kadar bu kural geçerlidir.

## Yaşam Döngüsü Kuralları (T01, Faz 1.10 — `2026-12-04`)

### TTL kategorileri (proje sahibi kararı `2026-12-04`, seçenek "3 kategori, orta")
| Kategori | Nasıl belirlenir | TTL |
| :--- | :--- | :--- |
| `zamana_duyarli` | Sorgu anlık durum soruyor: kural tabanlı Türkçe zaman ipuçları (`bugün`, `şu an`, `şimdi`, `son durum`, `güncel`, `bu hafta`, `kur`, `hava durumu` vb.; ASCII katlanmış metinde de aranır). Liste Faz 2'de dev kümesinde genişletilir. | **Önbelleğe yazılmaz ve okunmaz (bypass).** |
| `belge_bagli` | Mesajda belge/bağlam var (kural 2: belge hash'i anahtarda). | **7 gün** |
| `genel` | Diğer tüm uygun istekler. | **30 gün** |

Kategori kayıt yazılırken bir kez belirlenir ve kayda yazılır. Süre dolan kayıt okunmaz (isabet sayılmaz) ve tahliye edilir. TTL değerleri test sonucuna göre değiştirilmez; değişirse `policy_version` artar.

### Kurallar ve Faz 2.3 testleri
| # | Tetikleyici | Eylem | Faz 2.3 testi (planlanan ad) |
| :--- | :--- | :--- | :--- |
| L1 | Kayıt TTL'i doldu | Okunmaz, tahliye edilir | `test_ttl_expired_entry_is_not_served` |
| L2 | `zamana_duyarli` istek | Okuma ve yazma yok, telemetride `cache_bypass_reason = "time_sensitive"` | `test_time_sensitive_request_bypasses_cache` |
| L3 | Katmanın model revizyonu değişti (Sert Kapı 8) | O revizyona ait tüm kayıtlar geçersiz | `test_model_revision_change_invalidates_entries` |
| L4 | Sistem promptu veya belge değişti | Anahtar hash'i değiştiği için eski kayıt eşleşmez (silme gerekmez) | `test_changed_system_prompt_or_document_misses` |
| L5 | Kullanıcının rolü değişti | O kullanıcının tüm kayıtları silinir | `test_role_change_purges_user_entries` |
| L6 | Boyut sınırı aşıldı | LRU ile tahliye | `test_lru_eviction_at_capacity` |
| L7 | Yanlış isabet tespit edildi | Kayıt ve aynı kaynak `request_id`'den yazılan kayıtlar silinir; olay regresyon testine dönüşür (AGENTS.md) | `test_false_hit_purges_entry_and_siblings` |
| L8 | `schema_version` veya `policy_version` arttı | Eski sürümdeki tüm kayıtlar toplu geçersiz | `test_schema_version_bump_invalidates_all` |
| L9 | İstemci yanıt bitmeden koptu / `finish_reason != stop` | Yazılmaz (kural 4) | `test_incomplete_response_is_not_written` |

### Bağımsız test negatifleri (Sert Kapı 6)
- TR-CacheBench test negatiflerinin en az **%30**'unu bağımsız değerlendiriciler (`D1`/`D2`) yazar; guard kurallarını yazan kişi veya ajan bu çiftleri hash sabitlenmeden önce görmez. Küme kural kategorilerinin dışında kalan örnekler de (`category = other`) içerir. Ayrıntı: `docs/cachebench-kilavuz.md`.
- `scripts/independent_negatives.py pin` dosyayı doğrular ve SHA-256'sını `data/cachebench/independent_negatives_v1.sha256` dosyasına bir kez yazar; farklı veriyle yeniden sabitlemeyi reddeder.
- `tests/unit/test_independent_negatives.py::test_hard_gate_6_holds_in_this_repository` (`make test`): `src/sayzek/guard/` altında kod varken sabitleme yoksa, hash tutmuyorsa veya sabitleme ilk guard commit'inden **önceki** bir commit'te yapılmamışsa başarısız olur.

## Uygulama (Faz 2.2, `2026-12-04`)
Kod: `src/sayzek/cache/`; gateway bağlantısı `src/sayzek/gateway/app.py`. Kurallar uygulanırken verilen ve bu ADR'de açıkça yazmayan kararlar:
- **Belge/soru ayrımı (kural 2):** Mesajda boş satırla ayrılmış en az iki paragraf varsa ve son paragraf `?` ile bitiyorsa son paragraf soru, öncesi belge sayılır. Diğer mesajların tamamı sorudur. Token sayısı ağ geçidinin bütçe rezervasyonundaki gibi tutucu olarak tahmin edilir (3 karakter = 1 token). Bölünemeyen mesaj veya soru kısmı `512` token'ı aşarsa istek bypass edilir (`long_unsplittable`).
- **Uygunluk ayrıntıları:** `system` ve `developer` rolleri sistem promptu sayılır. `tools`, `tool_choice`, `functions`, `function_call` alanlarından biri doluysa istek `tools`, `tool` veya `function` rolü geçiyorsa `tool_role` gerekçesiyle bypass edilir. Metin dışı içerik (`non_text_content`) ve `n > 1` (`multiple_choices`) de bypass edilir.
- **Parametre hash'i (kural 3):** `messages`, `stream`, `stream_options` ve `user` dışındaki **tüm** istek alanları hash'lenir. Bu yalnızca fazladan ıskaya yol açabilir; farklı üretim ayarları arasında isabete yol açamaz. Anahtara istenen model kimliği ve embedding modeli de girer.
- **Kullanıcı/rol:** Kullanıcı, API anahtarının hash'idir. Rol, `configs/gateway.yaml` → `api_keys[].role` alanından gelir (varsayılan `default`).
- **Arama:** Yalnızca aynı kapsam anahtarı, aynı embedding revizyonu (`<model>@<routed_model>`, ADR-003), aynı boyut, güncel `schema_version`/`policy_version` ve süresi dolmamış kayıtlar arasında tam kosinüs araması yapılır (ADR-002).
- **Yazma (kural 4):** Tek seçenekli, `finish_reason: stop`, `tool_calls` içermeyen ve boş olmayan yanıtlar yazılır. Cascade kabulü `final_confidence ≥ confidence_threshold` demektir. Kabul yoksa yalnızca `medium`/`large` katmanın yanıtı yazılır. **Akışlı saf geçiş yanıtları yazılmaz**, çünkü SSE parçaları birleştirilmiyor (`not_written:stream_pass_through`). Akışlı cascade yanıtı tamponlu olduğu için yazılır.
- **İsabet yanıtı:** Saklanan yanıt yeni bir `id` ile ve `usage` sıfırlanarak döner; başlıkta `X-Sayzek-Cache: hit` bulunur. Akışlı istekte yanıt SSE olarak yeniden oynatılır. İsabetler bütçe rezervasyonu yapmaz; dakika başı istek sınırı yine uygulanır.
- **Single-flight:** Kimlik, kapsam anahtarı ile normalleştirilmiş sorudur. İzleyiciler liderin yazılan yanıtını alır (`cache_decision = "shared"`). Lider yanıt yazmazsa (hata, kopma, yazma politikası reddi) izleyiciler kendi isteklerini kendileri yürütür. **Bilinen sınır:** İzleyici beklerken istemci koparsa bu ayrıca izlenmez; bekleme liderin upstream zaman aşımıyla sınırlıdır.
- **Fail-open:** Anahtar hazırlama (`cache_error`), embedding (`embed_error`, `embed_timeout` = `730 ms`), arama (`search_error`, `search_timeout` = `50 ms`) ve yazma (`write_error`) hataları isteği durdurmaz.
- **Telemetri:** `cache_decision` alanı `hit`/`shared`/`miss`/`bypass`/`error` değerlerinden birini alır. `cache_reason` bypass/hata gerekçesini veya `written`/`not_written:<gerekçe>` değerini taşır. `stage_ms.embed` ve `stage_ms.search` doldurulur.
- **Yönlendiriciyle birlikte (`2026-12-24`):** `sayzek-auto` isteği önce önbelleğe bakar, yalnızca ıska ve atlamalar yönlendirilir (plandaki sıra). Hangi katmanın yanıtlayacağı bakarken bilinmediği için kapsam anahtarına model revizyonu yerine bir özet girer: yönlendirici dosyası, yedek katman, ortak istek ayarları ve üç katmanın modeli, revizyonu ve ayarları. Bunlardan biri değişirse eski yanıtlar sunulmaz. Kural 4 yanıtı gerçekten veren katmana uygulanır, yani yönlendirici küçük katmanı seçtiyse yanıt yazılmaz. Adı verilen modelle otomatik istek birbirinin kaydını kullanmaz. Iskada iki embedding çağrısı yapılır: önbellek normalleştirilmiş soruyu, yönlendirici ham metni kullanır. `stage_ms.embed` ikisinin toplamıdır. Yönlendirici ile cascade birlikte çalışmaz.
- **Varsayılan kapalı:** `cache.enabled: false`. Önbelleği açmak için `similarity_threshold` gerekir; bu eşik Faz 2.5'te yalnızca dev üzerinde seçilir. *(`2026-12-30`: kararı doğrulayıcı verdiği için gereken eşik artık `verifier.threshold`; ayrıntı [ADR-011](0011-cache-verifier.md) §Uygulama.)*

## Yaşam Döngüsü Uygulaması (Faz 2.3, `2026-12-04`)
L1–L9'un her biri tablodaki adla `tests/unit/test_cache_lifecycle.py` içinde test ediliyor. `test_every_adr_006_rule_has_its_test` testi, tablodaki her test adının o dosyada tanımlı olduğunu denetliyor; tablo ile kod ayrışırsa `make test` kırılır. Uygulama kararları:
- **Ne zaman çalışır:** L1 ve L6, her yazmada aynı işlem içinde uygulanır. L1, L3, L5 ve L8 ağ geçidi açılırken çalışır (`gateway/app.py::_open_cache_store`). Model revizyonları ve roller yapılandırmadan geldiği için ancak yeniden başlatmayla değişebilir; bu yüzden açılışta denetlemek yeterli.
- **L3:** Yanıtı üreten modelin revizyonu (`model_revision` kolonu) kayıtlı katman revizyonlarından biri değilse kayıt silinir. Cascade'de yanıtı üreten katman, istenen katmandan farklı olabilir.
- **L5:** `role` kolonu eklendi, depo şeması v2 oldu. Bir (kiracı, kullanıcı) çiftinin kayıtlı rolü yapılandırmadakinden farklıysa o kullanıcının tüm kayıtları silinir. *(`2026-12-30`: `question` kolonuyla v3, ADR-011.)*
- **L6:** `cache.max_entries` (varsayılan `50.000`, ADR-002'nin yeniden açma eşiği) aşılınca en uzun süredir erişilmeyen kayıtlar silinir. Bu değer geçicidir; Faz 2 iş yükünde bellek ölçülünce gözden geçirilecek: `TODO(ölçülecek)`.
- **L7:** İsabet telemetrisinde `cache_reason = "entry:<id>"` yazılır. Yanlış isabet tespit edilince `sayzek cache purge-false-hit --db <dosya> --entry-id <id>` komutu kaydı ve aynı kaynak isteğinden yazılmış kayıtları siler. Bu komut sürüm geçişi yapmaz, başka kayda dokunmaz. Olay ayrıca regresyon testine dönüştürülür (AGENTS.md).
- **L8:** `cache_meta` tablosundaki şema sürümü farklıysa (meta tablosu olmayan eski dosyalar dahil) tablo yeniden kurulur. Başka bir `policy_version`'a ait kayıtlar açılışta silinir.
- **Fail-open:** Depo açılamazsa veya açılış temizliği başarısız olursa önbellek o süreç boyunca kapalı kalır ve istekler upstream'e gider. Böylece silinmesi gereken kayıtlar hiçbir zaman sunulmaz.

## Alternatifler
- **Yalnızca son mesaj metniyle küresel önbellek:** Kiracı/rol sızıntısına, sistem promptu/parametre uyumsuzluğuna ve çok turlu bağlam hatalarına yol açar.
- **Tüm istekleri önbelleğe yazma:** Yarım veya kalitesiz küçük model yanıtlarıyla önbelleği zehirler.

## Sonuçlar
- Yaşam döngüsü ve izolasyon kurallarının her biri Faz 2'de otomatik birim ve güvenlik testine (T01, T04) bağlanır.
- T04 (Faz 2.8, `2026-12-04`): `tests/security/test_cache_security.py` şu tehditleri test ediyor: başka kullanıcıya, kiracıya veya role sızıntı; yetkisiz parafraz; istek alanı ya da başlıkla kapsam seçme; yazma politikasını atlatarak zehirleme (bitmemiş yanıt, küçük katman, `tool_calls`, akış, çok turlu, `tools`, `n > 1`, istemci kopması); enjeksiyonlu yanıtın kapsam dışına çıkması. Embedder her metni aynı vektöre eşliyor, böylece testler izolasyonun benzerlik eşiğinden değil kapsam anahtarından geldiğini gösteriyor.
- Faz 1.10'da somut kategori TTL değerleri eklendi (`2026-12-04`, yukarıda). Proje sahibi `2026-12-04`'te kabul etti; Sert Kapı 2 açıldı.
- **Kalan risk:** `zamana_duyarli` tespiti kural tabanlıdır; listede olmayan bir zaman ifadesi `genel` sayılır ve 30 gün boyunca bayat yanıt dönebilir. Kaçan örnekler Faz 2 dev kümesinde ölçülür: `TODO(ölçülecek)`.

## Durum
Kabul Edildi — **Sert Kapı 2 açıldı:** Faz 2 önbellek kodu (`src/sayzek/cache/`) yazılabilir. Guard kodu (`src/sayzek/guard/`) Sert Kapı 6'ya bağlı olarak kapalı kalır.

## Tarih
2026-12-02 (taslak); 2026-12-04 (yaşam döngüsü kuralları ve TTL, Faz 1.10; aynı gün kabul)

## Bağlantılar
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.10)
- [docs/phases/faz-2.md](../phases/faz-2.md) (Görev 2.2, 2.3, 2.8)
- [ADR-009](0009-morphological-analyzer.md)
- [docs/cachebench-kilavuz.md](../cachebench-kilavuz.md)
