# Faz 0 Gateway ve Veri Hattı Denetimi — Aşama 4: Değişmez Çıktı Deposu ve Manifest Bütünlüğü

- **Tarih:** 2026-12-03
- **Branch:** `audit/faz0-gateway` (`PR #1`)
- **Kapsam:** Yalnız Faz 1 Görev 1.0 Aşama 4 (`src/sayzek/store/`, `src/sayzek/manifest.py`, `D1`–`D5`)
- **Ortak Kural:** P1 bulgular (`D3`, `D4`) için önce başarısız test commit'i, ardından düzeltme commit'i atıldı; ilk seferde geçen `D1`, `D2`, `D5` kod değiştirilmeden `doğrulandı` olarak kaydedildi.

## 1. Ortam ve Kontrol Paketi (`K`) Özeti

| Kontrol | Başlangıç (`295c7d0`) | Son Durum (`93ec27e`) |
| :--- | :--- | :--- |
| `uv run ruff check src tests scripts` | PASS | PASS |
| `uv run ruff format --check src tests scripts` | PASS (`74` dosya) | PASS (`75` dosya) |
| `uv run mypy src/sayzek` | PASS (`29` dosya) | PASS (`29` dosya) |
| `uv run mypy --strict --explicit-package-bases scripts` | PASS (`10` dosya) | PASS (`10` dosya) |
| `uv run pytest -m "not contract and not pilot" -q` | PASS (`228 passed, 9 deselected`) | PASS (`233 passed, 9 deselected`) |
| `uv run pytest tests/contract -q` | PASS (`6 passed`) | PASS (`6 passed`) |

## 2. D1–D5 Özet Tablosu

| Kimlik | Konu | Hüküm | Önem | Kanıt Testi (`tests/unit/test_store_audit.py`) | Test Commit | Düzeltme Commit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **D1** | Var olan kaydın üzerine yazma reddi (süreç içi ve dış dosya) | `doğrulandı` | — | `test_d1_overwrite_rejected_in_process_and_for_external_file` | `93ec27e` | — |
| **D2** | Boş Parquet tablosu okuma ve yazma davranışı | `doğrulandı` | — | `test_d2_empty_parquet_table_read_and_write_behavior` | `93ec27e` | — |
| **D3** | Yarıda kalan yazmada kısmi/bozuk dosya kalmaması | `bulgu` (kapatıldı) | **P1** | `test_d3_interrupted_write_leaves_no_partial_file_and_allows_retry` | `7fd872a` | `57728cf` |
| **D4** | İçerik veya `content_hash` kurcalamasının okumada yakalanması | `bulgu` (kapatıldı) | **P1** | `test_d4_tampered_record_content_or_hash_detected_on_read` | `7fd872a` | `57728cf` |
| **D5** | Manifest alanları (`revision`, `config_sha256`, `git_commit`) ve Sert Kapı 8 | `doğrulandı` | — | `test_d5_manifest_required_fields_and_hard_gate_8_revision_change` | `93ec27e` | — |

## 3. Bulgu ve Doğrulama Ayrıntıları

### D3 — Yarıda Kalan Parquet Yazımında Kısmi Dosya Riski (`P1`, Kapatıldı)
- **Kanıt (`7fd872a`):** Düzeltme öncesinde `pq.write_table(table, target)` doğrudan hedef Parquet dosyasına yazıyordu; yazım ortasında `OSError` oluştuğunda yarım kalmış bozuk dosya `store.exists(key)` olarak görünmeye devam ediyor ve sonraki yeniden denemeyi engelliyordu.
- **Düzeltme (`57728cf`):** `src/sayzek/store/parquet_store.py` içinde `put()` önce kardeş geçici dosyaya (`<hedef>.<uuid>.tmp`) yazacak, ardından üzerine yazmayı engelleyen `os.link` (desteklenmeyen dosya sistemlerinde `target.exists()` kontrolü sonrası `os.replace`) ile atomik olarak taşıyacak biçimde güncellendi; hata durumunda geçici dosya `finally`/`except BaseException` içinde silinir.

### D4 — Kurcalanan İçerik ve Anahtar Uyumsuzluğu Doğrulaması (`P1`, Kapatıldı)
- **Kanıt (`7fd872a`):** Düzeltme öncesinde hedef `.parquet` içindeki `response_text` veya `content_hash` alanı dışarıdan değiştirildiğinde `get()` ve `iter_all()` sessizce kurcalanmış veriyi döndürüyordu.
- **Düzeltme (`57728cf`):** `OutputRecord` ve `_PARQUET_SCHEMA` içine `record_sha256` alanı eklendi (`compute_record_sha256`), `StoreIntegrityError(ValueError)` tanımlanıp `sayzek.store` dışa aktarımına eklendi (`src/sayzek/store/__init__.py`). Hem `get()` hem `iter_all()`, `_validate_loaded_record` ile dosya adı/`content_hash` uyumunu ve `record_sha256` özetini doğrulamadan kayıt döndürmez (eski `record_sha256=None` kayıtları yalnızca `content_hash == dosya kökü` kontrolüne tabi tutulur).

### D1, D2 ve D5 — Doğrulanan Kontroller (`93ec27e`)
- **D1:** Aynı süreçte tekrarlanan `put()` ve dışarıdan yerleştirilmiş `.parquet` dosyası `ImmutableWriteError` ile reddedilir; mevcut dosya değiştirilmez.
- **D2:** 0 satırlı `_PARQUET_SCHEMA` Parquet dosyası `get()` çağrısında `None`, `iter_all()` çağrısında `[]` döner; `exists()` `True` kaldığı için `put()` üzerine yazmayı `ImmutableWriteError` ile reddeder.
- **D5:** `create_manifest` `models[].revision`, `config_sha256` ve `git_commit` alanlarını doldurur; yapılandırma değişikliği yeni `run_id` üretir ve model revizyonu değişimi `collect_outputs` içinde `RevisionDriftError` (Sert Kapı 8) ile yeni koşu açtırır.

## 4. Açık P0/P1 Listesi

- `yok` (`D3` ve `D4` test + düzeltme commit'leriyle kapatıldı).

## 5. Sonraki Aşamalara Devredilen Maddeler

1. Eski/haricî araçlarca `record_sha256=None` ile üretilmiş arşiv Parquet dosyaları varsa `content_hash` dışında yük bütünlüğü koruması yalnızca yeni `put()` kayıtları için geçerlidir.
2. Performans ve gecikme bütçesi ölçümleri (Aşama 6 kapsamı).

## 6. Aşama 4 Kararı

**PASS** — `D3` ve `D4` (`P1`) atomik yazma ve bütünlük doğrulamasıyla kapatıldı; `D1`, `D2` ve `D5` doğrulandı; açık P0/P1 bulgu yok.
