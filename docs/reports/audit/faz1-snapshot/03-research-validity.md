# Faz 1 Anlık Fotoğrafı — 03 Araştırma Geçerliliği Denetimi

Bu rapor; araştırma sorularının (`RQ1–RQ4`) deneysel geçerliliğini, puanlayıcı ve istatistik fonksiyonlarının doğruluğunu, maliyet ve gecikme ölçüm protokollerini ve L1/L2 tekrarlanabilirliği kanıtlarla inceler.

---

## 1. İstatistik Fonksiyonlarının Doğrulanması (Hypothesis + Kapalı Form Kanıtı)

`tests/audit/test_audit_properties.py` (`5 passed`, Hypothesis `max_examples=50`) ile tüm çekirdek istatistik fonksiyonları bağımsız referans/kapalı form özellikleriyle doğrulanmıştır:
- `paired_bootstrap_ci` (`src/sayzek/stats/tests.py:45`): Sabit eşleştirilmiş farkta GA tek noktaya çöker (`|mean - offset| < 1e-9`).
- `mcnemar_test` (`tests.py:124`): Küçük uyumsuzluklarda (`b + c <= 20`) kesin iki yönlü binom toplamıyla (`1e-12` hassasiyetle) birebir eşleşir *(yüksek `exact_threshold` overflow hatası hariç: `AUD-ENG-08`)*.
- `holm_correction` (`tests.py:159`): Sonuçlar `[0, 1]` içinde kalır, ham p-değerinden küçülmez ve sıra kararını korur.
- `anova_icc` (`src/sayzek/stats/power.py:66`): Dengeli kümelerde kapalı form `(MSB - MSW) / (MSB + (m - 1)*MSW)` ile `1e-9` içinde eşleşir.
- `binary_auroc` (`src/sayzek/sim/baselines.py:64`) & `cohen_kappa` (`src/sayzek/stats/agreement.py:7`): Pozitif ölçekleme altında değişmez (`AUD-ENG` alt-normal float sınırı hariç), ters işarette `auroc(s) + auroc(-s) == 1.0`, özdeş etiketlerde `kappa == 1.0`. *(Not: `paired_bootstrap_ci`, `binary_auroc` ve `anova_icc` `NaN`/`inf` girdi doğrulaması yapmaz.)*

---

## 2. Doğrulanan Araştırma Geçerliliği Bulguları (`AUD-RES-*`)

### AUD-RES-01
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P0`
- **Konum:** `src/sayzek/sim/b0_b1.py:107-119` (`score_item`), `src/sayzek/sim/collect.py:717-722, 808`, `src/sayzek/store/parquet_store.py:25-44` (`OutputRecord`)
- **Sorun / kök neden / tetikleyici / etki:** `score_item()` yalnızca `em_f1`, `numeric` ve `label` türlerini puanlar; `rubric` ve `state_match` için `NotImplementedError` fırlatır. `data/routebench/v1_draft.jsonl` (`2.944` öğe) içindeki `652` `comparison` (`rubric`, `%22,1`) ve `328` `agent` (`state_match`, `%11,1`) öğesi = **`980` öğe (`%33,3`)** çevrimdışı simülatörde doğrudan çöküyor. Ek olarak `collect.py:717-722` `agent_spec["tools"]` alanını `/v1/chat/completions` gövdesine eklemiyor ve `OutputRecord` şemasında `tool_calls`, `logprobs` ve `cached_tokens_in` sütunları yok — yani gerçek depo kayıtları üzerinden çevrimdışı `B4` cascade ve `agent` simülasyonu bugün çalıştırılamaz.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_01_score_item_rubric_and_state_match --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `ADR-010` kalibrasyonlu `rubric` yargıç puanlayıcısını + deterministik `state_match` puanlayıcısını ekleyin; `OutputRecord` şemasını `tool_calls_json`, `logprobs_json` ve `cached_tokens_in` alanlarıyla genişletip `collect.py` içine `agent_spec["tools"]` gönderimini bağlayın. Doğrulama: `test_aud_res_01_score_item_rubric_and_state_match`.

### AUD-RES-02
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/scoring/oracle.py:10-15, 63` (`oracle_label`, `DEFAULT_SCORER_THRESHOLDS`)
- **Sorun / kök neden / tetikleyici / etki:** Satır 63 `verdicts[0] and not verdicts[1]` kontrolü yaparak Faz 0'dan kalma iki katmanlı varsayımı korur; Faz 1'in üç katmanlı yapısında `(small=False, medium=True, large=False)` veya `(True, True, False)` monoton olmayan öğeleri `non_monotonic=False` diye kaçırır. Ayrıca `DEFAULT_SCORER_THRESHOLDS` içinde `"state_match"` tanımlı değildir (varsayılan `100.0` alır).
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_02_oracle_label_three_tier_non_monotonic --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `any(verdicts[i] and not verdicts[i + 1] for i in range(len(verdicts) - 1))` kullanın ve `"state_match": 100.0` ekleyin. Doğrulama: `test_aud_res_02_oracle_label_three_tier_non_monotonic`.

