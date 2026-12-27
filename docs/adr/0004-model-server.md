# ADR-004: Model Sunucusu ve Hesaplama Ortamı (EVREN birincil; Kaggle profil/embedding)

## Bağlam
Model katmanları (küçük / orta / büyük) bir sunucu üzerinden servis edilmelidir. Tek geçişli cascade güven sinyali için token log-olasılıkları (`logprobs`) ve tekrarlanabilirlik için sabit model revizyonu gerekir (Sert Kapı 8).

İlk taslak, deneylerin yerel donanımda vLLM, geliştirmenin Ollama ile yapılmasını öneriyordu. **2026-12-02 tarihli proje sahibi kararıyla yerel donanım deney ve model koşuları için kullanılmayacaktır.** Erişilebilir hesaplama kaynakları:

- **EVREN** (SSB milli yapay zekâ platformu): açık ağırlıklı modellere tek bir API üzerinden erişim; proje için tüm API anahtarlarının toplamı **günlük 10 milyon token** kotası (her gün **TSİ 03:00** / `00:00 UTC` sıfırlanır; önbellekten okunan girdi tokenı kotaya **`%3`** ağırlıkla yansır).
- **Kaggle 2× NVIDIA T4 (16 GB × 2):** **EVREN büyük katmanının yedeği DEĞİLDİR** (`glm-5.3` 2× T4'e sığmaz; tek bir oracle koşusunda sağlayıcı/model karıştırmak Sert Kapı 8'i ihlal eder). Kaggle'ın tek rolü: **(1)** `4A` kapsamındaki GPU-saniye profilleme koşusu (ADR-005) ve **(2)** Faz `0.8` GPU embedding gecikme ölçümüdür (ADR-003).
- **Yerel makine:** Yalnızca GPU'suz işler: birim/özellik/kontrat/altın/güvenlik testleri (sahte sağlayıcı ile) ve `make reproduce` (L1).

## Karar
Kabul edilen yapı (`2026-12-03`; EVREN API ayrıntıları doğrulandı, kullanım izni `K8` ile netleşti):

