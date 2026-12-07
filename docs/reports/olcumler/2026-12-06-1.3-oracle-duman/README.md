# Faz 1.3 — 50 Öğelik Oracle Duman Koşusu Raporu (`train`-only)

> [!NOTE]
> **Normalleştirme ve sürüm notu (`2026-12-06`):** Bu duman raporu ve bağlı `runs/store-v1` puanlamaları, `AUD-ENG-07` düzeltmesiyle normalleştirici (`NORMALIZER_VERSION = "v1.1"`) ve puanlayıcı (`SCORER_VERSION = "v1.1"`) güncellenmeden **önce** (`scorer_version: v1.0`) üretilmiştir; normalleştirme değiştiğinden (`lowercase=True` altında korunan para birimi simgelerinin küçültülmesi, `turkish_casefold` `i\u0307` temizliği) `v1.1` sonraki koşularla doğrudan karşılaştırmalarda bu fark dikkate alınmalıdır.

## 1. Koşu Özeti, Kapsam ve Kota Gerekçesi

- **Örneklem:** `50` öğe (paket başına 10, `seed=42`, yalnız `train` bölünmesinden — `0 val`, `0 test`; dosya: `data/routebench/smoke_train_50_v1_draft2.jsonl`, `sha256: 4cd0229c971a9cf2...`).
- **Depo ve anahtar:** `runs/store-v1` (`key_version: v1`), `3` tekrar/katman, önbellekli girdi ağırlığı `0.03`.
- **Eşzamanlılık:** Aşama 1'de EVREN `429 fair_share_limit_exceeded` (en fazla 2 eşzamanlı istek) gözlendiği için `collect.concurrency: 1` ile başlatıldı.
- **`--quota-used-today 0` gerekçesi:** Proje sahibi 2026-12-06'da EVREN panelinde güncel kotanın `23.952.949` kalan hak (`1.047.051 / 25.000.000` kullanım, `%4,2`, sıfırlanma TSİ `03:00`) olduğunu doğruladı; toplayıcı günlük kotayı muhafazakâr biçimde `10.000.000` varsaydığı için `0` değeri gerçek EVREN kotasını aşmaya izin vermez.
- **Tamamlanan koşu dizinleri:**
  - Birincil (`thinking-on`): `runs/collect-20261205-234122-31ff5709`
  - `AUD-RES-09d` (`large` `thinking-off`): `runs/collect-20261206-014032-a958dd6c`

### Sabitlenen Model Revizyonları (`Hard Gate 8`)

| Katman | Revizyon (`routed_model`) |
| :--- | :--- |
| `small` | `gemma-4-31b@google/gemma-4-31b` |
| `medium` | `qwen3.8-flash-next@qwen/qwen3.8-flash-next` |
| `large` | `glm-5.3@zai/glm-5.3-fp8` |

---

## 2. Ağırlıklı Token Tüketimi (`uncached_in + 0,03·cached_in + out`) ve Projeksiyon

### Katman Bazında Özet (50 Öğe × 3 Tekrar = 150 Çağrı/Katman)

| Katman (Mod) | Ort. Girdi | Önbellek Payı | Ort. Çıktı | Çıktı P95 / Max | Ağırlıklı / Çağrı | Ağırlıklı / Öğe (×3) | Maliyet (CR) |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: |
| `small` (`thinking=off`, `max=256`) | 344.5 | `%24.2` | 35.4 | 125 / 176 | 299.1 | **897.4** | `0.0263` |
| `medium` (`thinking=off`, `max=256`) | 403.9 | `%0.0` | 45.6 | 163 / 189 | 449.5 | **1.348.4** | `0.0465` |
| `large` (`thinking=on`, `max=4096`) | 401.5 | `%1.7` | 605.9 | 2.478 / 4.096 | 1.000.8 | **3.002.5** | `1.8307` |
| `large` (`thinking=off`, `max=256`) | 402.5 | `%1.7` | 60.3 | 256 / 256 | 456.2 | **1.368.7** | `0.4701` |

### Paket Bazında Öğe Başı Ağırlıklı Token (3 Katman × 3 Tekrar, `thinking-on`)

| Paket | Duman n | `small` (×3) | `medium` (×3) | `large` (×3) | **Öğe Başı Toplam** | Ort. Süre / Öğe (s) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `agent` | 10 | 1.613.0 | 3.047.9 | 4.181.0 | **8.841.8** | 190.37 |
| `classification` | 10 | 346.8 | 428.2 | 3.419.7 | **4.194.7** | 168.96 |
| `comparison` | 10 | 1.657.9 | 1.934.7 | 4.485.9 | **8.078.5** | 216.79 |
| `extraction` | 10 | 523.2 | 896.7 | 1.299.7 | **2.719.6** | 32.85 |
| `numeric` | 10 | 346.1 | 434.6 | 1.626.3 | **2.407.0** | 101.49 |

### `PREREG.md` §5 Tahminiyle Karşılaştırma ve Tam Koşu Projeksiyonu

