# ADR-010: LLM Yargıç Modeli, Kalibrasyon ve Uzunluk Yanlılığı Kontrolü

## Bağlam
TR-RouteBench'teki "çok kaynaklı karşılaştırma" (200 soru) görev paketi madde listesi formatında çıktı üretir ve kısa metin EM/F1 ile doğrudan puanlanamaz. Bu görev paketi için rubrik temelli bir LLM yargıç kullanılması planlanmaktadır; ancak değerlendirilen modellerle aynı aileden/aynı modelle üretip puanlamak anti-hedeftir ve LLM yargıçlar uzun yanıtları kayırma (verbosity bias) eğilimi taşır.

## Karar
Faz 1 kalibrasyonunu bekliyor. Model katmanları kilitlendi (ADR-004, `2026-12-03`): `gemma-4-31b`, `qwen3.8-flash-next` ve `glm-5.3`. Yargıç bu üç modelden ve aynı model ailelerinden (Google, Qwen, ZAI) seçilemez. **Üretici–yargıç ayrımı (`2026-12-04`):** LLM yargıç, rubrik veya taslak veri üreten modelle (`deepseek-v4.1-flash`, `K10`) de aynı olamaz.

**EVREN `/v1/models` doğrulaması (`2026-12-06`):** EVREN kataloğundaki `laya` (`source_model: evren/laya-tr-v5`, `license_url: https://huggingface.co/convaiinnovations/laya`) ve `clef` (`source_model: Cloudflare/clef`) modelleri `task: "decision"` (`completion_token_price: 0.0`, `default_max_output_tokens: null`, `tools/thinking/response_format: false`) türünde olup üretici `chat` modeli değildir. Kalan sohbet modelleri (`gemma-4-31b`, `qwen3.8-flash-next`, `glm-5.3`, `deepseek-v4.1-flash`, `qwen3-vl-30b`, `auto`) aile/üretici/Hard Gate 8 kısıtları nedeniyle uygun olmadığından, EVREN üzerinde bağımsız bir üretici sohbet yargıcı bulunmamaktadır.

**Seçim sırası (`2026-12-06` proje sahibi kararı):** Her iki durumda da önce **≥ 100 öğelik insan puanlı `comparison` kalibrasyon seti** oluşturulur; ardından ya `laya`/`clef` (decision puanlayıcı olarak) ya da harici/Kaggle bağımsız bir aday bu insan seti üzerinde sınanır (`κ ≥ 0,80` ve uzunluk yanlılığı kontrolü). Hiçbir bağımsız aday eşiği geçemezse `comparison` paketi yalnızca insan etiketiyle puanlanır. *(Sabit kurallar: Yargıç modeli değerlendirilen model katmanlarından ve rubrik/veri üreticiden bağımsız seçilir; toplam en az **100 öğelik** insan puanlı kalibrasyon seti üzerinde yargıç–insan uyumu ve uzunluk–skor korelasyonu raporlanır; rubrik yanıt uzunluğunu ödüllendirmeyecek şekilde yazılır.)*

**Karar 4 = Seçenek 3 (`2026-12-07` proje sahibi kararı):** `comparison` paketi için **EVREN dışında bağımsız model ailesinden bir LLM yargıç** seçilir ve [`comparison_cal100_v1.jsonl`](../../data/routebench/calibration/comparison_cal100_v1.jsonl) (≥ 100 `train` öğesi) üzerinde insan puanlarıyla kalibre edilir (**`κ ≥ 0,80`** ve uzunluk yanlılığı raporu zorunludur). Bağımsız yargıç bu kalibrasyonu geçemezse geri dönüş planı **Seçenek 4a**'dır (`comparison` yanıtları toplanıp saklanır). Harici yargıç sağlayıcısı, model kimliği ve bütçe onayı `TODO(proje sahibi)` olarak açıktır; bu ADR'nin durumu kalibrasyon sonucu doğrulanana kadar `Önerilen` kalır.

### Kalibrasyon kapısı (yargıç koşulmadan önce sabitlenir)

**Karar** `TODO(proje sahibi)`

**Uzunluk yanlılığı kabul ölçütü** `TODO(proje sahibi)`

κ ≥ 0,80 eşiği korunur. [Sahip görevi 16](../proje-sahibi/16-comparison-yargic-kararlari.md) uyarınca aşağıdaki ölçülerden biri ilk çağrıdan önce seçilir.

- **`pass80_kappa` (`pass80`, önerilen birincil)** insanın ve yargıcın genel puanlarının ≥ 80 olup olmadığına ilişkin Cohen κ değeridir. Oracle yeterlilik kararını doğrudan ölçer. Aynı tarafta kalan büyük puan farklarını gizleyebilir ve sınıflar dengesizse kararsız olabilir.
- **`criterion_kappa` (`criterion`)** tüm etkin rubrik maddelerindeki ikili kararları birleştirerek Cohen κ hesaplar. Aynı genel puana farklı maddeler üzerinden ulaşan değerlendirmeleri ayırt eder. Çok maddeli yanıtların etkisi daha büyüktür.
- **Quadratic weighted κ (`quadratic`)** 0–100 puanları karşılaştırır ve büyük farkları karesel ağırlıkla cezalandırır. 79 ve 80 gibi birbirine yakın puanlar ayrı oracle etiketleri üretse bile bu farkın etkisi küçük kalır.

Analizci **Karar** satırı açıkken veya `--gate` verilmediğinde `passes=null` döndürür. Sabitlenmiş kararla çelişen bir seçenek hata verir. Doğrusal ağırlıklı κ ve uzunluk korelasyonları da raporlanır. Geçersiz satırlar katmanlara göre sayılır ve puan istatistiklerinden çıkarılır. Oran tüm satırların %5’ini aşarsa kalibrasyon geçersizdir. Anthropic veya Claude için rol ayrımı raporda beyan edilir.

## Alternatifler
- **Değerlendirilen büyük katmanı yargıç yapma:** Kendi çıktılarını kayırma riski taşır (anti-hedef).
- **Tamamen insan puanlaması:** ~2.930 soru × 3 katman × 3 tekrar (~26.000 çağrı; `PREREG.md` §4b `K3`) ölçeğinde pratik değildir.
- **Yalnızca ROUGE/BERTScore:** Çok kaynaklı karşılaştırma rubriğindeki mantıksal/maddesel eksiklikleri yakalayamaz.

## Sonuçlar
- Kalibrasyon seti uyumu (`κ` / korelasyon) ve uzunluk yanlılığı raporu Faz 1'de bu ADR'ye eklenerek karar kilitlenecektir.

## Durum
Önerilen

## Tarih
2026-12-02

## Bağlantılar
- [docs/metrics.md](../metrics.md)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.2, 1.3)
