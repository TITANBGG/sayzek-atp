# Faz 1.3 — `TR-RouteBench v1` (`train+val`) Oracle Etiketleme Raporu

> [!NOTE]
> **Toplama `v1.2` / etiketleme `v1.3` notu:** Aşama 3 toplama yapılandırması (`configs/experiments/routebench-v1-draft3-trainval-think.yaml`) ve toplama koşu manifestleri toplama anını `scorer_version: v1.2` olarak kaydeder. Etiketleme ise güncel `SCORER_VERSION = "v1.3"` (`agent_scoring: first_step`, Kart G) ile çalıştırılır; her iki sürüm de `oracle_manifest.json` içinde birlikte izlenir.

> [!IMPORTANT]
> **Önceden sabitlenen analiz seçimi (sonuç görülmeden sabitlenmiştir):**
> - **Birincil analiz:** `primary`: kayıtlar olduğu gibi puanlanır; boş yanıt puanlayıcıda başarısız olur; kesilmiş ama cevap içeren yanıt puanlayıcının verdiği skoru alır; kalite bayrakları skoru değiştirmez.
> - **Duyarlılık analizi:** `sensitivity_excl_truncated` (`is_truncated == true` tekrarları kümeden çıkarılır, kalan tekrarlara ham skorlarla mevcut 2/3 çözülme kuralı oranı uygulanır: `3` geçerli tekrar → en az `2/3` doğru, `2` geçerli tekrar → ikisi de doğru (`2/2`), `1` geçerli tekrar → o tek tekrar doğru (`1/1`), `0` geçerli tekrar → `undetermined`).
> - Bu tercih, Aşama 3b tam toplama sonuçları görülmeden önce sabitlenmiştir.

- **Ölçüm tarihi:** `2026-12-10` (Aşama 3b tamamlandıktan sonra; `5304 / 5304` `large` çıktısı)
- **Yeniden üretim (GPU'suz, EVREN çağrısı yok, depo salt okunur):**

  ```powershell
  uv run python scripts/label_oracle.py --config configs/experiments/routebench-v1-draft3-trainval-think.yaml --out-dir runs/oracle-labels-v1draft3-full-20261210
  uv run python scripts/report_oracle_labels.py --labels-dir runs/oracle-labels-v1draft3-full-20261210 --out-md runs/oracle-labels-v1draft3-full-20261210/report_tables.md --out-json runs/oracle-labels-v1draft3-full-20261210/report_tables.json
  ```

  Çıktılar (`oracle_labels.jsonl`, `oracle_manifest.json`, `oracle_summary.*`, `report_tables.*`) `runs/` altındadır ve git'e girmez.

---

## 0. Özet

| Durum | Öğe |
| :--- | ---: |
| Toplam (`train+val`) | `1768` |
| Etiketlenen (`labeled`) | `1376` |
| Ertelenen (`deferred:rubric_scorer_pending`, `comparison`, `ADR-010`) | `392` |
| Toplama bekleyen (`pending_collection`) | `0` |
| Çözülemez (`unsolvable`, `primary`) | `206` |
| Monoton olmayan (`non_monotonic`) | `325` |

**`primary` etiket dağılımı (etiketlenen `1376` öğe):** `small` `974` (`%70,8`), `medium` `65` (`%4,7`), `large` `131` (`%9,5`), `unsolvable` `206` (`%15,0`).

| Paket | `small` | `medium` | `large` | `unsolvable` | Monoton olmayan |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `agent` | `147` | `39` | `0` | `10` | `40` |
| `classification` | `223` | `8` | `21` | `44` | `148` |
| `extraction` | `404` | `7` | `1` | `80` | `52` |
| `numeric` | `200` | `11` | `109` | `72` | `85` |
| `comparison` | — | — | — | — | — *(`392` ertelendi)* |

**Gözlemler (yorum değil, ölçüm özeti):**
1. `large` etiketlerinin `109 / 131`'i (`%83`) `numeric` paketindedir; `agent` paketinde `large` etiketi yoktur.
2. `extraction` paketinde `80 / 492` öğe (`%16`) hiçbir katmanda 2/3 kuralını geçmemektedir; aynı pakette yalnızca `1` öğe `large` gerektirmektedir. Altın cevaplar henüz insan doğrulamasından geçmediği için (`review_status = draft`) bu öğeler, gerçek zorluk ile altın cevap/puanlayıcı kaynaklı başarısızlığı ayırmak üzere ayrıca incelenmelidir.
3. Monoton olmayan öğelerin (`325`) `148`'i `classification` paketindedir (`296` öğenin `%50`'si).
4. Duyarlılık analizi genel tabloyu değiştirmez: `21` öğenin etiketi değişir (§4).

