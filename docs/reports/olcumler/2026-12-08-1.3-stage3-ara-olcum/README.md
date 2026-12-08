# Faz 1.3 — Aşama 3 Ara Ölçüm ve Ölçüm Riskleri (`2026-12-08`)

> **Kapsam:** `data/routebench/train_val_1768_v1_draft3.jsonl` (`sha256: c010058c...56ed`, `1.768` öğe × 3 katman × 3 tekrar = `15.912` çağrı) · Yapılandırma: `configs/experiments/routebench-v1-draft3-trainval-think.yaml` · Depo: `runs/store-v1` (`key_version: v1`).
> **Ölçüm anı:** `2026-12-08 17:08 UTC` (`20:08 TSİ`). Aşama 3b (`large`) bu anda **sürmektedir**; `large` sayıları ara değerdir.
> **Yöntem:** Salt-okunur. `main` (`3424f85`) üzerindeki `scripts/label_oracle.py --allow-partial` + `scripts/report_oracle_labels.py --sections a,d,e,f` ve doğrudan DuckDB sayımları. EVREN'e istek atılmadı, depoya yazılmadı. **Etiket dağılımı (`b`) ve skorlar (`c`) bilerek okunmadı ve raporlanmadı** (`large` eksikken yanıltıcı olur; birincil analiz tanımı sonuç görülmeden sabitlenmelidir).
> **Hazırlayan:** Claude (inceleme rolü). Aşama 3'ün resmî ilerleme kaydı PR `#56` (`docs/reports/olcumler/2026-12-07-1.3-stage3/ilerleme.md`) içindedir; bu belge onu tamamlayan bağımsız doğrulama ve risk notudur.

## 1. Özet

- **Aşama 3a (`small`, `medium`) tamamlandı:** `10.368` yeni + `240` duman kaydı yeniden kullanıldı = `10.608 / 10.608`, `0` hata (`runs/collect-20261207-112819-05c36e35`, `git 8f57fe1`, `git_dirty: false`, `scorer_version: v1.2`).
- **Aşama 3b (`large`) sürüyor:** güncel yapılandırmaya karşılık gelen `1.394 / 5.304` kayıt (`120` duman + `1.274` yeni), tam kapsanan öğe `464 / 1.768`.
- **EVREN kapasitesi:** `2026-12-08` gündüz saatlerinde `glm-5.3` için `503 upstream_overloaded` yanıtları arttı; hız saatte `~130–156` kayıttan `~11–12` kayda düştü. Süreç kendi geri çekilme mekanizmasıyla sürüyor; müdahale edilmedi.
- **Depo bütünlüğü:** `train+val` dışında (test dahil) **`0`** kayıt. Bilinen yinelenen kayıtlar zararsız (bkz. §5).
- **Ölçüm riskleri:** (i) `large` düşünme bütçesi tükenmesiyle boş yanıt, (ii) `comparison` 256 token kesilmesi, (iii) `small` katmanında iki sunucu yapılandırması. Üçü de raporlanacak sınırlılıktır; toplama yapılandırması **değiştirilmedi** (Sert Kapı 8).

## 2. Aşama 3a sonuçları (`collect_result.json`)

| Alan | Değer |
| :--- | :--- |
| Yazılan / atlanan (yeniden kullanılan) / başarısız | `10.368` / `240` / `0` |
| Yeniden deneme | `1` (`2,32 s` bekleme) |
| Girdi tokenı (önbellekli) / çıktı tokenı | `3.498.908` (`953.856`) / `418.106` |
| Ağırlıklı kota tokenı (`effective_quota_tokens`) | `2.991.773,68` |
| Kredi (`credits_charged`) | `2,4949 CR` |
| Revizyonlar | `small`: `gemma-4-31b@google/gemma-4-31b` · `medium`: `qwen3.8-flash-next@qwen/qwen3.8-flash-next` |
| Kota / kapasite durması | yok / yok |

## 3. Aşama 3b ara durumu (`runs/collect-20261208-003327-05c36e35`)

