# Faz 1 Anlık Fotoğrafı — 02 Mühendislik Denetimi

Bu rapor `main@4f33cc6` mimarisini, async/iptal ve bağlantı yönetimini, hata yönetimini, OpenAI SDK kontrat uyumunu, yeni eklenen `router/` ve `cascade/` modüllerini, model kayıt yapısını ve sahte upstream altında eşzamanlılık davranışını kanıtlarıyla inceler.

---

## 1. Mimari Değerlendirme

- **Modül bağımlılıkları ve döngüsüzlük:** `src/sayzek/` üzerindeki tüm `.py` dosyalarının AST import taramasında **hiçbir paket veya modül döngüsü yoktur** ([`00b-component-status.md`](00b-component-status.md) §2). `cascade/`, `router/`, `scoring/` temiz biçimde ayrışmıştır.
- **Bağlanma (coupling) boşluğu:** `gateway/app.py` şu an yalnızca `cascade`'i içe aktarmakta (`app.py:21-28`); **`router/` ve `normalize/` modüllerini henüz içe aktarmamaktadır**. Yönlendiriciler yalnızca çevrimdışı simülatörde (`sim/baselines.py`) yaşamaktadır.
- **İçe aktarma (import-time) global durum yan etkisi:** `src/sayzek/gateway/app.py:886` modül import edildiği anda `app = create_app()` çalıştırır (`load_runtime_config()` CWD'deki `configs/gateway.yaml` ve `configs/models.yaml` dosyalarını okuyup canlı `SAYZEK_*` ortam değişkenlerini çözümler). `SAYZEK_GATEWAY_HOST=0.0.0.0` ayarlı bir kabukta `pytest` test toplaması dahi `ValidationError` ile çöker.
- **Sabit göreceli CWD yolları:** `gateway/app.py:66,79-80,88`, `cli.py:32`, `sim/routebench.py:233-237`, `sim/b0_b1.py:345` ve `scripts/reproduce.py:115` CWD-bağımlı göreceli yollar kullanır (`manifest.py:84` `get_git_state()` `cwd=None`).

---

## 2. Async, İptal, Bağlantı Havuzu ve Hata Yönetimi

- **OpenAI SDK uyumluluğu:** `tests/contract/test_openai_sdk_contract.py` (`6 passed`) resmi `openai.AsyncOpenAI` istemcisiyle passthrough (`/v1/chat/completions`, SSE, `/v1/models`) kontratını doğrular. Ancak kontrat testleri **yalnız `cascade.enabled=False`** durumunu ve süreç içi `ASGITransport` üzerini sınar; `docs/compat-matrix.md` Faz 1.5 cascade + `502 invalid_tool_calls` davranışıyla henüz güncellenmemiştir (`AUD-DOC-01`).
- **Çözülmemiş P2 `Y5` (`stage_ms.upstream` & per-chunk `is_disconnected`):** Akış modunda (`gateway/app.py:610-635`) `with timer.stage("upstream"):` bloğu `yield chunk` satırını da kapsadığından istemcinin okuma yavaşlığı model gecikmesiymiş gibi kaydedilir; ayrıca her chunk'ta `await request.is_disconnected()` çağrısı akış CPU işinin ~%70'ini tutar ([`07-final.md:89`](../faz0-gateway/07-final.md#L89)).
- **Bağlantı havuzu (`Y6`):** `UpstreamClient` (`upstream.py:99-104`) varsayılan `httpx.AsyncClient` limitlerini (`max_connections=100`) korur; `100` üzeri eşzamanlı yavaş istekte havuz beklemesi `504 upstream_timeout` üretir (bilinen düşük öncelikli sınır).
- **`cascade/` tasarım notları:**
  - `CascadeEngine` (`cascade/engine.py:296`) `temperature=1.0` sabitler; `calibrate_temperature` (`confidence.py:144-169`) motora bağlı değildir.
  - `allow_missing_logprobs=False` varsayılanı (`engine.py:48,297-300`), EVREN `logprobs` alanını dönmezse veya eksik dönerse `confidence=0.0` verip her isteği otomatik olarak `large` katmanına yükseltir.
  - `CapabilityFilter` (`router/types.py:99-143`) `CascadeEngine` tarafından hiç çağrılmaz (`engine.py:246-396`).

---

## 3. Doğrulanan Mühendislik Bulguları (`AUD-ENG-*`)

### AUD-ENG-01
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P0`
- **Konum:** `src/sayzek/router/routers.py:24-33, 59, 63-70` (`RuleRouter`, `extract_rule_features`), `src/sayzek/normalize/turkish.py:13-16, 167`
- **Sorun / kök neden / tetikleyici / etki:** `extract_rule_features()` Türkçe karakterleri (`ç, ğ, ı, ö, ş, ü`) koruyan `normalize_turkish(query)` çalıştırdıktan sonra yalnızca ASCII harfli regexler arar (`karsilastir`, `kiyasla`, `celiski`, `gerekce`, `adim`, `ozetle`, `nasil`, `acikla`, `degerlendir`, `degil`, `ragmen`, `karsin`, `haric`, `yalnizca`; `agent_step`: `"arac"`, `"ozet"`). Ayrıca `normalize_turkish` para birimlerini büyük harfle (`"100 TL"`, `"50 USD"`) korurken `_PERCENT_CURRENCY_RE` `re.IGNORECASE` bayrağı taşımadığı için `tl|usd|eur` asla eşleşmez; dahası `kar` alt dizgesinin kelime sınırı olmadığından `"karşılaştırarak"` içindeki `"kar"` her `comparison` öğesinde (`652/652 = %100`) sahte para birimi vuruşu üretir. `B3a` `RuleRouter` temel karşılaştırmasını Türkçe metinde geçersiz kılar.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_01_rulerouter_turkish_diacritics_and_currency --no-cov -q` → `1 xfailed` (reason: `AUD-ENG-01`).
- **Düzeltme önerisi:** Regex anahtar sözcüklerini Türkçe karakterli ve ASCII eşdeğerleriyle genişletin (ör. `karşılaştır|karsilastir`), `_PERCENT_CURRENCY_RE`'ye `re.IGNORECASE` ile `\bkar\b` kelime sınırı ekleyin (`tools/step` için `"araç"`/`"özet"`). Doğrulama: `test_aud_eng_01_rulerouter_turkish_diacritics_and_currency` XPASS olmalı.

### AUD-ENG-02
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/gateway/app.py:518-521, 684, 880-883` (`chat_completions`, `_handle_streaming_completion`, `_handle_cascade_completion`)
- **Sorun / kök neden / tetikleyici / etki:** `AGENTS.md` önbellek/indeks/telemetri aksaklıklarında hata toleransı beklerken, yanıt üretildikten sonra `finally:` bloğundaki `await writer.write(record)` / `writer.write_sync(record)` disk hatasında (`OSError`, dolu disk, kilitli dizin) yakalanmaz. Tamamlanmış HTTP `200` upstream yanıtı istemciye HTTP `500` olarak döner (fail-closed).
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_02_telemetry_write_failure_is_fail_open --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** Telemetri yazım çağrılarını `try ... except OSError:` ile sarıp yapısal `logger.exception(...)` düşerek HTTP yanıtının korunmasını sağlayın. Doğrulama: `test_aud_eng_02_telemetry_write_failure_is_fail_open`.

### AUD-ENG-03
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/cascade/engine.py:285-289`, `src/sayzek/gateway/app.py:803-806, 874-875`
- **Sorun / kök neden / tetikleyici / etki:** Faz 0 denetimindeki `Y8` bulgusu (`gateway/app.py:477-482` ve `:645-646`), upstream yanıtında `usage` alanı yoksa `error="upstream_usage_missing"` işaretleyerek sessiz $0 faturalamayı önlüyordu. Yeni eklenen `CascadeEngine.execute()` ise `usage` yokken `u_in=0, u_out=0, hop_cost=0.0` sayıp `error_label=None` bırakır — sessiz $0 maliyet regresyonudur.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_03_cascade_missing_usage_sets_error_label --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `CascadeAttempt` ve `CascadeResult` üzerinde `usage_missing: bool` bayrağı taşıyıp `_handle_cascade_completion` içinde `error_label = "upstream_usage_missing"` atayın. Doğrulama: `test_aud_eng_03_cascade_missing_usage_sets_error_label`.

### AUD-ENG-04
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/gateway/app.py:78-146, 387`, `src/sayzek/cascade/engine.py:276-282`, `configs/models.yaml:11-14`
- **Sorun / kök neden / tetikleyici / etki:** `load_runtime_config()` (`app.py:91-113`), `configs/gateway.yaml` içinden yalnızca `host`, `redact_payloads`, `telemetry_path` ve `api_keys` okur; `port`, `upstream_timeout_s` ve `cascade` bloklarını **hiç okumaz** (YAML üzerinden cascade açılamaz!). İkinci olarak `apply_default_body()` (`app.py:387`), `models.yaml` global `defaults.extra_body` (`enable_thinking: false`) değerini tüm isteklere basar ve `CascadeEngine` (`engine.py:276-282`) `large` (`glm-5.3`) katmanına geçerken bunu kaldırmaz — oysa `PREREG.md:53` thinking-off `glm-5.3`'ün sayısal görevlerde bozuk çalıştığını kanıtlamıştır.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_04_load_runtime_config_reads_cascade_and_timeout --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `load_runtime_config()` içinde `port`, `upstream_timeout_s` ve `cascade` alanlarını parse edin (`models.yaml` katman düzeyinde `extra_body` override destekleyecek şekilde). Doğrulama: `test_aud_eng_04_load_runtime_config_reads_cascade_and_timeout`.

### AUD-ENG-05
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/router/types.py:111-113, 193, 204` (`CapabilityFilter.filter`, `BaseRouter.score`)
- **Sorun / kök neden / tetikleyici / etki:** `CapabilityFilter.filter()` (`types.py:111-113`) `tier_order` dışındaki ek katmanları `eligible` listesine eklerken `BaseRouter.score()` (`types.py:193`) yalnızca `self.tier_order` için `probabilities` sözlüğünü doldurur; satır 204 `eligible` üzerinde `probabilities[tier_name]` okurken `KeyError` fırlatır.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_05_base_router_extra_tier_no_keyerror --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `CapabilityFilter.filter()` yalnızca `tier_order` içindeki katmanları sıralayıp değerlendirsin veya `BaseRouter` `probabilities` sözlüğünü tüm `eligible` katmanlar için doldursun. Doğrulama: `test_aud_eng_05_base_router_extra_tier_no_keyerror`.

### AUD-ENG-06
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P2`
- **Konum:** `src/sayzek/router/routers.py:138-140, 151-161` (`RuleRouter`)
- **Sorun / kök neden / tetikleyici / etki:** `RuleRouter` katman merkezlerini `[0.5*s, 0.5*(s+m), 0.5*(m+1)]` seçtiği için karar sınırı `small_threshold` ve `medium_threshold` yerine sırasıyla `0.5*s + 0.25*m` ve `0.25*s + 0.5*m + 0.25`'e kayar (`s=0.10, m=0.80` iken `difficulty=0.18` hâlâ `small`'a gider!). Ayrıca `step_code == 0.5` için `max(..., s + 0.08)` ifadesi `m - s < 0.08` iken aracı `medium` üstüne iter.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_06_rulerouter_boundary_matches_thresholds --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** Karar kuralını doğrudan `[0, s)`, `[s, m)`, `[m, 1]` aralıklarına veya gerçek sınıf sınırlarını eşiklere oturtan kalibrasyona bağlayın. Doğrulama: `test_aud_eng_06_rulerouter_boundary_matches_thresholds`.

### AUD-ENG-07
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P2`
- **Konum:** `src/sayzek/normalize/turkish.py:13-16, 51-55, 144-147`
- **Sorun / kök neden / tetikleyici / etki:** `_CURRENCY_RE` yalnız büyük harf `TL|USD|EUR|TRY` yakalayıp boşluk sıkıştırma öncesi metni koruduğundan `normalize_turkish("100 TL") != normalize_turkish("100 tl")` ve çift boşluklu `"100  TL"` farklı çıkar. `turkish_casefold("İSTANBUL".lower())` Python `'i\u0307'` dizisini temizlemez. Ayrıca `NormalizeOptions(deasciify=True)` (`deasciifier=None` iken) sessizce etkisiz kalır.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_07_normalize_turkish_currency_and_combining_dot --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** Korunan dilimlerde boşluk sıkıştırma ve büyük/küçük para birimi kanonikleştirmesi yapın, `i\u0307 -> i` temizleyin ve `deasciifier=None` iken `ValueError` fırlatın. Doğrulama: `test_aud_eng_07_normalize_turkish_currency_and_combining_dot`.

### AUD-ENG-08
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P2`
- **Konum:** `src/sayzek/stats/tests.py:147-151`, `src/sayzek/sim/splits.py:291`, `scripts/bench_morph_analyzers.py:407-418`
- **Sorun / kök neden / tetikleyici / etki:** (1) `mcnemar_test` `exact_threshold >= 1024` verildiğinde `math.comb(1100, k)` float64 sınırını aşıp `OverflowError` üretir; (2) `find_sparse_cosine_pairs` satır 291 `max(0.0, (threshold - 1e-6) ** 2)` yazdığı için (`max(0.0, threshold - 1e-6) ** 2` yerine) `0 < threshold < 1e-6` iken geçerli çiftleri budar; (3) `wilson_ci(51, 50)` geçersiz girdi kontrolü olmadan `math domain error` fırlatır ve `%0,1` yuvarlama yapar.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_eng_08_stats_mcnemar_overflow_and_sparse_cosine_pruning --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** Kesin McNemar toplamını log-uzayında (`math.lgamma`), budama sınırını `max(0.0, threshold - 1e-6) ** 2` biçiminde hesaplayın ve `wilson_ci`'yi girdi doğrulamasıyla `src/sayzek/stats/` altına taşıyın. Doğrulama: `test_aud_eng_08_stats_mcnemar_overflow_and_sparse_cosine_pruning`.

---

## 4. Eşzamanlılık ve Hata Enjeksiyonu Ölçümleri (`Yerel Makine + Sahte Upstream`)

> [!IMPORTANT]
> Aşağıdaki ölçümler süreç içi ASGI + `httpx.MockTransport` (**yerel makine + sahte upstream**) üzerinde alınmıştır; **üretim kapasitesi veya EVREN/vLLM gecikme iddiası DEĞİLDİR.**

| Mod | Eşzamanlı İstek | Hata Oranı | Yazılan Telemetri | Sızan Async Task | Yarım Yanıt | P50 (ms) | P95 (ms) | P99 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Pass-through (`cascade=False`) | 1 | `%0` (`0/1`) | `1` | `0` | `0` | `9,73` | `9,73` | `9,73` |
| Pass-through (`cascade=False`) | 10 | `%0` (`0/10`) | `10` | `0` | `0` | `8,92` | `10,51` | `10,51` |
| Pass-through (`cascade=False`) | 50 | `%0` (`0/50`) | `50` | `0` | `0` | `32,70` | `43,10` | `44,02` |
| Pass-through (`cascade=False`) | 100 | `%0` (`0/100`) | `100` | `0` | `0` | `64,05` | `82,45` | `84,27` |
| Cascade (`cascade=True`) | 1 | `%0` (`0/1`) | `1` | `0` | `0` | `2,85` | `2,85` | `2,85` |
| Cascade (`cascade=True`) | 10 | `%0` (`0/10`) | `10` | `0` | `0` | `8,04` | `10,75` | `10,75` |
| Cascade (`cascade=True`) | 50 | `%0` (`0/50`) | `50` | `0` | `0` | `42,94` | `53,11` | `53,95` |
| Cascade (`cascade=True`) | 100 | `%0` (`0/100`) | `100` | `0` | `0` | `71,53` | `90,64` | `92,14` |

- **Hata enjeksiyonu testleri (`uv run pytest tests/audit/test_audit_concurrency.py --no-cov -q` → `14 passed`):**
  - Upstream timeout → HTTP `504` (`upstream_timeout`), tek telemetri satırı, `0` task sızıntısı.
  - Upstream `429` / `503` (normal + ön-akış SSE) → HTTP `429`/`503` ve `Retry-After` başlığı birebir korunuyor.
  - Akış ortasında ve cascade 2. hop sırasında istemci kopması → upstream iptal ediliyor, yarım yanıt yazılmıyor, hop-1 harcaması doğru kesiliyor.

---

### Uyarılar
- `Y5` (akış aşamasında istemci okuma süresinin `stage_ms.upstream` içine karışması) Faz 0 denetiminden devralınmış açık bir P2 mühendislik sınırıyken burada yeniden ölçümlenmemiştir (`07-final.md:89`).

### Doğrulayamadıklarım
- Gerçek `uvicorn` TCP soketi ve gerçek ağ üzerinde `100` eşzamanlı bağlantı davranışının yerel ek yük değerleriyle ilişkisi denenmemiştir (yalnız süreç içi ASGI ve `test_gateway_resilience.py` tekil TCP kopması doğrulandı).

### Test edilmeyen varsayımlar
- Gerçek üretimde `httpx` varsayılan 100 bağlantı havuzu sınırının aşılmayacağı ve cascade açıkken upstream sunucuların `logprobs` alanını düzenli döndüreceği.
