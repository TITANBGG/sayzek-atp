# Aşama 3 — Oracle Toplama Günlük İlerleme Kaydı (`2026-12-07`)

> **Kapsam:** `data/routebench/train_val_1768_v1_draft3.jsonl` (`sha256: c010058ca183e9dcce65a317ff7dfcaf6197c36418098096d1097d96110756ed`, `1.768` öğe = `15.912` toplam çağrı) · Yapılandırma: `configs/experiments/routebench-v1-draft3-trainval-think.yaml` (`key_version: v1`, `concurrency: 1`) · Yalıtılmış worktree: `../sayzek-stage3` (`8f57fe1`).
> **Başlangıç Ön Kontrolleri:** EVREN `GET /v1/models` tüm 3 katman revizyonunu `configs/models.yaml` ile birebir doğruladı (`gemma-4-31b@google/gemma-4-31b`, `qwen3.8-flash-next@qwen/qwen3.8-flash-next`, `glm-5.3@zai/glm-5.3-fp8`); başlangıç yeniden kullanım sayısı `360` (`120 / katman`, duman deposu).

## Günlük İlerleme Tablosu

| Tarih | Aşama / Durum | `small` (Tamamlanan / Toplam) | `medium` (Tamamlanan / Toplam) | `large` (Tamamlanan / Toplam) | Günün Ağırlıklı Tokenı | `429` / Yeniden Deneme / Hata | `large` Boş `response_text` Oranı | Tahmini Bitiş (ETA) |
| :--- | :--- | :---: | :---: | :---: | ---: | :---: | :---: | :--- |
| `2026-12-07` | **3a aktif** (`small,medium`, arka plan; `3b` `large` sırada) | `286 / 5.304` *(120 duman + 166 yeni)* | `120 / 5.304` *(120 duman; `small` sonrası)* | `120 / 5.304` *(120 duman; `3b` bekliyor)* | `47.751,0` | `0 / 0 / 0` | `%1,7` (`2 / 120` duman; `3b` henüz başlamadı) | 3a kalan `~10.202` çağrı ≈ `~15,9` saat (`~5,6 s/çağrı` ilk `small` hızıyla); 3b `TODO(3a sonrası ölçülecek)` |
| `2026-12-08` | **3a TAMAMLANDI (`0` hata); 3b başlatıldı** (`large`, arka plan) | **`5.304 / 5.304`** *(120 duman + 5.184 yeni)* | **`5.304 / 5.304`** *(120 duman + 5.184 yeni)* | `120 / 5.304` *(120 duman; `glm-5.3@zai/glm-5.3-fp8` sabitlendi)* | `306.253,0` *(03:00 TSİ penceresi; 3a toplamı `2.991.773,7`)* | `0` / `1` (`2,32 s`) / `0` *(3a toplamı)* | `%1,7` (`2 / 120` duman; `3b` yeni başladı) | 3a bitti (`~13,0` saat); 3b (`5.184` yeni çağrı) `TODO(3b ilk hızına göre)` |

---

## Raporlama

1. **Uyarılar:**
   - Satır değerleri `2026-12-07` gün ortası anlık kesitidir (`collect-20261207-112819-05c36e35`, `169` telemetri satırı / `932,7 s` pencere); 3a arka planda çalışmayı sürdürdüğü için `small` tamamlanan sayısı aktif olarak artmaktadır.
   - İlk `small` hızından (`~5,6 s/çağrı`) türetilen 3a ETA tahmini, `medium` katmanının gerçek ortalama gecikmesini ve olası TSİ `03:00` kota beklemelerini henüz içermemektedir.
2. **Doğrulayamadıklarım:**
   - `medium` (`5.184` yeni çağrı) ve `large` (`3b`, `5.184` yeni çağrı) hız/kesilme oranları ile nihai Aşama 3 manifesti henüz tamamlanmadığından doğrulanmamıştır.
3. **Test edilmeyen varsayımlar:**
   - EVREN günlük kota yenileme döngüsü ve kapasite yanıt süresinin (`429`/`503`) ilk `932,7 s`'lik pencereye yakın kararlılıkta süreceği varsayılmıştır.
