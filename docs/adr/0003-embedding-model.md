# ADR-003: Embedding Modeli Seçimi

## Bağlam
Hem anlamsal önbellek (Faz 2) hem de embedding+LR / kNN yönlendiricileri (Faz 1) için Türkçe sorgularda düşük gecikmeli, düşük bellekli ve sert negatifleri olabildiğince ayırabilen bir gömme (embedding) modeli gereklidir. v2 denetiminde 30 ms ek yük hedefinin gerçekçi olmadığı görülmüş, bütçenin Faz 0 ölçümüyle sabitlenmesine karar verilmiştir.

## Karar
Faz 0 ölçümünü bekliyor. *(Varsayılan aday: `multilingual-e5-small` int8/ONNX. `BGE-M3` yalnızca doğruluk üst sınırı olarak denenir. Seçimde sert negatif ayrımı, CPU/GPU gecikmesi ve bellek kullanımı birlikte değerlendirilir.)*

## Alternatifler
- **`multilingual-e5-small` (int8 / ONNX):** Küçük ayak izi, CPU ve GPU'da hızlı çıkarım, çok dilli Türkçe desteği.
- **`BGE-M3`:** Daha yüksek doğruluk tavanı, ancak yüksek VRAM/RAM ve gecikme maliyeti; ana üretim varsayılanı yerine üst sınır referansı olarak değerlendirilir.
- **Yalnızca kelime/TF-IDF temsili:** Parafraz yakalama başarısı düşük kalır.

## Sonuçlar
- Faz 0.8'de CPU ve GPU'da ayrı aşama gecikmesi ölçülerek ek yük bütçesi ve yardımcı model maliyeti kesinleştirilecektir.
- **Ölçüm protokolü (`2026-12-03`):** `scripts/bench_latency.py`, Kaggle 2× T4 oturumunda (yerel donanım kullanılmaz, ADR-004) üç hedef: CPU fp32, CPU ONNX dinamik int8 (`avx512_vnni` destekleniyorsa o, yoksa `avx2`), GPU fp32. Girdi `data/pilot/route_pilot.jsonl` (100 soru), batch = 1, `query: ` ön eki, `20` ısınma atılır, `500` ölçüm. Adımlar: `docs/runbooks/kaggle-0.8-embedding.md`.
- **Ek yük bütçesi kuralı (ölçümden önce sabitlendi, `2026-12-03`):** Her cihaz için bütçe = ölçülen `pipeline_embed_*` (normalleştirme + embedding) **P95 × 1,5**, en yakın üst `5 ms`'ye yuvarlanır. Faz 2'de önbellek yolunun ek yükü bu bütçeyi aşarsa regresyon sayılır. Bütçe ölçüm sonucuna göre değiştirilmez; yalnızca donanım veya model revizyonu değişirse yeni ölçümle yeniden hesaplanır (Sert Kapı 8).
- **EVREN seçeneği (`2026-12-03`):** EVREN katalogunda `qwen3-embedding-8b` var. Ölçümün nerede ve hangi modelle yapılacağı proje sahibi kararını bekliyor (`docs/proje-sahibi/03-embedding-karari.md`: A = EVREN `qwen3-embedding-8b`, B = Kaggle `multilingual-e5-small`, C = ikisi). Bütçe kuralı seçilen yola aynen uygulanır.
- **Ölçüm sonuçları:** `TODO(ölçülecek)`

## Durum
Önerilen

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.8, 0.12)
- [ADR-002](0002-vector-index.md)