- **Duman eşit ağırlıklı ort.:** **5.248.3** ağırlıklı token/öğe (`PREREG` `1.480` → **`3.55×`**).
- **`train+val` (`1768` öğe) paket ağırlıklı:** **4.764.1** ağırlıklı token/öğe (`PREREG` `1.480` → **`3.22×`**).
- **Tam `train+val` (`1768` öğe = `15.912` çağrı):** **8.422.980** ağırlıklı token (`10M/gün`: `0.84` gün; `25M/gün`: `0.34` gün).
- **Tüm veri kümesi (`2944` öğe) referansı:** 14.025.595 ağırlıklı token.
- **Önerilen Aşama 3 `per_item_token_cap` (`1,2×`):** `5717` (Phase 0 `1.776` alt sınırının yerine).

---

## 3. `finish_reason == "length"` Kesilme Analizi (`max_tokens` Yeterliliği)

| Paket | `small` (`max=256`) | `medium` (`max=256`) | `large` (`on`, `4096`) | `large` (`off`, `256`) |
| :--- | :---: | :---: | :---: | :---: |
| `agent` | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 1/30 (`%3.3`) | 0/30 (`%0.0`) |
| `classification` | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 3/30 (`%10.0`) | 0/30 (`%0.0`) |
| `comparison` | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 16/30 (`%53.3`) |
| `extraction` | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 0/30 (`%0.0`) |
| `numeric` | 0/30 (`%0.0`) | 0/30 (`%0.0`) | 1/30 (`%3.3`) | 0/30 (`%0.0`) |

- **`small` + `medium` (`max_tokens=256`) toplam `length` kesilmesi:** `0/300` (`%0.0`).
- **`large` (`thinking=on`, `max_tokens=4096`) `length` kesilmesi:** `5/150` (`%3.3`).
- **`large` (`thinking=off`, `max_tokens=256`) `length` kesilmesi:** `16/150` (`%10.7`).
- **Öneri (Sert Kapı 8):** `small` ve `medium` katmanlarında `max_tokens=256` hiç kesilme üretmediyse (`0` vaka) mevcut `256` ayarı korunarak duman çıktıları Aşama 3'te yeniden kullanılabilir; kesilme yaşanan katmanlarda (`large thinking=on` veya `AUD-RES-09d` `large thinking=off`) `max_tokens` artırılmak istenirse eski `runs/store-v1` kayıtlarının üzerine yazmadan **yeni `experiment_id`** açılmalıdır.

---

## 4. `AUD-RES-09e` — `system_fingerprint` / `routed_model` Çeşitliliği

- **Revizyon kararlılığı (`routed_model`):** Tüm koşularda `0` `RevisionDriftError` — sabitlenen `routed_model` her katmanda %100 korundu.

| Katman (Mod) | Tekil `upstream_fingerprint` | 3 Tekrarda >1 Kopya | Dağılım (ilk 5) |
| :--- | :---: | :---: | :--- |
| `small` (`thinking=off`, `max=256`) | 2 | 21/50 | `vllm-0.28.0-tp2-5ac704fc`: 108, `vllm-0.28.0-1bc396dd`: 42 |
| `medium` (`thinking=off`, `max=256`) | 1 | 0/50 | `vllm-0.31.0-tp4-ep-2dcbbedd`: 150 |
| `large` (`thinking=on`, `max=4096`) | 1 | 0/50 | `vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd`: 150 |
| `large` (`thinking=off`, `max=256`) | 1 | 0/50 | `vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd`: 150 |

---

## 5. `AUD-RES-09d` — `large` Thinking Açık vs Kapalı (`50` Öğe)

