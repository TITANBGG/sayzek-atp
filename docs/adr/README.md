# Mimari Karar Kayıtları (ADR)

Her önemli mimari veya deneysel karar burada belgelenir. Yeni ADR açmak için [0000-template.md](0000-template.md) şablonunu kullanın.

| No | Başlık | Durum | Tarih | Kritik Bağımlılık |
| :--- | :--- | :--- | :--- | :--- |
| [ADR-001](0001-openai-compatible-gateway.md) | Neden OpenAI uyumlu ağ geçidi, neden kütüphane değil? | Kabul Edildi | 2026-12-03 | Denetim: Faz 1.0 |
| [ADR-002](0002-vector-index.md) | Vektör indeksi seçimi | Kabul Edildi (numpy tam arama + SQLite) | 2026-12-04 | Faz 2 önbellek |
| [ADR-003](0003-embedding-model.md) | Embedding modeli seçimi | Kabul Edildi (EVREN `qwen3-embedding-8b`, bütçe 730 ms) | 2026-12-03 | Doğruluk: Faz 2 |
| [ADR-004](0004-model-server.md) | Model sunucusu ve hesaplama ortamı (EVREN birincil, Kaggle yedek) | Kabul Edildi | 2026-12-03 | **Sert Kapı 1 açıldı** (cascade kodu yazılabilir) |
| [ADR-005](0005-token-cost-and-gpu-seconds.md) | Token bazlı maliyet modeli ve iki GPU-saniye görünümü | Kabul Edildi | 2026-12-06 | EVREN CR / Kaggle GPU-sn |
| [ADR-006](0006-cache-key-eligibility-lifecycle.md) | Önbellek anahtarı, uygunluk, yazma politikası ve yaşam döngüsü | Kabul Edildi (T01 kuralları + TTL) | 2026-12-04 | **Sert Kapı 2 açıldı** (önbellek kodu yazılabilir) |
| [ADR-007](0007-streaming-cascade-policy.md) | Streaming ile cascade arasındaki politika | Kabul Edildi | 2026-12-06 | ADR-004 (eşikler `dev`'de) |
| [ADR-008](0008-agent-plan-and-execute-step-inference.md) | Ajan mimarisi (plan-and-execute) ve adım çıkarım kuralları | Taslak | 2026-12-02 | T09 Ocak kapısı |
| [ADR-009](0009-morphological-analyzer.md) | Türkçe morfolojik analizör seçimi | Kabul Edildi (`lightweight_rule`, imza v2) | 2026-12-03 | Faz 0 RQ2 pilotu |
| [ADR-010](0010-llm-judge-calibration.md) | LLM yargıç modeli, kalibrasyon ve uzunluk yanlılığı | Önerilen | 2026-12-02 | Faz 1 çok kaynaklı görev |
| [ADR-011](0011-cache-verifier.md) | Önbellek adayının doğrulanması | Kabul Edildi | 2026-12-28 | ADR-006 kural 6, Faz 2.4 |
