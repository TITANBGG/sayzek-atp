# Faz 0 Gateway ve Veri Hattı Denetimi — Aşama 3: Toplayıcı Hata Toleransı

- **Tarih:** 2026-12-03
- **Branch:** `audit/faz0-gateway` (`PR #1` üzerinde doğrulandı)
- **Kapsam:** Yalnız Faz 1 Görev 1.0 Aşama 3 (`src/sayzek/sim/collect.py`, `R1`–`R5`, ağsız `httpx.MockTransport` testleri)
- **Ortak Değişmez:** Hiçbir hata yolunda değişmez çıktı deposuna (`ImmutableParquetStore`) veya JSONL telemetriye (`JsonlTelemetryWriter`) yarım ya da bozuk kayıt yazılmadığı tüm testlerde doğrulandı.

## 1. Ortam ve Kontrol Paketi (`K`) Özeti

| Kontrol | Başlangıç (Aşama 2 kapanışı `52793b8`) | Son Durum (`e282dea`) |
| :--- | :--- | :--- |
| `uv run ruff check src tests scripts` | PASS | PASS |
| `uv run ruff format --check src tests scripts` | PASS (`73` dosya) | PASS (`74` dosya) |
| `uv run mypy src/sayzek` | PASS (`29` dosya) | PASS (`29` dosya) |
| `uv run mypy --strict --explicit-package-bases scripts` | PASS (`10` dosya) | PASS (`10` dosya) |
| `uv run pytest -m "not contract and not pilot" -q` | PASS (`221 passed, 9 deselected`) | PASS (`228 passed, 9 deselected`) |
| `uv run pytest tests/contract -q` | PASS (`6 passed`) | PASS (`6 passed`) |

Not: Çalışma ortamı Python `3.12.10` (`win32`); Aşama 2 kapanışında S8 için gerçek alt süreç (`subprocess`) kilit çakışması testi (`cf308bb`) eklendi, `pyproject.toml`'daki gereksiz `duckdb.*` override'ı kaldırıldı (`cf308bb`) ve `.github/workflows/ci.yml` içine `pull-requests: read` yetkisi eklenerek (`52793b8`) Linux CI (`gitleaks` dahil) yeşil doğrulandı.

## 2. R1–R5 Özet Tablosu

| Kimlik | Konu | Hüküm | Önem | Kanıt Testi (`tests/unit/test_collect_resilience.py`) | Test Commit | Düzeltme Commit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **R1** | `200 OK` + bozuk veya nesne olmayan JSON | `bulgu` (kapatıldı) | **P1** | `test_r1_http_200_malformed_and_non_object_json_retry_and_fail_cleanly` | `dfaa1e9` | `9ad0f00` |
| **R2** | `httpx.TransportError` (`ConnectError`, `ReadTimeout`, `RemoteProtocolError`) | `doğrulandı` | — | `test_r2_transport_errors_retry_and_respect_max_total_wait` | `e282dea` | — |
| **R3** | TSİ 03:00 kota penceresi sıfırlaması (`02:59 → 03:00`) ve koşu başı durdurma | `doğrulandı` | — | `test_r3_quota_window_reset_tsi_0300_and_start_of_run_stop` | `e282dea` | — |
| **R4** | Revizyon izlenemezliği (Sert Kapı 8: ne `routed_model` ne `system_fingerprint`) | `doğrulandı` | — | `test_r4_missing_revision_and_fingerprint_raises_collect_error_no_store_write` | `e282dea` | — |
| **R5** | `Retry-After` ISO-8601 ve RFC 7231 HTTP-tarih biçimleri | `doğrulandı` | — | `test_r5_retry_after_iso_and_http_date_formats` | `e282dea` | — |

## 3. Bulgu ve Doğrulama Ayrıntıları

