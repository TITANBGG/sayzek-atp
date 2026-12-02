# Metrikler, Oracle Tanımı ve İstatistik Protokolü

Bu belge, deneylerde kullanılan puanlama metriklerini, oracle etiketleme kuralını, maliyet görünümlerini ve istatistiksel test protokolünü tanımlar. Tezdeki tüm sayılar test edilmiş analiz kodundan (`src/sayzek/scoring/`, `src/sayzek/stats/`) üretilir.

## 1. Görev Paketine Göre Kalite Metrikleri (0–100 Normalize Skor)

| Görev Paketi | Altın Cevap Türü | Birincil Puanlama | Normalizasyon (0–100) |
| :--- | :--- | :--- | :--- |
| Belgeden bilgi çıkarma | Kısa metin / tarih | Türkçe normalize EM + token F1 | `0–100` ölçeği |
| Çok kaynaklı karşılaştırma | Madde listesi | Rubrik + insan kalibrasyonlu yargıç (ADR-010) | `0–100` ölçeği |
| Sayısal akıl yürütme | Sayı | Sayısal tolerans `± %1` | İkili `0` / `100` |
| Basit sohbet / sınıflandırma | Etiket | Tam etiket doğruluğu | İkili `0` / `100` |
| Çok adımlı ajan görevi (RQ4) | Son durum + araç izi | Durum eşleşmesi | `0–100` ölçeği |
| Mentor alan paketi | Alana göre | Alana göre (`docs/scope.md`) | `0–100` ölçeği |

- **Toplam kalite skoru:** Önceden `PREREG.md`'de ilan edilen trafik karışımı ağırlıklarıyla **makro ortalama** + her görev paketi bazında ayrı raporlama.
- **Sayısal ayrıştırıcı kuralı (`parse_turkish_number`):** Çift ayırıcılı (`1.250,50` / `1,250.50`), çoklu noktalı (`1.250.000`) ve `[1-9]\d{0,2}\.\d{3}` biçimli Türkçe binlik ayırıcıları (`1.250` → `1250.0`) destekler; `0.xxx` (`0.005`, `0.125`) ve 1–2 basamaklı noktalı değerler (`3.14`) ondalık olarak korunur.

## 2. Oracle Etiketleme Kuralı (Sabit)
- Her soru her model katmanına **3 kez** sorulur.
- En az **2/3** doğru yanıt veren katman o soruda **yeterli** kabul edilir.
- **Oracle etiketi:** Yeterli olan en ucuz katman (sıralı etiket).
- Hiçbir katman yeterli değilse **"çözülemez"** (yönlendirici eğitiminden çıkarılır, testte ayrı raporlanır).
- Küçük yeterli, orta yetersiz ise **"monoton olmayan"** etiketi eklenir.

## 3. Maliyet Görünümleri (ADR-005)
1. **Token bazlı (`$/1M` girdi+çıktı token):** Tüm katmanlar + embedding, guard, yönlendirici ve (ablasyonda) self-consistency maliyetleri dahil.
2. **Yerel GPU-saniye (iki ayrı tanım):**
   - İzole tek istek GPU-saniyesi
   - Hedef eşzamanlılıkta throughput'tan amorti GPU-saniye
- İki görünüm tek sayıya birleştirilmez; Pareto eğrileri ayrı çizilir.

## 4. İstatistiksel Protokol ve Altın Test Gereksinimleri
- **Eşleştirilmiş bootstrap:** `10.000` yeniden örnekleme, sabit tohum, `%95` güven aralığı (iki yanlı veya önbellek yanlış isabetinde tek yönlü `%95` üst sınır).
- **McNemar testi:** Önceden kaydedilmiş ikili doğruluk karşılaştırmaları.
- **Holm düzeltmesi:** Çoklu hipotez karşılaştırmalarında aile-bazlı hata kontrolü.
- **Etiketleyici uyumu:** İkili kararlarda `Cohen κ`, sıralı etiketlerde ağırlıklı `κ` (hedef `≥ 0,80`).
- **Yönlendirici ayrımı:** "Küçük katman yeterli mi?" ikili kararında `AUROC` (hedef `≥ 0,80`).
- **Gecikme protokolü:** Isınma koşusu atılır, `5` tekrar, sabit yük profili (`5–10` eşzamanlı), `P50 / P95 / P99` yükseltilen ve yükseltilmeyen istekler için ayrı + streaming'de `TTFT` (cascade açıkken toplam süre).
