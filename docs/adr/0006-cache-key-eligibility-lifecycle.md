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

6. **Morfoloji guard (ADR-009, `2026-12-03`):** Embedding araması bir aday bulduğunda `lightweight_rule` (imza v2), ham metin üzerinde iki sorgunun imzalarını karşılaştırır. Uyuşmazlıkta isabet reddedilir, yani istek önbelleği atlar. Guard hatası da fail-open'dır ve isteği önbelleği atlayarak sürdürür. **Açık risk:** Bağımsız test kümesinde guard, yeniden ifade edilen çiftlerin 17/17'sini reddetti. Guard'ın hangi özellik farklarında veto vereceği, Faz 2'de embedding benzerliğiyle birlikte dev kümesinde belirlenecek.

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

## Alternatifler
- **Yalnızca son mesaj metniyle küresel önbellek:** Kiracı/rol sızıntısına, sistem promptu/parametre uyumsuzluğuna ve çok turlu bağlam hatalarına yol açar.
- **Tüm istekleri önbelleğe yazma:** Yarım veya kalitesiz küçük model yanıtlarıyla önbelleği zehirler.

## Sonuçlar
- Yaşam döngüsü ve izolasyon kurallarının her biri Faz 2'de otomatik birim ve güvenlik testine (T01, T04) bağlanır.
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