---

## 1. Soy Kaydı (Provenance)

| Alan | Değer |
| :--- | :--- |
| Veri dosyası | `data/routebench/train_val_1768_v1_draft3.jsonl` |
| `data_sha256` | `c010058ca183e9dcce65a317ff7dfcaf6197c36418098096d1097d96110756ed` |
| Deney yapılandırması | `configs/experiments/routebench-v1-draft3-trainval-think.yaml` (`config_sha256: b8b10f987165c4fe2e20c72f14b6e60d5bf9b9a83fa1d8bcf5b8300c88c82990`) |
| Toplama `scorer_version` | `v1.2` (kaynak: toplama koşu manifestleri) |
| Etiketleme `scorer_version` | `v1.3` |
| `agent_scoring` | `first_step` |
| Varsayılan etiket varyantı | `primary` (`label_variants`: `primary`, `sensitivity_excl_truncated`) |
| `git_commit` (etiketleme anı) | `86b1e125500b073cee1060341491edcbe4bd8baf` (`git_dirty: false`) |
| `allow_partial` | `false` |
| Kullanılan `content_hash` sayısı | `15912` (`1768` öğe × `3` katman × `3` tekrar) |
| Üzerine yazma koruması | Doğrulandı (`ImmutableWriteError`) |
| Depo | `runs/store-v1` (salt okunur) |

---

## 2. Bilinen Sınırlılıklar ve Kapsam Notları

1. **`large` düşünme bütçesi tükenmesi ve gürültülü tek-tekrar duyarlılığı:** `large` (`glm-5.3`, `enable_thinking=true`, `max_tokens=4096`) düşünme bütçesini doldurup `finish_reason == "length"` ile boş yanıt üretebilmektedir (boş yanıtlar puanlayıcıda doğal olarak başarısız olur; kesilmiş ama cevap içeren yanıtlar `primary` altında puanlayıcının verdiği skoru alır). Ölçülen: `175` `length`, bunların `171`'i boş (§3). `sensitivity_excl_truncated` altında yalnızca `1` geçerli tekrara (`n_valid_repeats == 1`) dayanan kararlar tek örnekleme dayalı olduğu için gürültülüdür (`large` için `27` öğe, §7). Kesilmelerin dağılımı, maliyeti ve etiketlere etkisi için bkz. §11.
2. **`comparison` kesilmesi ve erteleme (`ADR-010`):** `small` ve `medium` katmanlarında `max_tokens=256` sınırı `comparison` paketinde kesilmelere yol açmaktadır (`small` `75`, `medium` `149` kayıt, §3). Ayrıca `comparison` (`rubric`) öğeleri bağımsız yargıç ve insan kalibrasyonu tamamlanana kadar `deferred` (`rubric_scorer_pending`) kalır; bu raporda yalnızca kalite bayrakları raporlanır.
3. **`small` katmanı iki sunucu yapılandırması:** `small` katmanı aynı model revizyonu altında iki farklı `upstream_fingerprint` (`vllm-0.28.0-tp2-5ac704fc` ve `vllm-0.28.0-1bc396dd`) üzerinden yanıt almıştır. Öğeler parmak izlerine rastgele atanmadığı için §5'teki ortalama farkları sunucu yapılandırmasına nedensel olarak bağlanamaz.
4. **Aşama 3b EVREN `503` dönemi:** `large` katmanı toplanırken EVREN aralıklı `503`/`429` yanıtları döndürmüş ve toplayıcı geri çekilme (backoff) ile devam etmiştir. Tam kapsama (`5304 / 5304`) `2026-12-10` tarihinde tamamlanmış ve nihai etiketleme `--allow-partial` olmadan çalıştırılmıştır (§6).
5. **Sert Kapı 7:** `test` bölünmesi bu çalışmaya dahil edilmemiştir (`0` test öğesi; kanonik bölünme `membership_sha256` denetimi geçti).

