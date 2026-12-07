# TR-RouteBench `v1_draft3` — `classification` İstem Biçimi Düzeltmesi ve T03 Raporu (Kart F / F2)

- **Tarih:** 2026-12-07
- **Kaynak arşiv (`v1_draft2.jsonl`, değiştirilmedi):** `3b465a0739aa1eb22452dd11cc312d7b0cc02827645af9883f3afca73f07a635`
- **Yeni sürüm (`v1_draft3.jsonl`):** `26989d6196e03b58018bb5d47418aa38cf2b78c9e98ab38ebdbfbc97863350c7`
- **Aşama 3 girdi kümesi (`train_val_1768_v1_draft3.jsonl`):** `c010058ca183e9dcce65a317ff7dfcaf6197c36418098096d1097d96110756ed`
- **Harcanan EVREN token'ı:** `0` (yalnız belirlenimci yerel biçim dönüşümü)

---

## 1. Uygulanan Belirlenimci Dönüşüm

Duman tanısında ([2026-12-06-1.3-classification-tanisi](../2026-12-06-1.3-oracle-duman/README.md)) `Seçenekler: ..., X veya Y.` yapısının özellikle iki tekil sözcüklü etiketlerde (`Onay veya Red`) modeller tarafından tek seçenek sanıldığı saptanmıştı. [`scripts/format_classification_v1_draft3.py`](../../../../scripts/format_classification_v1_draft3.py) ile tüm bölünmelerde (`train`, `val`, `test`) aynı belirlenimci dönüşüm uygulanmıştır:

- Yalnızca `package == "classification"` (`492` öğe) içindeki tekil `Seçenekler:` satırı virgül ve sondaki `" veya "` bağlacından ayrılarak numaralı listeye çevrildi (`Seçenekler: 1) ...  2) ...`).
- Örnek (`rb1-cls-010-04`):
  - **Eski (`v1_draft2`):** `Seçenekler: Bütçe Artışı, Bütçe Kesintisi, Revizyon Talebi, Onay veya Red.`
  - **Yeni (`v1_draft3`):** `Seçenekler: 1) Bütçe Artışı  2) Bütçe Kesintisi  3) Revizyon Talebi  4) Onay  5) Red`
- **Değişmezlik doğrulaması:**
  - `gold_answer`, `Metin:` içeriği, yönerge satırı, `template_id`, `source_group_id` ve diğer tüm metadata alanları birebir korundu (`0` değişiklik).
  - Dönüşüm sonrasında tüm sınıflandırma öğelerinde (`492/492`) `gold_answer` değerinin numaralı seçenekler listesinde **birebir (`exact verbatim`)** yer aldığı doğrulandı.
  - Sınıflandırma dışındaki `2.452` öğenin JSONL satırları (`extraction`, `comparison`, `numeric`, `agent`) bayt düzeyinde özdeş bırakıldı.
  - `data/routebench/v1_draft2.jsonl` arşiv olarak korundu; `v1_draft3.jsonl` ve `train_val_1768_v1_draft3.jsonl` LF satır sonuyla yeni dosya olarak yazıldı.

---

## 2. SHA-256 Özetleri ve Strict T03 Bölünme Denetimi

| Dosya | Adet | SHA-256 | Not |
| :--- | ---: | :--- | :--- |
| `data/routebench/v1_draft2.jsonl` | `2944` | `3b465a0739aa1eb22452dd11cc312d7b0cc02827645af9883f3afca73f07a635` | Arşiv (dokunulmadı) |
| `data/routebench/v1_draft3.jsonl` | `2944` | `26989d6196e03b58018bb5d47418aa38cf2b78c9e98ab38ebdbfbc97863350c7` | Yeni tam taslak (`492` cls + `2452` korunan) |
| `data/routebench/train_val_1768_v1_draft3.jsonl` | `1768` | `c010058ca183e9dcce65a317ff7dfcaf6197c36418098096d1097d96110756ed` | Yalnız `train` (`1456`) + `val` (`312`), `0` test |

- **Strict T03 (`audit_splits.py --mode strict`, `seed=42`) sonucu:** `GEÇTİ` — `violations=0`, `warnings=0` ([split_audit_report.md](split_audit_report.md)).
- **Bölünme kimliği karşılaştırması (`split_manifest_v1_draft3.json` vs `split_manifest_v1_draft2.json`):**
  - `counts`: `{"train": 1456, "val": 312, "test": 1176}` (birebir özdeş).
  - `membership_sha256`:
    - `train`: `ae1acb3d42b7de875da194d21476563f79770f4ef0290458f4818a0946b47f36` (özdeş)
    - `val`: `fa34b4c6c41b0bde79b80224b6feea7c14acf59c47c6beb4ff87b9fbe8e33319` (özdeş)
    - `test`: `13f1541d120b3a9b3415f547f5e9a58c36d107e1b5669416e0111f16fdbb7826` (özdeş)

