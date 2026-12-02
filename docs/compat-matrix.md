# OpenAI API Uyumluluk Matrisi

Bu belge, SAYZEK-ATP ağ geçidinin (`src/sayzek/gateway/`) OpenAI uyumlu uç noktalarında desteklediği, kısmen desteklediği ve reddettiği parametreleri kayıt altına alır.

> **Durum:** İskelet — **Görev C.2** (pass-through ağ geçidi + `openai` Python SDK kontrat testleri) tamamlandığında doğrulanmış davranışlarla doldurulacaktır.

## Uç Noktalar

| Uç Nokta | Yöntem | Durum | Not |
| :--- | :--- | :--- | :--- |
| `/v1/chat/completions` | `POST` | `TODO(ölçülecek)` | Akışsız ve SSE streaming (`stream: true`), araç geçişi |
| `/v1/models` | `GET` | `TODO(ölçülecek)` | `configs/models.yaml` katman/model kaydını döner |
| `/healthz` | `GET` | `TODO(ölçülecek)` | Sağlık ve yapılandırma durumu |

## İstek Parametreleri (`/v1/chat/completions`)

| Parametre / Başlık | Durum | Davranış / Not |
| :--- | :--- | :--- |
| `model`, `messages` | `TODO(ölçülecek)` | Zorunlu alanlar; geçersizse `400` OpenAI hata gövdesi |
| `stream` | `TODO(ölçülecek)` | `true` ise SSE (`data: ...\n\n` + `data: [DONE]`) |
| `tools`, `tool_choice` | `TODO(ölçülecek)` | Pass-through ve `tool_calls` delta birleştirme |
| `temperature`, `top_p`, `max_tokens`, `stop`, `seed` | `TODO(ölçülecek)` | Örnekleme parametreleri |
| `response_format` | `TODO(ölçülecek)` | Structured output yetenek kontrolüyle |
| `logprobs`, `top_logprobs` | `TODO(ölçülecek)` | vLLM uyumlu katmanlarda |
| `Authorization: Bearer <key>` | `TODO(ölçülecek)` | Zorunlu; eksik/geçersizse `401` |
| `X-Agent-Step` | `TODO(ölçülecek)` | İsteğe bağlı ipucu başlığı |

## Hata Biçimi (OpenAI Standart Zarflama)

| HTTP Kodu | Senaryo | OpenAI Hata Türü |
| :--- | :--- | :--- |
| `400` | Geçersiz istek gövdesi / desteklenmeyen parametre | `invalid_request_error` |
| `401` | Eksik veya geçersiz API anahtarı | `authentication_error` |
| `429` | Anahtar bazlı rate limit veya günlük bütçe aşımı | `rate_limit_error` |
| `502` | Upstream model sunucusu hatası / bozuk yanıt | `bad_gateway_error` |
| `504` | Upstream zaman aşımı | `timeout_error` |
