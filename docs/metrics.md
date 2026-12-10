# Metrikler, Oracle Tanımı ve İstatistik Protokolü

Bu belge, deneylerde kullanılan puanlama metriklerini, oracle etiketleme kuralını, maliyet görünümlerini ve istatistiksel test protokolünü tanımlar. Tezdeki tüm sayılar test edilmiş analiz kodundan (`src/sayzek/scoring/`, `src/sayzek/stats/`) üretilir.

## 1. Görev Paketine Göre Kalite Metrikleri (0–100 Normalize Skor)

| Görev Paketi | Altın Cevap Türü | Birincil Puanlama | Normalizasyon (0–100) |
| :--- | :--- | :--- | :--- |
| Belgeden bilgi çıkarma | Kısa metin / tarih | Türkçe normalize EM + token F1 | `0–100` ölçeği |
| Çok kaynaklı karşılaştırma | Madde listesi | Rubrik + insan kalibrasyonlu yargıç (ADR-010) | `0–100` ölçeği |
| Sayısal akıl yürütme | Sayı | Sayısal tolerans `± %1` | İkili `0` / `100` |
| Basit sohbet / sınıflandırma | Etiket | Tam etiket doğruluğu (numaralı seçenekte numara kabulü, `SCORER_VERSION v1.4`) | İkili `0` / `100` |
| Çok adımlı ajan görevi (RQ4) | Son durum + araç izi | Faz 1: tek turlu önek eşleşmesi (`first_step`, `SCORER_VERSION v1.3`); T09+: tam durum/araç izi eşleşmesi (`state_match`, `full_trace`) | İkili `0` / `100` |

- **Toplam kalite skoru:** Önceden `PREREG.md`'de ilan edilen trafik karışımı ağırlıklarıyla **makro ortalama** + her görev paketi bazında ayrı raporlama.
- **Sınıflandırma etiket kuralı (`exact_label_score` — `PREREG.md` §2c):** Etiket, Türkçe normalleştirme ve noktalama temizliğinden sonra seçeneklerden biriyle birebir eşleşmelidir. İstemde numaralı `Seçenekler: 1) A  2) B …` satırı varsa (`TR-RouteBench v1_draft3+`), yanıtın **yalnızca** bir seçenek numarasından (`2`, `2)`) ya da numara ile **o numaranın kendi etiketinden** (`2) B`, `**2) B**`, `2. B`) oluştuğu durumda yanıt o seçenek sayılır; numara ile etiket uyuşmazsa (`1) B`), numara aralık dışındaysa ya da yanıtta başka sözcük varsa (`Cevap: 2`, `2) B çünkü …`) puan `0`'dır (`exact_label_score`, `SCORER_VERSION v1.4`).
- **Sayısal ayrıştırıcı kuralı (`parse_turkish_number` — ilkesel sabit kural):**
  - Çok adımlı yanıtlarda ara hesaplar ve düzeltilen tahminler başta geçtiğinden, yanıttaki **son geçerli sayısal belirteç** sonuç olarak alınır (tek sayılık yanıtlarda ilk ve son aynıdır).
  - Bitişik/bozuk ayırıcılı belirteçler (`103575.395.879,50`, `2.2.4400` gibi) 3 basamaklı grup doğrulamasından (`_parse_single_number_token`) geçemediği için atlanır ve yalnızca o sayısal belirteç varsa `None` (`0` puan) döner.
  - Çift ayırıcılı (`1.250,50` / `1,250.50`), çoklu noktalı (`1.250.000`) ve tek noktalı 3 basamaklı grup (`[1-9]\d{0,2}\.\d{3}`, ör. `1.250`) biçimleri Türkçe binlik ayırıcı sayılır (`0.xxx` ve `3.14` gibi 1–2 basamaklılar ondalık kalır). **Ödünleşim:** Bu kural gereği `2.125 saat` → `2125.0`, `1.500 kg` → `1500.0` okunur; üç ondalık basamaklı Türkçe değerlerde virgül (`2,125`) kullanılmalıdır.