1. **Birincil upstream: EVREN API.** Ağ geçidi yine yalnızca `127.0.0.1` üzerinde dinler; upstream uzak bir HTTPS uç noktasıdır. Upstream anahtarı yalnızca `SAYZEK_UPSTREAM_API_KEY` ortam değişkeninden okunur (`SecretStr`, repoya girmez); `SAYZEK_UPSTREAM_BASE_URL` EVREN uç noktasını gösterir.
2. **Kota davranışı:** Upstream 429 (hız limiti / günlük token kotası) istemciye `429 rate_limit_error` (`upstream_rate_limited`) olarak, upstream 401/403 ise ağ geçidi yapılandırma hatası olarak `502` (`upstream_auth_error`) döner.
3. **Kaggle 2× T4 rolü (`4A` profilleme ve `0.8` GPU embedding):** Kaggle **EVREN büyük katmanının (`glm-5.3`) yedeği değildir** (`glm-5.3` sığmaz ve tek oracle koşusunda farklı sağlayıcı karıştırılamaz — Sert Kapı 8). Yalnızca GPU-saniye profilleme koşusu (`4A` / ADR-005) ve GPU embedding gecikme ölçümü (`0.8` / ADR-003) için kullanılır; çıktılar (`JSONL`, manifest) değişmez depoya eklenir.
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
- [x] **Düşünme (reasoning) modu:** Modeller varsayılan olarak düşünme token'ı üretir. `chat_template_kwargs: {"enable_thinking": false}` dört modelde de düşünmeyi kapattı. Deneylerdeki katman başına ayar aşağıda §Katman eşlemesi'ndedir (`2A` / `K4`: `small`/`medium` kapalı, `large` açık). `reasoning_effort` her modelde desteklenmez (`gemma-4-31b` 400 döndürür).
- [x] **Revizyon sabitleme (pilot koşusunda ölçüldü):** EVREN aynı modeli birden çok kopyadan (replica) sunar; `system_fingerprint` istekten isteğe değişir (ör. `gemma-4-31b` için `vllm-0.28.0-tp2-5ac704fc` ve `vllm-0.28.0-1bc396dd`). Bu nedenle sürüm kimliği `<model>@<usage.evren.routed_model>` (ör. `gemma-4-31b@google/gemma-4-31b`) olarak sabitlenir; kopya imzası her çıktıyla birlikte depoya (`upstream_fingerprint`) yazılır ve dağılımı raporlanır. `routed_model` değişirse koşu durur ve yeni deney açılır (Sert Kapı 8). **Kısıt:** Kopyalar arası küçük sayısal farklar (ör. farklı tensor-parallel ayarı) kontrol edilemez; raporda belirtilir.
- [x] **Kota/kredi bilgisi:** Her yanıtta `usage.evren` (`credits_charged_cr`, `credits_remaining_cr`, `quota_weight`). Hafta içi 09:00–18:00 (Europe/Istanbul) fiyat çarpanı **×2**. Koşu saatinde kısıt yoktur (proje sahibi kararı, `2026-12-23`); raporlanan maliyet liste fiyatıyla hesaplanır.
- [x] **Kapasite ve yeniden deneme politikası (`2026-12-03` güncellendi):** `glm-5.3` ölçüm sırasında `503 model_capacity_exhausted` (`resets_at` alanıyla) döndürdü ve thinking açık Koşu 2'de (`185839`) `21` çağrı `503`/`429` nedeniyle düştü (`19` eksik öğe). Bunu yönetmek için toplayıcıya (`src/sayzek/sim/collect.py`, `gateway/`) şu politika eklenmiştir:
  - `429`/`503` (ve `502`/`504`) için üstel geri çekilme (`retry_base_delay_s = 2.0`, `retry_max_delay_s = 60.0`) + jitter (`retry_jitter_ratio = 0.25`); varsa sunucunun `resets_at` ve `Retry-After` ipuçlarına uyulur (`max(backoff, server_wait)`).
  - Çağrı başına `max_retries` (varsayılan `8`) ve toplam bekleme üst sınırı (`max_total_wait_s = 300.0`) deney YAML'ından okunur; `400` ve diğer 4xx hatalarda yeniden deneme yapılmaz (`0` deneme).
  - Her çağrının `retry_count`, `retry_wait_ms` ve yanıt `usage` alanındaki önbellekten okunan girdi tokenı (`cached_tokens_in`) telemetri satırına yazılır; yarım yanıt kesinlikle yazılmaz, değişmez depodaki kaydın üzerine yazılmaz ve `seed`/`repeat_idx` denemeler arasında değişmez.
  - **Kapasite devre kesicisi (`PREREG.md` §5 Kural 3):** Sunucunun bildirdiği bekleme (`resets_at`/`Retry-After`) `max_total_wait_s`'yi aşıyorsa ya da kayan `50` mantıksal çağrılık pencerede (`capacity_window_size = 50`) retry tükenmesiyle biten `503`/`429` oranı `%20`'yi aşarsa **tüm koşu** durdurulur (`stopped_for_capacity = true`, `next_resume_at = resets_at` veya `şimdi + retry_max_delay_s`). Yeni çağrı başlatılmaz, uçuştaki çağrılar normal tamamlanır; yeniden başlatıldığında değişmez depodan kaldığı yerden devam edilir.
  - **Kota koruması, ölçekli tavan ve devam etme:** Koşu tavanı YAML'daki `per_item_token_cap × koşudaki öğe sayısı N` olarak hesaplanır (ayrıca sabit `per_run_token_cap` verilirse ikisinden küçüğü geçerlidir; thinking profili `1.776`, kapalı profil `1.221`). Koşunun kendi tüketimi `run_used ≥ koşu tavanı` olduğunda veya kalan günlük EVREN kotası uçuş içi güvenlik rezervinin (`concurrency × (max_tokens + ortalama girdi tokenı) × 1,2`) altına düştüğünde yeni çağrı başlatılmadan durulur (`stopped_for_quota = true`); **TSİ 03:00** sıfırlamasından sonra aynı depo ve `evren-quota.json` durum dosyası üzerinden tamamlanmış öğeler atlanarak devam edilir. Koşudan önce EVREN panelinden o gün kullanılan toplam token değerini okuyup `sayzek eval collect <config> --quota-used-today <token>` ile girmek gerekir (`max(CLI, yerel durum)` uygulanır).
  - **Oracle sonuçlarına etki:** Geçici `503`/`429` yoğunlaşmalarında eksik öğe oranı azalır; devre kesici veya kalıcı hata durumunda eksik öğeler başka sağlayıcıdan doldurulmaz (Sert Kapı 8), `collect_result.json` içinde başarısız/atlanan olarak açıkça raporlanır.