### AUD-RES-03
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/sim/baselines.py:94-119, 232, 277, 355, 459, 535-570`
- **Sorun / kök neden / tetikleyici / etki:** (1) `run_offline_baselines` `B6_oracle`'ı doğrudan `pareto_frontier()` ve `quality_cost_auc()` içine sokarak gerçekçi yönlendiricileri Pareto sınırından eliyor; (2) `quality_cost_auc()` sabit referans maliyet aralığı yerine uç noktalar arası `span` bölmesi yaptığı için ucuz nokta eklemek AUC'yi düşürüyor (`len < 2` ise `0.0` uçurumuna düşüyor); (3) `mean_score` `PREREG.md` §3 trafik ağırlıklı makro ortalama yerine ağırlıksız öğe ortalaması alıyor; (4) `B3a` gerçek RouteLLM değil, `RuleRouter`/`EmbeddingLogisticRouter` olarak etiketleniyor; (5) `compute_oracle_table` 3 tekrarı değerlendirirken `evaluate_routed_policy` yalnızca `repeat_idx=0` okuyor ve `gpu_seconds_*` kısmi alt küme toplamını tam veri gibi yazıyor.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_03_pareto_excludes_oracle --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `B6_oracle`'ı Pareto sınırından çıkarın, sabit referans maliyet aralığı + makro trafik ağırlığı kullanın ve çok tekrarlı ortalama değerlendirme ekleyin. Doğrulama: `test_aud_res_03_pareto_excludes_oracle`.

### AUD-RES-04
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/sim/sizing.py:55-86`, `src/sayzek/stats/power.py:106, 109-158`
- **Sorun / kök neden / tetikleyici / etki:** `final_test_size_from_val()` iki kritik hataya sahiptir: (1) `paired_non_inferiority_power()` çağrısında `planned_test_size` geçirmediği için Faz 0 değeri `440` sabit kalır ve K3 (~1.172) altında `reporting_mode` neredeyse her zaman hatalı biçimde `"diff_plus_ci"` döner; (2) tekil `correct_threshold=100.0` varsayıldığı için `em_f1`/`rubric` öğelerinde `[80, 100)` puanları yanlışlıkla "yanlış" sayılır ve `discordance_rate` şişer (Sert Kapı 3 riski). Ayrıca tek-elemandan oluşan bileşenlerde (`m=1`) `anova_icc()` çöker ve eşit-küme DEFF dengesiz kümede DEFF'i ~%5 düşük kestirir.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_04_sizing_uses_per_scorer_threshold --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `paired_non_inferiority_power` içine öğe bazlı `correct_threshold` veya paket eşikleri geçirin ve `planned_test_size` parametresini K3 hedefine göre dışarıdan alın. Doğrulama: `test_aud_res_04_sizing_uses_per_scorer_threshold`.

