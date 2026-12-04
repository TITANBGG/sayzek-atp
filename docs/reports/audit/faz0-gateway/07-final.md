# Faz 0 Gateway ve Veri Hattı Denetimi — Final Raporu

- **Tarih:** 2026-12-03
- **Görev:** Faz 1 Görev 1.0 (`docs/phases/faz-1.md`)
- **Branch:** `audit/faz0-gateway` → `main` (`PR #1`, `7b08b93` ile birleştirildi); birleştirme sonrası ek bulgular `fix/stream-p2` dalında (§7)
- **Kapsam:** `main@496ce96` üzerine denetim commit'leri (`0930dc9` sonrası)
- **Aşama raporları:** [01-baseline](01-baseline.md) · [02-security](02-security.md) · [03-resilience](03-resilience.md) · [04-store](04-store.md) · [05-gateway-resilience](05-gateway-resilience.md) · [06-performance](06-performance.md)

## 1. Karar

**PASS.** Faz 0'dan devralınan gateway, toplayıcı, değişmez depo ve telemetri hattı; güvenlik, hata toleransı, veri bütünlüğü, istemci kopması ve yük altında denetlendi. **1 P0 ve 9 P1 bulgu** bulundu ve her biri, önce bulguyu kanıtlayan başarısız bir test, ardından ayrı bir düzeltme commit'i ile kapatıldı. **Açık P0/P1 bulgu yoktur.** Açık kalan 2 P2 ve 2 P3 madde gerekçeleriyle §4'te kayıtlıdır. Birleştirme sonrası canlı EVREN duman testinin ortaya çıkardığı 2 P2 bulgu (Y7, Y8) da aynı yöntemle kapatıldı (§7). Hiçbir ADR kararı ve hiçbir dondurulmuş veri değiştirilmedi.

Kabul kriterlerinin karşılanma durumu:

| Kriter (`faz-1.md` 1.0) | Durum |
| :--- | :--- |
| Aşama 1 baseline kayıtlı | ✔ [01-baseline.md](01-baseline.md) (`0930dc9`) |
| Her bulgu tekrarlanabilir testle kanıtlı | ✔ Kapatılan her bulgu için düzeltmeden önce başarısız olan test commitlendi (§3). Yalnız Y5 ve Y6 kod okuması ve profil ile kayıtlı; ikisi de açık ve P0/P1 değil. |
| Açık P0/P1 yok ya da gerekçeli kayıtlı | ✔ Açık P0/P1 yok |
| Final denetim raporu | ✔ Bu belge |

## 2. Baseline → Final

