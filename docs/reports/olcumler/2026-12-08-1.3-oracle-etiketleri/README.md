# Faz 1.3 — `TR-RouteBench v1` (`train+val`) Oracle Etiketleme Raporu (Taslak İskelet)

> [!NOTE]
> **Toplama `v1.2` / etiketleme `v1.3` notu:** Aşama 3 toplama yapılandırması (`configs/experiments/routebench-v1-draft3-trainval-think.yaml`) ve toplama koşu manifestleri toplama anını `scorer_version: v1.2` olarak kaydeder. Etiketleme ise güncel `SCORER_VERSION = "v1.3"` (`agent_scoring: first_step`, Kart G) ile çalıştırılır; her iki sürüm de `oracle_manifest.json` içinde birlikte izlenir.

> [!IMPORTANT]
> **Önceden sabitlenen analiz seçimi (sonuç görülmeden sabitlenmiştir):**
> - **Birincil analiz:** `primary`: kayıtlar olduğu gibi puanlanır; boş yanıt puanlayıcıda başarısız olur; kesilmiş ama cevap içeren yanıt puanlayıcının verdiği skoru alır; kalite bayrakları skoru değiştirmez.
> - **Duyarlılık analizi:** `sensitivity_excl_truncated` (`is_truncated == true` tekrarları kümeden çıkarılır, kalan tekrarlara ham skorlarla mevcut 2/3 çözülme kuralı oranı uygulanır: `3` geçerli tekrar → en az `2/3` doğru, `2` geçerli tekrar → ikisi de doğru (`2/2`), `1` geçerli tekrar → o tek tekrar doğru (`1/1`), `0` geçerli tekrar → `undetermined`).
> - Bu tercih, Aşama 3b tam toplama sonuçları görülmeden önce sabitlenmiştir.

---

## 1. Soy Kaydı (Provenance)

| Alan | Değer |
| :--- | :--- |
| Veri dosyası | `data/routebench/train_val_1768_v1_draft3.jsonl` |
| `data_sha256` | `c010058ca183e9dcce65a317ff7dfcaf6197c36418098096d1097d96110756ed` |
| Deney yapılandırması | `configs/experiments/routebench-v1-draft3-trainval-think.yaml` |
| Toplama `scorer_version` | `TODO(ölçülecek)` (`v1.2` beklenir) |
| Etiketleme `scorer_version` | `TODO(ölçülecek)` (`v1.3` beklenir) |
| `agent_scoring` | `TODO(ölçülecek)` (`first_step` beklenir) |
| Varsayılan etiket varyantı | `primary` (`label_variants`: `primary`, `sensitivity_excl_truncated`) |
| `git_commit` (etiketleme anı) | `TODO(ölçülecek)` |
| Kullanılan `content_hash` sayısı | `TODO(ölçülecek)` |
| Üzerine yazma koruması | `TODO(ölçülecek)` |

---

## 2. Bilinen Sınırlılıklar ve Kapsam Notları

1. **`large` düşünme bütçesi tükenmesi ve gürültülü tek-tekrar duyarlılığı:** `large` (`glm-5.3`, `enable_thinking=true`, `max_tokens=4096`) düşünme bütçesini doldurup `finish_reason == "length"` ile boş yanıt üretebilmektedir (boş yanıtlar puanlayıcıda doğal olarak başarısız olur; kesilmiş ama cevap içeren yanıtlar `primary` altında puanlayıcının verdiği skoru alır). `sensitivity_excl_truncated` altında yalnızca `1` geçerli tekrara (`n_valid_repeats == 1`) dayanan kararlar tek örnekleme dayalı olduğu için gürültülüdür.
2. **`comparison` kesilmesi ve erteleme (`ADR-010`):** `small` ve `medium` katmanlarında `max_tokens=256` sınırı `comparison` paketinde kesilmelere yol açmaktadır. Ayrıca `comparison` (`rubric`) öğeleri bağımsız yargıç ve insan kalibrasyonu tamamlanana kadar `deferred` (`rubric_scorer_pending`) kalır; bu raporda yalnızca kalite bayrakları raporlanır.
3. **`small` katmanı iki sunucu yapılandırması:** `small` katmanı aynı model revizyonu altında iki farklı `upstream_fingerprint` (`vllm-0.28.0-tp2-5ac704fc` ve `vllm-0.28.0-1bc396dd`) üzerinden yanıt almıştır.
4. **Aşama 3b EVREN `503` dönemi:** `large` katmanı toplanırken EVREN aralıklı `503` yanıtları döndürmüş ve toplayıcı geri çekilme (backoff) ile devam etmiştir; tam kapsama tamamlandıktan sonra nihai etiketleme `--allow-partial` olmadan çalıştırılacaktır.
5. **Sert Kapı 7:** `test` bölünmesi bu çalışmaya dahil edilmemiştir (`0` test öğesi).

