# Faz 1 Anlık Fotoğrafı — 05 Güvenlik Deltası (Faz 1.0 Sonrası Yeni Yüzey)

Bu rapor Faz 1.0 denetiminde (`docs/reports/audit/faz0-gateway/02-security.md`) kapanan bulgulara (S1–S8) **ek olarak** PR #4, #5 ve #6 ile açılan yeni saldırı ve kötüye kullanım yüzeyini değerlendirir.

---

## 1. Doğrulanan Güvenlik Bulguları (`AUD-SEC-*`)

### AUD-SEC-01
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/gateway/app.py:722-738` (`_handle_cascade_completion`), `src/sayzek/cascade/engine.py:324-331` (`CascadeEngine.execute`)
- **Sorun / kök neden / tetikleyici / etki:**
  1. `_handle_cascade_completion()` satır 723 `int(payload.get("max_tokens") or 256)` çalıştırır: istemci `"max_tokens": "abc"` gönderirse yakalanmayan `ValueError` oluşur ve gateway OpenAI `400` yerine **`500 Internal Server Error`** fırlatır.
  2. İstemci negatif `"max_tokens": -100` gönderirse: `estimate_worst_chain_cost_usd()` bunu `0` çıktı tokenına kırpar (rezervasyon düşük tutulur), ardından `CascadeEngine.execute()` satır 326'da `max(0, ...)` koruması olmadan `_attempt_cost_usd(next_model, u_in, -100)` çağırıp **`est_next_cost < 0`** hesaplar ve üst katman bütçe tavanını atlatır.
  3. `max_tokens` hiç verilmezse rezervasyon `256` varsayar (`app.py:723`); oysa `large` (`glm-5.3`) thinking açıkken `4.096` çıktı tokenı üretir (`PREREG.md:23`) — **~16× eksik S4 rezervasyonu** demektir (`engine_cap` yalnızca isteği durdurabilir ama `reserve_budget`'ın ilk girişi daraltmasını telafi edemez).
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_sec_01_cascade_invalid_and_negative_max_tokens --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `chat_completions` girişinde `max_tokens` (ve `max_completion_tokens`) için pozitif tamsayı doğrulaması (`1..context_window` → aksi 400 `GatewayError`), `engine.py:326`'da `max(0, ...)` koruması ve `max_tokens` yokken `large` katmanı için `4096` varsayılan tavanı uygulayın. Doğrulama: `test_aud_sec_01_cascade_invalid_and_negative_max_tokens`.

### AUD-SEC-02
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/gateway/app.py:356, 424-522, 681-682`, `src/sayzek/gateway/auth.py:81-138`
- **Sorun / kök neden / tetikleyici / etki:** `Faz 1.0` denetiminde `S4` (eşzamanlı isteklerde günlük bütçe aşımı) cascade tasarımıyla birlikte kapatılmak üzere açık P2 bırakılmıştı (`07-final.md:88`). PR #6 ile S4 rezervasyonu (`reserve_budget`/`settle_reservation`) yalnızca `_handle_cascade_completion` içine kondu; gateway varsayılan olarak açık geldiği pass-through (normal ve SSE akışlı) yolda **hâlâ S4 rezervasyonu yoktur**. Bütçesi `B = $1,00` olan bir kiracı aynı anda 3 yavaş `$1,00`'lık istek gönderirse 3'ü de `check_and_consume_quota` ön kontrolünü geçer ve toplam **`$3,00` (`3×B`)** harcar. Ayrıca `app.py:356` RPM kotasını cascade S4 bütçe reddinden önce tüketir.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_sec_02_passthrough_concurrent_s4_budget_enforcement --no-cov -q` → `1 xfailed` (3 eşzamanlı isteğin 3'ü de `200` döndü).
- **Düzeltme önerisi:** `reserve_budget`/`settle_reservation` mekanizmasını pass-through (akışlı ve akışsız) yola da uygulayın; kopma/hata durumunda `settle_reservation(..., actual_cost)` garantileyin. Doğrulama: `test_aud_sec_02_passthrough_concurrent_s4_budget_enforcement`.