| Ölçüt | Baseline (`main@7942e82`) | Final (`37167d2`) |
| :--- | :--- | :--- |
| `make test` karşılığı | 186 geçti | **245 geçti** (9 seçim dışı) |
| Kontrat testleri | 6 geçti | 6 geçti |
| `make test-pilot` (`-m pilot`, yerel) | 1 geçti | **3 geçti** (CI'da koşmuyor) |
| `ruff check` / `ruff format --check` | PASS (68 dosya) | PASS (79 dosya) |
| `mypy src/sayzek` (strict modüller) | PASS (29 dosya) | PASS (29 dosya) |
| `mypy --strict scripts` | PASS (9 dosya) | PASS (11 dosya) |
| Toplam kapsam (dal dahil) | %91 | **%93** |
| `gateway/app.py` | %90 | %94 |
| `gateway/auth.py` | %100 | %100 |
| `gateway/upstream.py` | %97 | %97 |
| `sim/collect.py` | %90 | %97 |
| `store/parquet_store.py` | %98 | **%100** (`os.link` geri düşüş ve yarış dalları eklendi) |
| `telemetry/writer.py` | %94 | %86 (yeni `SingleWorkerLock` platform dalları) |
| Linux CI (`PR #1`) | yeşil | yeşil (`PR #1`) |

Baseline §5'te "testsiz kritik yol" olarak listelenen 7 yolun tamamı denetlendi: akış ortasında kopma → G1–G3; gömülü yedek anahtar → S1; ağ hataları → R2; `200` + bozuk JSON → R1; kota penceresi → R3; revizyon izlenemezliği → R4; eşzamanlı telemetri yazımı → S8 ve Y4.

## 3. Bulgu Envanteri

Önem: **P0** veri/bütçe/güvenlik ihlali, hemen düzeltilir · **P1** doğruluğu veya deney geçerliliğini bozar · **P2** dar koşullarda risk · **P3** bakım/netlik.

### 3.1 Kapatılan bulgular

| Kimlik | Önem | Bulgu | Etki | Test → Düzeltme |
| :--- | :--- | :--- | :--- | :--- |
| **S2** | **P0** | Kayıtsız model adıyla istek upstream'e gidiyor, maliyet `0` hesaplanıyordu | Günlük bütçe tamamen atlatılabiliyordu | `ad88df3` → `1e27322` |
| **S1** | P1 | `SAYZEK_DEMO_API_KEY` tanımsızken gömülü `sk-sayzek-dev-placeholder` geçerli anahtar sayılıyordu | Bilinen bir anahtarla kimlik doğrulama | `568d520` → `dd0c2df` |
| **S5** | P1 | Upstream bağlantı hatası metni (iç IP, yol) istemciye dönüyordu | İç ayrıntı sızıntısı | `6771cbe` → `c04cbb0` |
| **S7** | P1 | `0.0.0.0` dinleme adresi kabul ediliyordu | Gateway ağa açılabiliyordu (ADR-004 yalnız `localhost`) | `a273ae8` → `1244afc` |
| **R1** | P1 | Toplayıcıda `200` + bozuk/nesne olmayan JSON tüm koşuyu kırıyor veya yeniden denemeyi atlıyordu | Uzun toplama koşularının tek yanıtla düşmesi | `dfaa1e9` → `9ad0f00` |
| **D3** | P1 | Parquet doğrudan hedefe yazılıyordu; yarıda kalan yazım bozuk ve "var" görünen bir dosya bırakıyordu | Değişmez depoda kalıcı bozuk kayıt, yeniden deneme engeli | `7fd872a` → `57728cf` |
| **D4** | P1 | Depodaki kaydın içeriği veya `content_hash`'i değişince okuma bunu fark etmiyordu | Kurcalanmış çıktıların sessizce analize girmesi | `7fd872a` → `57728cf` |
| **G4** | P1 | Akışsız istekte istemci kopunca upstream çağrısı iptal edilmiyordu | AGENTS.md "istemci koparsa upstream iptal edilir" ihlali, boşa kota | `8832d31` → `9b9c4dc` |
| **G5** | P1 | `[DONE]` gelmeden kesilen akış "tamamlandı" sayılıp ücretlendiriliyordu | Yarım yanıtın başarılı kaydı (anti-hedef) | `8832d31` → `9b9c4dc` |
| **Y3** | P1 | Chunk'lara bölünen SSE `usage` olayı okunamıyor, token ve maliyet `0` yazılıyordu | Akışlı isteklerde bütçe atlatma, ADR-005 maliyetinde eksik sayım | `31ce1b4` → `b81e296` |
| **S8** | P2 | Birden fazla worker aynı telemetri dosyasına kilitsiz yazabiliyordu | Telemetri satırı bozulması | `8641474` → `e421406` |
| **Y4** | P2 | `write_sync` (akış/kopma yolu) ile `write` (iş parçacığı) aynı anda dosyaya ekleyebiliyordu | Windows'ta telemetri satırı ezilmesi | `a6c198f` → `0625144` |
| **Y7** | P2 | Akış başlamadan gelen upstream hatası (503/429/5xx) istemciye `200` + SSE hata olayı olarak dönüyordu | `Retry-After` kayboluyor; durum koduna bakan istemciler hatayı başarı sayıyor | `57ff135` → `eede4a8` |
| **Y8** | P2 | `usage` göndermeyen bir akış (ör. `include_usage` istenmeyen vLLM) `cost=0`, `error=null` olarak kaydediliyordu | Sessiz bütçe atlatma ve sıfır maliyet | `57ff135` → `eede4a8` |
| `.env.example` | P3 | Eski yer tutucu anahtar değeri | S1 ile tutarsız örnek | `d2cdd28` |
| R1 takip | P3 | Bütçe tükenince hata iletisi `"HTTP 0"` diyordu | Yanıltıcı tanı | `eaa713f` → `295c7d0` |

### 3.2 Bulgu çıkmadan doğrulanan kontroller

S3 (kiracı izolasyonu), S6 (`redact_payloads` varsayılanı), R2 (ağ hatası yeniden denemesi), R3 (TSİ 03:00 kota penceresi), R4 (revizyon izlenemezliğinde durma, Sert Kapı 8), R5 (`Retry-After` biçimleri), D1 (üzerine yazma reddi), D2 (boş Parquet), D5 (manifest alanları ve revizyon değişiminde yeni koşu, Sert Kapı 8), G1–G3 (akışta kopma, iptal ve telemetri), Y2 (eşzamanlı isteklerin sıraya girmemesi).

### 3.3 Ölçüm (Y1)

Sıfır gecikmeli sahte upstream ile ölçülen gateway'in kendi ek yükü (3 koşu, 500 istek; [06-performance.md](06-performance.md) §3):

| Senaryo | Ek yük P95 (ms) |
| :--- | ---: |
| Akışsız, tek istek | 0,07–0,16 |
| 500 chunk'lık akış, tek istek | 0,43–0,48 |
| 50 chunk'lık akış, 32 eşzamanlı | 32,34–34,96 |

Geçiş katmanı, ADR-003'teki `730 ms` önbellek yolu bütçesinin tek istekte %0,1'inden azını kullanıyor. 32 eşzamanlı akıştaki değer, istemci, gateway ve sahte upstream aynı event loop'u paylaştığı için üst sınırdır.

## 4. Açık Maddeler (P0/P1 Değil)

| Kimlik | Önem | Madde | Neden açık | Ne zaman ele alınmalı |
| :--- | :--- | :--- | :--- | :--- |
| **S4** | P2 | Bütçe upstream'den önce kontrol ediliyor, harcama ise sonra yazılıyor: eşzamanlı yavaş istekler bütçeyi birkaç kat aşabilir. `daily_budget_usd=0.0` "sınırsız" demektir (`configs/gateway.yaml`'da belgelendi). | Tek kullanıcılı prototipte eşzamanlılık düşük; düzeltme rezervasyon modeli gerektirir | Cascade (Faz 1, görev 1.5) bütçe tavanıyla birlikte |
| **Y5** | P2 | Akışlı isteklerde `stage_ms.upstream`, istemcinin okuma süresini de içeriyor. Ayrıca chunk başına `is_disconnected()` yedek kontrolü akış işinin ~%70'ini alıyor. | Ölçülen yükte darboğaz değil; telemetri şeması kararı gerektirir | Faz 1 gecikme raporlarından **önce** (`IDEAS.md`) |
| **Y6** | P3 | `httpx` havuzu varsayılan 100 bağlantı; havuzda bekleme aşımı `504 upstream_timeout` olarak raporlanıyor | Beklenen eşzamanlılık çok düşük; testle doğrulanmadı | Eşzamanlı yük gerektiğinde (`IDEAS.md`) |
| Baseline §7 | P3 | `tests/unit/test_cache_eval_cli.py:46` yapılandırmayı çalışma dizinine göre okuyor | pytest depo kökünden koşulduğu sürece sorun yok | Bakım |

