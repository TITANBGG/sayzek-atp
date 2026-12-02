# Ön Kayıt Belgesi (PREREG) — SAYZEK-ATP

> [!IMPORTANT]
> **Değişiklik Kuralı (Plan v3):** Bu belgedeki sabitlenmiş eşik ve hedefler (`δ_max`, `%40` maliyet düşüşü, görev karışımı, oracle 2/3 kuralı) test sonuçlarına bakılarak **değiştirilemez**. Faz 1'de **yalnızca tek bir kurala göre** güncellenebilirler: oracle üst sınırı (B6) hedefin altında kalırsa hedef, oracle kazancının sabit bir oranına çekilir. Güncelleme, `val` sonuçlarıyla ve gerekçesiyle, **test kümesi koşulmadan önce** yapılır ve tarihli git etiketi ile kaydedilir.

## 1. Ön Kayıtlı Sabit Hedefler

- **Kalite marjı (`δ_max`):** `3` puan (0–100 normalize skor, eşleştirilmiş bootstrap 10.000 yeniden örnekleme ile %95 güven aralığının üst sınırı `≤ 3` puan; "hep büyük model" B1'e göre).
- **Maliyet düşüş hedefi (RQ1):** `≥ %40` düşüş, **hem `$/1M` girdi+çıktı token** görünümünde **hem de yerel `GPU-saniye`** görünümünde ayrı ayrı (yardımcı modeller dahil).
- **Yönlendirici ayrım hedefi:** "Küçük katman yeterli mi?" ikili ayrımında `AUROC ≥ 0,80`.
- **Önbellek hedefleri (RQ2):**
  - Sert negatif yanlış isabet (tek turlu): genel tek yönlü %95 üst sınır `≤ %2` (kategori bazında nokta tahmini + GA).
  - Gerçek parafraz isabeti: `≥ %60`.
  - Çok turlu / araçlı isteklerde isabet: `%0` (bypass).
  - Kullanıcı A → B izolasyon ihlali: `%0`.
- **Onay etiketi:** `TODO(ölçülecek)` *(Faz 0.15 sonunda tarihli git etiketi atılacak)*

## 2. Oracle Etiketleme Kuralı (Sabit)
- TR-RouteBench'teki her soru, değerlendirilen her model katmanına (küçük, orta, büyük) **3 kez** sorulur.
- Bir katman en az **2/3** doğru cevap verirse o soruda **"yeterli"** sayılır.
- **Oracle etiketi:** Yeterli olan **en ucuz** katmandır (sıralı etiket).
- Hiçbir katman yeterli değilse soru **"çözülemez"** işaretlenir (yönlendirici eğitiminden çıkarılır, test raporunda ayrı gösterilir).
- Küçük katmanın yeterli olup orta katmanın yeterli olmadığı örnekler **"monoton olmayan"** olarak ayrı işaretlenir.

## 2b. Sayısal Puanlama Kuralı (Faz 1 Testi Öncesi Sabit)
- `parse_turkish_number` (`src/sayzek/scoring/metrics.py`), yanıt içi ara adımlardan değil sonuçtan puanlamak için **son geçerli sayısal belirteci** seçer; bozuk gruplamalı/yapışık sayıları (`103575.395.879,50`, `2.2.4400`) geçersiz sayarak atlar.
- Türkçe metin varsayımı gereği `[1-9]\d{0,2}(?:\.\d{3})+` kalıbı binlik ayırıcı kabul edilir (`0.xxx` ondalık kalır); bu seçimin ödünleşimi olarak İngilizce üç ondalıklı değerler (`2.125`, `1.500`) binlik olarak ayrıştırılır ve istemlerde virgüllü ondalık (`2,125`) / ayırıcısız çıktı esas alınır. Bu kural test kümesi koşulmadan önce sabitlenmiştir.

## 3. Görev Karışımı (Trafik Ağırlıkları)
*(Kaynak: `docs/scope.md` mentor kurumu tipik istek karışımı görüşmesinden sonra Faz 0.15'te kesinleşir; test koşulmadan sabitlenir.)*

| Görev Paketi | TR-RouteBench Hedef Boyut | İlan Edilen Trafik Ağırlığı |
| :--- | :---: | :--- |
| Belgeden bilgi çıkarma | 250 | `TODO(ölçülecek)` |
| Çok kaynaklı karşılaştırma | 200 | `TODO(ölçülecek)` |
| Sayısal akıl yürütme | 200 | `TODO(ölçülecek)` |
| Basit sohbet / sınıflandırma | 150 | `TODO(ölçülecek)` |
| Çok adımlı ajan görevi (RQ4) | 100 | `TODO(ölçülecek)` |
| Mentor alan paketi | 200 | `TODO(ölçülecek)` |

## 4. Güç Analizi (Faz 0.15)
*(Ölçüm aracı: `scripts/power_and_budget.py`, `src/sayzek/stats/power.py` · sonuç: `runs/power-budget/power_budget_summary.json`)*

- **Hedef güç:** `%80` (tek yönlü tip-I hata `α = 0,05`, `δ_max = 3` puan marjını test etmek için; minimum taban `400` öğe).
- **Koşu 1 (düşünme kapalı, `collect-20261202-134026-e6be71e6`, `n = 100`):**
  - B0/B1 ikili uyuşmazlık oranı: `0,230` (`21` yalnız küçük, `2` yalnız büyük) · eşleştirilmiş fark SD: `41,98` puan.
  - Gereken test boyutu: ikili `1.580` · sürekli `1.211` → `diff_plus_ci` (düşünme kapalı `glm-5.3` bozuk olduğu için referans alınmaz).
- **Koşu 2 (büyük katman thinking açık, `collect-20261202-185839-b8ebd59f`, `n = 81` tam öğe):**
  - B0/B1 ikili uyuşmazlık oranı: `0,086` (`3` yalnız küçük, `4` yalnız büyük) · eşleştirilmiş fark SD: `22,97` puan.
  - Gereken test boyutu: ikili `594` · sürekli `363` (önerilen taban `594`, planlanan `1.100 × %40 = 440`).
- **Yedek kural:** Test kümesi `594` öğeye büyütülemezse (planlanan `440` kalırsa) veya EVREN katman seçimi değişirse RQ1 non-inferiority yerine `fark + GA` olarak raporlanır ve iddia daraltılır (`δ_max` asla güç analizine göre genişletilmez).

## 5. Hesaplama Bütçesi Tahmini ve Durdurma Kuralı (Faz 0.15)
- **Oracle tahmini çağrı sayısı:** `1.100 × 3 katman × 3 tekrar = 9.900` çağrı.
- **EVREN token ve kredi tahmini (`configs/models.yaml`, 10M token/gün kotası):**
  - **Düşünme kapalı profili (`134026`, `n = 100`):** `~1.059.300` girdi + `~59.730` çıktı = **`1.119.030` toplam token** (`~2,81 CR` off-peak, `~5,62 CR` hafta içi 09:00–18:00 ×2; günlük `10M` kotanın `%11,2`'si).
  - **Büyük katman thinking açık profili (`185839`, `n = 81`):** `~1.037.382` girdi + `~590.388` çıktı = **`1.627.770` toplam token** (`~11,60 CR` off-peak, `~23,20 CR` peak ×2; günlük `10M` kotanın `%16,3`'ü).
  - **GPU-saniye karşılığı:** `TODO(ölçülecek)` *(EVREN API GPU-saniye raporlamaz; Kaggle 2× T4 ölçümü veya PREREG güncellemesi `docs/OPEN_QUESTIONS.md`'de karar bekliyor)*.
- **Koşu başı bütçe sınırı ve durdurma kuralı:**
  1. Tüm büyük oracle toplama koşuları hafta içi `09:00–18:00` (Europe/Istanbul) **dışında** (off-peak `1×` tarife) çalıştırılır.
  2. Koşu başı üst sınır (`1,2×` güvenlik payı): thinking açık oracle koşusu için **`1.953.324` toplam token** veya **`13,92 CR`** (düşünme kapalı için `1.342.836` token / `3,37 CR`). Aşımında koşu durdurulur (`daily_budget_usd` / kredi tavanı) ve küme boyutu küçültülür.
  3. `routed_model` değişirse (`RevisionDriftError`, Sert Kapı 8) veya ardışık üstel geri çekilme sonrası `503 upstream_overloaded` oranı `%20`'yi aşarsa toplama durdurulup kapasite/alternatif model incelenir.
