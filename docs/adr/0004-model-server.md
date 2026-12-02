# ADR-004: Model Sunucusu ve Hesaplama Ortamı (EVREN birincil, Kaggle yedek)

## Bağlam
Model katmanları (küçük / orta / büyük) bir sunucu üzerinden servis edilmelidir. Tek geçişli cascade güven sinyali için token log-olasılıkları (`logprobs`) ve tekrarlanabilirlik için sabit model revizyonu gerekir (Sert Kapı 8).

İlk taslak, deneylerin yerel donanımda vLLM, geliştirmenin Ollama ile yapılmasını öneriyordu. **2026-12-02 tarihli proje sahibi kararıyla yerel donanım deney ve model koşuları için kullanılmayacaktır.** Erişilebilir hesaplama kaynakları:

- **EVREN** (SSB milli yapay zekâ platformu): açık ağırlıklı modellere tek bir API üzerinden erişim; proje için **günlük 10 milyon token'a kadar** kullanım hakkı. Gerekirse platformdaki GPU kaynakları (yüksek GPU/RAM gerektiren iş) ayrıca kullanılabilir.
- **Kaggle:** 2× NVIDIA T4 (16 GB) notebook ortamı; EVREN yetmezse yedek.
- **Yerel makine:** Yalnızca GPU'suz işler: birim/özellik/kontrat/altın/güvenlik testleri (sahte sağlayıcı ile) ve `make reproduce` (L1).

## Karar
Önerilen yapı (EVREN API ayrıntıları doğrulanınca `Kabul Edildi` olacak):

1. **Birincil upstream: EVREN API.** Ağ geçidi yine yalnızca `127.0.0.1` üzerinde dinler; upstream uzak bir HTTPS uç noktasıdır. Upstream anahtarı yalnızca `SAYZEK_UPSTREAM_API_KEY` ortam değişkeninden okunur (`SecretStr`, repoya girmez); `SAYZEK_UPSTREAM_BASE_URL` EVREN uç noktasını gösterir.
2. **Kota davranışı:** Upstream 429 (hız limiti / günlük token kotası) istemciye `429 rate_limit_error` (`upstream_rate_limited`) olarak, upstream 401/403 ise ağ geçidi yapılandırma hatası olarak `502` (`upstream_auth_error`) döner.
3. **Yedek: Kaggle 2× T4 üzerinde vLLM.** EVREN'de `logprobs` veya revizyon sabitleme yoksa, kota yetmezse ya da GPU-saniye ölçümü gerekiyorsa kullanılır. Sunucu notebook içinde `localhost` üzerinde çalışır; çıktılar (JSONL, manifest, Parquet) indirilip değişmez depoya eklenir.
4. **Yerel Ollama profili** isteğe bağlı duman testi olarak kalır; deney sonuçları için kullanılmaz.

**Sert Kapı 1:** Bu ADR `Kabul Edildi` durumuna geçmeden Faz 1'deki **cascade** kodu yazılmaz.

## EVREN doğrulama ölçümü (2026-12-02)
Taban URL: `https://evren-llmapi.ssyz.org.tr/v1` (anahtarsız istek OpenAI biçiminde `401 authentication_error` döndü). Ölçüm tek seferlik, birkaç kısa istekle yapıldı (toplam ~0,003 CR); gecikmeler tek ölçümdür ve yalnızca gösterge niteliğindedir.

| Model (`id`) | Kaynak model | Fiyat CR/1M (girdi / çıktı) | `logprobs` | `tools` | SSE + `usage` | Gecikme (akışsız, tek ölçüm) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `gemma-4-31b` | google/gemma-4-31b | 0,378 / 1,285 | Var | Var | Var | 0,9 sn |
| `qwen3.8-flash-next` | qwen/qwen3.8-flash-next | 0,567 / 1,776 | Var | Var | Var | 1,0 sn |
| `deepseek-v4.1-flash` | deepseek/deepseek-v4.1-flash | 0,567 / 2,268 | Var | Var | Var | 34,6 sn (kuyruk) |
| `glm-5.3` | zai/glm-5.3-fp8 | 5,293 / 16,635 | Var | Ölçülemedi (503) | Ölçülemedi (503) | 85,5 sn; ardından `503 model_capacity_exhausted` |

