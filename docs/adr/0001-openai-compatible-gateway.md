# ADR-001: Neden OpenAI Uyumlu Ağ Geçidi, Neden Kütüphane Değil?

## Bağlam
SAYZEK-ATP, mevcut ajan çatıları (LangGraph, n8n, doğrudan `openai` Python SDK istemcileri) ile kod değişikliği gerektirmeden çalışabilmelidir. Ayrıca yönlendirme, önbellek, rate limit, bütçe takibi, telemetri maskeleme ve streaming iptali gibi kontrollerin merkezi olarak tek noktadan uygulanması gerekir.

## Karar
Proje çekirdeği, Python içi bir SDK sarmalayıcı kütüphane yerine HTTP üzerinde OpenAI uyumlu bir ağ geçidi (`/v1/chat/completions` SSE streaming dahil, `/v1/models`, `/healthz`) olarak tasarlanır.
- İstemciler yalnızca `base_url` ve API anahtarını değiştirerek bağlanır.
- `X-Agent-Step` gibi özel HTTP başlıkları yalnızca isteğe bağlı ipucudur, zorunlu değildir.
- İstek başına API anahtarı → kiracı eşlemesi, rate limit, günlük bütçe, OpenAI biçimli hata gövdeleri (`400`, `401`, `413`, `429`, `502`, `503`, `504`; tam liste `docs/compat-matrix.md`) ve istemci kopmasında upstream iptali (`asyncio.CancelledError`) ağ geçidi katmanında uygulanır.

## Uygulama notu (17 Aralık 2026)

`routing.enabled` varsayılan olarak kapalıdır. Açıldığında `/v1/models` yerel `sayzek-auto` adını da listeler. Otomatik seçim standart `model` alanıyla istenir. Özel başlık veya istemci kodu gerekmez. Kayıtlı model adları saf geçişi korur. Sağlayıcının `auto` modeli kullanılmaz. Yönlendirme açıkken cascade ve önbellek kapalı olmalıdır.

Başlangıçta `routing.router_path` bir kez yüklenir. Aday 26 için proje sahibinin onayıyla sabit eğitim girdileri ve ayarları kullanıldı. `uv run python -m scripts.export_finalist --out-dir runs/t02-router-20261217` komutu, sayısal kütüphaneler tek iş parçacığındayken yalnızca 244 katman ve 244 skorun tamamı birebir eşleşirse yeni dosya yazar. Doğrulanan dosyanın SHA-256 değeri `bc13255f59a1db46a229d0a5e57901ea075d16a89edb1df9fe9ad492da34e41b`. [Faz 1.4 kaydı](../reports/olcumler/2026-12-17-1.4-yonlendirici-auroc/README.md) korunur.

**23 Aralık 2026:** Sayısal altınlar düzeltilince aynı aday yeni etiketlerle yeniden eğitildi ve dışa aktarıldı. Ayardaki dosya `runs/router-numfix2-20261223/router.json` oldu, SHA-256 değeri `e44574f07d3355209e7d5b82fdde90d213793e55acc5c707bc3f21c85886e194`. [Güncel tablolardaki](../reports/olcumler/2026-12-23-1.4-temel-cizgiler/README.md) 239 val kararının hepsini ağ geçidinde de birebir verdi, eski dosya bunların 11'inde başka katman seçiyordu. T02 ölçümü eski dosyayla yapıldı ve onunla kalıyor. Etiketler yine değişirse aynı komut yeni karar dosyasıyla çalıştırılır (`--finalist`, `--finalist-sha256`).

**25 Aralık 2026:** Orta katman düşünen `gemma-4-31b` olunca ([12. karar](../proje-sahibi/21-ertelenen-kararlar.md)) ağ geçidinin varsayılan katman kaydı `configs/models-thinking-middle.yaml`, yönlendirici dosyası `runs/router-orta-katman-20261225/router.json` oldu (SHA-256 `fd06df1793badb43b2b3ff893451a10f6d93f1b9262cca7799007e874687cf32`). Bu dosya yeni tablolardaki 239 val kararının hepsini birebir veriyor. İstemciler orta katmanı `gemma-4-31b-thinking` adıyla çağırır. Eski katmanlar gerekirse `SAYZEK_GATEWAY_MODELS=configs/models.yaml` ile açılır; bu ayar eski yönlendirici dosyasını da ister.

Ağ geçidi, tablodaki basit görev türü kuralını da çalıştırabiliyor (`--policy task_type_rule`). İstek türünü söylemediği için bir sınıflandırıcı katmanı istemin embedding'inden tahmin ediyor. Ağ geçidinden geçirilen 307 val sorusunun hepsinde tablodaki katmanı seçti. Beş görev türünden hiçbirine benzemeyen bir istek de bu türlerden birinin katmanına gider. Hangi yönlendiricinin kullanılacağı proje sahibinin [1. kararına](../proje-sahibi/21-ertelenen-kararlar.md) bağlı.

**28 Aralık 2026:** Varsayılan yönlendirici, bugünkü modellerin eğitim etiketleriyle üretilen görev türü kuralı oldu: `runs/router-kural-20261228/router.json` (SHA-256 `699164f29db2f94f932e01ae99f14431ca53e8a87400cb27f6829a6caccdf720`). Önceki dosya sayısal soruları, artık en pahalı katman olan orta katmana gönderiyordu. Ayrıca EVREN kaldırılan bir model adına başka modelle yanıt verdiğinde ağ geçidi bunu `usage.evren.routed_model` alanından anlıyor: telemetriye gerçek modeli ve `upstream_model_mismatch` yazıyor, yanıtı önbelleğe koymuyor, istemciye yine veriyor ([canlı deneme](../reports/olcumler/2026-12-28-3.3-canli-deneme/README.md)).

Son kullanıcı iletisinin metni `qwen3-embedding-8b` ile 730 ms bütçede işlenir. Yetenek filtresi uygulanır. İstemci sınır vermemişse seçilen modelin çıkış sınırı ve kayıtlı düşünme ayarı kullanılır. Yükleme hatası başlangıçta hata düzeyinde kaydedilir. Yükleme, embedding veya puanlama hatalarında desteklenen yedek katman (varsayılan `large`) seçilir. Yedek uygun değilse destekleyen en yüksek katman kullanılır. Hiçbiri uygun değilse 400 döner. Telemetri 1.1 içinde `route_decision` ve başarılı seçimde `scores.small_sufficiency_score` yazılır.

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
