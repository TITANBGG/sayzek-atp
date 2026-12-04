# Faz 1 Anlık Fotoğrafı — 00b Bileşen Durumu ve Mimari Diyagramlar

Bu belge `main@4f33cc6` üzerindeki tüm sistem bileşenlerini gerçek koda dayanarak sınıflandırır. `semantic cache`, `guard` ve `agent` bileşenleri `AGENTS.md` modül açılış kapıları (Sert Kapı 2, Sert Kapı 6, T09) nedeniyle bilinçli olarak kapalıdır (`GATED`); bunlar kusur sayılmaz, yalnızca kapı hazırlıkları raporlanır.

## 1. Bileşen Durum Matrisi

| Bileşen | Durum | Kod / Test Kanıtı ve Kalan Eksikler |
| :--- | :---: | :--- |
| **Gateway (`chat/models/healthz/SSE`)** | `IMPLEMENTED` | `src/sayzek/gateway/app.py:283-690`, `upstream.py:82-185`, `errors.py:1-60`; `tests/contract/test_openai_sdk_contract.py` (`6 passed`), `test_gateway_resilience.py`, `test_gateway_stream_followups.py`. Eksik: `Y5` açık (`07-final.md:89`), telemetri yazma hatası fail-open değil (`AUD-ENG-02`), import anında `app = create_app()` yan etkisi (`app.py:886`). |
| **Auth + Tenant** | `IMPLEMENTED` | `src/sayzek/gateway/auth.py:14-80`; `test_audit_phase2_security.py` (401/kiracı izolasyonu). |
| **Rate Limit (RPM)** | `IMPLEMENTED` | `src/sayzek/gateway/auth.py:93-105` (60 sn kayan pencere + test `clock` enjeksiyonu). |
| **Günlük Bütçe + S4 Rezervasyonu** | `PARTIAL` | `reserve_budget` / `settle_reservation` (`auth.py:107-138`) ve tam zincir tahmini (`app.py:722-738`) **yalnız cascade modunda** bağlı; varsayılan pass-through yolu hâlâ S4 rezervasyonsuz (`AUD-SEC-02`), cascade `max_tokens` doğrulama/negatif/varsayılan-256 boşluğu var (`AUD-SEC-01`). |
| **Normalleştirici (`normalize/turkish.py`)** | `IMPLEMENTED` | `normalize_turkish`, `turkish_casefold`, korunan dilimler, opt-in ablasyon (`turkish.py:1-181`); `test_normalize.py`, `test_normalize_properties.py`. Eksik: henüz `gateway/app.py`'ye bağlı değil (`router` ve `sim` kullanıyor); `"100 TL"`/`"100 tl"` ve `U+0307` kenar durumları (`AUD-ENG-07`). |
| **Telemetri (`JSONL`)** | `IMPLEMENTED` | `telemetry/writer.py`, `schema.py`, `timer.py`: `SingleWorkerLock` + `threading.Lock` + `redact_payloads=True`. Eksik: disk yazma hatasında fail-open yok (`AUD-ENG-02`), `writer.py` dal kapsamı `%83` (`< %85`). |
| **Değişmez Parquet Deposu** | `IMPLEMENTED` | `store/parquet_store.py:1-229`: atomik yazım, `os.link`, `record_sha256` bütünlük kontrolü (%99 dal kapsamı). Eksik: `OutputRecord` şemasında `logprobs`, `cached_tokens_in` ve `tool_calls` yok (`AUD-RES-01` bağımlılığı). |
| **Manifest (`T05`)** | `IMPLEMENTED` | `src/sayzek/manifest.py:1-185`: T05 JSON şeması, revizyon kilidi, repo hash'i (`%100` kapsam). Eksik: `ModelEntry` fiyat kaydetmiyor ve `models.yaml` hash'i eksik, `build_run_id` 1 sn çözünürlüklü (`AUD-RES-06`). |
| **Router (`Rule/LR/kNN, CapabilityFilter`)** | `PARTIAL` | `src/sayzek/router/types.py`, `routers.py`: birim ve çevrimdışı testler var. Eksikler: `RuleRouter` Türkçe karakter/para birimi kırığı (`AUD-ENG-01`), `BaseRouter` ekstra katmanda `KeyError` (`AUD-ENG-05`), eşik kayması (`AUD-ENG-06`), `gateway/app.py`'ye bağlı değil, gerçek embedding/`dev` verisiyle eğitilmedi. |
| **Offline Simülatör (`B0–B4, B6`)** | `PARTIAL` | `src/sayzek/sim/b0_b1.py`, `baselines.py`: B0–B4/B6 çatısı yazıldı. Eksikler: `rubric`/`state_match` (`v1_draft.jsonl`'ın `%33,3`'ü) `NotImplementedError` (`AUD-RES-01`), `B6_oracle` Pareto/AUC kirletiyor + ağırlıksız ortalama (`AUD-RES-03`), `B3a` yanlış etiketli (`RouteLLM` yok), `repeat_idx=0` tutarsızlığı, yardımcı model maliyeti `0`. |
| **Cascade** | `PARTIAL` | `src/sayzek/cascade/engine.py`, `confidence.py` ve `app.py:404-422,702-883` eklendi; kopma harcaması ve S4 zincir rezervasyonu mevcut. Eksikler: `load_runtime_config` YAML'dan `cascade` okumuyor ve `large` `enable_thinking: false` miras alıyor (`AUD-ENG-04`), eksik `usage` `Y8` regresyonu (`AUD-ENG-03`), `calibrate_temperature` motora bağlı değil, `ADR-007` hâlâ `Taslak`. |
| **`tool_calls` Şema Doğrulama** | `PARTIAL` | `src/sayzek/cascade/tools.py:1-267` + `502 invalid_tool_calls` reddi uygulandı (`test_cascade.py`). Eksik: `dict` tipinde `arguments` kabul ediliyor ve `bool` `enum` içinde `int` ile eşleşiyor (`AUD-SEC-03`), `anyOf`/`oneOf`/`$ref`/`pattern` yok, `routebench.py` düz araç şeması üretiyor. |
| **Maliyet Modeli** | `PARTIAL` | `configs/models.yaml:28-57` ve `_compute_token_cost`: off-peak EVREN kredileri (`CR`) `*_usd` alanlarında saklanıyor. Eksikler: gerçek `USD`/kredi ayrımı (`ADR-005` `Taslak`), peak `×2`, `%3` önbellek indirimi, router/embedding/guard/cascade/retry maliyetleri ve `GPU-saniye` ölçümleri yok (Faz 1.6 açık). |
| **Scoring** | `PARTIAL` | `scoring/metrics.py` (`em_f1`, `numeric`, `label`, `macro_weighted_score`) ve `oracle.py` uygulandı. Eksikler: **`rubric`** (ADR-010 yargıç) ve **`state_match`** **YOK / `MISSING`** (`b0_b1.py:115-119`), `oracle_label` 3 katmanlı monoton olmayan durumları kaçırıyor (`AUD-RES-02`). |
| **Stats (`bootstrap, McNemar, Holm, güç/ICC, AUROC`)** | `IMPLEMENTED` | `stats/tests.py`, `power.py`, `agreement.py`, `baselines.py:binary_auroc`. Eksikler: `mcnemar_test` yüksek `exact_threshold` overflow hatası (`AUD-ENG-08`), `sizing.py` `planned_test_size=440` ve tekil `100.0` eşik hatası (`AUD-RES-04`), `wilson_ci` yalnızca `scripts/bench_morph_analyzers.py` içinde. |
| **RouteBench Üretici + T03 Sızıntı Denetimi** | `PARTIAL` | `sim/routebench.py`, `splits.py`, `scripts/routebench_review.py`: 2.944 öğelik `v1_draft.jsonl` 5 katmanlı T03 `strict` denetimini geçti. Eksikler: `review_status="draft"`, insan doğrulaması / `κ` yok, `numeric_specs_v1.jsonl` 33/246 kullanılmayan değişken (`AUD-RES-07`), 1 etkisiz ajan görevi, `test/` dondurulmadı. |
| **Morfoloji (`ADR-009`)** | `IMPLEMENTED` | `scripts/morph_eval.py`, `bench_morph_analyzers.py`: `cache_eval/test` (`85` çift) üzerinde tek seferlik ölçüm tamamlandı ve `lightweight_rule` v2 kabul edildi (`60/60` tuzak). Ancak `yeniden_ifade` çiftlerinde `17/17` yanlış veto üretiyor ve `src/sayzek/guard/` henüz açılmadı. |
| **Semantic Cache** | `GATED` | **Sert Kapı 2 (`ADR-006` `Taslak`):** `src/sayzek/cache/` bilinçli olarak yok (`AGENTS.md`). Yalnız ön değerlendirme yardımcıları (`sim/cache_eval.py`, `data/pilot/cache_pilot.jsonl`) mevcut. Kapı durumu: `ADR-006` yaşam döngüsü/yazma/anahtar kurallarının kabulünü bekliyor (Faz 1.10 / Faz 2). |
| **Guard** | `GATED` | **Sert Kapı 2 & 6 (`ADR-006` `Taslak` + `ADR-009` `Kabul Edildi`):** Sert Kapı 6 bağımsız negatif hash sabitlemesi (`PREREG.md:132-136`) tamamlandı, ancak `src/sayzek/guard/` `ADR-006` kabulü olmadan açılmaz (`AGENTS.md`). Parafraz yanlış vetosu (`17/17`) çözülmeden üretime geçiş `RQ2`'yi tehdit ediyor. |
| **Agent / Step Routing** | `GATED` | **T09 Kapısı (`ADR-008` `Taslak`):** `src/sayzek/agent/` bilinçli olarak yok (`AGENTS.md`). Gateway `X-Agent-Step` ipucunu yalnızca telemetriye yazıyor (`app.py:401,810`); `T09` 20 görevlik pilot (Faz 1.9) yapılmadı. |
| **L1 `reproduce`** | `PARTIAL` | `scripts/reproduce.py:1-128`: tek bir `telemetry.jsonl` üzerinde DuckDB özet tablosu (`b0_b1`) üretiyor. Temiz git klonunda `runs/` olmadığı için çıkış kodu `1` ile düşüyor (`AUD-RES-05`); B2–B6, Pareto, GA ve Parquet depolarını yeniden üretmiyor. |
| **L2 `regenerate`** | `PLANNED` | `Makefile:34-36`: yalnızca `"L2 regenerate placeholder (Phase 4)"` mesajıyla `exit 1` döndürüyor (Faz 4 kapsamı). |

