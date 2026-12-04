# ADR-010: LLM Yargıç Modeli, Kalibrasyon ve Uzunluk Yanlılığı Kontrolü

## Bağlam
TR-RouteBench'teki "çok kaynaklı karşılaştırma" (200 soru) görev paketi madde listesi formatında çıktı üretir ve kısa metin EM/F1 ile doğrudan puanlanamaz. Bu görev paketi için rubrik temelli bir LLM yargıç kullanılması planlanmaktadır; ancak değerlendirilen modellerle aynı aileden/aynı modelle üretip puanlamak anti-hedeftir ve LLM yargıçlar uzun yanıtları kayırma (verbosity bias) eğilimi taşır.

## Karar
Faz 1 kalibrasyonunu bekliyor. Model katmanları kilitlendi (ADR-004, `2026-12-03`): `gemma-4-31b`, `qwen3.8-flash-next` ve `glm-5.3`. Yargıç bu üç modelden ve aynı model ailelerinden (Google, Qwen, ZAI) seçilemez. **Üretici–yargıç ayrımı (`2026-12-04`):** LLM yargıç, rubrik veya taslak veri üreten modelle (`deepseek-v4.1-flash`, `K10`) de aynı olamaz; uygun farklı bir aday bulunamazsa `comparison` paketi yalnızca insan etiketiyle puanlanır. Seçim Faz 1 kalibrasyon sonucuna bağlıdır. *(Sabit kurallar: Yargıç modeli değerlendirilen model katmanlarından ve rubrik/veri üreticiden bağımsız seçilir; toplam en az **100 öğelik** insan puanlı kalibrasyon seti üzerinde yargıç–insan uyumu ve uzunluk–skor korelasyonu raporlanır; rubrik yanıt uzunluğunu ödüllendirmeyecek şekilde yazılır.)*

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
