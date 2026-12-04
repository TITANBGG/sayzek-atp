# Y5 · Akışlı İsteklerde Upstream Süresinin Ayrı Ölçülmesi — Kısa Tasarım

- **Tarih:** `2026-12-05` · **Durum:** proje sahibince onaylandı (Seçenek A)
- **Kaynaklar:** `docs/reports/audit/faz0-gateway/06-performance.md` §Y5, `07-final.md` (Y5 kararı Faz 1 gecikme ölçümünden önce), `IDEAS.md` (`2026-12-03`), `docs/phases/faz-1.md` 1.7, `docs/phases/faz-3.md` 3.3

## Amaç ve Neden
Akışlı (SSE) saf geçiş isteklerinde `stage_ms.upstream`, `yield` aynı zamanlayıcı bloğunun içinde olduğu için istemcinin chunk'ı tüketme süresini de içeriyor; yavaş istemci upstream'i yavaş gösteriyor. 1.7 (T02) ve 3.3 gecikme raporları istemciden bağımsız bir upstream süresine ve TTFT'ye ihtiyaç duyuyor.

## Karar (Seçenek A)
- `StageTimings`'e iki isteğe bağlı alan eklenir; telemetri `schema_version` `1.0` → `1.1`. Eski satırlar (alanlar yok) okunmaya devam eder.
  - `upstream_wait`: yalnızca upstream'den bir sonraki chunk beklenirken geçen sürelerin toplamı (ilk chunk dahil), ms. İstemciye yazma ve gateway'in chunk işleme süresi dahil değildir.
  - `ttft`: isteğin gateway'e girişinden (`req_start`) upstream'den ilk **içerik taşıyan** chunk'ın (boş olmayan `delta.content`, `delta.reasoning_content` veya `delta.tool_calls`) gelişine kadar geçen süre, ms. Yalnız `role` taşıyan ilk chunk sayılmaz.
- `upstream` alanının anlamı değişmez (geriye dönük karşılaştırılabilirlik).
- Akışsız ve cascade (tamponlu, ADR-007) yollarında `upstream` zaten saf beklemedir; yeni alanlar bu yollarda `null` kalır. Gecikme raporları akışlı isteklerde `upstream_wait`/`ttft`'yi kullanır.

## Hedef Dışı
- Chunk başına `is_disconnected()` kontrolünün seyreltilmesi (Y5'in ikinci önerisi, `IDEAS.md`'de kalır).
- İstemci tarafı (ağ dahil) TTFT ölçümü; bu 3.3'ün yük aracına aittir.

## Yaklaşımlar
1. **Seçilen — yeni alanlar (A).** Ayrıntı yukarıda.
2. `upstream`'in anlamını değiştirmek (B): aynı ad farklı ölçüm, sessiz uyumsuzluk.
3. Kod değişmeden T02'de yalnız akışsız istek (C): 3.3'te TTFT yine gerekir.

## Benim Kararlarım
- Testte yavaş istemci, `httpx.ASGITransport` gövdeyi tamponladığı için doğrudan ASGI `send` içinde beklenerek taklit edilir.
