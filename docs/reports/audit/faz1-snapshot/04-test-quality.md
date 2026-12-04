# Faz 1 Anlık Fotoğrafı — 04 Test Kalitesi ve Veri Bütünlüğü Denetimi

Bu rapor; mevcut test paketinin gerçek davranışı ne ölçüde doğruladığını, sahte/mock bağımlılıklarını, zamanlama/CWD duyarlılıklarını, dondurulmuş veri SHA-256 doğrulama kapsamını ve temiz kurulumda `pilot` testlerinin atlanma kök nedenini inceler.

---

## 1. Mock'a Dayanan Kritik Yollar vs. Gerçek Davranış

| Kritik Yol | Bugünkü Test Yöntemi | Eksik Kalan Gerçekçi Doğrulama |
| :--- | :--- | :--- |
| **OpenAI SDK Kontratı** (`tests/contract/test_openai_sdk_contract.py`) | Süreç içi `ASGITransport` + `MockProviderState`, yalnız `cascade.enabled=False` | `cascade.enabled=True` iken SDK kontratı + tamponlu SSE + canlı vLLM/EVREN şema testi |
| **Zorluk Yönlendiriciler** (`test_router.py`, `test_baselines_offline.py`) | 2B/3B el yapımı ortogonal vektörler + 6 oyuncak `RouteItem` | Gerçek 4096-boyutlu `qwen3-embedding-8b` vektörleri, Türkçe gerçek veri, gateway entegrasyonu |
| **Cascade Motoru** (`test_cascade.py`) | Sentetik sözlük yanıtları + `ASGITransport` | Gerçek TCP (`uvicorn`) kopması, mid-hop `502`/`503`/`504` sonrası harcama muhasebesi, dış `CancelledError`, tamponlu `_stream_buffered()` geç kopma, UTC gün devri aktif S4 rezervasyon testi (`ADR-007:19`) |
| **L1 Reproducibility** (`test_sim_and_reproduce.py`) | `tmp_path` üzerinde 6 oyuncak öğe | Temiz git klonu davranışı (`AUD-RES-05`), çoklu tablo/Parquet doğrulaması, CI koşusu |

---

## 2. Zamanlama, CWD ve Ortam Bağımlı Testler

1. **CWD-bağımlı:** `tests/unit/test_cache_eval_cli.py:46` (`Path("configs/cache_eval.yaml")`) depo kökü dışından koşturulursa düşer (`07-final.md:91` P3).
2. **Import-zamanı CWD & ortam değişkeni bağımlılığı:** `src/sayzek/gateway/app.py:886` (`app = create_app()`) import anında CWD `configs/*.yaml` ve `SAYZEK_*` değişkenlerini okur. Kabukta `SAYZEK_GATEWAY_HOST=0.0.0.0` varsa test toplama aşaması çöker.
3. **Zamanlama / yarış hassasiyetli testler:**
   - `tests/security/test_audit_phase2_security.py:428,482-492`: S4 öncesi yarışı göstermek için `await asyncio.sleep(0.04)` kullanır; aşırı yüklü CPU'da 3 istek çakışmayabilir (`tests/audit/test_audit_findings_xfail.py` ise bunun için deterministik `asyncio.Event` kullanır).
   - `tests/unit/test_cascade.py:881-882`: 5 görevin event loop'a yerleşmesi için sabit `for _ in range(10): await asyncio.sleep(0)` döngüsü varsayar.
   - `tests/unit/test_gateway_performance.py:264-265`: Her geçişte `second_entered.wait(timeout=1.0)` tam 1 saniye uyur.
   - `tests/unit/test_bench_latency_targets.py:97`: Test ortamında `sentence-transformers` kurulu *olmadığını* varsayar.
   - `tests/unit/test_cache_eval_data.py:52-54`: `data/cache_eval/blind/key_v1.jsonl` yoksa sessizce `pytest.skip` çağırır.

---

## 3. Dondurulmuş ve Taslak Veri SHA-256 Denetim Durumu

