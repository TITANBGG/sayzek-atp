# Faz 1.8 · T03 Bölünme Bütünlüğü — TR-RouteBench v1 Taslağı

- **Tarih:** 2026-12-04
- **Girdi:** `data/routebench/v1_draft.jsonl` (SHA-256 `21a291e3304a6a099b112048f492b3515f74d602bf6c42319199c8924732c725`, `2944` öğe)
- **Komut:** `uv run python scripts/audit_splits.py --split-input data/routebench/v1_draft.jsonl --out-dir <geçici> --seed 42 --mode strict` (`make test-leakage` ile aynı)
- **Sonuç:** `strict` modda geçti; `0` sızıntı, `0` bileşen/pay/oran ihlali, `0` uyarı. Ayrıntı: [`split_audit_report.md`](split_audit_report.md), [`split_audit_report.json`](split_audit_report.json).
- **Bölünme sabitlemesi:** [`data/routebench/split_manifest_v1_draft.json`](../../../../data/routebench/split_manifest_v1_draft.json) (`1456 / 312 / 1176`).
- **Kapsam dışı:** EVREN `qwen3-embedding-8b` yakın kopya katmanı bu koşuda çalıştırılmadı (rapor `koşulmadı` yazar). Aynı taslak üzerinde daha önce yapılan EVREN koşusunun sonucu (`0`) yalnızca `docs/phases/faz-1.md` 1.2 notunda kayıtlıdır; o koşunun rapor dosyası depoda yoktur.
- **Geçerlilik:** Veri hâlâ `draft`. İnsan doğrulaması veya `AUD-RES-07` düzeltmesiyle veri yeniden üretilirse bu rapor geçersizleşir; yeni sürüm için bölünme yeniden sabitlenir ve denetim tekrarlanır.
