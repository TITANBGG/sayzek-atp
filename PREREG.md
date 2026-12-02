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
- **Hedef güç:** `%80` (tip-I hata `α = 0,05`, `δ_max = 3` puan marjını test etmek için).
- **Pilot uyuşmazlık oranı (`σ` / çift uyumsuzluğu):** `TODO(ölçülecek)` *(100 soruluk mikro pilottan hesaplanacak)*.
- **Gereken test kümesi boyutu:** `TODO(ölçülecek)` *(minimum `400` öğe)*.
- **Yedek kural:** Mevcut küme yetmezse test kümesi büyütülür; bu da mümkün değilse RQ1 non-inferiority yerine `fark + GA` olarak raporlanır ve iddia daraltılır (`δ_max` asla güç analizine göre genişletilmez).

## 5. Hesaplama Bütçesi Tahmini ve Durdurma Kuralı (Faz 0.15)
- **Oracle tahmini çağrı sayısı:** `~1.100 × 3 katman × 3 tekrar = ~9.900` çağrı.
- **Tahmini token ve GPU-saat karşılığı:** `TODO(ölçülecek)` *(Faz 0.3 GPU throughput ölçümü sonrası hesaplanacak)*.
- **Koşu ve deney başı bütçe sınırı / durdurma kuralı:** `TODO(ölçülecek)`.