---

## 3. (a) Katman × Paket Kalite Bayrakları

| Katman | Paket | `n` | `length` | `boş` | `length∧boş` |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `small` | `agent` | `588` | `0` | `0` | `0` |
| `small` | `classification` | `888` | `0` | `0` | `0` |
| `small` | `comparison` | `1176` | `75` | `0` | `0` |
| `small` | `extraction` | `1476` | `0` | `0` | `0` |
| `small` | `numeric` | `1176` | `1` | `0` | `0` |
| `medium` | `agent` | `588` | `0` | `0` | `0` |
| `medium` | `classification` | `888` | `0` | `0` | `0` |
| `medium` | `comparison` | `1176` | `149` | `0` | `0` |
| `medium` | `extraction` | `1476` | `0` | `0` | `0` |
| `medium` | `numeric` | `1176` | `0` | `0` | `0` |
| `large` | `agent` | `588` | `29` | `29` | `29` |
| `large` | `classification` | `888` | `40` | `40` | `40` |
| `large` | `comparison` | `1176` | `26` | `23` | `23` |
| `large` | `extraction` | `1476` | `1` | `1` | `1` |
| `large` | `numeric` | `1176` | `79` | `78` | `78` |
| **`small` toplam** | _(tümü)_ | **`5304`** | **`76`** | **`0`** | **`0`** |
| **`medium` toplam** | _(tümü)_ | **`5304`** | **`149`** | **`0`** | **`0`** |
| **`large` toplam** | _(tümü)_ | **`5304`** | **`175`** | **`171`** | **`171`** |

---

## 4. (b) `primary` vs `sensitivity_excl_truncated` Etiket Dağılımı

- **Varyantlar arasında etiketi değişen öğe sayısı:** `21`

| Etiket / Durum | `primary` | `sensitivity_excl_truncated` |
| :--- | :---: | :---: |
| `small` | `974` | `971` |
| `medium` | `65` | `64` |
| `large` | `131` | `136` |
| `unsolvable` | `206` | `189` |
| `undetermined` | — | `16` |
| `deferred:rubric_scorer_pending` | `392` | `392` |

| Geçiş (`primary` → `sensitivity_excl_truncated`) | Öğe Sayısı |
| :--- | :---: |
| `unsolvable` → `undetermined` | `12` |
| `unsolvable` → `large` | `5` |
| `small` → `undetermined` | `3` |
| `medium` → `undetermined` | `1` |

---

## 5. (c) `small` Katmanı `upstream_fingerprint × Paket` Özeti

| `upstream_fingerprint` | Paket | `n` | Ortalama Skor |
| :--- | :--- | :---: | :---: |
| `vllm-0.28.0-tp2-5ac704fc` | `agent` | `416` | `73.32` |
| `vllm-0.28.0-tp2-5ac704fc` | `classification` | `650` | `76.77` |
| `vllm-0.28.0-tp2-5ac704fc` | `comparison` | `864` | `deferred` |
| `vllm-0.28.0-tp2-5ac704fc` | `extraction` | `961` | `86.91` |
| `vllm-0.28.0-tp2-5ac704fc` | `numeric` | `753` | `55.38` |
| `vllm-0.28.0-1bc396dd` | `agent` | `172` | `79.65` |
| `vllm-0.28.0-1bc396dd` | `classification` | `238` | `72.27` |
| `vllm-0.28.0-1bc396dd` | `comparison` | `312` | `deferred` |
| `vllm-0.28.0-1bc396dd` | `extraction` | `515` | `84.27` |
| `vllm-0.28.0-1bc396dd` | `numeric` | `423` | `42.79` |

