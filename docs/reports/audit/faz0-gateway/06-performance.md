# Faz 0 Gateway ve Veri Hattı Denetimi — Aşama 6: Sahte Upstream ile Performans

- **Tarih:** 2026-12-03
- **Branch:** `audit/faz0-gateway` (`PR #1`)
- **Kapsam:** Yalnız Faz 1 Görev 1.0 Aşama 6. Gateway'in (`src/sayzek/gateway/app.py`, `src/sayzek/telemetry/writer.py`) sıfır gecikmeli sahte upstream karşısındaki ek yükü, eşzamanlılık davranışı ve yük altında telemetri ile bütçe muhasebesinin doğruluğu (`Y1`–`Y6`).
- **Ortak kural:** P1 bulgu (`Y3`) ve telemetri yazım bulgusu (`Y4`) için önce başarısız test commit'i, ardından düzeltme commit'i atıldı. Testler olaya dayalıdır ve duvar saati eşiği iddia etmez; gecikme sayıları yalnızca ölçüm betiğinden gelir. Hiçbir ADR kararı değiştirilmedi.

## 1. Kontrol Paketi (`K`) Özeti

| Kontrol | Başlangıç (`5a91a9e`) | Son durum (`7ff67d8`) |
| :--- | :--- | :--- |
| `uv run ruff check src tests scripts` | PASS | PASS |
| `uv run ruff format --check src tests scripts` | PASS (`76` dosya) | PASS (`79` dosya) |
| `uv run mypy src/sayzek` | PASS (`29` dosya) | PASS (`29` dosya) |
| `uv run mypy --strict --explicit-package-bases scripts` | PASS (`10` dosya) | PASS (`11` dosya) |
| `uv run pytest -m "not contract and not pilot" -q` | PASS (`237 passed, 9 deselected`) | PASS (`243 passed, 9 deselected`) |
| `uv run pytest tests/contract -q` | PASS (`6 passed`) | PASS (`6 passed`) |

## 2. Y1–Y6 Özet Tablosu

| Kimlik | Konu | Hüküm | Önem | Kanıt | Test commit | Düzeltme commit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Y1** | Gateway'in kendi ek yükü (akışlı/akışsız, eşzamanlılık 1 ve 32) | `ölçüldü` | — | `scripts/bench_gateway.py`, §3 | `7ff67d8` | — |
| **Y2** | Eşzamanlı isteklerin upstream'e paralel ulaşması (sıraya girmeme) | `doğrulandı` | — | `test_y2_concurrent_requests_reach_upstream_in_parallel` | `a6c198f` | — |
| **Y3** | Chunk'lara bölünmüş SSE `usage` olayının faturalandırılması | `bulgu` (kapatıldı) | **P1** | `test_y3_split_sse_usage_event_is_counted_for_cost_and_budget` | `31ce1b4` | `b81e296` |
| **Y4** | Telemetri JSONL yazımında karşılıklı dışlama (`write_sync` ↔ `write`) | `bulgu` (kapatıldı) | **P2** | `test_y4_sync_and_async_telemetry_writes_are_mutually_exclusive` | `a6c198f` | `0625144` |
| **Y5** | Akışta `stage_ms.upstream` anlamı ve chunk başına maliyet | `bulgu` (açık, raporlandı) | **P2** | Kod okuma + profil, §4 | — | — |
| **Y6** | Upstream bağlantı havuzu sınırı (`httpx` varsayılanları) | `gözlem` (açık, raporlandı) | **P3** | Kod okuma, §4 | — | — |

Testlerin tamamı `tests/unit/test_gateway_performance.py` ve `tests/unit/test_bench_gateway.py` içindedir.

