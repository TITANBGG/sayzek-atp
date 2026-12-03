# 3 — Faz 0.8: Embedding Ölçümü Nerede Yapılsın?

> **Tamamlandı (`2026-12-03`).** Seçimin A oldu ve ölçümü yaptım: normalleştirme + embedding P95 `486 ms`, kurala göre ek yük bütçesi `730 ms`. Ayrıntılar ADR-003'te. Senden bu dosyada başka bir şey beklemiyorum.

## Durum
Kaggle yerine EVREN'i tercih ettiğini not ettim: LLM koşuları zaten EVREN'de ve öyle kalacak; Kaggle yalnızca son çare.

0.8 ölçümü ise farklı bir şey: önbellek her istekte cümleyi bir **embedding modeline** sokacak; bunun ne kadar gecikme eklediğini ölçüyoruz. EVREN kataloğunu kontrol ettim (`2026-12-03`): **`qwen3-embedding-8b`** sunuluyor. Yani EVREN'de yapılabilir, ama ölçülen şey ve model değişir:

| Seçenek | Model | Nerede çalışır | Artısı | Eksisi |
| :--- | :--- | :--- | :--- | :--- |
| **A — EVREN** | `qwen3-embedding-8b` | EVREN (H200), ağ üzerinden API çağrısı | Kaggle'a gerek yok; büyük ve güçlü model, Türkçe anlam ayrımı muhtemelen daha iyi | Her istekte ağ gecikmesi eklenir; EVREN kapasite sorunu (`503`) olursa önbellek devre dışı kalır (fail-open, istek yine çalışır); embedding de kotadan düşer (çok az) |
| **B — Kaggle** | `multilingual-e5-small` | Ağ geçidinin yanında, yerel CPU/GPU | Ağdan bağımsız, çok hızlı, ADR-003'teki orijinal plan | Ölçüm için Kaggle gerekiyor (hazır, 10–15 dk) |
| **C — İkisi de** | İkisi | A + B | Faz 2'de ikisini doğruluk ve gecikme açısından karşılaştırabiliriz (tezde güçlü bir karşılaştırma) | İki ölçüm |

**Önerim: A ile başla.** EVREN tercihine uygun, şimdi hemen ölçebilirim (birkaç yüz kısa embedding çağrısı, kota açısından önemsiz). B'yi Faz 2'de karşılaştırma için tutarız; o zaman Kaggle'a bir kez gerekirse girilir.

## Senden şunu yapmanı istiyorum
Birini işaretle:
- [x] **A** — EVREN `qwen3-embedding-8b` ile ölç **(önerilen)**
- [ ] **B** — Kaggle'da `multilingual-e5-small` ile ölç (runbook hazır)
- [ ] **C** — İkisi de

A seçilirse ADR-003'ü (embedding modeli) EVREN seçeneğini içerecek şekilde güncelleyip ölçümü ben yaparım; senden başka bir şey gerekmez.