## 2. Oracle Etiketleme Kuralı (Sabit — Onaylı 3A)
- Her soru her model katmanına **3 kez** sorulur.
- **Görev türüne göre doğruluk eşiği (`src/sayzek/scoring/oracle.py`):** İkili puanlayıcılarda (`numeric`, `label`, `state_match`) **`skor == 100`**, kısmi/sürekli puanlayıcılarda (`em_f1`, ADR-010 `rubric`) **`skor ≥ 80`**.
- **`agent` puanlama modları (`src/sayzek/scoring/state_match.py`, `SCORER_VERSION v1.3` ile eklendi):**
  - **Veri şeması ve toplama vs etiketleme ayrımı:** Veri dosyasındaki `scorer_type: state_match` alanı değiştirilmez; mod eşlemesi kodda (`agent_scoring: first_step | full_trace`) yapılır. Aşama 3 toplama yapılandırmasındaki (`configs/experiments/routebench-v1-draft3-trainval-think.yaml`) `scorer_version: v1.2` alanı **toplama anının** kaydıdır ve değiştirilmez; oracle etiket çıktıları (`oracle_labels.jsonl`, `oracle_summary.json`, `oracle_summary.md`) ise etiketleme anında gerçekten kullanılan `SCORER_VERSION` (`v1.3`; `2026-12-10` itibarıyla `v1.4`) ve `agent_scoring` modunu kaydeder.
  - **Faz 1 varsayılanı (`first_step`, Karar 2 = a):** Tek turda üretilen `tool_calls` listesi önce OpenAI şema doğrulamasından geçer. Liste boş değilse (`k = len(üretilen) >= 1`) ve beklenen izin ilk `k` adımıyla (`expected_tool_trace[:k]`) ad ve argümanlar (`_json_exact_equal`) bakımından birebir örtüşüyorsa **`100`** puan verilir; çağrı yok, yalnızca metin, `k > len(expected_tool_trace)`, yanlış sıra/argüman veya şema ihlalinde **`0`** döner. *Sınırlılık:* İlk adım tek turda ölçüldüğünden `agent` paketi ilk adımda tavana yakındır (50 öğelik duman `train` deposunda `medium` `29/30` çağrı / `10/10` öğe, `large` `24/30` / `8/10`, `small` `18/30` / `6/10` geçmektedir).
  - **T09 sonrası tam iz modu (`full_trace` / `state_match_score`):** `tool_calls` JSON Schema doğrulamasını geçemezse otomatik **`0`** alır; açık son durum JSON'u (`final_state`/`expected_final_state`) veya tek turlu `tool_calls` izi beklenenle anahtar/değer/sıra bakımından birebir örtüşürse **`100`**, kısmi eşleşmede **`0`** döner (`agent/` T09 kapısı sonrasına bırakılmıştır).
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
- **Uygulama kuralı (Onaylı 4A):** EVREN API üzerinde birincil RQ1 değerlendirmesi token/kredi (`$/1M` + `CR`) görünümünde raporlanır; GPU-saniye (izole + amorti) görünümleri Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme koşusuyla elde edilir (`PREREG.md` §1).

## 4. İstatistiksel Protokol ve Altın Test Gereksinimleri
- **Eşleştirilmiş bootstrap:** `10.000` yeniden örnekleme, sabit tohum, `%95` güven aralığı (iki yanlı veya önbellek yanlış isabetinde tek yönlü `%95` üst sınır).
- **McNemar testi:** Önceden kaydedilmiş ikili doğruluk karşılaştırmaları.
- **Holm düzeltmesi:** Çoklu hipotez karşılaştırmalarında aile-bazlı hata kontrolü.
- **Etiketleyici uyumu:** İkili kararlarda `Cohen κ`, sıralı etiketlerde ağırlıklı `κ` (hedef `≥ 0,80`).
- **Yönlendirici ayrımı:** "Küçük katman yeterli mi?" ikili kararında `AUROC` (hedef `≥ 0,80`).
- **Gecikme protokolü:** Isınma koşusu atılır, `5` tekrar, sabit yük profili (`5–10` eşzamanlı), `P50 / P95 / P99` yükseltilen ve yükseltilmeyen istekler için ayrı + streaming'de `TTFT` (cascade açıkken toplam süre).
