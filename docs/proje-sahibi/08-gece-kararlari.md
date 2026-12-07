# 08 — Gece Otonom Çalışma Sonrası Karar Listesi (`2026-12-06`)

> **Durum:** 2026-12-06 gecesi proje sahibine bağlı olmayan tüm kod, test ve L1 yeniden üretim düzeltme işleri tamamlanıp ayrı dallarda **taslak (draft) PR** olarak açıldı (**0 EVREN token** harcandı). Aşağıdaki maddeler senin onayını veya insan işini bekliyor.

## Senden şunları yapmanı istiyorum

### 8.1 Açık PR'ların sırayla incelenip birleştirilmesi
Mevcut ve gece açılan PR'ların birleştirilmesini bekliyorum (hiçbiri ajan tarafından birleştirilmedi):

- [x] **PR #31** (`feat/faz2-2.6-pool-loader`): Gerçek `train`/`dev` havuz yükleyicisi (CI `SUCCESS`). *(Birleştirildi)*
- [x] **PR #32** (`docs/prereg-rq3-workload`): `PREREG.md` RQ3/T08 tekrar oranı kilidi (`0,2` / `0,4` / `0,6` onaylıysa) (CI `SUCCESS`). *(Birleştirildi)*
- [x] **PR #34** (`exp/faz1-1.3-oracle-smoke`): 50 öğelik `train`-only duman koşusu + `qwen3-embedding-8b` token loglaması (CI `SUCCESS`). *(Birleştirildi)*
- [x] **PR #35** (`feat/faz1-1.3-oracle-labeling-pipeline`, **taslak**): Faz 1.3 oracle etiketleme boru hattı + üzerine yazma koruması (`build_oracle_labels`, `scripts/label_oracle.py`, CI `SUCCESS`). *(Birleştirildi)*
- [x] **PR #36** (`feat/faz1-1.4-1.5-dev-calibration-harness`, **taslak**): Sert Kapı 7 korumalı `dev` kalibrasyon ve `val` maliyet değerlendirme donanımı (`scripts/calibrate_dev.py`, CI `SUCCESS`). *(Birleştirildi; inceleme düzeltmeleri uygulandı)*
- [x] **PR #37** (`fix/aud-res-05-reproduce-l1`, **taslak**): `AUD-RES-05` (`scripts/reproduce.py` boş `runs/` + gateway `scores` + zaman damgası sırası). *(Birleştirildi)*
- [x] **Gece günlüğü PR'ı** (`docs/gece-gunlugu-2026-12-06`, **taslak**): Bu karar belgesi ve `2026-12-06` gece günlüğü. *(PR #38 birleştirildi)*
- [x] **`2026-12-07` Entegrasyon Paketi (PR #42, #40, #45, #43, #41, #44, #46, #47, #48, #49):** Tüm onaylı PR'lar sırayla `main`'e birleştirildi (`merge commit`); ayrıntılı kayıt ve `2026-12-07` kararları [11-kararlar-2026-12-07.md](11-kararlar-2026-12-07.md) içindedir.

### 8.2 Faz 1.3 Aşama 3 — Tam `train+val` oracle toplama onayı (`1.768` öğe)
PR #34 duman raporuna (`docs/reports/olcumler/2026-12-06-1.3-oracle-duman/README.md`) göre tam `train+val` (`1.768` öğe = `15.912` çağrı) tahmini **`~8,42M` ağırlıklı token** sürmektedir. Başlatmam için şu 3 tercihi ve `"başla"` komutunu vermeni istiyorum:

- [x] `collect.concurrency`: **`1`** seçildi (`collect.py` sabit `Semaphore(concurrency)` kullandığından güvenli yol; ~`63,4` saat).
- [x] `per_item_token_cap`: **`5.717`** kabul edildi (`1,2×` güvenlik payı → `10.107.656`).
- [x] `max_tokens`: `small`/`medium = 256` (`0/300` kesilme) ve `large (thinking=on) = 4096` korundu *(5/150 kesilme boş `response_text` ile düşünme döngüsü olarak doğrulandı; duman kayıtları yeniden kullanılır)*.

### 8.3 `ADR-010` LLM Yargıç Seçimi ve `state_match` Eşiği (`AUD-RES-01`, `AUD-RES-09a`)
- [x] [`docs/adr/0010-llm-judge-calibration.md`](../adr/0010-llm-judge-calibration.md): EVREN `/v1/models` ile `laya`/`clef` modellerinin `task: "decision"` olduğu doğrulandı; önce ≥ 100 öğelik insan puanlı `comparison` seti hazırlanıp bağımsız adaylar ona göre sınanacak, yoksa yalnızca insan etiketi kullanılacak.
- [x] `src/sayzek/scoring/oracle.py` (`state_match`): Ajan paketi (`state_match`) için oracle yeterlilik eşiği **`100.0`** olarak sabitlendi.

### 8.4 `ADR-007` ve `ADR-005` Kabul Kararları (`AUD-RES-09c`)
- [x] [`docs/adr/0007-streaming-cascade-policy.md`](../adr/0007-streaming-cascade-policy.md): `Kabul Edildi (2026-12-06)` yapıldı (eşikler `dev` kalibrasyonundan ayrı belirlenir).
- [x] [`docs/adr/0005-token-cost-and-gpu-seconds.md`](../adr/0005-token-cost-and-gpu-seconds.md): `Kabul Edildi (2026-12-06)` yapıldı (`qwen3-embedding-8b` fiyatı `TODO(ölçülecek)` olarak korundu).

### 8.5 Faz 1.4 Açık Tasarım Kararları (`TODO(karar)` / `AUD-RES-03`, `AUD-RES-09b`)
- [x] `src/sayzek/sim/baselines.py`: `quality_cost_auc()` sabit `[0, B1]` referans maliyet aralığına ve `PREREG §3` makro ağırlıklı `macro_mean_score` alanına geçirildi.
- [x] `src/sayzek/router/routers.py` (`AUD-RES-09b`): Sentetik üretimdeki `[Kaynak N]` biçim ipucu `RuleRouter`'dan çıkarıldı.

### 8.6 `AUD-ENG-07` Tasarım Sorusu (`normalize/turkish.py`)
- [x] [`docs/reports/audit/faz1-snapshot/06-remediation.md`](../reports/audit/faz1-snapshot/06-remediation.md): Korumalı para birimi `lowercase=True` iken tutarlı biçimde küçük harfe çevrilir, `turkish_casefold` `i\u0307` kalıntısını temizler ve `NormalizeOptions(deasciify=True)`/`stem=True` çağrılabilir yoksa `ValueError` yükseltir (`xfail` kaldırıldı).

### 8.7 İnsan / Harici Donanım Görevleri (`1.2`, `1.10`, `1.6`)
- [ ] [05-faz1-veri-uretimi.md](05-faz1-veri-uretimi.md) §5.2–5.3: `D1` ve `D2` yayın onayı + haftalık doğrulama saatleri ve 200 soruluk kör doğrulama (`κ ≥ 0,80`).
- [ ] [06-bagimsiz-negatifler.md](06-bagimsiz-negatifler.md): `D1`/`D2` bağımsız CacheBench test negatiflerinin oluşturulup SHA-256 hash'inin sabitlenmesi (Sert Kapı 6: `guard/` modülü açılış kilidi).
- [ ] Faz 1.6 Kaggle 2× T4 `GPU-saniye` profilleme koşusu (izole ve amorti ölçüm).