### R1 — `200 OK` + Bozuk / Nesne Olmayan JSON (`P1`, Kapatıldı)
- **Kanıt (`dfaa1e9`):** `_post_with_retry` düzeltme öncesinde `parsed = response.json()` çağrısını `try/except` dışında bırakıyordu (`src/sayzek/sim/collect.py`); HTTP `200` ile HTML/bozuk JSON döndüğünde ham `JSONDecodeError` tüm koşuyu kırıyor, nesne olmayan JSON (`[1, 2, 3]`) döndüğünde ise yeniden deneme bütçesine hiç girmeden hemen hata fırlatıyordu.
- **Düzeltme (`9ad0f00`):** Varsayılan karar uyarınca `HTTP 200` gövdesinde `json.JSONDecodeError` / `UnicodeDecodeError` / `ValueError` oluşması veya JSON'un `dict` olmaması geçici yeniden deneme kapsamına alındı; aynı sınırlı yeniden deneme ve `max_total_wait_s` bütçesine dahil edildi. Bütçe tükenince `CollectError` yükselir, `store` boş kalır ve yalnızca geçerli hata telemetri kaydı yazılır.
- **Takip Düzeltmesi (`P3`, `eaa713f` → R1 P3 düzeltmesi):** İlk düzeltmede `status = 0` atandığı için bütçe tükendiğinde hata başlığı `"HTTP 0"` diyordu. Hatanın ağ kopmasıyla karışmaması için `retryable_malformed` bayrağıyla `status = 200` korundu; artık `CollectError` iletisi açıkça `"HTTP 200"` ve `status_code=200` döndürür.

### R2 — `httpx.TransportError` Dayanıklılığı (`Doğrulandı`)
- **Kanıt (`e282dea`):** `ConnectError`, `ReadTimeout` ve `RemoteProtocolError` türlerinin üçü için geçici hatalarda üstel geri çekilme ile kurtarma (`retries == 2`, `written == 1`), kalıcı hatalarda ise bir sonraki bekleme `max_total_wait_s` sınırını aşmadan kesilerek (`slept == [2.0] < 5.0s`) `CollectError` fırlatıldığı, `store`'a kayıt yazılmadığı ve telemetrinin geçerli kaldığı doğrulandı.

### R3 — TSİ 03:00 Kota Penceresi ve Koşu Başı Durdurma (`Doğrulandı`)
- **Kanıt (`e282dea`):** Enjekte edilen saat (`now=...`) ile iki durum doğrulandı:
  1. **Koşu başı durdurma:** Kalan günlük kota uçuş içi tamponun altında kaldığında tek bir HTTP çağrısı dahi yapılmadan `stopped_for_quota=True` dönülür; `store` ve telemetri temiz kalır.
  2. **TSİ 02:59 → 03:00 geçişi:** `2026-12-03T23:59:00+00:00` (TSİ 02:59) anında yarıda kalan koşu sonrası saat `2026-12-04T00:00:05+00:00` (TSİ 03:00) olarak ilerletildiğinde `_QuotaTracker` pencereyi otomatik sıfırlar ve önceki çıktının üzerine yazmadan yalnızca eksik öğeyi tamamlar.

### R4 — Revizyon İzlenemezliği / Sert Kapı 8 (`Doğrulandı`)
- **Kanıt (`e282dea`):** Hem yoklama (`probe`) hem de iş öğesi yanıtında `usage.evren.routed_model` ve `system_fingerprint` alanlarının ikisi de eksik olduğunda `_pinned_revision` `CollectError` fırlatır; `store.iter_all()` boş kalır ve yarım iş telemetrisi yazılmaz.

### R5 — `Retry-After` ISO-8601 ve HTTP-Tarih Ayrıştırması (`Doğrulandı`)
- **Kanıt (`e282dea`):** `_parse_retry_hint` işlevinin RFC 7231 HTTP-tarih (`Thu, 03 Dec 2026 12:00:45 GMT`), ISO-8601 `Z` ve `+03:00` saat dilimli tarihleri saniye cinsinden tam hesapladığı, geçmiş tarihleri `0.0`'a kırptığı, geçersiz değerlerde `(None, None)` döndüğü ve `max_total_wait_s` eşiğini aşan HTTP-tarih yanıtlarında uyku yapmadan kapasite devre kesiciyi (`stopped_for_capacity=True`) tetiklediği doğrulandı.

## 4. Açık P0/P1 Listesi

- `yok` (`R1` test + düzeltme commit'leriyle kapatıldı; `R2`–`R5` kod değişikliği gerektirmeden doğrulandı).

## 5. Aşama 4'e Devredilen Maddeler

1. Değişmez çıktı deposu (`store/parquet_store.py`), manifest ve veri bütünlüğü denetimi (Aşama 4 kapsamı).
2. Akış ortasında istemci kopması ve gateway uçtan uca akış yolları (Aşama 5 kapsamı).

## 6. Aşama 3 Kararı

**PASS** — `R1` (`P1`) bulgusu test-öncelikli düzeltildi; `R2`–`R5` davranışları ve ortak hata-yolu değişmezi offline testlerle doğrulandı; açık P0/P1 bulgu kalmadı.