| Alan | Değer |
| :--- | :--- |
| Revizyon | `glm-5.3@zai/glm-5.3-fp8` (sabitlendi; değişmedi) |
| Fingerprint (yeni kayıtlar) | `vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd` (`1.274 / 1.274`) |
| Güncel yapılandırma kayıtları | `1.394 / 5.304` (`%26,3`) |
| EVREN `200` / `503` (log) | `1.275` / `98` |
| Ağ geçidi `504` (`upstream_timeout_s = 60`) | `5` |
| Yeniden denemeler sonrası atlanan öğe | `1` (`rb1-cls-098-03`, `r2`; sarmalayıcının sonraki turunda yeniden denenecek) |
| Kota penceresi (`03:00 TSİ`'den beri) | `1.658.657` ağırlıklı token (sınır `10M`) |

**Saatlik `large` kayıt hızı (UTC, `2026-12-08`):**

| 00* | 01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 | 10 | 11 | 12 | 13 | 14 | 15 | 16 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 33 | 156 | 105 | 134 | 141 | 154 | 80 | 133 | 79 | 50 | 36 | 49 | 30 | 34 | 37 | 12 | 11 |

\* 3b `00:33 UTC`'de başladı.

**Bitiş tahmini:** Gece (`00–06 UTC`) hızı tekrarlanırsa günde `~1.300` kayıt → kalan `~3.900` kayıt için `~3` gün (**11–12 Aralık**). Bu tahmin tek bir gecelik gözleme dayanır; `TODO(ölçülecek)`.

## 4. Kalite bayrakları (Kart R/R2 araçları; `length` = `finish_reason == "length"`, boş = metin boş ve `tool_calls` yok)

### (a) Katman × paket

| Katman | Paket | `n` | `length` | boş | `length ∧ boş` |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `small` | `comparison` | 1.176 | 75 | 0 | 0 |
| `small` | `numeric` | 1.176 | 1 | 0 | 0 |
| `small` | diğer üç paket | 2.952 | 0 | 0 | 0 |
| `medium` | `comparison` | 1.176 | **149** | 0 | 0 |
| `medium` | diğer dört paket | 4.128 | 0 | 0 | 0 |
| `large` | `agent` | 588 | 29 | 29 | 29 |
| `large` | `classification` | 716 | 29 | 29 | 29 |
| `large` | `numeric` | 30 | 1 | 1 | 1 |
| `large` | `comparison` / `extraction` | 30 / 30 | 0 / 0 | 0 / 0 | 0 / 0 |

### (e) Kesilmiş tekrarlar çıkarılınca kalan geçerli tekrar sayısı (yalnız tam kapsanan öğeler)

| Katman | 3 | 2 | 1 | 0 |
| :--- | ---: | ---: | ---: | ---: |
| `small` | 1.731 | 14 | 7 | 16 |
| `medium` | 1.687 | 35 | 24 | 22 |
| `large` | 427 | 20 | 13 | 4 |

### (f) Otomatik puanlanan paketlerde kesilmiş ama boş olmayan kayıt

`small numeric`: `1`; diğer tüm katman × paket hücreleri: `0`.

### Yorum

1. **`large` düşünme bütçesi:** `large` `agent` (`29/588`, `%4,9`) ve `classification` (`29/716`, `%4,1`) yanıtlarında model `4.096` tokenlık bütçeyi düşünmeye harcayıp **hiç yanıt üretmeden** kesiliyor. Duman koşusundaki oran `%1,7` (`2/120`) idi. Bu kayıtlar `primary` analizde başarısız sayılır (puanlayıcı boş yanıtı geçirmez; Kart R2 testiyle doğrulandı) ve oracle etiketini aşağı katmana kaydırma yönünde **sistematik bir yanlılık** yaratabilir. Etkisi `sensitivity_excl_truncated` varyantıyla ölçülecek.
2. **`comparison` kesilmesi:** `max_tokens = 256` sınırında `small` `%6,4`, `medium` `%12,7` kesiliyor. `comparison` yargıç/insan skoru gelene kadar ertelendiği için oracle'ı bugün etkilemez; ancak Karar 4 kalibrasyonu ve yargıç analizinde ayrı sütun olarak raporlanmalıdır. Tüm tekrarları kesilmiş `comparison` öğeleri (`small 16`, `medium 22`) duyarlılık varyantında `undetermined` olacaktır.
3. **Kesilmiş ama cevap içeren** yanıtlar otomatik paketlerde pratikte yok (`1` kayıt); `primary` tanımının (ham skor) bugünkü etkisi ihmal edilebilir.

## 5. Depo bütünlüğü

- `train+val` dışında kayıt: **`0`** (test split'inden hiç kayıt yok; Sert Kapı 7).
- **Bilinen yinelenen kayıtlar** (aynı `item_id × katman × tekrar` için farklı `content_hash`):
  - `10` `classification` öğesinin `v1_draft2` metniyle alınmış duman kayıtları (her katmanda `30`);
  - `large` için `enable_thinking=false` / `max_tokens=256` ile alınmış eski duman kayıtları (`150`).
  `build_oracle_labels`, kayıtları güncel yapılandırmadan hesaplanan `content_hash` ile seçtiği için bunlar etiketlemeye girmez (Kart R testi: `test_duplicate_content_hash_selects_only_current_config_hash`). Değişmez depo kuralı gereği silinmezler.
- **`small` sunucu yapılandırması:** aynı revizyon (`gemma-4-31b@google/gemma-4-31b`) iki fingerprint'ten yanıt verdi: `vllm-0.28.0-tp2-5ac704fc` (`3.559`) ve `vllm-0.28.0-1bc396dd` (`1.625`). Zaman damgaları koşu boyunca iç içe olduğundan yük dengeleme olduğu değerlendiriliyor (`TODO(doğrulanacak)`). Sert Kapı 8 ihlali değildir (revizyon aynı); etiketleme sonrası fingerprint × paket skor karşılaştırması (`report_oracle_labels.py` bölüm `c`) sınırlılık olarak raporlanacak.

## 6. Sürüm ve soy kaydı

- Toplama: `scorer_version: v1.2` (Aşama 3 YAML'ı ve toplama manifesti). Puanlayıcı sürümü depo anahtarının parçası değildir.
- Etiketleme: `SCORER_VERSION = v1.3` (Kart G, `agent_scoring: first_step`, Karar 2a). `oracle_manifest.json` her iki sürümü de kaydeder (`collection_scorer_version` alanı).

## Uyarılar
- `large` boş yanıt oranları 3b sürerken ölçüldü; nihai değerler Kart I-final raporunda verilecek.
- 3b bitiş tahmini EVREN kapasitesine bağlıdır ve tek gecelik gözleme dayanır.

## Doğrulayamadıklarım
- `503` yanıtlarının nedeni (EVREN tarafı yük / bakım); log yalnızca durum kodu ve kısa hata mesajı (`upstream_overloaded`) tutuyor.
- Atlanan öğenin (`rb1-cls-098-03`, `r2`) sarmalayıcının sonraki turunda yeniden toplanacağı bu koşuda henüz gözlenmedi.

## Test edilmeyen varsayımlar
- `small`'daki iki fingerprint'in yük dengeleme olduğu.
- 3b'nin kalan kısmında revizyonun (`glm-5.3@zai/glm-5.3-fp8`) değişmeyeceği.
