# 08 — Gece Otonom Çalışma Sonrası Karar Listesi (`2026-12-06`)

> **Durum:** 2026-12-06 gecesi proje sahibine bağlı olmayan tüm kod, test ve L1 yeniden üretim düzeltme işleri tamamlanıp ayrı dallarda **taslak (draft) PR** olarak açıldı (**0 EVREN token** harcandı). Aşağıdaki maddeler senin onayını veya insan işini bekliyor.

## Senden şunları yapmanı istiyorum

### 8.1 Açık PR'ların sırayla incelenip birleştirilmesi
Mevcut ve gece açılan PR'ların birleştirilmesini bekliyorum (hiçbiri ajan tarafından birleştirilmedi):

- [ ] **PR #31** (`feat/faz2-2.6-pool-loader`): Gerçek `train`/`dev` havuz yükleyicisi (CI `SUCCESS`).
- [ ] **PR #32** (`docs/prereg-rq3-workload`): `PREREG.md` RQ3/T08 tekrar oranı kilidi (`0,2` / `0,4` / `0,6` onaylıysa) (CI `SUCCESS`).
- [ ] **PR #34** (`exp/faz1-1.3-oracle-smoke`): 50 öğelik `train`-only duman koşusu + `qwen3-embedding-8b` token loglaması (CI `SUCCESS`).
- [ ] **PR #35** (`feat/faz1-1.3-oracle-labeling-pipeline`, **taslak**): Faz 1.3 oracle etiketleme boru hattı + üzerine yazma koruması (`build_oracle_labels`, `scripts/label_oracle.py`, CI `SUCCESS`).
- [ ] **PR #36** (`feat/faz1-1.4-1.5-dev-calibration-harness`, **taslak**): Sert Kapı 7 korumalı `dev` kalibrasyon ve `val` maliyet değerlendirme donanımı (`scripts/calibrate_dev.py`, CI `SUCCESS`).
- [ ] **PR #37** (`fix/aud-res-05-reproduce-l1`, **taslak**): `AUD-RES-05` (`scripts/reproduce.py` boş `runs/` + gateway `scores` + zaman damgası sırası).
- [ ] **Gece günlüğü PR'ı** (`docs/gece-gunlugu-2026-12-06`, **taslak**): Bu karar belgesi ve `2026-12-06` gece günlüğü.

### 8.2 Faz 1.3 Aşama 3 — Tam `train+val` oracle toplama onayı (`1.768` öğe)
PR #34 duman raporuna (`docs/reports/olcumler/2026-12-06-1.3-oracle-duman/README.md`) göre tam `train+val` (`1.768` öğe = `15.912` çağrı) tahmini **`~8,42M` ağırlıklı token** sürmektedir. Başlatmam için şu 3 tercihi ve `"başla"` komutunu vermeni istiyorum:

- [ ] `collect.concurrency`: güvenli **`1`** (~`63,4` saat / `2,64` gün, `0` hata) yoksa kontrollü **`2`** (iyimser ~`31,7` saat, `429 fair_share_limit_exceeded` görülürse otomatik/geri dönüşlü `1`)?
- [ ] `per_item_token_cap`: duman verisinden önerilen **`5.717`** (`1,2×` güvenlik payı, Phase 0 `1.776` alt sınırının yerine) kabul mü?
- [ ] `max_tokens`: `small`/`medium = 256` (`0/300` kesilme) ve `large (thinking=on) = 4096` (`5/150` kesilme) aynen korunsun mu (duman kayıtları yeniden kullanılır)?

### 8.3 `ADR-010` LLM Yargıç Seçimi ve `state_match` Eşiği (`AUD-RES-01`, `AUD-RES-09a`)
- [ ] [`docs/adr/0010-llm-judge-calibration.md`](../adr/0010-llm-judge-calibration.md): Üretici `deepseek-v4.1-flash` (`K10`) yargıç olamadığı için EVREN'deki kalan `laya`/`clef` modelleri üzerinde ≥ 100 soruluk kalibrasyon pilotu mu denensin, yoksa `comparison` (`rubric`) yalnızca insan etiketiyle mi puanlansın?
- [ ] `src/sayzek/scoring/oracle.py:15` (`TODO(karar)`): Ajan paketi (`state_match`) için oracle yeterlilik eşiği **`100.0`** (kesin durum eşleşmesi) olarak sabitlensin mi?

### 8.4 `ADR-007` ve `ADR-005` Kabul Kararları (`AUD-RES-09c`)
- [ ] [`docs/adr/0007-streaming-cascade-policy.md`](../adr/0007-streaming-cascade-policy.md): Durumunun `Taslak → Kabul Edildi` yapılması onaylı mı (dev kalibrasyonu sonrası eşiklerle)?
- [ ] [`docs/adr/0005-token-cost-and-gpu-seconds.md`](../adr/0005-token-cost-and-gpu-seconds.md): EVREN API (`gemma/qwen/glm`, token/kredi) ile Kaggle 2× T4 (`GPU-saniye` profilleme; `glm-5.3` çalıştırmaz) arasındaki iki-görünüm kıyas kuralı ve `qwen3-embedding-8b` fiyatının maliyet modeline nasıl yansıtılacağı (1.6 `TODO(ölçülecek)`) netleştirilip `Kabul Edildi` yapılsın mı?

### 8.5 Faz 1.4 Açık Tasarım Kararları (`TODO(karar)` / `AUD-RES-03`, `AUD-RES-09b`)
- [ ] `src/sayzek/sim/baselines.py:130`: `quality_cost_auc()` için sabit referans maliyet aralığı `[0, B1_referans]` veya açık sabit sınır ve paket bazlı makro ortalama ağırlık kuralı onaylı mı?
- [ ] `src/sayzek/router/routers.py` (`AUD-RES-09b`): Sentetik üretimdeki `[Kaynak N]` biçim etiketini eşleştiren kuralın `RuleRouter`'dan çıkarılması veya korunması (`dev` kalibrasyonundan önce karar verilmeli).

### 8.6 `AUD-ENG-07` Tasarım Sorusu (`normalize/turkish.py`)
- [ ] [`docs/reports/audit/faz1-snapshot/06-remediation.md`](../reports/audit/faz1-snapshot/06-remediation.md): `"100 TL"` vs `"100 tl"` para birimi büyük/küçük harf normalleştirmesi ve `NormalizeOptions(deasciify=True)` sessiz no-op yerine hata/uyarı davranışı nasıl olsun? (Bu karar verilene kadar `tests/audit/test_audit_findings_xfail.py` içindeki `xfail` bilerek açık tutuluyor.)

### 8.7 İnsan / Harici Donanım Görevleri (`1.2`, `1.10`, `1.6`)
- [ ] [05-faz1-veri-uretimi.md](05-faz1-veri-uretimi.md) §5.2–5.3: `D1` ve `D2` yayın onayı + haftalık doğrulama saatleri ve 200 soruluk kör doğrulama (`κ ≥ 0,80`).
- [ ] [06-bagimsiz-negatifler.md](06-bagimsiz-negatifler.md): `D1`/`D2` bağımsız CacheBench test negatiflerinin oluşturulup SHA-256 hash'inin sabitlenmesi (Sert Kapı 6: `guard/` modülü açılış kilidi).
- [ ] Faz 1.6 Kaggle 2× T4 `GPU-saniye` profilleme koşusu (izole ve amorti ölçüm).