---

## 6. (d) Katman Başına Kapsama Durumu

| Katman | Tam (`complete`) | Toplama Bekleyen (`pending_collection`) | Toplanan Tekrar | Beklenen Tekrar |
| :--- | :---: | :---: | :---: | :---: |
| `small` | `1768` | `0` | `5304` | `5304` |
| `medium` | `1768` | `0` | `5304` | `5304` |
| `large` | `1768` | `0` | `5304` | `5304` |

---

## 7. (e) Katman × Geçerli Tekrar Sayısı (`n_valid_repeats`: 3 / 2 / 1 / 0)

| Katman | `3` | `2` | `1` | `0` | Tam (`complete`) | Toplama Bekleyen |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `small` | `1731` | `14` | `7` | `16` | `1768` | `0` |
| `medium` | `1687` | `35` | `24` | `22` | `1768` | `0` |
| `large` | `1658` | `64` | `27` | `19` | `1768` | `0` |

---

## 8. (f) Otomatik Puanlanan Paketlerde Kesilmiş Ama Boş Olmayan Kayıtlar (`length ∧ ¬boş`)

| Katman | Paket | `n` | `length ∧ ¬boş` |
| :--- | :--- | :---: | :---: |
| `small` | `agent` | `588` | `0` |
| `small` | `classification` | `888` | `0` |
| `small` | `extraction` | `1476` | `0` |
| `small` | `numeric` | `1176` | `1` |
| `medium` | `agent` | `588` | `0` |
| `medium` | `classification` | `888` | `0` |
| `medium` | `extraction` | `1476` | `0` |
| `medium` | `numeric` | `1176` | `0` |
| `large` | `agent` | `588` | `0` |
| `large` | `classification` | `888` | `0` |
| `large` | `extraction` | `1476` | `0` |
| `large` | `numeric` | `1176` | `1` |
| **`small` toplam** | _(otomatik paketler)_ | **`4128`** | **`1`** |
| **`medium` toplam** | _(otomatik paketler)_ | **`4128`** | **`0`** |
| **`large` toplam** | _(otomatik paketler)_ | **`4128`** | **`1`** |

## 9. `v1_draft4` Yeniden Etiketleme (en kısa `extraction` altın cevapları, `2026-12-10`)
`extraction` paketindeki `80` çözülemez öğenin kök nedeni, altın cevapların metinden ek ve yüklemleriyle kopyalanmasıydı (ör. `Emre Yalçın'a devredildi`); istem çıplak cevap istediği için doğru yanıtlar token F1 `< 80` alıyordu. Proje sahibi **Seçenek 1**'i (altın cevapları düzelt, puanlayıcıyı değiştirme) seçti; değişiklik test koşusundan önce, `816` `extraction` öğesinin tamamına aynı kuralla uygulandı (`data/routebench/DATASHEET.md`, `v1_draft3` → `v1_draft4` notu). İstemler değişmediği için aynı `15912` depo kaydı yeniden kullanıldı (yeni EVREN çağrısı yok).

- **Koşu:** `configs/experiments/routebench-v1-draft4-trainval-think.yaml`, `git e187dbc` (`git_dirty: false`), veri `train_val_1768_v1_draft4.jsonl` (`4f365674…`), bölünme `split_manifest_v1_draft4.json`; çıktı `runs/oracle-labels-v1draft4-full-20261210/`.

| Ölçüt | `v1_draft3` | `v1_draft4` |
| :--- | ---: | ---: |
| `small` / `medium` / `large` | `974 / 65 / 131` | `1014 / 71 / 134` |
| `unsolvable` (tümü) | `206` | `157` |
| `unsolvable` (`extraction`) | `80` | `31` |
| Monoton olmayan | `325` | `315` |
| `sensitivity_excl_truncated` `unsolvable` | `189` | `140` |