## 2. Gerçek Modül Bağımlılıkları (AST İncelemesi)

`src/sayzek/` altındaki tüm Python modüllerinin gerçek içe aktarma (import) grafiği AST taramasıyla çıkarılmıştır. Paket döngüsü (`cycle`) **yoktur**, ancak `gateway` modülünün henüz `router` ve `normalize` modüllerini içe **aktarmadığı** ve `gateway/app.py:886`'nın içe aktarma anında `create_app()` yan etkisi ürettiği görülür:

```mermaid
flowchart LR
    cli["cli.py"] --> sim["sim/* (b0_b1, baselines, collect, routebench, splits, sizing, cache_eval)"]
    sim --> cfg["config.py"]
    sim --> man["manifest.py"]
    sim --> norm["normalize/turkish.py"]
    sim --> rtr["router/* (types, routers)"]
    sim --> scr["scoring/* (metrics, oracle)"]
    sim --> sts["stats/* (tests, power, agreement)"]
    sim --> str["store/parquet_store.py"]
    sim --> tel["telemetry/*"]
    sim --> gw["gateway/* (app, auth, errors, upstream)"]

    gw --> cas["cascade/* (engine, confidence, tools)"]
    gw --> cfg
    gw --> tel

    cas --> tel
    rtr --> cfg
    rtr --> norm
    scr --> norm

    cache["cache/* (GATED: ADR-006)"]:::gated
    guard["guard/* (GATED: ADR-006 + SG-6)"]:::gated
    agent["agent/* (GATED: T09 / ADR-008)"]:::gated

    gw -.-> cache
    gw -.-> guard
    gw -.-> agent

    classDef gated fill:#f4f4f4,stroke:#666,stroke-dasharray: 5 5,color:#555
```

