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
- **Güven sinyali kaynağı (`2026-12-03`):** EVREN'deki üç katman modeli de `logprobs` / `top_logprobs` döndürüyor (ADR-004 doğrulaması). Tek geçişli güven sinyali bu yüzden uygulanabilir. ADR-004 kabul edildiği için bu ADR Faz 1.5'te eşiklerle birlikte kabule getirilecek.
- `openai` SDK streaming kontratı korunurken cascade bütünlüğü sağlanır.
- Gecikme tablolarında yükseltilen ve yükseltilmeyen istekler ile cascade açık/kapalı TTFT farkı ayrı raporlanır.
- **S4 eşzamanlı bütçe rezervasyonu:** Cascade istekleri uçuş öncesinde tüm erişilebilir zincirin en kötü durum maliyetini (`AuthAndQuotaGuard.reserve_budget`) rezerve eder; UTC gün devrinde önceki güne ait bayat rezervasyonlar günlük harcama sıfırlamasıyla birlikte temizlenir ve o sırada sürmekte olan istekler tamamlandığında gerçekleşen maliyeti yeni güne kapatır.

## Durum
Taslak

## Tarih
2026-12-02

## Bağlantılar
- [ADR-004](0004-model-server.md)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.5)
- [docs/compat-matrix.md](../compat-matrix.md)
