# Faz 0 Gateway ve Veri Hattı Denetimi — Aşama 2: Güvenlik

- **Tarih:** 2026-12-03
- **Branch:** `audit/faz0-gateway` (`e1f0c15` ile `main@496ce96` birleştirildi)
- **Kapsam:** Yalnız Faz 1 Görev 1.0 Aşama 2 (`S1`–`S8`, ağsız mock/ASGI testleri)
- **Kural:** P0/P1 bulgular (`S1`, `S2`, `S5`, `S7`) ve tek-worker sertleştirmesi (`S8`) için önce başarısız test commit'i, ardından düzeltme commit'i oluşturuldu; yalnızca `S4` (P2) belge notuyla bırakıldı ve `.env.example` (P3) temizlendi.

## 1. Ortam ve Hazırlık Özeti

| Kontrol | Başlangıç (`e1f0c15`) | Son Durum (`d2cdd28`) |
| :--- | :--- | :--- |
| `uv run ruff check src tests scripts` | PASS | PASS |
| `uv run ruff format --check src tests scripts` | PASS (`72` dosya) | PASS (`73` dosya) |
| `uv run mypy src/sayzek` | PASS (`29` dosya) | PASS (`29` dosya) |
| `uv run pytest -m "not contract and not pilot" -q` | PASS (`210 passed, 9 deselected`) | PASS (`220 passed, 9 deselected`) |
| `uv run pytest tests/contract -q` | PASS (`6 passed`) | PASS (`6 passed`) |

Not: Çalışma ortamı Python `3.12.10` (`win32`); tüm güvenlik testleri ağ çağrısı olmadan `httpx.MockTransport` ve `httpx.ASGITransport` üzerinden çalıştırıldı.

## 2. S1–S8 Özet Tablosu

| Kimlik | Konu | Hüküm | Şiddet | Kanıt Testi (`tests/security/test_audit_phase2_security.py`) | Test Commit | Düzeltme Commit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **S1** | Gömülü yedek anahtar (`sk-sayzek-dev-placeholder`) | `bulgu` (kapatıldı) | **P1** | `test_s1_hardcoded_dev_fallback_key_rejected_when_env_unset` | `568d520` | `dd0c2df` |
| **S2** | Kayıtsız model adıyla bütçe atlatma | `bulgu` (kapatıldı) | **P0** | `test_s2_unregistered_model_rejected_and_cannot_bypass_budget` | `ad88df3` | `1e27322` |
| **S3** | Kiracı izolasyonu (RPM, bütçe, telemetri) | `doğrulandı` | — | `test_s3_tenant_isolation_rpm_budget_and_telemetry` | `45f523d` | — |
| **S4** | Rate limit ve günlük bütçe sınırları | `bulgu` (açık, raporlandı) | **P2** | `test_s4_rate_limit_exact_boundary_and_concurrent_requests`, `test_s4_daily_budget_boundary_concurrent_overdraft_and_zero_budget_p2` | `45f523d` | — |
| **S5** | Hata gövdeleri (400/401/429/502/504) ve sızıntı | `bulgu` (kapatıldı) | **P1** | `test_s5_error_envelopes_openai_format_and_no_secret_or_internal_leak` | `6771cbe` | `c04cbb0` |
| **S6** | `redact_payloads` varsayılanı ve JSONL sızıntısı | `doğrulandı` | — | `test_s6_redaction_default_and_no_prompt_response_or_auth_leak` | `45f523d` | — |
| **S7** | Dinleme adresi ve sırların kaynağı (`SAYZEK_UPSTREAM_API_KEY`) | `bulgu` (kapatıldı) | **P1** | `test_s7_localhost_default_and_upstream_key_env_only` | `a273ae8` | `1244afc` |
| **S8** | Telemetri eşzamanlı yazımı ve tek-worker zorlaması | `bulgu` (kapatıldı) | **P2** | `test_s8_telemetry_writer_single_process_safe_and_multiworker_rejected`, `test_s8_multiworker_rejected_at_startup` | `8641474` | `e421406` |

## 3. Bulgu ve Doğrulama Ayrıntıları

