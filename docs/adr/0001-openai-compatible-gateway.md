# ADR-001: Neden OpenAI Uyumlu Ağ Geçidi, Neden Kütüphane Değil?

## Bağlam
SAYZEK-ATP, mevcut ajan çatıları (LangGraph, n8n, doğrudan `openai` Python SDK istemcileri) ile kod değişikliği gerektirmeden çalışabilmelidir. Ayrıca yönlendirme, önbellek, rate limit, bütçe takibi, telemetri maskeleme ve streaming iptali gibi kontrollerin merkezi olarak tek noktadan uygulanması gerekir.

## Karar
Proje çekirdeği, Python içi bir SDK sarmalayıcı kütüphane yerine HTTP üzerinde OpenAI uyumlu bir ağ geçidi (`/v1/chat/completions` SSE streaming dahil, `/v1/models`, `/healthz`) olarak tasarlanır.
- İstemciler yalnızca `base_url` ve API anahtarını değiştirerek bağlanır.
- `X-Agent-Step` gibi özel HTTP başlıkları yalnızca isteğe bağlı ipucudur, zorunlu değildir.
- İstek başına API anahtarı → kiracı eşlemesi, rate limit, günlük bütçe, OpenAI biçimli hata gövdeleri (`400`, `401`, `413`, `429`, `502`, `503`, `504`; tam liste `docs/compat-matrix.md`) ve istemci kopmasında upstream iptali (`asyncio.CancelledError`) ağ geçidi katmanında uygulanır.

## Alternatifler
- **Yalnızca Python kütüphanesi / SDK sarmalayıcı:** LangGraph veya n8n gibi dış araçlarla ve dil bağımsız istemcilerle doğrudan çalışamaz; telemetri ve bütçe denetimi istemciye dağılır.
- **Ters vekil + harici plugin (Nginx/Envoy):** Önbellek uygunluğu, Türkçe morfoloji guard ve cascade mantığını ifade etmek için uygun değildir.

## Sonuçlar
- Mevcut OpenAI istemcileri kod değişikliği olmadan bağlanabilir; uyumluluk `docs/compat-matrix.md` ve `openai` SDK kontrat testleriyle doğrulanır.
- Ağ geçidi katmanı ek HTTP atlama gecikmesi getirir; bu ek yük Faz 0'da aşama zamanlayıcısı ile ölçülür.
- **Saf geçişin tek istisnası (`2026-12-03`, denetim Y8):** Akışlı isteklerde ağ geçidi `stream_options.include_usage=true` alanını zorlar; aksi halde maliyet ve bütçe hesaplanamaz. Akış başlamadan gelen upstream hataları istemciye gerçek HTTP durumu ile döner (Y7). Ayrıntı: `docs/compat-matrix.md`, `docs/reports/audit/faz0-gateway/07-final.md` §7.
- **İstek gövdesi boyut sınırı (`2026-12-04`, AUD-SEC-03, PR-B):** `configs/gateway.yaml` içindeki `max_request_bytes` (varsayılan `4194304` bayt = 4 MiB) aşılırsa ağ geçidi upstream'e gitmeden OpenAI biçiminde `413 request_too_large` döner. Hem `Content-Length` başlığı hem de başlıksız (chunked) gövdede okunan bayt sayısı denetlenir. Gerekçe: en büyük bağlam penceresi (`glm-5.3`, `524288` token) × token başına en fazla ~4 karakter × Türkçe karakter başına en fazla 2 UTF-8 baytı ≈ 4 MiB. Böylece meşru bir istek bağlam penceresine sığdığı sürece sınıra takılmaz. TR-RouteBench'teki en büyük meşru istek yalnızca `3462` bayttır (`rb1-cmp-021-04`), ama çok adımlı ajan konuşmaları bağlam penceresine doğru büyüdüğü için ölçüt olarak RouteBench değil bağlam penceresi alındı. Aynı PR'da `X-Agent-Step` başlığı `^[A-Za-z0-9_-]{1,64}$` dışındaysa yok sayılır ve yalnız uzunluğu loglanır (`400` dönülmez).

## Durum
Kabul Edildi — Ağ geçidi Faz 0'da bu kararla kuruldu (`src/sayzek/gateway/`); `openai` SDK kontrat testleri ve CI yeşil. Uygulamanın güvenlik ve dayanıklılık denetimi Faz 1 görev `1.0`'da yapıldı (`2026-12-03`, PASS; `docs/reports/audit/faz0-gateway/07-final.md`); bu denetim kararı değil, uygulamayı sınadı.

## Tarih
2026-12-02 (taslak); 2026-12-03 (kabul)

## Bağlantılar
- [docs/PLAN.md](../PLAN.md)
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.5, 0.6)
- [docs/compat-matrix.md](../compat-matrix.md)
