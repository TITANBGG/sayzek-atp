# OpenAI API Uyumluluk Matrisi

Bu belge, SAYZEK-ATP ağ geçidinin (`src/sayzek/gateway/`) OpenAI uyumlu uç noktalarında desteklediği, kısmen desteklediği ve reddettiği parametreleri kayıt altına alır.

> **Doğrulama Kaynağı:** Saf geçiş (cascade kapalı, varsayılan) davranışları [test_openai_sdk_contract.py](../tests/contract/test_openai_sdk_contract.py) (`openai` Python SDK: çok adımlı `plan` → `tool_calls` → `role="tool"` ajan döngüsü, SSE tool-call delta birleştirme, `X-Agent-Step` telemetrisi ve `400`/`401`/`429`/`502`/`504` hata zarfları), [test_gateway.py](../tests/unit/test_gateway.py) ve [test_gateway_security.py](../tests/security/test_gateway_security.py) ile doğrulanmıştır. Cascade açık davranışı (aşağıda §Cascade) `tests/unit/` altındaki cascade/gateway entegrasyon testleriyle sınanır; `openai` SDK kontrat testleri yalnız `cascade.enabled = false` durumunu kapsar. Canlı LangGraph çerçeve duman testi `faz-0.md` kesim kuralı #1 uyarınca Faz 1.9 (T09 pilotu) kapsamına bırakılmıştır.

## Uç Noktalar

| Uç Nokta | Yöntem | Durum | Not |
| :--- | :--- | :--- | :--- |
| `/v1/chat/completions` | `POST` | **Desteklenir** | Akışsız JSON ve SSE streaming (`stream: true`), `tools` / `tool_calls` delta geçişi |
| `/v1/models` | `GET` | **Desteklenir** | `configs/models-thinking-middle.yaml` katman/model kaydını (`SAYZEK_GATEWAY_MODELS` ile değişir) OpenAI `list` formatında döner (`Authorization` zorunlu) |
| `/healthz` | `GET` | **Desteklenir** | Ağ geçidi durumu, `redact_payloads` ve kayıtlı model sayısını döner |

## İstek Parametreleri ve Başlıklar (`/v1/chat/completions`)

| Parametre / Başlık | Durum | Davranış / Not |
| :--- | :--- | :--- |
| `model` (str), `messages` (boş olmayan list) | **Desteklenir (zorunlu)** | Eksik veya geçersiz tipte ise `400 invalid_request_error` döner |
| `model="sayzek-auto"` | **İsteğe bağlı** | `routing.enabled` açıldığında listelenir. Son kullanıcı metninden alınan embedding ile uygun katman seçilir. Yükleme, embedding veya puanlama hatasında desteklenen yedek katmana geçilir. |
| `stream` | **Desteklenir** | Cascade açıkken tamponlanır (aşağıda §Cascade). Saf geçişte `true` ise `text/event-stream` (`data: ...\n\n` + `data: [DONE]\n\n`); istemci kopmasında upstream iptal edilir. Upstream ilk byte'tan **önce** hata verirse istemci SSE yerine aşağıdaki tablodaki HTTP hata kodunu (ve varsa `Retry-After`) alır; ilk byte'tan sonraki hatalar `data: {"error": ...}` olayı olarak gelir |
| `stream_options` | **Gateway tarafından zorlanır** | Akışlı isteklerde `include_usage` her zaman `true` yapılır (istemci `false` gönderse bile), çünkü maliyet ve bütçe `usage` olmadan hesaplanamaz. İstemci, sonda `choices: []` ve `usage` içeren bir chunk alır |
| `tools`, `tool_choice` | **Desteklenir (pass-through)** | Upstream'e aynen iletilir; SSE `tool_calls` delta parçaları `openai` SDK tarafından eksiksiz birleştirilir |
| `temperature`, `top_p`, `max_tokens`, `stop`, `seed` | **Desteklenir (pass-through)** | Upstream model sunucusuna iletilir. `max_tokens` / `max_completion_tokens` pozitif tam sayı değilse `400 invalid_value` döner (S4 bütçe rezervasyonu bu değeri kullanır) |
| `chat_template_kwargs` | **Varsayılan eklenir** | İstemci göndermezse katman kaydındaki değer eklenir (EVREN için `enable_thinking: false`, düşünen katmanlarda `true`); istemcinin değeri asla ezilmez |
| `response_format`, `logprobs`, `top_logprobs` | **Pass-through (modele bağlı)** | Saf geçişte upstream'e aynen iletilir. Cascade açıkken istemci vermemişse `logprobs: true` ve `top_logprobs: 5` eklenir (güven sinyali, ADR-007). Otomatik seçimde `CapabilityFilter` araç, logprob, yapısal çıktı ve bağlam gereksinimlerini denetler. |
| `Authorization: Bearer <key>` | **Zorunlu** | Eksik/geçersiz anahtarda `401 authentication_error`; kiracı, RPM ve günlük bütçe eşlemesi uygulanır |
| `X-Agent-Step` | **İsteğe bağlı ipucu** | Zorunlu değildir; gönderilirse telemetride `route_decision` alanına ipucu olarak işlenir. `^[A-Za-z0-9_-]{1,64}$` dışındaki değer yok sayılır (yalnız uzunluğu loglanır, `400` dönülmez; ADR-001) |
| Çok turlu / `tools` içeren isteklerde önbellek | **Bypass (Faz 2)** | Önbellek henüz yoktur (Sert Kapı 2); Faz 2'de ADR-006 uyarınca bypass edilecektir |