- [x] **OpenAI uyumluluğu:** `/v1/models`, `/v1/chat/completions`, SSE, `stream_options.include_usage`, `tools` → `tool_calls` doğrulandı. Arka uç vLLM (`system_fingerprint`, ör. `vllm-0.28.0-tp2-…`).
- [x] **`logprobs` / `top_logprobs`:** Dört sohbet modelinde de dönüyor → ADR-007 tek geçişli güven sinyali mümkün.
- [x] **Düşünme (reasoning) modu:** Modeller varsayılan olarak düşünme token'ı üretir. `chat_template_kwargs: {"enable_thinking": false}` dört modelde de düşünmeyi kapattı; deneylerde bu ayar sabitlenir. `reasoning_effort` her modelde desteklenmez (`gemma-4-31b` 400 döndürür).
- [x] **Revizyon sabitleme (pilot koşusunda ölçüldü):** EVREN aynı modeli birden çok kopyadan (replica) sunar; `system_fingerprint` istekten isteğe değişir (ör. `gemma-4-31b` için `vllm-0.28.0-tp2-5ac704fc` ve `vllm-0.28.0-1bc396dd`). Bu nedenle sürüm kimliği `<model>@<usage.evren.routed_model>` (ör. `gemma-4-31b@google/gemma-4-31b`) olarak sabitlenir; kopya imzası her çıktıyla birlikte depoya (`upstream_fingerprint`) yazılır ve dağılımı raporlanır. `routed_model` değişirse koşu durur ve yeni deney açılır (Sert Kapı 8). **Kısıt:** Kopyalar arası küçük sayısal farklar (ör. farklı tensor-parallel ayarı) kontrol edilemez; raporda belirtilir.
- [x] **Kota/kredi bilgisi:** Her yanıtta `usage.evren` (`credits_charged_cr`, `credits_remaining_cr`, `quota_weight`). Hafta içi 09:00–18:00 (Europe/Istanbul) fiyat çarpanı **×2**; büyük koşular bu saatlerin dışında planlanır.
- [ ] **Kapasite:** `glm-5.3` ölçüm sırasında `503 model_capacity_exhausted` (`resets_at` alanıyla) döndürdü; thinking açık Koşu 2'de (`185839`) de `21` çağrı `503`/`429` nedeniyle düştü (`19` eksik öğe). Büyük katman için yeniden deneme/geri çekilme politikası ve alternatif büyük katman gerekir.
- [ ] **Günlük 10M token kotasının sıfırlanma saati:** `TODO(ölçülecek)`.
- [ ] **Kullanım koşulları (yayın izni):** `TODO(ölçülecek)` (`docs/scope.md` §3).

### Katman eşlemesi ve düşünme ayarı (Proje sahibi onaylı `2A` [2026-12-02] ve `K4` [2026-12-03])
- **Katmanlar:** `small` = `gemma-4-31b`, `medium` = `qwen3.8-flash-next`, `large` = `glm-5.3` (büyük/küçük çıktı fiyatı oranı ≈ 13×). EVREN'de 3B/8B sınıfı küçük model yoktur; "küçük" katman burada "en ucuz" anlamındadır ve bu sapma raporda açıkça belirtilir.
- **Düşünme modu:** `small` ve `medium` katmanlarında `enable_thinking: false` (`max_tokens: 256`), `large` katmanında `enable_thinking: true` (`max_tokens: 4096`) sabitlenir (`PREREG.md` §2). Pilot bulgularında `gemma-4-31b` soruların %93+'ünü çözdüğünden `TR-RouteBench v1` üretiminde katman ayrımını büyütecek daha yüksek zorluklu sorular eklenecektir. Düşünme modunun yalnız `large` katmanda açık olması B1 çıktı tokenını (~37×) ve gecikmesini (`P95 = 140.283 ms`) yükselttiği için RQ1 raporlamasında ikincil B1 (düşünme kapalı) duyarlılık karşılaştırması ve yukarıdaki `503`/`429` kayıp takibi birlikte tutulur.
- *(Not: ADR-004 durumu `glm-5.3` `503` yedek/geri çekilme politikası, kota sıfırlama saati ve kullanım koşulları netleşene kadar `Önerilen` kalır.)*

## Alternatifler
- **Yerel vLLM / Ollama (ilk taslak):** Proje sahibi yerel donanımın deneylerde kullanılmasını istemiyor.
- **Yalnızca Kaggle:** Ücretsiz ve revizyon kontrolü tam, ancak 2× T4 (32 GB) ile büyük katman 14B 4-bit'le sınırlı; oturum süreleri ve kotalar uzun koşuları böler.
- **Ticari bulut API'leri:** Veri yurt dışına çıkar ve maliyet doğurur; EVREN veri egemenliği açısından tercih edilir.

## Sonuçlar
- **Maliyet raporlaması (ADR-005):** EVREN API üzerinden yalnızca token bazlı (`$/1M` veya kredi) maliyet ölçülebilir; **GPU-saniye ölçülemez**. `PREREG.md` RQ1 hedefi GPU-saniye görünümünü de istediğinden bu görünümün nasıl elde edileceği (Kaggle'da vLLM ile ayrı ölçüm veya PREREG kuralına uygun güncelleme) `docs/OPEN_QUESTIONS.md` altında açık soru olarak bekler.
- **Gecikme:** Paylaşımlı uzak altyapıda gecikme ağ ve yük gürültüsü içerir; gecikme raporları tekrarlı koşu ve aralıklarla verilir, mutlak donanım iddiası yapılmaz.
- **Bütçe:** Günlük 10M token sınırı PREREG durdurma kuralına ve ~9.900 oracle çağrısı planına girdi olur (Faz 0.15).
- **Tekrarlanabilirlik:** Koşu manifesti upstream sağlayıcıyı (`evren` / `kaggle-vllm`), model adını ve bilinen revizyonu kaydeder; revizyon değişirse yeni deney açılır (Sert Kapı 8).

## Durum
Önerilen

## Tarih
2026-12-02 (ilk taslak); 2026-12-02 (EVREN birincil olarak revize edildi)

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.3, 0.8)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.5)
- [ADR-005](0005-token-cost-and-gpu-seconds.md)
- [ADR-007](0007-streaming-cascade-policy.md)
