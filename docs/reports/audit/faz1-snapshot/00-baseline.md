# Faz 1 Anlık Fotoğrafı — 00 Baseline

- **Denetlenen temel SHA (`main`):** `4f33cc6552099cefa139c5bbc579a0a7e463ae25` (PR #4, #7, #5, #6 birleşmiş)
- **Denetim dalı:** `audit/faz1-snapshot`
- **Tarih:** 2026-12-04
- **Ön koşul doğrulaması:** `gh pr list --state merged` ile PR #1, #2, #3, #4, #5, #6, #7 birleşmiş; açık PR yok (`[]`).

## 1. Ortam Notu (Temiz Kurulum vs. Yerel Çalışma `.venv`)

CI davranışı (`.github/workflows/ci.yml:28`) ile birebir eşleşen temiz bir kurulum, izole sanal ortamda `uv sync --python 3.12 --all-groups --frozen` (63 paket, `[project.optional-dependencies]` extras hariç) ile oluşturulmuştur.

- **Temiz kurulum (`--all-groups`, extras yok):** `zeyrek` ve `zemberek-python` kurulmadığından `pytest -m pilot --no-cov -q -rs` komutu **3 testi `SKIPPED`** olarak atlamaktadır (bkz. `AUD-TST-01`).
- **Yerel çalışma `.venv` farkı:** Bu çalışma makinesindeki ana `.venv` içinde daha önceki Faz 0.12 çalışmaları nedeniyle `zeyrek==0.2.0` ve `zemberek-python==0.2.3` ek paketleri kurulu olduğundan ana `.venv` üzerinden koşulan `-m pilot` 3/3 geçmektedir; ancak bu durum temiz kurulumdaki veya CI'daki eksikliği maskelemektedir.

## 2. Sekiz Komutun Tam Özeti (Temiz Kurulum)

| # | Komut | Çıkış Kodu | Süre (duvar saati) | Özet Çıktı |
| :---: | :--- | :---: | :---: | :--- |
| 1 | `uv run ruff check src tests scripts` | `0` | `0,11 s` | `All checks passed!` |
| 2 | `uv run ruff format --check src tests scripts` | `0` | `0,10 s` | `99 files already formatted` |
| 3 | `uv run mypy src/sayzek` | `0` | `0,67 s` | `Success: no issues found in 39 source files` |
| 4 | `uv run mypy --strict --explicit-package-bases scripts` | `0` | `0,65 s` | `Success: no issues found in 13 source files` *(not: `pyproject.toml: unused section(s): module = ['sayzek.cli']`)* |
| 5 | `uv run pytest -m "not contract and not pilot" --cov=src/sayzek --cov-branch --cov-report=term-missing -q` | `0` | `31,23 s` *(pytest `29,55 s`)* | `310 passed, 9 deselected`; toplam line+branch kapsamı **`%92`** |
| 6 | `uv run pytest tests/contract --no-cov -q` | `0` | `3,36 s` *(pytest `2,09 s`)* | `6 passed` |
| 7 | `uv run pytest -m pilot --no-cov -q -rs` | `0` | `5,02 s` *(pytest `3,62 s`)* | **`3 skipped, 316 deselected`** (`zeyrek` ve `zemberek` yok) |
| 8a | `uv run python scripts/reproduce.py --runs-dir <boş_dizin>` | **`1`** | `0,34 s` | `ERROR __main__: L1 reproduce skipped/failed: No run directories with telemetry.jsonl found` |
| 8b | `uv run python scripts/reproduce.py` *(yerel izlenmeyen `runs/` ile)* | `0` | `0,37 s` | `Reproduced L1 tables into runs\20261202-201027-e6be71e6\tables` *(yalnız tek koşunun `b0_b1` özetini üretir)* |

> [!IMPORTANT]
> **Temiz kurulum `reproduce.py` bulgusu (`AUD-RES-05`):** `runs/` dizini `.gitignore` içinde olduğu için taze bir git klonunda `uv run python scripts/reproduce.py` komutu **çıkış kodu `1`** ile başarısız olur. Mevcut yerel `runs/` altında çalıştığında ise yalnızca sözlüksel olarak en son (`20261202-201027-e6be71e6`) tek bir koşunun `reproduced_b0_b1.{csv,md}` tablosunu üretmektedir.

## 3. Çekirdek Modül Bazında Satır + Dal Kapsamı (Line + Branch Coverage vs. `%85` Hedefi)

Kaynak hedef: [`docs/PLAN.md`](../../../PLAN.md) §2 satır 33 (`≥ %85` çekirdek modül kapsamı). Ölçüm temiz kurulumda `pytest -m "not contract and not pilot" --cov=src/sayzek --cov-branch` ile alınmıştır:

| Modül | İfade (`Stmts`) | Kaçan (`Miss`) | Dal (`Branch`) | Kısmi (`BrPart`) | Kapsam | `%85` Hedefi |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| `src/sayzek/__init__.py` | 1 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/cascade/__init__.py` | 4 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/cascade/confidence.py` | 119 | 10 | 62 | 12 | `%87` | GEÇER |
| `src/sayzek/cascade/engine.py` | 199 | 3 | 40 | 6 | `%96` | GEÇER |
| `src/sayzek/cascade/tools.py` | 155 | 12 | 102 | 14 | `%90` | GEÇER |
| `src/sayzek/cli.py` | 48 | 4 | 8 | 1 | `%91` | GEÇER |
| `src/sayzek/config.py` | 46 | 0 | 12 | 0 | `%100` | GEÇER |
| `src/sayzek/gateway/__init__.py` | 5 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/gateway/app.py` | 464 | 33 | 140 | 22 | `%89` | GEÇER |
| `src/sayzek/gateway/auth.py` | 77 | 1 | 20 | 2 | `%97` | GEÇER |
| `src/sayzek/gateway/errors.py` | 19 | 0 | 2 | 0 | `%100` | GEÇER |
| `src/sayzek/gateway/upstream.py` | 77 | 2 | 24 | 1 | `%97` | GEÇER |
| `src/sayzek/manifest.py` | 89 | 0 | 6 | 0 | `%100` | GEÇER |
| `src/sayzek/normalize/__init__.py` | 2 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/normalize/turkish.py` | 121 | 2 | 40 | 4 | `%96` | GEÇER |
| `src/sayzek/router/__init__.py` | 3 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/router/routers.py` | 268 | 8 | 92 | 6 | `%96` | GEÇER |
| `src/sayzek/router/types.py` | 121 | 5 | 42 | 4 | `%94` | GEÇER |
| `src/sayzek/scoring/__init__.py` | 2 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/scoring/metrics.py` | 82 | 4 | 32 | 1 | `%96` | GEÇER |
| `src/sayzek/scoring/oracle.py` | 35 | 0 | 4 | 0 | `%100` | GEÇER |
| `src/sayzek/sim/__init__.py` | 5 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/sim/b0_b1.py` | 187 | 5 | 42 | 4 | `%96` | GEÇER |
| `src/sayzek/sim/baselines.py` | 248 | 10 | 82 | 14 | `%93` | GEÇER |
| `src/sayzek/sim/cache_eval.py` | 264 | 7 | 82 | 6 | `%96` | GEÇER |
| `src/sayzek/sim/collect.py` | 466 | 16 | 100 | 11 | `%95` | GEÇER |
| `src/sayzek/sim/routebench.py` | 917 | 29 | 314 | 22 | `%96` | GEÇER |
| `src/sayzek/sim/sizing.py` | 36 | 0 | 4 | 0 | `%100` | GEÇER |
| `src/sayzek/sim/splits.py` | 336 | 16 | 138 | 14 | `%94` | GEÇER |
| `src/sayzek/stats/__init__.py` | 3 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/stats/agreement.py` | 17 | 0 | 6 | 0 | `%100` | GEÇER |
| `src/sayzek/stats/power.py` | 158 | 10 | 32 | 5 | `%92` | GEÇER |
| `src/sayzek/stats/tests.py` | 117 | 7 | 46 | 4 | `%93` | GEÇER |
| `src/sayzek/store/__init__.py` | 2 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/store/parquet_store.py` | 108 | 0 | 22 | 1 | `%99` | GEÇER |
| `src/sayzek/telemetry/__init__.py` | 4 | 0 | 0 | 0 | `%100` | GEÇER |
| `src/sayzek/telemetry/schema.py` | 66 | 3 | 12 | 1 | `%95` | GEÇER |
| `src/sayzek/telemetry/timer.py` | 22 | 0 | 2 | 0 | `%100` | GEÇER |
| **`src/sayzek/telemetry/writer.py`** | 85 | 12 | 18 | 5 | **`%83`** | **ALTINDA (`< %85`)** |
| **TOPLAM (kod + scripts)** | **7083** | **431** | **2124** | **227** | **`%92`** | `scripts/` dahil genel toplam (`scripts/reproduce.py %63`, `bench_morph_analyzers.py %70` aşağı çekiyor) |

> [!WARNING]
> **Kapsam eşiği zorlanmıyor (`AUD-TST-02`):** [`pyproject.toml`](../../../../pyproject.toml) (`[tool.pytest.ini_options]`) ve `.github/workflows/ci.yml` içinde `--cov-fail-under=85` zorlaması yoktur; ayrıca `telemetry/writer.py` line+branch kapsamı `%83` ile `%85` hedefinin altındadır.

## 4. Faz 0 Denetimi (Görev 1.0) Regresyon Doğrulaması

Önceki denetimin ([`docs/reports/audit/faz0-gateway/07-final.md`](../faz0-gateway/07-final.md)) kapattığı `1 P0 + 9 P1 + Y7/Y8` bulgularının tamamı temiz kurulumda regresyon testleriyle yeniden doğrulandı:

- Komut: `uv run pytest tests/security/test_audit_phase2_security.py tests/unit/test_collect_resilience.py tests/unit/test_store_audit.py tests/unit/test_gateway_resilience.py tests/unit/test_gateway_performance.py tests/unit/test_gateway_stream_followups.py --no-cov -q`
- Sonuç: **`41 passed in 4.64s`** — Faz 0 bulgularında geriye gidiş (regresyon) yok. (Not: Ancak `Y8` eksik `usage` davranışı yeni eklenen `cascade/engine.py` yoluna taşınmamış olduğu için `AUD-ENG-03` yeni bulgu olarak açılmıştır.)

## 5. Dosya Bütünlüğü Anlık Özeti (`data/routebench/` LF vs. CRLF Gözlemi)

| Dosya | Disk SHA-256 (ham) | LF-normalize SHA-256 | Kayıtlı SHA-256 |
| :--- | :--- | :--- | :--- |
| `data/cache_eval/test/pairs.jsonl` | `c55f24bb...1f97dd` | `c55f24bb...1f97dd` | `c55f24bb...1f97dd` (`PREREG.md:135`) — EŞLEŞİYOR |
| `data/cache_eval/pairs_v1.jsonl` | `79bc786f...9230454` | `79bc786f...9230454` | `79bc786f...9230454` (`PREREG.md:127`) — EŞLEŞİYOR |
| `data/routebench/v1_draft.jsonl` | `b347ffea...b81ee69` *(CRLF)* | `21a291e3...732c725` | `21a291e3...732c725` (`DATASHEET.md:6`) — Windows CRLF farkı |
| `data/routebench/numeric_specs_v1.jsonl` | `1e9e8a22...a700f55` *(CRLF)* | `ef19f3c8...216e5e7` | `ef19f3c8...216e5e7` (`DATASHEET.md:7`) — Windows CRLF farkı |

---

### Uyarılar
- Windows checkout ortamında `.gitattributes` `eol=lf` tanımı bulunmadığından `data/routebench/*.jsonl` dosyaları diskte CRLF olarak yer almaktadır; doğrudan ham SHA-256 alan araçlar `DATASHEET.md` değerlerinden farklı özet görür.
- `uv run mypy --strict --explicit-package-bases scripts` çıktısında `pyproject.toml: note: unused section(s): module = ['sayzek.cli']` bilgi notu görülmektedir.

### Doğrulayamadıklarım
- Gerçek EVREN veya Kaggle uç noktalarına istek atılmamıştır; baseline yalnızca çevrimdışı/sahte testlerle ölçülmüştür.

### Test edilmeyen varsayımlar
- Linux (GitHub Actions runner) üzerinde `data/routebench/*.jsonl` dosyalarının LF satır sonuyla checkout edilip ham SHA-256'nın `DATASHEET.md` ile birebir eşleşeceği (yalnız Windows diskindeki `\r\n -> \n` dönüşümü ile doğrulandı).