- **Değişen etiketler:** `51` öğe, tamamı `extraction`: `unsolvable → small 38`, `unsolvable → medium 8`, `unsolvable → large 3`, `medium → small 2`. Diğer paketlerde `0` değişiklik.
- **Kalan `31` `extraction` çözülemezi:** Bunlardan `6`'sı (`033-01`, `072-01`, `139-03`, `147-01`, `155-01`, `160-02`) incelemede sonuç görülmeden konan `kaç X → N X` (birim korunur) kuralının uygulandığı öğelerdir; bu, modellerin çoğunlukla yalın sayı yazdığına işaret ediyor olabilir. Kural sonuç görüldükten sonra **değiştirilmedi** (metriği sonuca göre ayarlamama kuralı); değiştirilmesi ancak ayrı, gerekçeli bir sahip kararıyla ve test koşusundan önce yapılabilir. `rb1-ext-055-03` metinden yanıtlanamaz (DATASHEET bilinen sınırlılık).

## 10. `classification` Numaralı Seçenek Puanlaması (`SCORER_VERSION v1.4`, `2026-12-10`)
`v1_draft4` etiketlerinde `classification` paketindeki `296` öğenin `148`'i monoton değildi ve `126`'sı `small ✓ / medium ✗ / large ✓` desenindeydi. Kök neden: `v1_draft3` ile numaralı seçenek biçimi (`Seçenekler: 1) A  2) B …`) gelmişti ve `medium` katman (`qwen3.8-flash-next`) `888` yanıtın `506`'sında seçeneği numarasıyla yazdı (`438` `N) etiket`, `68` yalnız numara; `small` `67`, `large` `49`). `540` önekli yanıtın tamamında numara etiketle uyuşuyordu; katı eşleşme bunları `0` sayıyordu. Proje sahibi **Seçenek A**'yı seçti: `exact_label_score` artık yalnız numarayı ya da numara + o numaranın kendi etiketini o seçenek sayar; uyuşmayan numara ve ek sözcük `0` alır (`PREREG.md` §2c). Model çağrısı yapılmadı; aynı `15912` kayıt yeniden puanlandı.

- **Koşu:** `git 3af9d69` (`git_dirty: false`), aynı `v1_draft4` yapılandırması; çıktı `runs/oracle-labels-v1draft4-scorer14-20261210/`.

| Ölçüt | `v1.3` | `v1.4` |
| :--- | ---: | ---: |
| `classification` doğru çağrı `small / medium / large` (`/888`) | `671 / 310 / 669` | `719 / 697 / 704` |
| `classification` etiketleri `small / medium / large / unsolvable` | `223 / 8 / 21 / 44` | `239 / 20 / 8 / 29` |
| `classification` monoton olmayan | `148` | `50` |
| Tüm veri `small / medium / large / unsolvable` | `1014 / 71 / 134 / 157` | `1030 / 83 / 121 / 142` |
| Tüm veri monoton olmayan | `315` | `217` |
| `sensitivity_excl_truncated` `unsolvable` | `140` | `126` |

- **Değişen etiketler:** `31` öğe, tamamı `classification` (`unsolvable → medium 8`, `large → small 8`, `unsolvable → small 6`, `large → medium 6`, `medium → small 2`, `unsolvable → large 1`); diğer paketlerde puan ya da etiket değişikliği `0`.
- **Kalan `50` monoton olmayan öğe:** `27`'sinde üst katman `3/3` başka bir seçenek seçiyor, `12`'sinde `large` düşünme bütçesinde (`4096`) kesilip boş dönüyor, `11`'inde üst katman `1/3` doğru (sınırda örnekleme gürültüsü). Ayrıca `46` öğede `9` çağrının en az `5`'i aynı yanlış seçenekte birleşiyor; bunlar altın etiket hatası adayıdır ve insan doğrulamasında öncelik verilmelidir. *(İlk sayım `44` idi; o hesap `v1.3` katı eşleşmesiyle yapıldığı için doğru numaralı yanıtları da yanlış sayıyordu. `v1.4` eşlemesiyle yeniden hesap ve liste: `scripts/classification_gold_candidates.py`, [`docs/proje-sahibi/13-classification-altin-adaylari.md`](../../../proje-sahibi/13-classification-altin-adaylari.md).)*