Ayrıca bulgu olmayan ama bilinmesi gereken sınırlar:
- **D4:** `record_sha256` alanı olmayan eski arşiv Parquet dosyaları yalnız `content_hash == dosya adı` kontrolünden geçer; tam içerik özeti yalnız yeni `put()` kayıtlarını korur.
- **CI farkları (baseline §6):** CI `pilot` testlerini koşmuyor (C-1), kapsam eşiği yok (C-2), yerel kurulum kilitsiz (C-5). Bu denetimde değiştirilmedi.

## 5. Kalıcı Kazanımlar

- **Regresyon testleri:** 10 kapatılan P0/P1 bulgusunun ve 2 P2 bulgusunun her biri, adı bulgu kimliğini taşıyan bir test olarak kalıcı (`tests/security/test_audit_phase2_security.py`, `tests/unit/test_collect_resilience.py`, `tests/unit/test_store_audit.py`, `tests/unit/test_gateway_resilience.py`, `tests/unit/test_gateway_performance.py`). AGENTS.md'deki regresyon kuralı burada da uygulandı.
- **Deterministik test yöntemi:** Kopma, eşzamanlılık ve kilit testleri `asyncio.Event` / `threading.Event` ile sıralanıyor; gerçek `sleep` ve duvar saati eşiği yok. Testler CI'da kararsız davranmadı.
- **Ölçüm aracı:** `scripts/bench_gateway.py` (`uv run python scripts/bench_gateway.py --out-dir runs/bench-gateway/runN`), cascade ve önbellek eklendikçe aynı ek yük ölçümünü tekrarlamak için kullanılabilir.

