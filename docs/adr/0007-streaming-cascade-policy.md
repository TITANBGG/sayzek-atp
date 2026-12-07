# ADR-007: Streaming ile Cascade Arasındaki Politika

## Bağlam
Ağ geçidi OpenAI uyumlu SSE streaming sunmak zorundadır. Ancak cascade açıkken küçük/orta model katmanının yanıtı üretilirken güven skoru veya `tool_calls` şema geçerliliği henüz doğrulanmadan ilk token'ların istemciye akıtılması, düşük güvenli bir cevabın üst katmana yükseltilmesini imkânsız kılar.

## Karar
- **Cascade kapalıyken:** Upstream'den gelen SSE akışı doğrudan istemciye aktarılır; gerçek TTFT (ilk token süresi) ölçülür ve raporlanır.
- **Cascade açıkken:** İlk basamak yanıtı ağ geçidinde tamponlanır; tek geçişli güven sinyali (log-olasılık/entropi) ve `tools` içeren isteklerde deterministik şema doğrulaması tamamlandıktan (gerekirse en fazla 2 basamak yükseltme yapıldıktan) sonra kabul edilen nihai yanıt istemciye SSE olayları olarak akıtılır.
- **Raporlama kuralı:** Cascade açık modda TTFT yerine **toplam süre** raporlanır ve cascade kapalı modla arasındaki fark tezde ve raporlarda açıkça belirtilir.

## Alternatifler
- **İyimser akış + düzeltme eki:** İstemci tarafı OpenAI SDK'ları üretilen ilk token'ları geri alamaz.
- **Streaming'i tamamen devre dışı bırakma:** `stream=true` isteyen LangGraph ve OpenAI istemcileriyle uyumluluğu bozar.

## Sonuçlar
- **Güven sinyali kaynağı (`2026-12-03`):** EVREN'deki üç katman modeli de `logprobs` / `top_logprobs` döndürüyor (ADR-004 doğrulaması). Tek geçişli güven sinyali bu yüzden uygulanabilir. ADR-004 kabul edildiği için bu ADR Faz 1.5'te eşiklerle birlikte kabule getirilecek. **Uygulama durumu (`2026-12-04`):** Tamponlu cascade ve S4 rezervasyonu `main`'e birleşti (`src/sayzek/cascade/`, `gateway/app.py`; varsayılan `cascade.enabled: false`). Güven eşiği şimdilik kod varsayılanıdır (`0.70`); dev/val kalibrasyonu yapılmadı. Bu ADR'nin `Taslak` durumu bilinçli olarak korunuyor: kabul kararı proje sahibinindir (Faz 1.5 `Kalan`). İstemciye görünen davranış: `docs/compat-matrix.md` §Cascade.
- `openai` SDK streaming kontratı korunurken cascade bütünlüğü sağlanır.
- Gecikme tablolarında yükseltilen ve yükseltilmeyen istekler ile cascade açık/kapalı TTFT farkı ayrı raporlanır.
- **S4 eşzamanlı bütçe rezervasyonu:** Cascade istekleri uçuş öncesinde tüm erişilebilir zincirin en kötü durum maliyetini (`AuthAndQuotaGuard.reserve_budget`) rezerve eder; UTC gün devrinde önceki güne ait bayat rezervasyonlar günlük harcama sıfırlamasıyla birlikte temizlenir ve o sırada sürmekte olan istekler tamamlandığında gerçekleşen maliyeti yeni güne kapatır.
- **Saf geçiş S4 rezervasyonu ve tahsilat politikası (`2026-12-04`, AUD-SEC-02 / AUD-ENG-03, PR-B):** Cascade kapalı (saf geçiş, akışlı ve akışsız) istekler de upstream çağrısından önce en kötü durum maliyetini rezerve eder: `tahmini girdi tokenı (mesaj + tools JSON uzunluğu / 3) + çıktı tavanı`. Çıktı tavanı sırasıyla istemcinin `max_tokens` / `max_completion_tokens` değeri, yoksa katmanın `configs/models.yaml` içindeki `max_output_tokens` değeri (`small`/`medium` `256`, `large` `4096`; ADR-004 düşünme profili), o da yoksa `256` olur. Rezervasyon şu kurallarla kapatılır:
  - Upstream `usage` bildirdi → gerçek maliyet tahsil edilir.
  - Upstream hatası (ilk bayttan önce veya akış ortasında) → `0`.
  - İstemci `usage` gelmeden koptu → `0` (Faz 1.0'da kabul edilen G1/G2/G4 davranışı korunur).
  - Yanıt tamamlandı ama `usage` yok → rezervasyonun tamamı bütçeden düşülür. Telemetrideki maliyet ölçülen değer olarak kalır ve satır `error = "upstream_usage_missing"` ile etiketlenir; cascade için de aynı etiket ve tahsilat uygulanır.
- **Kalan risk:** Ağ geçidi istemci isteğine `max_tokens` enjekte etmez (saf geçiş ilkesi, ADR-001). Bu yüzden `max_tokens` vermeyen bir istemcide upstream katman tavanından uzun yanıt üretirse gerçek maliyet rezervasyonu aşabilir ve bütçe en fazla o farkla aşılabilir. Girdi tahmini (`len/3`) de tokenizer sayımı değildir. Bu aşım miktarı ölçülmedi: `TODO(ölçülecek)`.
- **Kalibrasyon protokolü (`2026-12-06`, Faz 1.5 — `src/sayzek/sim/calibration.py`):**
  - **10 noktalı güven eşiği ızgarası:** `select_cascade_threshold_on_dev` işlevi, kalibre edilmiş log-olasılık güven eşiğini sabit `τ ∈ {0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95}` ızgarası üzerinde tarar.
  - **Makro `B1` karşılaştırması:** Her `τ` adayı, `PREREG.md` §3 görev karışımı ağırlıklarıyla hesaplanan makro ortalama puan (`macro_mean_score`) üzerinden `B1_large` referansıyla karşılaştırılır; `macro_score(τ) ≥ macro_score(B1_large) − δ_max` (`δ_max = 3,0` puan) koşulunu sağlayan adaylar arasından toplam maliyeti en düşük olan seçilir (eşitlikte daha yüksek makro skor, ardından daha düşük `τ`; koşulu sağlayan aday yoksa `meets_margin = false` ile en yüksek skorlu eşik seçilir).
  - **`RouteBench`'te `dev = train` ayrımı ve Sert Kapı 7:** TR-RouteBench `50/10/40` (`train`/`val`/`test`) grup-ayrık bölünmesinde katman bazlı sıcaklık kalibrasyonu (`small` ve `medium` için ayrı `T`, `calibrate_non_large_temperatures`) ile 10 noktalı eşik taraması yalnızca `train` bölünmesi (`dev = train`) üzerinde yapılır; `val` bölünmesi (`evaluate_val_with_cost_model`) yalnız çevrimdışı maliyet/politika değerlendirmesi içindir; tüm kalibrasyon ve değerlendirme girişlerinde zorunlu `test_items` parametresiyle Sert Kapı 7 (kimlik/şablon/kaynak-grubu çakışma yasağı) kütüphane düzeyinde zorunlu tutulur.

## Durum
Kabul Edildi (`2026-12-06`; eşikler `dev` kalibrasyonundan ayrı belirlenir)

## Tarih
2026-12-02

## Bağlantılar
- [ADR-004](0004-model-server.md)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.5)
- [docs/compat-matrix.md](../compat-matrix.md)