## 11. `large` Kesilme Analizi (`max_tokens = 4096`, `2026-12-10`)
`large` katmanı (`glm-5.3`, düşünme açık) `5304` çağrının `175`'inde (`%3,3`) `finish_reason == "length"` ile kesildi. Bu bölüm kesilmelerin nerede toplandığını ve etiketlere etkisini inceler. Model çağrısı yapılmadı; yalnız `train+val`, `v1.4` etiketleri ve draft4 yayın paketindeki yanıtlar kullanıldı:

```powershell
uv run python scripts/large_truncation_report.py --release-dir runs/release/tr-routebench-v1-draft4-trainval --labels runs/oracle-labels-v1draft4-scorer14-20261210/oracle_labels.jsonl --out runs/large-truncation-20261210/summary.json
```

**Kesilmelerin yeri:**
- **Hepsi bütçe sınırında:** `175` kesilmenin `175`'i tam `4096` çıktı token'ında duruyor. `171`'inde yanıt metni yok: düşünme bitmeden bütçe tükeniyor. Düşünme içeriği depoya yazılmadığı için bunun bir döngü mü yoksa uzun ama ilerleyen bir akıl yürütme mi olduğu ayırt edilemiyor.
- **Paket:** `numeric` `79/1176` (`%6,7`), `agent` `29/588` (`%4,9`), `classification` `40/888` (`%4,5`), `comparison` `26/1176` (`%2,2`), `extraction` `1/1476` (`%0,1`).
- **Zorluk:** zor `122/2505` (`%4,9`), orta `49/1473` (`%3,3`), kolay `4/1326` (`%0,3`).
- **Bölüm:** train `152/4368` (`%3,5`), validation `23/936` (`%2,5`).
- **Günler arası fark paket karışımından geliyor:** `2026-12-10`'daki yüksek oran (`74/1007`, `%7,3`) o gün toplanan çağrıların neredeyse tamamının `numeric` olmasından kaynaklanıyor. Tüm `large` çağrıları tek bir sunucu parmak izinden (`vllm-0.28.1rc1.dev580+g385dce36b-tp8-ep-1fdba6cd`) geldi; sunucu değişikliğine işaret yok. `numeric` içinde `2026-12-09` (`4/158`) ile `2026-12-10` (`74/988`) arasındaki fark ayrıştırılmadı; küçük örneklem ve farklı öğeler söz konusu.
- **Çoğunlukla rastlantısal:** Kesilme `110` soruya dağılıyor. `64` soruda yalnızca `1`, `27` soruda `2`, `19` soruda `3` tekrar kesildi. Aynı sorunun diğer tekrarları çoğunlukla bitiyor.
- **Bütçe dağılımın kuyruğunu kesiyor:** Bitmiş `large` yanıtlarının `121`'i `2048–3072`, `48`'i `3072–4096` token kullandı. Sınır, uzayan bir dağılımın kuyruğunu kesiyor.

**Maliyet ve gecikme:**
- Kesilen `175` çağrı (`%3,3`), `large` çıktı token'larının `%23,3`'ünü tüketiyor (`716.800 / 3.078.208`).
- Kesilen çağrıların medyan gecikmesi `176,3` sn, bitenlerinki `12,5` sn.
- Faz 1 maliyet/gecikme raporunda `large` katmanının kuyruğunu bu çağrılar belirleyecek; kesilmeli ve kesilmesiz değerler ayrı verilmeli.

**Etiketlere etkisi (`v1.4`):** Kesilmeli `110` sorudan `15`'i `comparison` (ertelendi). Kalan `95` soru:

| Etki | Soru |
| :--- | ---: |
| Zararsız (`large` yine yeterli) | `24` |
| Kesilmeden bağımsız (`large` kesilenler doğru sayılsa bile yetersiz) | `27` |
| Belirleyici (`large` kesilenler doğru sayılsaydı yeterli olurdu) | `44` |

- **Üst sınır:** `44` belirleyici sorudaki kesilmelerin hepsi doğru yanıtla bitseydi `25` çözülemez soru `large` olurdu ve `17` sorunun monoton olmama işareti kalkardı (`217 → 200`). Kalan `19` sorunun (`small 13`, `medium 6`) etiketi değişmezdi.
- **Gerçekçi beklenti üst sınırın altında:** Kesilmeli sorularda `large`'ın biten tekrarları yalnızca `68/136` (`%50,0`) doğru; tüm etiketli sorularda bu oran `3374/3979` (`%84,8`). Bu sorular zaten zor. Bütçe büyütülse de kesilen tekrarların hepsinin doğru bitmesi beklenmez.
- **Mevcut duyarlılık varyantı:** `sensitivity_excl_truncated` kesilen tekrarları dışarıda bırakıyor ve `126` çözülemez + `16` belirsiz veriyor (§4, §10). Birincil sonuç (`142` çözülemez) ile bu iki varyant birlikte raporlanmalı.

**Değerlendirme:**
- Birincil etiketin kesilmeyi başarısızlık sayması yönlendirme açısından doğru. Bu yapılandırmayla `large`'a giden bir istek gerçekten bu yanıtı alır.
- **Yalnızca kesilen çağrıları yeniden toplamak yapılmamalı.** Sonuca göre seçilmiş yeniden deneme, `large`'ı yapay olarak iyileştirir.
- Bütçeyi değiştirmek örnekleme parametresini değiştirir. Bu, yeni bir deney ve tüm `large` katmanının yeniden toplanması demektir (Sert Kapı 8). Bu karar ancak test koşusundan önce verilebilir.

---

### Uyarılar
- `comparison` paketi (`392` öğe) `ADR-010` yargıç + insan kalibrasyonu tamamlanana kadar `deferred` kalır; bu rapordaki etiket dağılımı yalnızca `agent`, `classification`, `extraction` ve `numeric` paketlerini kapsar.
- `extraction` paketindeki `80` çözülemez öğe (`v1_draft4` ile `31`'e indi, §9) ve `classification` paketindeki yüksek monoton olmama oranı (`148 / 296`; `v1.4` numaralı seçenek puanlamasıyla `50`'ye indi, §10) altın cevap ya da puanlayıcı kaynaklı olabilir; altın cevap insan doğrulaması (`κ ≥ 0,80`) henüz yapılmamıştır.

### Doğrulayamadıklarım
- Çözülemez ve monoton olmayan öğelerin nedenleri (gerçek zorluk, tekrarlar arası örnekleme gürültüsü, altın cevap ya da puanlayıcı hatası) öğe düzeyinde incelenmedi.
- §5'teki parmak izi farklarının sunucu yapılandırmasından mı yoksa öğe karışımından mı kaynaklandığı ayrıştırılmadı.
- `large` kesilmelerinin bir düşünme döngüsü mü yoksa uzun ama ilerleyen bir akıl yürütme mi olduğu (düşünme içeriği saklanmıyor, §11).

### Test edilmeyen varsayımlar
- Toplamanın `v1.2`, etiketlemenin `v1.3` puanlayıcı sürümüyle yapılmasının, `agent` puanlama modu (`first_step`) dışında etiketleri etkilemediği.
- `vllm-0.28.0-tp2-5ac704fc` ve `vllm-0.28.0-1bc396dd` parmak izlerinin `small` katmanındaki kalite skorları üzerinde sistematik bir dağılım kaymasına yol açmadığı (§5'te `numeric` ortalamaları `55.38` ve `42.79` olarak ayrışmaktadır; öğe karışımı kontrol edilmeden bu varsayım ne doğrulanmış ne de çürütülmüştür).