- **Çıktı token asimetrisi:** `large` (`thinking=on`) ort. `605.9` vs `large` (`thinking=off`) ort. `60.3` token/çağrı → **`10.05×`** (`small`'a göre `thinking=on`: **`17.13×`**, `thinking=off`: **`1.71×`**; Phase 0 pilot referansı `37,3×`).
- **Boş `message.content` sayısı:** `thinking=on`: `5/150`, `thinking=off`: `7/150` (araç çağrılı `agent` yanıtlarında içerik boş, `tool_calls_json` dolu olur).
- **`tool_calls_json` bulunan çağrı:** `thinking=on`: `29`, `thinking=off`: `30` (`small`: `30`, `medium`: `29`).
- **`logprobs_json` bulunan çağrı:** `small`: `150/150`, `medium`: `150/150`, `large (on)`: `150/150`, `large (off)`: `150/150`.
- **Otomatik puanlanan alt küme (`40/50` — `agent`, `classification`, `extraction`, `numeric`):** `small`: **52.43**, `medium`: **43.09**, `large (on)`: **55.10**, `large (off)`: **39.96** *(kalan `10` `comparison` öğesi `ADR-010` nedeniyle kapsam dışı bırakıldı)*.
- **Değişmez depo yeniden kullanımı:** İkinci koşuda `small` + `medium` (`300` çağrı) `runs/store-v1`'den 0 EVREN çağrısıyla yeniden kullanıldı.

| Otomatik Puanlı Paket (`n=10`) | `small` | `medium` | `large (on)` | `large (off)` |
| :--- | ---: | ---: | ---: | ---: |
| `agent` | 10.00 | 3.33 | 10.00 | 6.67 |
| `classification` | 70.00 | 60.00 | 40.00 | 46.67 |
| `extraction` | 83.05 | 82.37 | 80.40 | 83.15 |
| `numeric` | 46.67 | 26.67 | 90.00 | 23.33 |

---

## 6. Çağrı Başı Gecikme ve `train+val` Projeksiyonu (`15.912` Çağrı)

| Katman (Mod) | Min (s) | P50 (s) | Ort. (s) | P95 (s) | Max (s) | 150 Çağrı (dk) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `small` (`thinking=off`, `max=256`) | 0.30 | 3.12 | 6.79 | 23.22 | 51.94 | 16.98 |
| `medium` (`thinking=off`, `max=256`) | 0.44 | 1.68 | 4.21 | 14.70 | 21.06 | 10.53 |
| `large` (`thinking=on`, `max=4096`) | 1.18 | 16.62 | 36.36 | 193.17 | 270.15 | 90.90 |
| `large` (`thinking=off`, `max=256`) | 0.32 | 1.46 | 4.68 | 17.89 | 66.71 | 11.71 |

- **Tam `train+val` (`1768` öğe = `15912` çağrı) duvar saati (`concurrency = 1`, paket ağırlıklı):** **`63.40` saat** (**`2.64` gün**); eşit ağırlıklı ort. `69.78` saat.
- **`concurrency = 2` iyimser doğrusal alt sınır:** `31.70` saat (EVREN anahtar başına en fazla 2 eşzamanlı isteğe izin verir; `429 fair_share_limit_exceeded` retry gecikmeleri gerçek süreyi artırabilir).
- **Ek `AUD-RES-09d` (`large thinking=off`, `5.304` çağrı, `c=1`):** `+6.61` saat.

---

## 7. Toplayıcı Dayanıklılığı ve Toplam Harcanan EVREN Token'ı

| Koşu Grubu | Yazılan | Atlanan | Başarısız | Retry | Bekleme (s) | Durma | Girdi | Önbellekli | Çıktı | Ağırlıklı | Kredi (CR) |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| Birincil (`thinking=on`) | 450 | 0 | 0 | 0 | 0.0 | k=False, c=False | 172.529 | 13.504 | 103.033 | 262.463 | 1.9007 |
| `AUD-RES-09d` (`thinking=off`) | 150 | 300 | 0 | 0 | 0.0 | k=False, c=False | 60.425 | 1.024 | 9.050 | 68.482 | 0.4663 |

- **Toplam harcanan EVREN token'ı (iki koşu + probe'lar):** `232.954` girdi (`14.528` önbellekli) + `112.083` çıktı = **`330.945`** ağırlıklı token (`2.3670` CR).
- **Telemetri hata sayımları:** `0` kalıcı veya geçici hata kaydedildi.

---

## 8. Aşama 3 İçin Önerilen Yapılandırma Özeti

- **Hedef kapsam:** `train + val` = `1768` öğe (`15912` çağrı, `test` hariç) → tahmini `8.422.980` ağırlıklı token.
- **Önerilen `per_item_token_cap` (`1,2×`):** `5717` (PREREG `1.776` pilot alt sınırı yerine).
- **Önerilen `concurrency`:** `1` (`0` hata, tahmini `63.40` saat) veya dikkatli deneme olarak `2` (iyimser `31.70` saat, `429 fair_share_limit_exceeded` riski izlenerek).
- **Önerilen `max_tokens`:** `small`/`medium` için `256` korunabilir (kesilme oranına göre); `large (thinking=on)` için `4096` korunursa duman kayıtları yeniden kullanılır (değiştirilecekse yeni `experiment_id`).

---

### Uyarılar
- Bu rapor `v1_draft2.jsonl` içindeki 50 öğelik `train` alt kümesi üzerindedir; `comparison` (`rubric`) kalite puanları `ADR-010` nedeniyle kapsam dışıdır.
- `agent` (`state_match`, `scorer_version v1.2`) kayıtları `collect.py` tarafından tek turlu toplandığı için ara araç çıktısı gerektiren çok adımlı görevlerde tek turda eksik kalan çağrı izleri kesin eşleşme altında `0` puan alır.

### Doğrulayamadıklarım
- `val` ve `test` bölünmelerindeki gerçek token/gecikme dağılımı (Sert Kapı 7 gereği `test` gönderilmedi; `val` Aşama 3'te toplanacaktır).

### Test edilmeyen varsayımlar
- Aşama 3 tam `train+val` koşusu için projekte edilen süre ve token değerlerinin, kalan `1.718` öğedeki prompt uzunlukları ve EVREN sunucu yüküyle doğrusal ölçekleneceği.