### AUD-RES-05
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `scripts/reproduce.py:15-60, 109-124`
- **Sorun / kök neden / tetikleyici / etki:** (1) Temiz git checkout'unda `runs/` boş olduğu için `make reproduce` / `scripts/reproduce.py` **çıkış kodu `1`** ile başarısız olur (`L1 ≤ 15 dk` sözü karşılanmıyor); (2) `reproduce_run()` `AVG(CAST(scores.score AS DOUBLE))` sorgusuyla gateway telemetri dosyalarında (`scores: {}`) DuckDB `BinderException` ile çöker; (3) `_latest_run_dir()` sözlüksel isim sıralaması yapar (ör. `pilot-*` dizini tarihli dizinlerin önüne geçer); (4) Yalnızca tek bir `telemetry.jsonl` üzerinden `reproduced_b0_b1` üretir; B2–B6, Pareto/AUC, AUROC, paket kırılımı, bootstrap/McNemar/Holm veya Parquet deposunu doğrulamaz.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_05_reproduce_handles_gateway_telemetry --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** Boş/temiz depoda committed fixture veya sıfır-çöküşlü yönlendirme sağlayın, `telemetry` + değişmez Parquet deposunu birlikte okuyup B0–B6 ve tüm RQ1 istatistiklerini üretin. Doğrulama: `test_aud_res_05_reproduce_handles_gateway_telemetry`.

