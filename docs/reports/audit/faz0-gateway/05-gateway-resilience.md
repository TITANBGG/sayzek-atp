# Faz 0 Gateway ve Veri Hattı Denetimi — Aşama 5: Gateway Dayanıklılığı

- **Tarih:** 2026-12-03
- **Branch:** `audit/faz0-gateway` (`PR #1`)
- **Kapsam:** Yalnız Faz 1 Görev 1.0 Aşama 5 (`src/sayzek/gateway/app.py`, `src/sayzek/gateway/upstream.py`, `G1`–`G5`, olaya dayalı ASGI testleri — sıfır gerçek `sleep`)
- **Ortak Kural:** P1 bulgular (`G4`, `G5`) için önce başarısız test commit'i, ardından düzeltme commit'i atıldı; `G1`–`G3` kod değiştirilmeden `doğrulandı` olarak kaydedildi. ADR-007 dahil hiçbir ADR kararı değiştirilmedi.

## 1. Ortam ve Kontrol Paketi (`K`) Özeti

| Kontrol | Başlangıç (`93ec27e`) | Son Durum (`1cc0d88`) |
| :--- | :--- | :--- |
| `uv run ruff check src tests scripts` | PASS | PASS |
| `uv run ruff format --check src tests scripts` | PASS (`75` dosya) | PASS (`76` dosya) |
| `uv run mypy src/sayzek` | PASS (`29` dosya) | PASS (`29` dosya) |
| `uv run mypy --strict --explicit-package-bases scripts` | PASS (`10` dosya) | PASS (`10` dosya) |
| `uv run pytest -m "not contract and not pilot" -q` | PASS (`233 passed, 9 deselected`) | PASS (`237 passed, 9 deselected`) |
| `uv run pytest tests/contract -q` | PASS (`6 passed`) | PASS (`6 passed`) |

## 2. G1–G5 Özet Tablosu

| Kimlik | Konu | Hüküm | Önem | Kanıt Testi (`tests/unit/test_gateway_resilience.py`) | Test Commit | Düzeltme Commit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **G1** | SSE ortasında istemci kopunca upstream iptali | `doğrulandı` | — | `test_g1_g2_sse_disconnect_cancels_upstream_and_marks_telemetry_cancelled` | `1cc0d88` | — |
| **G2** | İptal durumunda yarım yanıtın "tamamlandı" yazılmaması | `doğrulandı` | — | `test_g1_g2_sse_disconnect_cancels_upstream_and_marks_telemetry_cancelled` | `1cc0d88` | — |
| **G3** | `is_disconnected()`, `CancelledError` ve `GeneratorExit` yolları | `doğrulandı` | — | `test_g3_sse_is_disconnected_cancelled_error_and_generator_exit_paths` | `1cc0d88` | — |
| **G4** | Akışsız (`stream=False`) istekte istemci kopması iptali | `bulgu` (kapatıldı) | **P1** | `test_g4_non_streaming_client_disconnect_cancels_upstream_and_logs_telemetry` | `8832d31` | `9b9c4dc` |
| **G5** | Upstream akış kesilmesi ve `[DONE]` eksikliği tespiti | `bulgu` (kapatıldı) | **P1** | `test_g5_upstream_mid_stream_drop_and_silent_truncation_emit_error` | `8832d31` | `9b9c4dc` |

## 3. Bulgu ve Doğrulama Ayrıntıları

### G4 — Akışsız İstekte İstemci Kopmasında Upstream İptali (`P1`, Kapatıldı)
- **Kanıt (`8832d31`):** Düzeltme öncesinde `chat_completions` yalnızca `await upstream.chat_completion(raw_body)` bekliyor, ASGI `http.disconnect` olayını izlemiyordu; istemci yanıt beklerken kopsa bile upstream çağrısı iptal edilmeden çalışmayı sürdürüyordu.
- **Düzeltme (`9b9c4dc`):** `src/sayzek/gateway/app.py` içinde `upstream_task` ile `_wait_for_disconnect(request)` görevleri `asyncio.wait(..., return_when=asyncio.FIRST_COMPLETED)` ile yarıştırıldı. Kopma önce gelirse `upstream_task` iptal edilip beklenir, bütçe düşülmez (`guard.record_spend` çağrılmaz) ve telemetri `error="client_disconnected"` + `cost.usd=0.0` ile `writer.write_sync` üzerinden kaydedilir (`499 client_closed_request`).

### G5 — Akış Ortasında Upstream Kopması ve Sessiz Kırpma (`P1`, Kapatıldı)
- **Kanıt (`8832d31`):** Mock upstream akış ortasında `httpx.RemoteProtocolError` fırlattığında gateway zaten `data: {"error": ...}` (`upstream_connection_error`) gönderiyordu; ancak upstream hata vermeden `data: [DONE]` göndermeden akışı kapattığında (`silent_truncate`) `_handle_streaming_completion` akışı `completed=True` sayıp harcama kaydediyor ve telemetriye `error=None` yazıyordu.
- **Düzeltme (`9b9c4dc`):** `_handle_streaming_completion` içine satır-sınırına dayanıklı `[DONE]` takibi (`saw_done`, `_line_is_done`) eklendi. Akış `[DONE]` gelmeden kapanırsa istemciye `data: {"error": {"code": "upstream_stream_truncated", ...}}` karesi gönderilir, `completed=False` kalır (bütçeden düşülmez) ve telemetriye `error="upstream_stream_truncated"` yazılır.

### G1, G2 ve G3 — Doğrulanan Kontroller (`1cc0d88`)
- **G1 & G2:** `asyncio.Event` eşzamanlı ASGI kopma testinde `Baslangic` parçasından sonra istemci kopunca upstream akışı `aclose()`/`CancelledError` ile kapanır (`upstream_cancelled.is_set()`), telemetriye yalnızca `error="client_disconnected"` + `cost.usd=0.0` yazılır ve takip eden istekte bütçe tüketilmemiş kalır.
- **G3:** `request.is_disconnected()` (`True`), dış görev `asyncio.CancelledError` ve `body_iterator.aclose()` (`GeneratorExit` / erken kapatma) yollarının üçü de `app.py` içinde çalıştırıldı ve tümünde `error="client_disconnected"` telemetrisi üretildi.

## 4. Açık P0/P1 Listesi

- `yok` (`G4` ve `G5` test + düzeltme commit'leriyle kapatıldı).

## 5. Aşama 6'ya Devredilen Maddeler

1. Performans, gecikme bütçesi (`StageTimer`, `730 ms` ADR-003 ek yük sınırı) ve yoğunluk ölçümleri (Aşama 6 kapsamı).

## 6. Aşama 5 Kararı

**PASS** — `G4` ve `G5` (`P1`) test-öncelikli kapatıldı; `G1`–`G3` deterministik olay testleriyle doğrulandı; açık P0/P1 bulgu kalmadı.
