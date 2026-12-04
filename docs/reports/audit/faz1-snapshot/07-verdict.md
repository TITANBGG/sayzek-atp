# Faz 1 Anlık Fotoğrafı — 07 Bağımsız Karar ve Değerlendirme (`Verdict`)

> [!NOTE]
> Bu belge puan tablosu üretmez; yalnızca `main@4f33cc6` itibarıyla doğrulanmış kanıtlara dayanarak mühendislik güvenilirliği, araştırma kanıtlanabilirliği ve sistem bütünlüğü hakkında net bir teknik hüküm verir.

---

## 1. Üç Ana Soruya Kanıta Dayalı Yanıtlar

### 1) Mühendislik: Mevcut `IMPLEMENTED` bileşenler senior düzeyde güvenilir mi?
- **Kısa yanıt:** **Çekirdek veri/iptal altyapısı yüksek kaliteli, ancak uçtan uca üretim/deney ağ geçidi henüz senior güvenilirlik eşiğinin altındadır — yakın ama eksik.**
- **Olumlu kanıtlar:** `store/parquet_store.py` (`%99` dal kapsamı), `manifest.py` (`%100`), `stats/*` (`%92–100`), `gateway/auth.py` (`%97`) ve istemci kopmasında iptal/yarım-yanıt engelleme mekanizmaları sıfır modül döngüsü, `mypy --strict` uyumu ve `1/10/50/100` eşzamanlılıkta sıfır sızan async görev ile son derece sağlamdır (`00-baseline.md`, `test_audit_concurrency.py`).
- **Senior bariyeri aşamayan somut açıklar:**
  1. Telemetri yazım hatası tamamlanmış HTTP `200` yanıtını HTTP `500`'e çeviriyor (fail-open değil: `AUD-ENG-02`).
  2. Varsayılan pass-through yolunda hâlâ `S4` eşzamanlı bütçe rezervasyonu yok (`AUD-SEC-02`); cascade yolunda ise `max_tokens` doğrulama eksikliği HTTP `500` ve negatif bütçe atlatmasına yol açıyor (`AUD-SEC-01`), ayrıca `Y8` eksik `usage` koruması cascade'e taşınmamış (`AUD-ENG-03`).
  3. `gateway/app.py:886` import anında CWD/env okuyor; `load_runtime_config()` YAML'dan cascade ayarlarını okumuyor (`AUD-ENG-04`).
  4. `telemetry/writer.py` `%83` dal kapsamıyla `%85` hedefinin altında; CI `pilot` testlerini sessizce atlıyor (`AUD-TST-01`).

### 2) Araştırma: Üç katkı bugün hangi ölçüde kanıtlanabilir; kritik yol nedir?
- **Bugünkü durum:** **Üç katkının hiçbiri (RQ1, RQ2, RQ3/RQ4) bugün bilimsel olarak kanıtlanamaz.**
  - **RQ1 (Zorluk yönlendirme + cascade):** Offline simülatör `v1_draft.jsonl`'ın `%33,3`'ünde (`rubric`/`state_match`) `NotImplementedError` ile çöküyor (`AUD-RES-01`); `RuleRouter` Türkçe karakter ve `"kar"` alt dizgesi hatası nedeniyle çalışmıyor (`AUD-ENG-01`); `B6_oracle` Pareto sınırını kirletiyor (`AUD-RES-03`); `comparison` (`%22,1`) için `ADR-010` uyumlu kalibre edilmiş yargıç yok (`AUD-RES-09`); `TR-RouteBench v1` henüz insan doğrulaması / `κ` geçmemiş taslak ve `GPU-saniye` ölçümü sıfır.
  - **RQ2 (Morfolojiye duyarlı Türkçe önbellek):** Doğrudan **TEHDİT ALTINDA**. `cache/` ve `guard/` Sert Kapı 2 (`ADR-006`) nedeniyle henüz yok. Mevcut `ADR-009` tam-imza kuralı `yeniden_ifade` parafrazlarının **`17/17`'sini (%100)** yanlış veto ettiği için mevcut tasarımla `PREREG.md:13` (`≥ %60` parafraz isabeti) hedefi matematiksel olarak ulaşılamaz (`AUD-RES-08`).
  - **RQ3 / RQ4:** `RQ3` (2×2 faktöriyel) `RQ1`+`RQ2` entegrasyonu gerektirir. `RQ4` için cascade araç şema doğrulayıcısı var, ancak toplayıcı araç göndermiyor/kaydetmiyor (`AUD-RES-01`) ve `agent/` T09 kapısında bekliyor.