### S2 — Kayıtsız Model Adıyla Günlük Bütçe Atlatma (`P0`, Kapatıldı)
- **Kanıt:** `test_s2_unregistered_model_rejected_and_cannot_bypass_budget` düzeltme öncesinde `200 OK` döndü (`ad88df3`).
- **Kök neden:** `src/sayzek/gateway/app.py` içinde `model_info = model_map.get(model_id)` değeri `None` döndüğünde istek reddedilmiyor, upstream'e iletiliyor ve `_compute_token_cost(None, tokens_in, tokens_out)` `0.0` döndürdüğü için `daily_budget_usd` tamamen atlatılabiliyordu.
- **Düzeltme (`1e27322`):** `src/sayzek/gateway/app.py` içinde `model_info is None` durumu upstream çağrısı öncesinde OpenAI `400 invalid_request_error` (`param="model"`, `code="model_not_found"`) ile reddedildi. Boş model kayıt defteriyle `m` / `429` gönderen `tests/unit/test_upstream_remote.py` testlerine `ModelInfo` kayıtları eklendi.

### S1 — Gömülü Yedek API Anahtarı (`P1`, Kapatıldı)
- **Kanıt:** `test_s1_hardcoded_dev_fallback_key_rejected_when_env_unset`, `SAYZEK_DEMO_API_KEY` tanımsızken `runtime.api_keys` listesinde `sk-sayzek-dev-placeholder` bulunduğunu kanıtladı (`568d520`).
- **Kök neden:** `src/sayzek/gateway/app.py` (`load_runtime_config`) içinde `if not resolved_key and key_env == "SAYZEK_DEMO_API_KEY": resolved_key = "sk-sayzek-dev-placeholder"` yedek ataması yapılıyordu.
- **Düzeltme (`dd0c2df`):** Gömülü yedek ataması kaldırıldı (`SAYZEK_DEMO_API_KEY` tanımsızsa etkin anahtar üretilmez ve `sk-sayzek-dev-placeholder` `401 authentication_error` alır). `tests/unit/test_config_and_cli.py` içindeki `test_load_runtime_config_reads_repo_yamls` ortam değişkenini açıkça ayarlayacak şekilde güncellendi.

### S5 — Upstream Bağlantı Hatasında İç Ayrıntı Sızıntısı (`P1`, Kapatıldı)
- **Kanıt:** `test_s5_error_envelopes_openai_format_and_no_secret_or_internal_leak`, mock `httpx.ConnectError("Connection refused to http://10.0.0.9:11434/internal/secret-path")` fırlatıldığında istemciye dönen `502` gövdesinde `10.0.0.9` ve `/internal/secret-path` ifadelerinin sızdığını gösterdi (`6771cbe`).
- **Kök neden:** `src/sayzek/gateway/upstream.py` (`chat_completion` ve `stream_chat_completion`) `httpx.HTTPError` yakalarken `{exc}` metnini doğrudan `GatewayError.message` içine yazıyordu. (400/401/429/502(upstream 401/403/500)/504 gövdelerinin OpenAI biçiminde olduğu ve `SAYZEK_UPSTREAM_API_KEY` veya upstream yanıt gövdesini sızdırmadığı doğrulandı.)
- **Düzeltme (`c04cbb0`):** İstemciye yalnızca sade mesaj (`"Upstream connection error."` / `"Upstream streaming connection error."`) döndürüldü; istisna sınıfı `logger.warning` ile sunucu loguna yazıldı.

### S4 — Eşzamanlı Bütçe TOCTOU Aşımı ve `daily_budget_usd=0.0` Davranışı (`P2`, Açık — Yalnız Raporlandı)
- **Doğrulananlar:** Sıralı ve eşzamanlı (`asyncio.gather`) RPM sınırlarında (`rpm_limit=3` için 3× `200`, 4. ve sonraki isteklerde `429 rate_limit_error`) ve sıralı bütçe sınırında (`spent >= daily_budget_usd`) `429 daily_budget_exceeded` doğru dönmektedir.
- **P2 Bulguları ve Belgeleme (`d2cdd28`):**
  1. `src/sayzek/gateway/auth.py` bütçe kontrolünü upstream çağrısından önce yapar, harcamayı (`record_spend`) yanıt döndükten sonra yazar. `daily_budget_usd=0.02` iken (tek çağrı `$0.023`) 3 eşzamanlı yavaş istek ön kontrolü geçip 3× `200` alarak bütçeyi 3 kat aşabilir (`test_s4_daily_budget_boundary_concurrent_overdraft_and_zero_budget_p2`).
  2. `auth.py:67` (`and policy.daily_budget_usd > 0.0`) nedeniyle `daily_budget_usd=0.0` "sıfır bütçe" yerine "sınırsız" olarak yorumlanmaktadır; bu anlam `configs/gateway.yaml` içinde açıkça belgelendi.