| Veri Artefaktı | Kayıtlı SHA-256 | Testte/CI'da Otomatik Doğrulanıyor mu? | Boşluklar |
| :--- | :--- | :---: | :--- |
| `data/cache_eval/test/pairs.jsonl` (+ `dev`, `excluded`) | `PREREG.md:132-136` | **EVET (`test_cache_eval_data.py:125-135`)** | Beklenen hash'i `PREREG.md`'den dinamik okur; iki dosya birlikte değişirse fark etmez *(bu nedenle `tests/audit/test_audit_verified_good.py` literal hash kontrolü ekledi)*. |
| `data/cache_eval/pairs_v1.jsonl` | `PREREG.md:127` (`79bc786f...`) | **HAYIR** | `test_cache_eval_data.py` ham/kör dosyaları kontrol eder ama `pairs_v1.jsonl` hash'ini sınamaz. |
| `data/routebench/v1_draft.jsonl` & `numeric_specs_v1.jsonl` | `DATASHEET.md:6-7` | **HAYIR** | `.github/workflows/ci.yml:45-46` T03 sızıntısı çalıştırır ama SHA-256 doğrulamaz ve `--embed-evren` koşmaz. Windows checkout CRLF nedeniyle ham SHA-256 farklı çıkar (`00-baseline.md` §5). |

---

## 4. Doğrulanan Test ve Dokümantasyon Bulguları (`AUD-TST-*`, `AUD-DOC-*`)

### AUD-TST-01
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `pyproject.toml:35-60`, `Makefile:3-4,14-23`, `.github/workflows/ci.yml:27-40`, `tests/unit/test_cache_pilot_and_morph.py:130-135`, `tests/unit/test_morph_signature_v2.py:50-60`
- **Sorun / kök neden / tetikleyici / etki:** `zeyrek>=0.2` ve `zemberek-python>=0.2` paketleri `[dependency-groups] dev` içinde değil **`[project.optional-dependencies] pilot`** altındadır. Hem `Makefile:4` hem `.github/workflows/ci.yml:28` `uv sync --python 3.12 --all-groups` kullanır (bu bayrak yalnızca dependency-group kurar, `optional-dependencies` kurmaz). Üç pilot testin üçü de `pytest.importorskip("zeyrek" / "zemberek")` içerdiğinden temiz kurulumda tüm pilot testler sessizce **`SKIPPED`** olur; ayrıca `ci.yml` içinde `-m pilot` adımı hiç yoktur. `ADR-009` analizör kodu CI regresyon korumasından tamamen yoksundur. *(Not: Bu makinedeki ana `.venv` içine ek paketler önceden kurulduğu için yerel koşu 3/3 geçip sorunu maskeliyordu.)*
- **KANIT:** `uv sync --python 3.12 --all-groups --frozen` ardından `uv run pytest -m pilot --no-cov -q -rs` → **`3 skipped, 316 deselected`** (`SKIPPED ... could not import 'zeyrek' / 'zemberek'`); ayrıca `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_tst_01_ci_runs_pilot_tests --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `.github/workflows/ci.yml` ve `Makefile` kurulumuna `--extra pilot` (veya ayrı pilot job'ı `uv sync --extra pilot` + `uv run pytest -m pilot --no-cov`) ekleyin; temiz kurulumda `SKIP` kalmaması için zorunlu kılın. Doğrulama: `test_aud_tst_01_ci_runs_pilot_tests` ve `uv run pytest -m pilot --no-cov -q -rs` (`3 passed, 0 skipped`).

### AUD-TST-02
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P2`
- **Konum:** `pyproject.toml:103-108`, `.github/workflows/ci.yml:36-46`, `src/sayzek/telemetry/writer.py:1-129`
- **Sorun / kök neden / tetikleyici / etki:** `docs/PLAN.md:33` çekirdek modüllerde `≥ %85` kapsam hedefler, ancak ne `pyproject.toml` ne `ci.yml` `--cov-fail-under=85` zorlar; temiz line+branch ölçümünde **`src/sayzek/telemetry/writer.py` `%83`** ile hedefin altındadır (`00-baseline.md` §3). Ayrıca `v1_draft.jsonl` ve `pairs_v1.jsonl` SHA-256 doğrulaması CI/pytest'te yoktur.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_tst_02_ci_enforces_coverage_floor --no-cov -q` → `1 xfailed` ve `uv run pytest -m "not contract and not pilot" --cov=src/sayzek/telemetry/writer --cov-branch -q` → `%83`.
- **Düzeltme önerisi:** `pyproject.toml` veya `ci.yml` içine `src/sayzek` odaklı `--cov-fail-under=85` ekleyin, `writer.py` platform/hata dallarını kapsayın ve `DATASHEET.md` / `PREREG.md:127` SHA-256 doğrulamasını ekleyin. Doğrulama: `test_aud_tst_02_ci_enforces_coverage_floor`.

