# OpenAI API Uyumluluk Matrisi

Bu belge, SAYZEK-ATP ağ geçidinin (`src/sayzek/gateway/`) OpenAI uyumlu uç noktalarında desteklediği, kısmen desteklediği ve reddettiği parametreleri kayıt altına alır.

> **Doğrulama Kaynağı:** Faz 0 pass-through ağ geçidi davranışları [test_openai_sdk_contract.py](../tests/contract/test_openai_sdk_contract.py) (`openai` Python SDK: çok adımlı `plan` → `tool_calls` → `role="tool"` ajan döngüsü, SSE tool-call delta birleştirme, `X-Agent-Step` telemetrisi ve `400`/`401`/`429`/`502`/`504` hata zarfları), [test_gateway.py](../tests/unit/test_gateway.py) ve [test_gateway_security.py](../tests/security/test_gateway_security.py) ile doğrulanmıştır. Canlı LangGraph çerçeve duman testi `faz-0.md` kesim kuralı #1 uyarınca Faz 1.9 (T09 pilotu) kapsamına bırakılmıştır.

## Uç Noktalar

| Uç Nokta | Yöntem | Durum | Not |
| :--- | :--- | :--- | :--- |
| `/v1/chat/completions` | `POST` | **Desteklenir** | Akışsız JSON ve SSE streaming (`stream: true`), `tools` / `tool_calls` delta geçişi |
| `/v1/models` | `GET` | **Desteklenir** | `configs/models.yaml` katman/model kaydını OpenAI `list` formatında döner (`Authorization` zorunlu) |
| `/healthz` | `GET` | **Desteklenir** | Ağ geçidi durumu, `redact_payloads` ve kayıtlı model sayısını döner |

## İstek Parametreleri ve Başlıklar (`/v1/chat/completions`)

| Parametre / Başlık | Durum | Davranış / Not |
| :--- | :--- | :--- |
| `model` (str), `messages` (boş olmayan list) | **Desteklenir (zorunlu)** | Eksik veya geçersiz tipte ise `400 invalid_request_error` döner |
| `stream` | **Desteklenir** | `true` ise `text/event-stream` (`data: ...\n\n` + `data: [DONE]\n\n`); istemci kopmasında upstream iptal edilir. Upstream ilk byte'tan **önce** hata verirse istemci SSE yerine aşağıdaki tablodaki HTTP hata kodunu (ve varsa `Retry-After`) alır; ilk byte'tan sonraki hatalar `data: {"error": ...}` olayı olarak gelir |
| `stream_options` | **Gateway tarafından zorlanır** | Akışlı isteklerde `include_usage` her zaman `true` yapılır (istemci `false` gönderse bile), çünkü maliyet ve bütçe `usage` olmadan hesaplanamaz. İstemci, sonda `choices: []` ve `usage` içeren bir chunk alır |
| `tools`, `tool_choice` | **Desteklenir (pass-through)** | Upstream'e aynen iletilir; SSE `tool_calls` delta parçaları `openai` SDK tarafından eksiksiz birleştirilir |
| `temperature`, `top_p`, `max_tokens`, `stop`, `seed` | **Desteklenir (pass-through)** | Upstream model sunucusuna iletilir |
| `chat_template_kwargs` | **Varsayılan eklenir** | İstemci göndermezse `configs/models.yaml` → `defaults.extra_body` değeri eklenir (EVREN için `enable_thinking: false`); istemcinin değeri asla ezilmez |
| `response_format`, `logprobs`, `top_logprobs` | **Pass-through (modele bağlı)** | Faz 0'da upstream'e iletilir; Faz 1'de `configs/models.yaml` yetenek filtresi uygulanacaktır |
| `Authorization: Bearer <key>` | **Zorunlu** | Eksik/geçersiz anahtarda `401 authentication_error`; kiracı, RPM ve günlük bütçe eşlemesi uygulanır |
| `X-Agent-Step` | **İsteğe bağlı ipucu** | Zorunlu değildir; gönderilirse telemetride `route_decision` alanına ipucu olarak işlenir |
| Çok turlu / `tools` içeren isteklerde önbellek | **Bypass (Faz 2)** | Faz 0'da önbellek yoktur; Faz 2'de ADR-006 uyarınca bypass edilecektir |

## Hata Biçimi (OpenAI Standart Zarflama)

Tüm hatalar `{"error": {"message": ..., "type": ..., "param": ..., "code": ...}}` biçiminde döner.

| HTTP Kodu | Senaryo | OpenAI Hata Türü (`type`) | Örnek `code` |
| :--- | :--- | :--- | :--- |
| `400` | Geçersiz JSON veya eksik `model`/`messages`; upstream `4xx` (401/403/429 hariç) | `invalid_request_error` | `invalid_json`, `invalid_request`, `upstream_bad_request` |
| `401` | Eksik, hatalı biçimli veya tanımsız Bearer API anahtarı | `authentication_error` | `invalid_api_key` |
| `429` | Anahtar bazlı RPM limiti, UTC günlük bütçe aşımı veya upstream `429` (EVREN hız/token kotası) | `rate_limit_error` | `rate_limit_exceeded`, `daily_budget_exceeded`, `upstream_rate_limited` |
| `502` | Upstream `5xx`, bağlantı hatası, bozuk JSON yanıtı veya upstream `401/403` (ağ geçidinin upstream anahtarı geçersiz) | `bad_gateway_error` | `upstream_error`, `upstream_connection_error`, `upstream_invalid_json`, `upstream_auth_error` |
| `503` | Upstream model kapasitesi dolu (EVREN `model_capacity_exhausted`); istemci kısa süre sonra yeniden denemeli | `service_unavailable_error` | `upstream_overloaded` |
| `504` | Upstream zaman aşımı (`httpx.TimeoutException`) | `timeout_error` | `upstream_timeout` |