### S7 — Loopback Dışı Dinleme Adresinin Reddi (`P1`, Kapatıldı)
- **Kanıt:** İlk incelemede `SAYZEK_GATEWAY_HOST=0.0.0.0` doğrulama hatası vermeden kabul ediliyordu (`45f523d`); güncellenen `test_s7_localhost_default_and_upstream_key_env_only` testimiz (`a273ae8`) env ve YAML üzerinden `0.0.0.0` reddini doğrulamadan geçmedi. (Upstream anahtarının yalnızca `SAYZEK_UPSTREAM_API_KEY` ortam değişkeninden `SecretStr` olarak okunduğu ve `repr(runtime)` içinde görünmediği de doğrulandı.)
- **Düzeltme (`1244afc`):** `src/sayzek/config.py` (`validate_loopback_host`, `GatewaySettings`) ve `src/sayzek/gateway/app.py` (`GatewayRuntimeConfig`, `load_runtime_config`) içinde yalnızca `{"127.0.0.1", "::1", "localhost"}` loopback adresleri kabul edildi; diğer tüm adresler doğrulama hatasıyla reddedildi. Ayrıca `.env.example` içindeki eski yer tutucu `SAYZEK_DEMO_API_KEY=sk-sayzek-dev-placeholder` değeri boşaltıldı (`P3`, `d2cdd28`).

### S8 — Tek-Worker Başlangıç Kilidi (`P2`, Kapatıldı)
- **Doğrulananlar:** Tek süreçli `asyncio.gather` altında `JsonlTelemetryWriter.write()` (`asyncio.Lock`) 25 eşzamanlı kaydı bozulmadan JSONL'e yazar.
- **Kanıt ve Düzeltme (`8641474` → `e421406`):** Çoklu worker başlatma riskini kilit eklemek yerine açılışta engellemek için `src/sayzek/telemetry/writer.py` içinde `SingleWorkerLock` eklendi ve `app.py` `lifespan` açılışına bağlandı. `WEB_CONCURRENCY > 1` veya aynı telemetri dosyası için aktif başka bir süreç kilidi (`msvcrt.locking` / `fcntl.flock`) varsa gateway açılışta `RuntimeError` ile durur (`test_s8_multiworker_rejected_at_startup`).

### S3 ve S6 — Doğrulanan Kontroller
- **S3 (`test_s3_tenant_isolation_rpm_budget_and_telemetry`):** Farklı anahtarların RPM pencereleri ve günlük bütçeleri izoledir; `tenant` ve `user_hash` telemetriye anahtara göre doğru yazılır.
- **S6 (`test_s6_redaction_default_and_no_prompt_response_or_auth_leak`):** `redact_payloads=True` varsayılanı aktiftir; akışlı ve akışsız yanıtlarda istem metni, upstream yanıt metni ve `Authorization` başlığı JSONL dosyasına yazılmaz.

## 4. Açık P0/P1 Listesi

- `yok` (`S1`, `S2`, `S5` ve `S7` test + düzeltme commit'leriyle kapatıldı).

## 5. Aşama 3'e Devredilen Maddeler

1. **S4 (P2):** Eşzamanlı isteklerde ön-rezervasyon/bütçe yarışının yönlendirici/cascade fazında ele alınması.
2. **Toplayıcı dayanıklılığı (Aşama 3 kapsamı):** Ağ hataları, `200` + bozuk JSON, 03:00 kota penceresi ve revizyon izlenebilirliği.

## 6. Aşama 2 Hükmü

**PASS-with-findings** — Tespit edilen 1 adet P0 (`S2`), 3 adet P1 (`S1`, `S5`, `S7`) ve tek-worker kilidi (`S8`, P2) kapatıldı; `.env.example` (P3) temizlendi; yalnızca düşük eşzamanlılıklı `S4` (P2) `configs/gateway.yaml` içinde belgelenerek ileriki fazlara bırakıldı.