## 6. Öneriler

1. **`PR #1`'in `main`'e birleştirilmesi** (proje sahibi kararı). Faz 1 veri üretimi (1.2–1.3) değişmez depo ve toplayıcıyı kullanacağından D3/D4/R1 düzeltmeleri bundan önce `main`'de olmalı.
2. **Y5 kararı Faz 1 gecikme ölçümünden önce verilmeli.** Aksi halde katman gecikmeleri istemci hızına bağlı olarak raporlanır. *(`2026-12-05` güncellemesi: ölçüm kararı verildi (Seçenek A, `docs/superpowers/specs/2026-12-05-y5-stream-timing-design.md`). Telemetri şeması `1.1`: akışlı saf geçiş isteklerinde `stage_ms.upstream_wait` (yalnız upstream chunk bekleme süresi) ve `stage_ms.ttft` (istek girişinden ilk içerik/araç çağrısı taşıyan chunk'a) yazılıyor; `upstream`'in anlamı değişmedi. Testler `tests/unit/test_gateway_stream_timing.py`. Chunk başına `is_disconnected()` önerisi açık kalıyor.)*
3. **S4, cascade (1.5) tasarımına girdi olmalı.** Cascade isteği başına birden fazla upstream çağrısı yapacağından eşzamanlı bütçe aşımı orada büyür.

- **Ek kapatılan boşluklar (`2026-12-03`):** `test_d3_os_link_fallback_and_concurrent_race` (`os.link` desteklenmeyen dosya sistemi ve eşzamanlı varlık yarışları → `parquet_store.py` %100) ile `test_g1_g4_real_uvicorn_tcp_disconnect_cancels_upstream` (gerçek `127.0.0.1` `uvicorn` TCP soket kopmasında SSE ve akışsız upstream iptali) eklendi ve `make test-pilot` (`3 passed`) doğrulandı.

## 7. Birleştirme Sonrası Ek Bulgular (`fix/stream-p2`)

`PR #1` birleştirildikten sonra canlı EVREN API'si üzerinden yapılan akışlı duman testi (katman başına 1 çağrı, toplam `102` token; betik repoda değil) iki davranışı gösterdi. İkisi de çevrimdışı yeniden üretilip test-öncelikli düzeltildi.

- **Y7 (P2):** `large` katmanı (`glm-5.3`) canlıda `503` döndürdü; gateway bunu istemciye `200` + SSE hata olayı olarak iletti ve `Retry-After` kayboldu. Neden: Starlette `200` başlığını üreteç ilk chunk'ı istemeden önce gönderiyor. **Düzeltme:** İlk upstream chunk'ı, `StreamingResponse` döndürülmeden önce istemci kopması izlenerek bekleniyor. Akış öncesi hatalar artık gerçek HTTP durumu ve `Retry-After` ile dönüyor; bu bekleme sırasında kopma `499` ile upstream'i iptal ediyor; istek görevi iptal edilirse yine tek telemetri satırı yazılıyor. İlk byte'tan sonraki hatalar (G5) SSE hata olayı olarak kalıyor.
- **Y8 (P2):** EVREN `usage`'ı istenmeden gönderiyor, ama standart OpenAI/vLLM davranışında akışta `usage` yalnız `stream_options.include_usage=true` ile gelir. `usage`'sız tamamlanan akış `cost=0`, `error=null` yazılıyor ve bütçeden düşülmüyordu. **Düzeltme:** Gateway her akışlı isteğe `include_usage=true` ekliyor (istemci `false` gönderse bile; faturalandırma isteğe bağlı olamaz). `usage` yine de gelmezse akışlı ve akışsız yanıtlar telemetriye `error="upstream_usage_missing"` olarak yazılıyor. Davranış değişikliği ADR-001 ve `docs/compat-matrix.md`'de belgelendi.
- **Ölçüm (3 koşu, `runs/bench-gateway-y7/`):** Tek istekli senaryolarda ek yük önceki ölçümle aynı aralıkta (500 chunk P95 `0,49–0,55 ms`). 32 eşzamanlı akışta telemetri ek yükü P95 `~33 ms`'den `3,71–4,52 ms`'ye düştü. Ancak bunun ana nedeni, loop bekleme süresinin artık ilk chunk beklemesiyle birlikte `upstream` aşamasına sayılmasıdır (Y5); istemci P95'i `212,94–269,17`'den `164,50–208,33 ms`'ye indi.
- **Kontrol paketi:** `254 passed, 9 deselected`; kontrat `6 passed`; pilot `3 passed`; `ruff`, `mypy` (strict) temiz.

## Uyarılar
- Aşama 6'daki Y4 düzeltmesi, Aşama 2 S8 testindeki bir yapısal iddiayı (eski kilitsiz yazımı kayda geçiren satır) değiştirdi; ayrıntı [06-performance.md](06-performance.md) §4.
- `mypy --strict scripts` çalıştırmasında `pyproject.toml` için `sayzek.cli` "kullanılmayan bölüm" bilgi notu görülüyor.
- `telemetry/writer.py` kapsamı baseline'ın altında (%94 → %86); düşüş, platforma özgü `SingleWorkerLock` dallarından kaynaklanıyor.
- Y7 düzeltmesi, akış öncesi upstream hatasında `200` + SSE hata olayı bekleyen iki eski testi (S5 akışlı bağlantı hatası, `test_gateway_edge_cases` upstream 500) gerçek `502` bekleyecek şekilde değiştirdi (§7).

## Doğrulayamadıklarım
- Gerçek `uvicorn` ve canlı ağ üzerinde ek yük performans ölçümü (`bench_gateway.py` Y1) yapılmadı; TCP soket kopma davranışı `test_g1_g4_real_uvicorn_tcp_disconnect_cancels_upstream` ile doğrulandı, gecikme ölçümü süreç içi ASGI üzerinden yapıldı.
- `httpx` bağlantı havuzu zaman aşımı (Y6) henüz testle doğrulanmadı. *(`2026-12-05`: kapatıldı. `configs/gateway.yaml` `upstream_max_connections` (varsayılan `100`) ve `upstream_pool_timeout_s` (varsayılan `upstream_timeout_s`); havuz dolu kalırsa `503 gateway_pool_exhausted`. Gerçek yerel TCP sunucusuyla test edildi: `tests/unit/test_upstream_pool.py`.)*
- Y4'teki satır ezilmesi gözlenmedi; yalnızca iki yazımın aynı anda dosyada açık olabildiği kanıtlandı.
- Gerçek EVREN API'sinin `stream=True` yanıtlarında `data: [DONE]` ve `usage` gönderdiği yalnızca `small` ve `medium` katmanlarında, birer çağrıda gözlendi (§7); `large` (`glm-5.3`) o sırada `503` döndürdüğü için gözlenemedi.
- Y8 ile her akışa eklenen `stream_options.include_usage=true` alanını EVREN'in kabul ettiği canlı testte `small` katmanında bir çağrıyla gözlendi; diğer katmanlarda denenmedi.

## Test edilmeyen varsayımlar
- Uvicorn'un ASGI `spec_version` değeri `2.3` kaldıkça Starlette'in akıştaki kopmayı kendi görevinde yakalayacağı (Y5 değerlendirmesi).
- Geçerli tüm upstream SSE akışlarının `data: [DONE]` ile bittiği (G5); bitmeyen akış `upstream_stream_truncated` olarak işaretlenir.
- EVREN kullanımının günlük 10M token kotasıyla sınırlı kalacağı ve eşzamanlılığın 100 bağlantının çok altında olacağı (Y5, Y6).
