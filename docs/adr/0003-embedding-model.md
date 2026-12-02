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

## Durum
Önerilen

## Tarih
2026-12-02

## Bağlantılar
- [docs/phases/faz-0.md](../phases/faz-0.md) (Görev 0.8, 0.12)
- [ADR-002](0002-vector-index.md)