### AUD-RES-06
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/manifest.py:20-28, 51-70, 111-114`, `configs/models.yaml:3-4, 11-14, 28-57`, `src/sayzek/sim/b0_b1.py:200-207`, `src/sayzek/sim/collect.py:706-713`
- **Sorun / kök neden / tetikleyici / etki:** (1) `RunManifest.ModelEntry` token birim fiyatlarını (`price_per_1m_in/out_usd`) kaydetmez ve `RunManifest` `configs/models.yaml` SHA-256 özetini tutmaz; fiyat değiştiğinde geçmiş maliyet tabloları sessizce uyumsuzlaşır; (2) `models.yaml` içindeki `defaults.extra_body` (`enable_thinking: false`) değişmez depo `compute_output_key()` anahtarına dahil değildir, ayar değişirse eski kayıtlarla sessiz anahtar çakışması doğar; (3) `models.yaml` `*_usd` alanlarında aslında EVREN Kredisi (`CR`) tutar ve peak `×2` / `%3` önbellek indirimini hesaba katmaz; (4) `build_run_id()` 1 saniyelik çözünürlük kullanır (`b0_b1.py:398-402` `exist_ok=True` ile aynı saniyede açılan koşularda `telemetry.jsonl` üzerine ekleme yapar).
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_06_manifest_tracks_model_prices --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `ModelEntry`'ye fiyat + para birimi (`currency: "CR"`) ve `RunManifest`'e `models_yaml_sha256` ekleyin; `collect.py`/`b0_b1.py` içinde `defaults.extra_body` bilgisini `sampling_params` içine katın. Doğrulama: `test_aud_res_06_manifest_tracks_model_prices`.

### AUD-RES-07
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `src/sayzek/sim/routebench.py:723-747, 904-980, 1507, 1586-1589`, `data/routebench/numeric_specs_v1.jsonl`, `data/routebench/v1_draft.jsonl`
- **Sorun / kök neden / tetikleyici / etki:** (1) `validate_numeric_spec()` formülün beyan edilen tüm değişkenleri kullanıp kullanmadığını denetlemez: `numeric_specs_v1.jsonl` içindeki **`246` varyantın `33`'ünde (`%13,4`) kullanılmayan değişken vardır** — örn. `num-005 (easy)` promptta kademeli `{ikinci_kg}` tanımlar ama formül bunu tamamen yok sayar; ayrıca `v1_draft.jsonl`'da `gold_answer == "0"` olan `6` sayısal öğe mevcuttur. (2) `validate_agent_payload()` OpenAI `{"type": "function", "function": ...}` sarmalı yerine düz araç şeması kaydeder ve `initial_state != expected_final_state` kontrolü yapmaz (`rb1-agn-045-04` etkisiz/no-op görev). (3) `routebench.py:1586-1589` yakın kopya onarımından ÖNCE checkpoint dosyasını siler. (4) `v1_draft.jsonl` Windows checkout'unda CRLF ile gelir; `DATASHEET.md` SHA-256 özetiyle ham bayt bazında uyuşmaz.
- **KANIT:** `uv run pytest tests/audit/test_audit_findings_xfail.py::test_aud_res_07_routebench_numeric_specs_all_variables_used --no-cov -q` → `1 xfailed`.
- **Düzeltme önerisi:** `validate_numeric_spec()` içine zorunlu AST değişken kullanım denetimi + `num-005` onarımı, ajan araç şemasına OpenAI sarıcısı, `initial_state != expected_final_state` kuralı ve `.gitattributes` `*.jsonl text eol=lf` ekleyin. Doğrulama: `test_aud_res_07_routebench_numeric_specs_all_variables_used`.

### AUD-RES-08
- **Durum:** `DOĞRULANDI`
- **Öncelik:** `P1`
- **Konum:** `data/cache_eval/reports/morph_test_v1.md:24`, `docs/adr/0009-morphological-analyzer.md:107, 119-121, 140-141`, `PREREG.md:13, 150`
- **Sorun / kök neden / tetikleyici / etki:** `ADR-009` kapsamında kabul edilen `lightweight_rule` v2 (ve yedekler `zeyrek`/`zemberek`) bağımsız `cache_eval/test` üzerinde `yeniden_ifade` gerçek parafraz çiftlerinin **`17/17`'sini (`%100`, `%95` GA `[%81,6; %100]`)** yanlış veto etmiştir. Mevcut tam-imza karşılaştırma tasarımı üretime alınırsa `RQ2 ≥ %60` parafraz isabet hedefi matematiksel olarak başarısız olur (`~%0` parafraz isabeti; yalnızca `yazim_farki` `0/8` geçer). Ayrıca tüm analizörlerin `60/60` tuzağı yakalaması test çiftlerinde tavan etkisi olduğunu gösterir.
- **KANIT:** `uv run pytest tests/unit/test_cache_eval_data.py::test_morph_test_report_matches_frozen_prereg --no-cov -q` ve [`data/cache_eval/reports/morph_test_v1.md:24`](../../../../data/cache_eval/reports/morph_test_v1.md#L24) → `yeniden_ifade 17/17 (%100.0)` raporlu bulgu.
- **Düzeltme önerisi:** `ADR-006` tasarımında tam imza eşitliği yerine yalnızca açık çelişki (olumsuzluk/kişi/zaman/sayı farkı) varsa veto uygulayan seçici guard politikası tanımlayın ve Faz 2'de TR-CacheBench v1 ile yeniden ölçün. Doğrulama: Faz 2 RQ2 parafraz `≥ %60` + sert negatif `≤ %2` testi.

### AUD-RES-09
- **Durum:** `DOĞRULANDI` *(katalog ve protokol incelemesi)*
- **Öncelik:** `P1`
- **Konum:** `docs/adr/0010-llm-judge-calibration.md:7`, `docs/adr/0004-model-server.md:9,17,35,46,64`, `docs/adr/0005-token-cost-and-gpu-seconds.md:7-21`, `PREREG.md:9,23-24`, `src/sayzek/router/routers.py:22`
- **Sorun / kök neden / tetikleyici / etki:** Deney tasarımındaki 4 yapısal geçerlilik darboğazı bir aradadır: (1) `deepseek-v4.1-flash` (`K10`) RouteBench'i ürettiği için `ADR-010:7` yargıç kümesinden çıkarıldı; geriye EVREN'de sınanmamış yalnız `laya` ve `clef` kaldı (onaylı LLM yargıcı yok). (2) `v1_draft.jsonl` %100 tek-LLM sentetiktir ve `RuleRouter` (`routers.py:22`) `[Kaynak 1]` biçim etiketini özellik olarak kullandığı için sentetik biçim sızıntısı riski taşır. (3) EVREN `GPU-saniye` vermez; Kaggle 2× T4 `glm-5.3` çalıştıramaz (`ADR-004:9,17`) — bu da `PLAN.md:19`'daki aynı modelde iki maliyet görünümünü imkânsız kılar, ayrıca `B1` thinking-on çıktısı `small`'un ~37×'idir (`PREREG.md:24`). (4) EVREN farklı `system_fingerprint` kopyalarını sabitlemez (`ADR-004:35`) ve pilotta `large` `%8` `503`/`429` hatası vermiştir (`PREREG.md:85`).
- **KANIT:** `uv run python -c "import yaml; d=yaml.safe_load(open('configs/models.yaml', encoding='utf-8')); print({k: (v['name'], v.get('gpu_sec_profile')) for k, v in d['tiers'].items()})"` → hiçbir katmanda `gpu_sec_profile` yoktur ve tüm EVREN modelleri `gemma/qwen/glm` + `deepseek` haricinde kalibrasyonlu yargıç bulundurmaz.
- **Düzeltme önerisi:** `ADR-010` için `laya`/`clef`/insan kalibrasyon pilotu kararını netleştirin; `RuleRouter`'dan sentetik `[Kaynak N]` biçim regexini çıkarın; `ADR-005` + `PLAN.md` içinde EVREN/Kaggle model farkı kısıtını ve `B1` thinking-off duyarlılığını raporlama kuralına bağlayın. Doğrulama: Faz 1.3 oracle + `ADR-005`/`ADR-010` kabul testleri.

---

## 3. Eksik Maliyet Kalemleri ve Gecikme Protokolü Özeti

1. **Eksik maliyetler:** `baselines.py:167-170,288,363` içinde (a) yönlendirici CPU/model maliyeti, (b) `qwen3-embedding-8b` çağrı maliyeti (`ADR-003`), (c) guard maliyeti, (d) başarısız/iptal cascade hop yeniden denemeleri, (e) peak `×2` tarifesi ve `%3` önbellek indirimi (`PREREG.md:110`), (f) `GPU-saniye` profili yoktur.
2. **Gecikme protokolü:** Canlı 5-tekrarlı warm-up sonrası ölçüm ve TTFT vs toplam süre ayrımı henüz yapılmamıştır. Ayrıca **P2 `Y5`** çözülmeden SSE akışında `stage_ms.upstream` istemci tüketim hızıyla kirlenmektedir ve EVREN `qwen3-embedding-8b` `730 ms` bütçesi tek başına `small` yanıt süresine (`~0,9 s`) yakındır (`ADR-003:40`, `ADR-004:27`).

---

### Uyarılar
- `scripts/morph_eval.py:39` doğrudan `scripts/bench_morph_analyzers.py`'deki `wilson_ci`'yi içe aktarmakta olup `AUD-ENG-08` uyarınca bu yardımcı henüz `src/sayzek/stats/` altında değildir.

### Doğrulayamadıklarım
- `data/routebench/v1_draft.jsonl` (`2.944` öğe) içindeki insan doğrulama kalitesi ve iki hakem `κ` uyumu henüz insan değerlendirmesi yapılmadığı için ölçülemedi.

### Test edilmeyen varsayımlar
- `paired_non_inferiority_power` (`power.py:149-150`) alternatif hipotez altında gerçek farkın sıfır (`Δ = 0`) olduğunu varsayar.