### AUD-DOC-01
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P2`
- **Konum:** `docs/adr/0001-openai-compatible-gateway.md:10,22`, `docs/adr/0003-embedding-model.md:23,44,47`, `docs/adr/0004-model-server.md:34,50,68,70`, `docs/adr/0007-streaming-cascade-policy.md:19,22`, `docs/compat-matrix.md:1-41`, `docs/OPEN_QUESTIONS.md:7,11`
- **Sorun / kök neden / tetikleyici / etki:** Dokümanlarda ajan ve geliştirici yönlendirmesini bozan çok sayıda güncel olmayan/çelişkili kayıt birikmiştir: (1) `ADR-007` `Taslak` görünürken cascade + S4 kodu `main`'e birleşmiştir; (2) `docs/compat-matrix.md` Faz 1.5 buffered SSE ve `502 invalid_tool_calls` eklemelerini hiç içermez; (3) `ADR-004:34` tüm modellerde thinking kapalı derken `:50` ve `PREREG.md:23` `large`'da thinking açık der, `:68` GPU-s açık soru bekler der (`K4/4A` kapanmış olmasına rağmen), `:70` eski `~9.900` çağrı sayısını yazar; (4) `ADR-003:23` hâlâ karar bekliyor der; (5) `ADR-001:22` Faz 1.0 için *"yapılacak"* der ve `:10` `503` hatasını atlar; (6) `OPEN_QUESTIONS.md:7,11` `K9` ile çözülen alan ve ağ maddelerini hâlâ `[ ]` tutar. *(Not: `AGENTS.md` / `GEMINI.md` / `.agents/skills/` hijyen listesi proje sahibinin ayrı planladığı `docs/agent-instructions-sync-2` kapsamındadır.)*
- **KANIT:** `uv run python -c "from pathlib import Path; print('ADR007:', [l for l in Path('docs/adr/0007-streaming-cascade-policy.md').read_text(encoding='utf-8').splitlines() if 'Taslak' in l or 'S4' in l]); print('OQ7_11:', Path('docs/OPEN_QUESTIONS.md').read_text(encoding='utf-8').splitlines()[6:12])"` → `ADR007` hem `Taslak` hem `S4` içerir; `OPEN_QUESTIONS` satır 7 ve 11 `[ ]` işaretlidir.
- **Düzeltme önerisi:** Kod/ADR senkron PR'ında `ADR-001/003/004`, `compat-matrix.md` ve `OPEN_QUESTIONS.md` metinlerini `K1–K10` ve `07-final.md` durumuna güncelleyin; `ADR-007`'yi inceleyip kabul sürecine alın. Doğrulama: Doküman tutarlılık taraması.

---

### Uyarılar
- Bu rapor için ekstra paketler içermeyen izole sanal ortam (`clean-venv`) kullanılmıştır; geliştiricinin kendi `.venv` ortamında `zeyrek` ve `zemberek-python` yüklü olması CI davranışını yansıtmamaktadır.

### Doğrulayamadıklarım
- Gerçek `tests/unit/test_gateway_performance.py` süreleri dışındaki yeni `router/` ve `cascade/` bileşenlerinin düşük GPU/yavaş bellek altındaki eşzamanlı davranışları denenmedi.

### Test edilmeyen varsayımlar
- Linux (GitHub Actions) runner üzerinde `uv sync --python 3.12 --all-groups --frozen` komutunun burada gözlenen Windows temiz kurulumla aynı şekilde 3 pilot testi atladığı (`.github/workflows/ci.yml` içeriğinden doğrulanmış, Linux'ta doğrudan koşulmamıştır).