## Hata Biçimi (OpenAI Standart Zarflama)

Tüm hatalar `{"error": {"message": ..., "type": ..., "param": ..., "code": ...}}` biçiminde döner.

| HTTP Kodu | Senaryo | OpenAI Hata Türü (`type`) | Örnek `code` |
| :--- | :--- | :--- | :--- |
| `400` | Geçersiz JSON, eksik `model`/`messages`, kayıtsız `model`, geçersiz `Content-Length`, pozitif tam sayı olmayan `max_tokens`/`max_completion_tokens`; upstream `4xx` (401/403/429 hariç) | `invalid_request_error` | `invalid_json`, `invalid_request`, `model_not_found`, `invalid_value`, `upstream_bad_request` |
| `400` | Otomatik seçimde istenen yetenekleri ve bağlam uzunluğunu destekleyen katman yok | `invalid_request_error` | `no_eligible_tier` |
| `401` | Eksik, hatalı biçimli veya tanımsız Bearer API anahtarı | `authentication_error` | `invalid_api_key` |
| `413` | İstek gövdesi `configs/gateway.yaml` → `max_request_bytes` (varsayılan 4 MiB) sınırını aşıyor; upstream'e gidilmez (ADR-001) | `invalid_request_error` | `request_too_large` |
| `429` | Anahtar bazlı RPM limiti, UTC günlük bütçe aşımı veya upstream `429` (EVREN hız/token kotası) | `rate_limit_error` | `rate_limit_exceeded`, `daily_budget_exceeded`, `upstream_rate_limited` |
| `502` | Upstream `5xx`, bağlantı hatası, bozuk JSON yanıtı veya upstream `401/403` (ağ geçidinin upstream anahtarı geçersiz) | `bad_gateway_error` | `upstream_error`, `upstream_connection_error`, `upstream_invalid_json`, `upstream_auth_error`, `invalid_tool_calls` (yalnız cascade) |
| `503` | Upstream model kapasitesi dolu (EVREN `model_capacity_exhausted`); istemci kısa süre sonra yeniden denemeli | `service_unavailable_error` | `upstream_overloaded` |
| `503` | Gateway'in kendi upstream bağlantı havuzu dolu (`upstream_max_connections`), `upstream_pool_timeout_s` içinde boş bağlantı çıkmadı; upstream'e istek gitmedi (denetim Y6) | `service_unavailable_error` | `gateway_pool_exhausted` |
| `504` | Upstream zaman aşımı (`httpx.TimeoutException`) | `timeout_error` | `upstream_timeout` |

Not: İstemci yanıt tamamlanmadan koparsa upstream iptal edilir ve telemetriye `499 client_disconnected` yazılır; bu kod istemciye ulaşmaz.

## Cascade Açıkken (Faz 1.5, ADR-007)

`configs/gateway.yaml` içinde `cascade.enabled: true` verildiğinde `/v1/chat/completions` davranışı saf geçişten şu noktalarda ayrılır (varsayılan `false`):

| Konu | Davranış |
| :--- | :--- |
| Katman zinciri | `small → medium → large`, en fazla `2` yükseltme. İstemcinin `model` alanı yerine her basamakta katmanın model kimliği gönderilir; yanıttaki `model` kabul edilen katmanın kimliğidir |
| Akış (`stream: true`) | Her basamak upstream'e akışsız çağrılır ve yanıt ağ geçidinde tamponlanır. Kabul edilen nihai yanıt sonra tek seferde SSE olarak gönderilir: rol + içerik / `tool_calls` tek `delta` chunk'ında, ardından `finish_reason` ve varsa `usage` içeren son chunk, sonra `data: [DONE]`. Gerçek TTFT yoktur; toplam süre raporlanır |
| `stream_options` | Upstream'e gönderilmez (basamaklar akışsızdır); `usage` son chunk'a eklenir. Saf geçişteki ayrı `choices: []` usage chunk'ı burada yoktur |
| Yükseltme koşulu | Log-olasılık güveni `confidence_threshold` (varsayılan `0.70`) altında veya `tools` içeren istekte `tool_calls` JSON Schema doğrulaması başarısız |
| Geçersiz `tool_calls` | Son basamakta (veya bütçe tavanı yükseltmeyi engellediğinde) hâlâ geçersizse istemciye yanıt verilmez; `502 bad_gateway_error` / `invalid_tool_calls` döner. Ayrıntılı neden yalnız sunucu logunda tutulur |
| Bütçe | Uçuş öncesinde tüm erişilebilir zincirin en kötü durum maliyeti rezerve edilir (S4, ADR-007); `max_request_budget_usd` istek başı tavandır |
| Hatalar | Basamaklardaki upstream hataları saf geçişteki tabloyla aynı kodlarla döner; akış başlamadan oluştukları için hep gerçek HTTP durumu olarak gelir |