- **Sıralı Kritik Yol ve Engel Sahipleri:**
  1. **Veri hijyeni & Türkçe düzeltmeleri (Mühendislik + Proje Sahibi):** `AUD-ENG-01` (`RuleRouter`), `AUD-RES-07` (`num-005` & ajan şeması), `AUD-RES-02/03/04/06` kapatılması + `05-faz1-veri-uretimi.md` 5.2–5.3 insan altın-cevap doğrulaması (`κ ≥ 0,80`) → *Engel: Mühendislik & Proje Sahibi*.
  2. **Yargıç & Puanlayıcı kilidi (Proje Sahibi + Mühendislik):** `ADR-010` yargıç seçimi/kalibrasyonu (`laya`/`clef` veya insan), `rubric`/`state_match` puanlayıcıları + `OutputRecord` şema genişletmesi (`AUD-RES-01`) → *Engel: Proje Sahibi (`ADR-010`) + Mühendislik*.
  3. **3×3 Oracle Toplama + K3 Nihai Boyut (Proje Sahibi + EVREN):** Tüm `2.944` öğede `small/medium/large` oracle etiketleri, `val` üzerinde `ICC_val` ile `K3` test dondurma, `B1` thinking-off duyarlılığı ve Kaggle `GPU-saniye` profili (`ADR-005` kabul) → *Engel: EVREN/Kaggle koşuları & Proje Sahibi*.
  4. **RQ2 Guard Yeniden Tasarımı (Proje Sahibi):** `ADR-006` içinde `17/17` parafraz yanlış vetosunu çözen seçici çelişki guard kuralının tanımlanıp kabul edilmesi → *Engel: Proje Sahibi (`ADR-006`)*.

### 3) Bütünlük: Tüm bileşenler birleşince ölçülebilir ve sürdürülebilir olacak mı? En büyük 5 entegrasyon riski
- **Kısa yanıt:** Modüler paket sınırları (`cascade`, `router`, `telemetry`, `store`, `stats`) döngüsüz olduğu için mimari iskelet birleşmeye müsaittir; ancak şu **5 kritik entegrasyon riski** çözülmeden uçtan uca ölçüm bozulur:
  1. **Ön bellek & Şema Kopukluğu (`OutputRecord` ↔ `Cascade` ↔ `Agent`):** Değişmez Parquet deposu `logprobs`, `tool_calls` ve `cached_tokens_in` saklamadığı için online gateway ile offline `T02` simülatörü birebir eşleştirilemez (`AUD-RES-01`).
  2. **`defaults.extra_body` (`enable_thinking`) Katman Çarpışması:** `models.yaml` genel varsayılanı tüm katmanlara `enable_thinking: false` basarken (`AUD-ENG-04`) cascade/router `large` katmanda düşünme gereksinimini yönetemez; `compute_output_key()` bunu izlemez (`AUD-RES-06`).
  3. **Uzak Embedding Ek Yükü vs. Küçük Katman Gecikmesi (`730 ms` ≈ `900 ms`):** `ADR-003` yalnızca embedding aşamasına `730 ms` bütçe tanırken `small` yanıtı `~0,9 s` sürer; önbellek kaçışında + router ek yükünde uçtan uca gecikme `B1` thinking-off'tan yavaş kalabilir (`Y5` açık kaldıkça bu gizlenir).
  4. **`ADR-009` Parafraz Vetosu ↔ `ADR-006` Önbellek Çarpışması:** Tam-imza guard her parafrazı reddederse `RQ2` önbelleği pratikte yalnızca birebir/yazım farkına düşer ve `RQ3` 2×2 etkileşim deneyi anlamını yitirir (`AUD-RES-08`).
  5. **Çok Aşamalı Bütçe, Maliyet ve Rezervasyon Tutarlılığı:** Router/embedding/guard/cascade yeniden denemeleri ve EVREN `CR` / peak `×2` / `%3` önbellek kuralları ortak maliyet modelinde (`1.6`) birleştirilmezse online `AuthAndQuotaGuard` bütçesi ile offline Pareto `cost` metrikleri birbirini tutmaz.

---

## 2. En Kritik 10 Sorun

1. **`AUD-RES-01` (P0):** `score_item()` `TR-RouteBench v1`'in `%33,3`'ünde (`rubric`/`state_match`) `NotImplementedError` veriyor; `OutputRecord` `logprobs`/`tool_calls` tutmuyor.
2. **`AUD-ENG-01` (P0):** `RuleRouter` Türkçe karakterli muhakeme/olumsuzluk kelimelerini kaçırıyor ve `"kar"` alt dizgesiyle `652/652` `comparison` öğesinde sahte vuruş üretiyor.
3. **`AUD-RES-08` (P1):** Kabul edilmiş `ADR-009` guard `yeniden_ifade` parafrazlarının `17/17`'sini (`%100`) yanlış veto ederek `RQ2 ≥ %60` hedefini imkânsızlaştırıyor.
4. **`AUD-RES-09` (P1):** `ADR-010` onaylı bağımsız LLM yargıcı yok (`deepseek-v4.1-flash` üretici olduğu için elendi), EVREN GPU-saniye vermiyor ve Kaggle 2× T4 `glm-5.3` çalıştıramıyor.
5. **`AUD-RES-03` (P1):** `run_offline_baselines` `B6_oracle`'ı Pareto sınırına katıp gerçek yönlendiricileri eliyor, ağırlıksız mikro ortalama ve hareketli AUC spanı kullanıyor.
6. **`AUD-SEC-02` & `AUD-SEC-01` (P1):** Varsayılan pass-through modunda S4 rezervasyonu yok; cascade'de string `max_tokens` `500` üretiyor ve negatif `max_tokens` bütçe tavanını atlatıyor.
7. **`AUD-ENG-02` & `AUD-ENG-03` (P1):** Telemetri diske yazma hatasında `200` yanıt `500`'e dönüyor (fail-closed) ve cascade `usage` yokken `$0, error=None` yazıyor (`Y8` regresyonu).
8. **`AUD-RES-04` & `AUD-RES-02` (P1):** `sizing.py` `planned_test_size=440` ve tekil `100.0` eşiği sabitliyor; `oracle_label` 3 katmanlı `(F, T, F)` monoton olmayan durumları kaçırıyor.
9. **`AUD-RES-05` & `AUD-RES-06` (P1):** `scripts/reproduce.py` temiz git klonunda `exit 1` ile başarısız oluyor; `ModelEntry` fiyat kaydetmiyor ve `defaults.extra_body` output hash anahtarına girmiyor.
10. **`AUD-RES-07` & `AUD-TST-01` (P1):** `numeric_specs_v1.jsonl` içindeki `246` varyantın `33`'ünde kullanılmayan değişken var (`num-005` easy formül hatası dahil); CI `optional-dependencies` kurmadığı için `3/3` pilot testi atlıyor.