- [x] **Günlük 10M token kotasının sıfırlanma saati ve ağırlık (`2026-12-03` EVREN paneli):** `10M token/gün`, tüm API anahtarlarının toplamıdır ve her gün **TSİ 03:00**'te (`00:00 UTC`) sıfırlanır. Önbellekten okunan girdi tokenı (`cached_tokens_in`) kotaya **`%3`** ağırlıkla yansır.
- [x] **Kullanım koşulları (yayın izni):** Tam kullanım izni; çıktı ve benchmark yayını serbest (`K8`, `2026-12-03`; `docs/scope.md` §3).
- [x] **Model katalogu (`2026-12-03`, `GET /v1/models`):** 15 model. Sohbet: `gemma-4-31b`, `qwen3.8-flash-next`, `deepseek-v4.1-flash`, `glm-5.3`, `laya`, `clef`, `qwen3-vl-30b`, `auto`. Embedding/yardımcı: `qwen3-embedding-8b`, `qwen3-reranker-8b`, `qwen3-guard-4b`, `qwen3-asr-1.7b`, `voxcpm2`, `dots-ocr`, `deepseek-ocr-2`. Deneylerde yalnızca `configs/models.yaml`'daki üç katman kullanılır; `auto` yönlendirici modeli hiçbir deneyde kullanılmaz (sağlayıcı tarafında gizli yönlendirme, Sert Kapı 8).

### Katman eşlemesi ve düşünme ayarı (Proje sahibi onaylı `2A` [2026-12-02] ve `K4` [2026-12-03])
- **Katmanlar:** `small` = `gemma-4-31b`, `medium` = `qwen3.8-flash-next`, `large` = `glm-5.3` (büyük/küçük çıktı fiyatı oranı ≈ 13×). EVREN'de 3B/8B sınıfı küçük model yoktur; "küçük" katman burada "en ucuz" anlamındadır ve bu sapma raporda açıkça belirtilir.
- **Düşünme modu:** `small` ve `medium` katmanlarında `enable_thinking: false` (`max_tokens: 256`), `large` katmanında `enable_thinking: true` (`max_tokens: 4096`) sabitlenir (`PREREG.md` §2). Pilot bulgularında `gemma-4-31b` soruların %93+'ünü çözdüğünden `TR-RouteBench v1` üretiminde katman ayrımını büyütecek daha yüksek zorluklu sorular eklenecektir. Düşünme modunun yalnız `large` katmanda açık olması B1 çıktı tokenını (~37×) ve gecikmesini (`P95 = 140.283 ms`) yükselttiği için RQ1 raporlamasında ikincil B1 (düşünme kapalı) duyarlılık karşılaştırması ve yukarıdaki `503`/`429` kayıp takibi birlikte tutulur.

### Katalog değişikliği (`2026-12-28`)
EVREN `gemma-4-31b` ve `glm-5.3` modellerini katalogdan çıkardı (kayıtlarımızda son görülme `2026-12-25`). Eski adlara gelen istek hata vermiyor, başka modele gidiyor: `gemma-4-31b` → `google/gemma-4-26b-moe`, `glm-5.3` → `deepseek/deepseek-v4.1-flash`. Bunu `usage.evren.routed_model` alanı gösterdi ve ajan pilotunun revizyon denetimi koşuyu durdurdu. **Ağ geçidinin kendisi bu alanı denetlemiyor**, yani eski kayıtla çalıştırılırsa yanlış modeli sessizce sunar.

Yeni katmanlar `configs/models-2026-12-28.yaml` dosyasında: `small` = `gemma-4-26b-moe`, `medium` = aynı model düşünerek, `large` = `deepseek-v4.1-flash` düşünerek. Yazı üreten başka aday yalnızca `qwen3.8-flash-next` idi (`clef` ve `laya` metin üretmiyor). Gerekçe ve bilinen sorunlar: `PREREG.md` §8, 12. not.