---

## 3. (a) Katman × Paket Kalite Bayrakları

| Katman | Paket | `n` | `length` | `boş` | `length∧boş` |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `small` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `comparison` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `comparison` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `comparison` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |

---

## 4. (b) `primary` vs `sensitivity_excl_truncated` Etiket Dağılımı

- **Varyantlar arasında etiketi değişen öğe sayısı:** `TODO(ölçülecek)`

| Etiket / Durum | `primary` | `sensitivity_excl_truncated` |
| :--- | :---: | :---: |
| `small` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `unsolvable` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `undetermined` | — | `TODO(ölçülecek)` |
| `deferred:rubric_scorer_pending` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |

---

## 5. (c) `small` Katmanı `upstream_fingerprint × Paket` Özeti

| `upstream_fingerprint` | Paket | `n` | Ortalama Skor |
| :--- | :--- | :---: | :---: |
| `vllm-0.28.0-tp2-5ac704fc` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-tp2-5ac704fc` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-tp2-5ac704fc` | `comparison` | `TODO(ölçülecek)` | `deferred` |
| `vllm-0.28.0-tp2-5ac704fc` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-tp2-5ac704fc` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-1bc396dd` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-1bc396dd` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-1bc396dd` | `comparison` | `TODO(ölçülecek)` | `deferred` |
| `vllm-0.28.0-1bc396dd` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `vllm-0.28.0-1bc396dd` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |

---

## 6. (d) Katman Başına Kapsama Durumu

| Katman | Tam (`complete`) | Toplama Bekleyen (`pending_collection`) | Toplanan Tekrar | Beklenen Tekrar |
| :--- | :---: | :---: | :---: | :---: |
| `small` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `5304` |
| `medium` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `5304` |
| `large` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `5304` |

---

## 7. (e) Katman × Geçerli Tekrar Sayısı (`n_valid_repeats`: 3 / 2 / 1 / 0)

| Katman | `3` | `2` | `1` | `0` | Tam (`complete`) | Toplama Bekleyen |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `small` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |

---

## 8. (f) Otomatik Puanlanan Paketlerde Kesilmiş Ama Boş Olmayan Kayıtlar (`length ∧ ¬boş`)

| Katman | Paket | `n` | `length ∧ ¬boş` |
| :--- | :--- | :---: | :---: |
| `small` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `small` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `medium` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `agent` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `classification` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `extraction` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |
| `large` | `numeric` | `TODO(ölçülecek)` | `TODO(ölçülecek)` |

---

### Uyarılar
- Bu belge yalnızca Aşama 3b tamamlandıktan sonra doldurulacak rapor iskeletidir; bütün ölçüm hücreleri kasıtlı olarak `TODO(ölçülecek)` bırakılmıştır.
- `comparison` paketi `ADR-010` yargıç + insan etiketi tamamlanana kadar `deferred` kalır.

### Doğrulayamadıklarım
- Tam `train+val` (`1768` öğe × `3` katman × `3` tekrar) nihai oracle etiket dağılımı ve duyarlılık geçiş sayıları (Aşama 3b henüz sürmektedir).

### Test edilmeyen varsayımlar
- `vllm-0.28.0-tp2-5ac704fc` ve `vllm-0.28.0-1bc396dd` parmak izlerinin `small` katmanındaki kalite skorları üzerinde sistematik bir dağılım kaymasına yol açmadığı (nihai ölçümde tablo (c) ile denetlenecektir).