## 3. Gerçek İstek Akışı vs. Hedef Mimari

Hedef mimari (`AGENTS.md`: `normalleştirici -> [önbellek + guard] -> yönlendirici -> model katmanı -> [cascade] -> yanıt`) ile bugünkü gerçek `/v1/chat/completions` çalışma akışı (`src/sayzek/gateway/app.py:348-884`) arasındaki fark aşağıda gösterilmiştir (kesik çizgili kutu ve oklar henüz gateway hattına bağlanmamış veya kapılı aşamalardır):

```mermaid
flowchart LR
    req(["İstemci İsteği (/v1/chat/completions)"]) --> auth["Auth + RPM + Bütçe Ön Kontrolü (auth.py)"]
    auth --> val["JSON & Kayıtlı Model Doğrulama (app.py)"]
    val --> defb["apply_default_body (models.yaml defaults)"]

    defb -.-> norm["Normalleştirici (normalize/turkish.py - Çevrimdışı, Bağlı Değil)"]:::unwired
    norm -.-> cg["Önbellek + Morfoloji Guard (GATED: ADR-006)"]:::gated
    cg -.-> ag["Ajan Adım Çıkarımı (GATED: T09 / ADR-008)"]:::gated
    ag -.-> rtr["Zorluk Yönlendirici (router/* - Çevrimdışı, Bağlı Değil)"]:::unwired

    defb --> passthru{"cascade.enabled? (YAML'dan okunmuyor, varsayılan False)"}
    passthru -- "False (varsayılan)" --> up["Tek Upstream Çağrısı (S4 rezervasyonu YOK)"]
    passthru -- "True (Python config)" --> s4["S4 Zincir Rezervasyonu + Tamponlu CascadeEngine (max 2 hop, tool doğrulama)"]
    up --> tel["JSONL Telemetri (hata durumunda 500, fail-open yok)"]
    s4 --> tel
    tel --> resp(["Yanıt / SSE + Bütçe Mahsubu"])

    classDef gated fill:#fff4e5,stroke:#b45309,stroke-dasharray: 5 5,color:#7c2d12
    classDef unwired fill:#eef2ff,stroke:#4338ca,stroke-dasharray: 5 5,color:#312e81
```

---

### Uyarılar
- `gateway/app.py` şu an varsayılan olarak `cascade.enabled=False` ile ayağa kalkmakta; `load_runtime_config()` (`app.py:78-146`) `configs/gateway.yaml` içinden cascade ayarlarını okumamaktadır.

### Doğrulayamadıklarım
- Canlı EVREN API üzerinde gerçek model yanıtlarının `tools` ve `logprobs` şemaları ile gateway cascade motorunun davranışı ağ çağrısı yasak olduğundan sınanmamıştır.

### Test edilmeyen varsayımlar
- `GATED` bileşenlerin (`cache/`, `guard/`, `agent/`) açıldığında mevcut `StageTimer` ve `TelemetryRecord` şemasına ek kırıcı değişiklik gerekmeden eklenebileceği.