### Revizyon sabitleme kuralı (`2026-12-03`, Faz 0.3)
- **Beklenen revizyonlar `configs/models.yaml`'da yazılı.** Bu değerler 2 Aralık pilot koşularının hepsinde gözlendi:
  - `small`: `gemma-4-31b@google/gemma-4-31b`
  - `medium`: `qwen3.8-flash-next@qwen/qwen3.8-flash-next`
  - `large`: `glm-5.3@zai/glm-5.3-fp8`
- **Koşu başlamadan:** Toplayıcı (`src/sayzek/sim/collect.py`) her katman için tek bir deneme çağrısı yapar. Dönen `<model>@<routed_model>` kayıttakiyle tutmazsa hiçbir iş çağrısı başlatılmaz (`RevisionDriftError`).
- **Koşu sırasında:** Revizyon değişirse koşu durur. Her iki durumda da yeni deney açılır (Sert Kapı 8). Testler: `tests/unit/test_collect.py`.
- **Kopya imzaları:** `system_fingerprint` değerleri sabitlenmez; her çıktıyla birlikte depoya yazılır ve dağılımları raporlanır.
- **Model değişikliği:** Katman modeli değiştirilirse (ör. `TR-RouteBench` zorluk dağılımı nedeniyle, `docs/OPEN_QUESTIONS.md`) bu, yeni revizyon ve yeni deney demektir. Eski çıktıların üzerine yazılmaz.

## Alternatifler
- **Yerel vLLM / Ollama (ilk taslak):** Proje sahibi yerel donanımın deneylerde kullanılmasını istemiyor.
- **Yalnızca Kaggle:** Ücretsiz ve revizyon kontrolü tam, ancak 2× T4 (32 GB) ile büyük katman 14B 4-bit'le sınırlı; oturum süreleri ve kotalar uzun koşuları böler.
- **Ticari bulut API'leri:** Veri yurt dışına çıkar ve maliyet doğurur; EVREN veri egemenliği açısından tercih edilir.

## Sonuçlar
- **Maliyet raporlaması (ADR-005):** EVREN API üzerinden yalnızca token bazlı (`$/1M` veya kredi) maliyet ölçülebilir; **GPU-saniye ölçülemez**. `PREREG.md` RQ1 hedefi GPU-saniye görünümünü de istediğinden bu görünüm, proje sahibi kararı `4A` (`2026-12-02`) ile Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme koşusuyla ölçülür; birincil RQ1 maliyet görünümü EVREN'de `$/1M` token / `CR`'dir (`PREREG.md` §1, ADR-005, `docs/OPEN_QUESTIONS.md`).
- **Gecikme:** Paylaşımlı uzak altyapıda gecikme ağ ve yük gürültüsü içerir; gecikme raporları tekrarlı koşu ve aralıklarla verilir, mutlak donanım iddiası yapılmaz.
- **Bütçe:** Günlük 10M token sınırı PREREG durdurma kuralına ve oracle çağrı planına girdi olur. Faz 0.15'teki ilk tahmin `~9.900` çağrıydı; güncel plan `K3` planlama boyutuyla `2.930 × 3 katman × 3 tekrar = 26.370` çağrıdır ve nihai sayı `ICC_val` ölçümünden sonra sabitlenir (`PREREG.md` §4b).
- **Tekrarlanabilirlik:** Koşu manifesti upstream sağlayıcıyı (`evren` / `kaggle-vllm`), model adını ve bilinen revizyonu kaydeder; revizyon değişirse yeni deney açılır (Sert Kapı 8).

## Durum
Kabul Edildi — **Sert Kapı 1 açıldı:** Faz 1 cascade kodu yazılabilir.

## Tarih
2026-12-02 (ilk taslak); 2026-12-02 (EVREN birincil olarak revize edildi); 2026-12-03 (kabul: K8 + revizyon sabitleme)

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.3, 0.8)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.5)
- [ADR-005](0005-token-cost-and-gpu-seconds.md)
- [ADR-007](0007-streaming-cascade-policy.md)