Birleştirme sonrası canlı EVREN duman testinden çıkan **Y7** (akış öncesi upstream hatasının `200` dönmesi) ve **Y8** (`usage`'sız akışın sessizce ücretsiz kalması) bulguları, ikisi de P2 ve kapatıldı, [07-final.md](07-final.md) §7'de; testleri `tests/unit/test_gateway_stream_followups.py` içindedir.

## 3. Y1 — Ek Yük Ölçümü

**Yöntem.** Gateway süreç içinde `httpx.ASGITransport` arkasında, upstream ise anında yanıt veren `httpx.MockTransport` olarak çalıştı. Her senaryo 20 ısınma ve 500 ölçüm isteğinden oluşur; senaryolar 3 bağımsız koşuda tekrarlandı (tek koşulu rapor yasağı, AGENTS.md). Tablodaki değerler 3 koşunun **min–max aralığıdır** (ms). "Ek yük", telemetrideki `stage_ms.total − stage_ms.upstream` değeridir. Çıktılar `runs/bench-gateway/run{1,2,3}/gateway_overhead.{json,md}` altındadır (git dışı).

Komut: `uv run python scripts/bench_gateway.py --warmup 20 --repeats 500 --out-dir runs/bench-gateway/runN`

| Senaryo | Eşz. | İstemci P50 | İstemci P95 | Ek yük P50 | Ek yük P95 | Ek yük P99 | İstek/sn |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `nonstream_c1` | 1 | 1,29–1,93 | 1,47–3,10 | 0,05–0,08 | 0,07–0,16 | 0,09–0,20 | 463–745 |
| `stream_1chunk_c1` | 1 | 1,33–1,90 | 1,48–4,10 | 0,10–0,14 | 0,12–0,34 | 0,14–0,52 | 428–715 |
| `stream_50chunk_c1` | 1 | 4,52–5,39 | 9,82–12,66 | 0,14–0,19 | 0,38–0,42 | 0,51–0,53 | 166–181 |
| `stream_500chunk_c1` | 1 | 34,07–35,74 | 56,07–60,52 | 0,20–0,22 | 0,43–0,48 | 0,55–0,58 | 26–27 |
| `nonstream_c32` | 32 | 33,04–35,91 | 45,73–67,05 | 0,05–0,05 | 0,09–0,13 | 0,13–0,17 | 515–587 |
| `stream_50chunk_c32` | 32 | 157,32–185,59 | 212,94–269,17 | 18,61–20,55 | 32,34–34,96 | 38,73–54,13 | 160–185 |

**Ortam:** Windows 11 Pro `10.0.26300`, Intel64 Family 6 Model 141, Python `3.12.10`, httpx `0.29.0`.

**Yorum.**
- Tek istekte gateway'in kendi işi P95'te **≤ 0,5 ms**. Bu, ADR-003'teki Faz 2 önbellek yolu ek yük bütçesinin (`730 ms`) %0,1'inden azdır. Geçiş (passthrough) katmanı bütçeyi anlamlı biçimde tüketmiyor.
- 32 eşzamanlı akışta ek yük P95 `~33 ms`'ye çıkıyor. Bu süre, akış üreteci başlamadan önce tek event loop'ta beklenen süredir. Bu düzenekte istemci, gateway ve sahte upstream **aynı loop'u ve aynı CPU'yu** paylaştığından, c32 istemci gecikmeleri canlı gateway için üst sınırdır, gerçek değer değildir.
- `nonstream_c32` satırında istemci P50 `~33 ms`, telemetri ek yükü ise `0,05 ms`. Fark, telemetri zamanlayıcısının (`req_start`) handler girişinde başlamasından kaynaklanır; yönlendirme ve gövde okuma öncesi kuyruk süresi telemetride görünmez. Telemetri ek yükü bu nedenle **alt sınırdır**.
- Bu sayılar gerçek TCP soketini ve uvicorn HTTP ayrıştırmasını içermez.

## 4. Bulgu ve Doğrulama Ayrıntıları

### Y3 — Bölünmüş SSE `usage` Olayı Faturalandırılmıyordu (`P1`, Kapatıldı)
- **Kanıt (`31ce1b4`):** Upstream, son `usage` olayını iki TCP chunk'ına bölerek gönderdiğinde telemetri `tokens_in=0`, `tokens_out=0`, `cost.usd=0.0` yazdı. Günlük bütçeden hiçbir şey düşülmediği için, bütçeyi aşması gereken ikinci istek `429` yerine kabul edildi.
- **Kök neden:** `_extract_sse_usage` her ham chunk'ı ayrı ayrı çözüp JSON ayrıştırıyordu. `[DONE]` takibi satır sınırına göre birleştirilmiş metin üzerinde yapılıyordu (G5), ama `usage` okuması yapılmıyordu. Chunk sınırları ağ tarafından keyfi belirlendiğinden gerçek upstream'de (EVREN) bu durum her istekte olabilir; sonuç bütçe atlatma ve ADR-005 maliyet raporlarında eksik sayımdır.
- **Düzeltme (`b81e296`):** `usage` artık `[DONE]` ile aynı, satır sınırına göre birleştirilmiş tam satırlardan okunuyor. Sonlandırıcısız son satır da ayrıştırılıyor. Çok baytlı UTF-8 karakterlerinin chunk sınırında kaybolmaması için ham `decode(errors="ignore")` yerine artımlı (incremental) UTF-8 çözücü kullanılıyor.

### Y4 — Telemetri Yazımında Karşılıklı Dışlama Yoktu (`P2`, Kapatıldı)
- **Kanıt (`a6c198f`):** `write()` kaydı `asyncio.Lock` altında bir iş parçacığında (`asyncio.to_thread`) ekliyor. Akış yolu ve kopma yolları ise `write_sync`'i event loop iş parçacığında, bu kilit olmadan çağırıyor. Test, iki eklemenin aynı anda dosyada açık olduğunu gösterdi (`peak == 2`).
- **Risk:** Windows CRT'de `O_APPEND` "sona git + yaz" biçiminde atomik olmayan iki adımdır; iki ekleme aynı konuma yazılıp bir telemetri satırını ezebilir. Satır kaybı `make reproduce` tablolarını sessizce saptırır. Pencere dar olduğu için önem P2 verildi; düzeltme tek satır olduğundan (S8 örneğinde olduğu gibi) kapatıldı.
- **Düzeltme (`0625144`):** `JsonlTelemetryWriter` içine her iki çağıranı da kapsayan bir `threading.Lock` (`_file_lock`) eklendi. Aşama 2'deki S8 testinin, eski açığı kayda geçiren yapısal satırı (`"_lock" not in write_sync`) yeni kilidi doğrulayacak şekilde güncellendi.

### Y2 — Eşzamanlı İstekler Paralel İşleniyor (Doğrulandı)
- 16 eşzamanlı istek (yarısı akışlı) upstream'e **aynı anda** ulaştı (`peak == 16`). Sahte upstream yalnızca isteklerin tamamı içerideyken serbest bıraktığı için, sıraya giren bir gateway testi kilitlerdi. 16 telemetri satırı da benzersiz `request_id` ve `error=None` ile yazıldı.

### Y5 — Akışta `stage_ms.upstream` Anlamı ve Chunk Başına Maliyet (`P2`, Açık)
- **Ölçüm anlamı:** `_handle_streaming_completion` içinde `yield chunk` satırı `with timer.stage("upstream")` bloğunun içindedir. Bu yüzden akışlı isteklerde `stage_ms.upstream`, upstream'i beklemenin yanında istemcinin chunk'ı tüketme süresini ve loop'taki bekleme süresini de içerir. Akışlı isteklerde "upstream" süresi gerçek upstream gecikmesinden büyük, `total − upstream` ise gateway maliyetinden küçük çıkar. Faz 1'de katman/yönlendirme gecikmesi bu alandan raporlanırsa yavaş istemciler upstream'i yavaş gösterir.
- **Profil (`stream_500chunk_c1`, 100 istek, `cProfile`):** Akış üretecinin toplam (kümülatif) süresinin yaklaşık %70'i chunk başına çağrılan `request.is_disconnected()` içinde geçiyor (`3,6 s / 5,1 s`; anyio `CancelScope` iptali ve görev `repr` üretimi). Uvicorn `0.55` ASGI `spec_version` olarak `2.3` bildirdiği için Starlette `StreamingResponse` kopmayı zaten ayrı bir `listen_for_disconnect` göreviyle dinleyip üreteci iptal ediyor; dolayısıyla chunk başına kontrol yalnızca yedek bir kontroldür.
- **Neden açık bırakıldı:** Ölçülen yükte (500 chunk'lık akışta gateway işi P95 `< 0,5 ms`) ve EVREN'in günlük 10M token kotasında (ortalama `~116` token/sn) bu maliyet darboğaz değildir. Yedek kontrolü kaldırmak ise G3'te doğrulanan bir kopma yolunu değiştirir. Öneriler `IDEAS.md`'ye yazıldı.

### Y6 — Upstream Bağlantı Havuzu Sınırı (`P3`, Açık)
- `UpstreamClient`, `httpx.AsyncClient`'ı varsayılan `Limits` değerleriyle (en fazla `100` bağlantı) ve tek bir `httpx.Timeout(timeout_s)` ile kuruyor. 100'ü aşan eşzamanlı upstream isteği havuzda en fazla `timeout_s` (varsayılan `60 s`) bekler; süre aşılırsa oluşan `PoolTimeout` bir `TimeoutException` olduğundan istemciye `504 upstream_timeout` ("upstream zaman aşımı") olarak döner. Oysa gecikme upstream'den değil gateway'in kendi havuzundan kaynaklanır.
- Tek kullanıcılı araştırma prototipinde ve EVREN'in bilinmeyen eşzamanlılık sınırı altında bu durum beklenmez. `MockTransport` havuzu atladığı için davranış testle **doğrulanmadı**; yalnızca kod okumasına dayanır.

## 5. Açık P0/P1 Listesi

- `yok` (`Y3` test + düzeltme commit'leriyle kapatıldı).

## 6. Sonraki Aşamalara Devredilen Maddeler

1. `Y5`: Akışlı isteklerde upstream bekleme süresi ile istemciye yazma süresinin ayrı ölçülmesi (ör. `ttft` + `upstream_wait`). Faz 1 gecikme raporlarından önce karar verilmeli (`IDEAS.md`).
2. `Y5`: Chunk başına `is_disconnected()` yedek kontrolünün kaldırılması ya da seyreltilmesi (`IDEAS.md`).
3. `Y6`: Havuz sınırı ve havuz zaman aşımının ayrı yapılandırılması; `PoolTimeout`'un ayrı bir hata koduyla raporlanması.
4. Canlı uvicorn + gerçek soket üzerinde ek yük ölçümü (bu aşamada süreç içi ASGI ile ölçüldü).

## 7. Aşama 6 Kararı

**PASS.** Gateway'in geçiş ek yükü tek istekte P95 `≤ 0,5 ms` ölçüldü (3 koşu). `Y3` (`P1`, bütçe/maliyet eksik sayımı) ve `Y4` (`P2`, telemetri satır kaybı riski) test-öncelikli kapatıldı, `Y2` doğrulandı. Açık P0/P1 bulgu yok; `Y5` (P2) ve `Y6` (P3) gerekçeleriyle kayıtlı.