---

## 3. Duman Alt Kümesinin Yeniden Toplanması (`10` `classification` Öğesi = `90` Birincil Çağrı)

`runs/store-v1` anahtarları (`key_version="v1"`) istem metninin SHA-256 özetini içerdiğinden:
- Kalan `40` duman öğesindeki (`agent`, `comparison`, `extraction`, `numeric` — `360` birincil + `120` `AUD-RES-09d` çağrı) istemler değişmediği için mevcut `runs/store-v1` kayıtları yeni Stage 3 yapılandırmasında (`tr-routebench-v1-draft3-trainval1768`) **doğrudan yeniden kullanılır** (`0` ek token).
- İstemleri güncellenen **`10` duman `classification` öğesi (`90` birincil çağrı = `10 × 3 katman × 3 tekrar`)** ise yeni `v1` içerik anahtarlarıyla yeniden toplanacaktır.

Duman koşusundaki ölçülü `classification` paket ortalamalarına ([`2026-12-06-1.3-oracle-duman/summary.json`](../2026-12-06-1.3-oracle-duman/summary.json)) göre `90` birincil çağrının tahmini maliyeti:

| Katman (Mod) | Çağrı | Öğe Başı Ağırlıklı Token (×3) | `10` Öğe Toplamı | Tahmini Süre (`c=1`) | Not |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `small` (`off`, `max=256`) | `30` | `346.82` | `~3.468` | `~1.6` dk (`ort 3.22s/çağrı`) | +`~4–6` token/çağrı numaralandırma farkı |
| `medium` (`off`, `max=256`) | `30` | `428.20` | `~4.282` | `~1.3` dk (`ort 2.56s/çağrı`) | +`~4–6` token/çağrı numaralandırma farkı |
| `large` (`on`, `max=4096`) | `30` | `3.419.70` | `~34.197` | `~25.3` dk (`ort 50.54s/çağrı`) | Çıktı `tokens_out` (`ort 988.8`) belirleyicidir |
| **Toplam (Birincil `thinking-on`)** | **`90`** | **`4.194.72`** | **`~41.947`** | **`~28.2` dk** | Günlük `10M` EVREN kotasının **`~%0,42`'si** |
| *(İsteğe bağlı) `AUD-RES-09d` (`large off`)* | *`30`* | *`472.40`* | *`~4.724`* | *`~0.5` dk* | Yalnızca thinking-off kıyas tablosu yenilenecekse |

*Ek biçim farkı notu:* Numaralandırma (`1) ...  2) ...`) `classification` başına yaklaşık `~4–6` girdi tokenı ekler (`90` birincil çağrı için toplam `~+450` ham girdi tokenı; önbellek indirimi olmadan en fazla `~+%1,1` etki). Aşama 3 tam `train+val` (`1.768` öğe, `296` `classification`) koşusunda `configs/experiments/routebench-v1-draft3-trainval-think.yaml` (`experiment_id: "routebench-v1-draft3-trainval-think"`, Kart F2 ile güncellendi) çalıştırıldığında bu `90` çağrı kendiliğinden yeni anahtarlarla toplanacaktır.

---

### Uyarılar
- Bu PR'da EVREN API çağrısı yapılmamıştır (`0` token); `10` duman `classification` öğesinin yeni anahtarlarla yeniden toplanması henüz çalıştırılmamıştır.
- `configs/experiments/routebench-v1-draft2-smoke-{think,nothink}.yaml` dosyaları ve `data/routebench/smoke_train_50_v1_draft2.jsonl` tamamlanmış `v1_draft2` duman koşusunun tarihsel çıktısı olarak korunmuştur (`scorer_version` alanı da PR #41/#43 ile çakışmaması için değiştirilmemiştir).

### Doğrulayamadıklarım
- `Seçenekler: 1) ...  2) ...` biçiminin gerçek EVREN katmanlarındaki (`small`, `medium`, `large`) puan ve `Onay veya Red` hata oranına etkisi, yeni `90` çağrı henüz koşulmadığı için ölçülmemiştir.
- `v1_draft3.jsonl` üzerinde embedding tabanlı near-duplicate taraması bu turda çalıştırılmamıştır (`audit_splits --mode strict` char 3–5 gram TF-IDF taramasından `0` sızıntı / `0` kopya ile geçmiştir).

### Test edilmeyen varsayımlar
- `large (thinking=on)` katmanının `v1_draft3` üzerindeki çıktı token ortalamasının `v1_draft2` duman ölçümüne (`~988.8` token/çağrı) yakın kalacağı varsayılarak `~41.947` ağırlıklı token tahmini yapılmıştır; numaralandırma thinking döngüsünü azaltırsa gerçek tüketim daha düşük gerçekleşebilir.