### AUD-SEC-03
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P2`
- **Konum:** `src/sayzek/gateway/app.py:351, 358-399, 401, 810, 866`, `src/sayzek/cascade/tools.py:66, 228-231`, `src/sayzek/router/routers.py:63-70`
- **Sorun / kök neden / tetikleyici / etki:**
  1. **`X-Agent-Step` başlık enjeksiyonu ve yönlendirme manipülasyonu:** `chat_completions()` (`app.py:351,401`) `X-Agent-Step` değerini uzunluk, karakter kümesi veya kontrol karakterleri açısından doğrulamadan `route_decision` / `TelemetryRecord` içine alır. Ayrıca `RuleRouter` (`routers.py:63-70`) ileride gateway'e bağlandığında güvenilmeyen istemci `"X-Agent-Step: plan"` göndererek maliyeti zorla `large` (`glm-5.3`) katmanına şişirebilir.
  2. **`tools.py` şema ve hata sızıntısı:** `validate_tool_calls_against_schema()` (`tools.py:229-230`) OpenAI sözleşmesine aykırı olarak `function.arguments` alanını `str` yanında `dict` olarak da kabul eder; ayrıca satır 66'daki hata mesajı (`f"... {value!r}"`) upstream model çıktısından gelen ham değerleri `502` HTTP gövdesine yansıtabilir.
  3. **Sınırsız istek gövdesi boyutu:** `await request.json()` öncesinde `Content-Length` / bayt sınırı yoktur (`uvicorn` varsayılanı dışında); aşırı büyük prompt `_extract_prompt_summary()` ve JSON ayrıştırmada bellek/CPU baskısı oluşturabilir.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_sec_03_gateway_header_sanitization_and_tool_args_string --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `X-Agent-Step` başlığını kısa alfanümerik/tire kümesiyle (`^[a-zA-Z0-9_-]{1,64}$`) sınırlayın, `tools.py`'da `function.arguments` için yalnızca JSON `str` kabul edip 502 hata metninde ham `value!r` yerine kısa tip/kısıt adı dönün, istek gövdesine makul bayt sınırı (ör. 1–2 MiB) koyun. Doğrulama: `test_aud_sec_03_gateway_header_sanitization_and_tool_args_string`.

---

## 2. Doğrulanan İyi Kontroller ve Test Eksikleri

- **Doğrulananlar (`tests/audit/test_audit_verified_good.py` + `tests/audit/test_audit_concurrency.py`):**
  - Loopback adres zorunluluğu (`0.0.0.0` reddi), `401` kimlik reddi ve kiracılar arası tam kota/bütçe izolasyonu.
  - Cascade 2. hop'ta istemci kopması → hop-1 harcaması (`record_spend > 0`) ve tokenların doğru yazımı.
  - Cascade açıkken ve explicit tavanla (`max_request_budget_usd` veya `max_tokens`) S4 eşzamanlı bütçe koruması.
  - Geçersiz `tool_calls` tüm katmanlarda reddedilince kesin `502 invalid_tool_calls` dönüşü (asla `200` sızdırmama).
  - `redact_payloads: true` varsayılanı (`gateway.yaml:6`).
- **Kalan test boşluğu:** `auth.py:44-47` içindeki **UTC gün değişiminde** (`today_fn` geçişi) aktif S4 rezervasyonlarının silinmesi davranışı (`ADR-007:19`) yalnızca statik okundu; gün dönümü sırasında devam eden bir isteğin `settle_reservation` çağrısını test eden dinamik bir test henüz yoktur.

---

## 3. Tek Sayfalık Tehdit Modeli (Faz 1 Gateway + Cascade + Router Yüzeyi)

| Tehdit Senaryosu | Saldırgan / Kaynak | Mevcut Kontrol | Boşluk / İlgili Bulgu | Öncelik |
| :--- | :--- | :--- | :--- | :---: |
| Eşzamanlı yavaş isteklerle günlük bütçeyi `k×` aşma | Yetkili kiracı (kötü niyetli veya hatalı istemci) | Cascade modunda S4 tam zincir rezervasyonu | Pass-through (varsayılan) modda rezervasyon YOK (`AUD-SEC-02`); cascade `max_tokens` boş (`AUD-SEC-01`) | `P1` |
| Negatif / string `max_tokens` ile S4 bypass veya `500` DoS | Yetkili kiracı | Yok (`int(or 256)`) | `500` çökmesi + negatif `est_next_cost` (`AUD-SEC-01`) | `P1` |
| Bozuk/zararlı `tool_calls` enjeksiyonu | Ele geçirilmiş/halüsinasyonlu upstream | `tools.py` + `InvalidToolCallsError` (`502`) | `dict` argüman kabulü + `502` gövdesinde `value!r` yansıması + `anyOf`/`$ref` yok (`AUD-SEC-03`) | `P2` |
| `X-Agent-Step` ile telemetri kirliliği / gelecekte pahalı katmana zorlama | Yetkili istemci | Yok (yalnızca `route_hint` ekleniyor) | Karakter/uzunluk sınırı yok; `RuleRouter` header'a tam güveniyor (`AUD-SEC-03`) | `P2` |
| Disk dolu / kilitli telemetri ile servis durdurma | Yerel dosya sistemi arızası | `SingleWorkerLock`, `threading.Lock` | `writer` hatası yakalanmıyor → `200` yanıt `500`'e dönüyor (`AUD-ENG-02`) | `P1` |
| Çoklu kiracı veri/önbellek sızıntısı | Yetkili kiracı | `auth.py` kiracı izole + `cache/` GATED | Pass-through iyi; Faz 2 `cache/` `ADR-006` olmadan açılmamalı (Sert Kapı 2) | Kapılı |
| Log/telemetride kullanıcı verisi sızıntısı | Yerel log okuma | `redact_payloads: true`, `prompt_sha256` | Sağlam (`prompts_text=None`); `tools.py` `502` mesajına dikkat (`AUD-SEC-03`) | `P2` |

---

### Uyarılar
- `docs/adr/0007-streaming-cascade-policy.md:19` içinde belgelendiği üzere UTC `00:00` gün değişiminde aktif in-flight S4 rezervasyonları temizlenir; gün değişimi anında tamamlanan istek yalnızca gerçek harcamasını yeni güne yazar (henüz otomatik testle doğrulanmadı).

### Doğrulayamadıklarım
- Çok büyük JSON istek gövdelerinin (ör. >10 MiB) `uvicorn` altında bellek/OOM etkisi gerçek TCP sunucusu üzerinde denenmemiştir.

### Test edilmeyen varsayımlar
- Ağ geçidinin yalnızca güvenilen yerel araştırmacı/deney istemcileri tarafından `127.0.0.1` üzerinden çağrılacağı (`ADR-004`, `validate_loopback_host`).