---

## 3. En Güçlü 5 Özellik (Somut Kanıtla)

1. **Deterministik İstemci Kopması & İptal Yönetimi:** Hem normal/SSE akışta hem cascade 2. hop'ta kopma anında upstream iptal edilir, yarım yanıt yazılmaz ve hop-1 harcaması korunur (`tests/unit/test_gateway_resilience.py`, `tests/audit/test_audit_verified_good.py`, `test_audit_concurrency.py`).
2. **İçerik Özetli Değişmez Parquet Deposu & Bütünlük Doğrulaması:** Atomik yazım, `os.link` üzerine yazma reddi ve `record_sha256` kurcalama tespiti `%99` dal kapsamıyla doğrulanmıştır (`src/sayzek/store/parquet_store.py`, `tests/unit/test_store_audit.py`).
3. **Bağlı Bileşen Tabanlı 5 Katmanlı T03 Sızıntı Denetimi:** Geçişli `(template_id, source_group_id)` bileşenleri bölünme sınırlarını asla geçmez; `v1_draft.jsonl` (`2.944` öğe) char n-gram (`0.85`) ve EVREN embedding (`0.90`) dahil 0 sızıntı ile geçmiştir (`src/sayzek/sim/splits.py`, CI strict adımı).
4. **Sıfır Modül Döngülü Katı Tip ve Şema Disiplini:** `src/sayzek/` 39 dosyada `mypy --strict` ve `ruff` tamamen temizdir; istatistik çekirdeği Hypothesis kapalı form testlerinden tam geçmektedir (`00-baseline.md`, `tests/audit/test_audit_properties.py`).
5. **Cascade `tool_calls` 502 Koruma Kapısı:** Geçersiz araç çağrıları hiçbir koşulda HTTP `200` ile sızdırılmaz; tüm basamaklar başarısızsa OpenAI uyumlu `502 invalid_tool_calls` döner (`src/sayzek/cascade/tools.py`, `test_audit_verified_good.py`).

---

## 4. Kod Kalitesi vs. Hedef Mimari Olgunluğu (Ayrı Değerlendirme)

- **Mevcut Uygulanmış Kod Kalitesi:** **İyi–Orta Üstü (`~%92` line+branch kapsam, döngüsüz modüller, güçlü iptal/depo testleri), ancak eksik uç kenar korumaları (`fail-open` telemetri, `max_tokens` doğrulama, pass-through S4, Türkçe `RuleRouter` regexi) acil temizlik gerektirir.**
- **Hedef Mimari Olgunluğu:** **Erken Prototip (`Faz 1 ortası`).** Gateway hattında normalleştirici ve yönlendirici henüz devreye alınmamış, önbellek/guard/ajan modülleri haklı olarak Sert Kapılar arkasında kapalıdır; veri kümesi henüz insan onayı almamış taslaktır (`review_status=draft`), yargıç ve GPU-saniye ölçüm boşlukları çözülmeden RQ1–RQ4 iddialarının bilimsel kanıtlanması mümkün değildir.

---

### Uyarılar
- Tüm nicel ölçüm iddiaları (sahte upstream eşzamanlılık dahil) yerel çalışma ortamı + izole temiz kurulum üzerinde alınmıştır; `P3` altındaki önceki açık maddeler (`Y5`, `Y6`, `test_cache_eval_cli.py`) kapanmamış sınırlar olarak devam etmektedir.

### Doğrulayamadıklarım
- Canlı EVREN API (`gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3`, `qwen3-embedding-8b`, `laya`, `clef`) ve Kaggle 2× T4 davranışı bu denetimde yasak gereği test edilmemiştir.

### Test edilmeyen varsayımlar
- Gerçek `TR-RouteBench v1` insan doğrulamasının mevcut `2.944` öğede yüksek `κ ≥ 0,80` sağlayacağı ve `3×3` oracle koşusunun üç katman arasında anlamlı zorluk ayrımı üreteceği.
