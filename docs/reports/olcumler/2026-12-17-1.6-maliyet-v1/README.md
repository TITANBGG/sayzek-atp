# Faz 1.6 — Maliyet modeli v1 (2026-12-17)

> **Güncelleme (23 Aralık 2026):** Sayılar, yanlış sayısal altınlar içeren `v1_draft4` ile hesaplandı. Güncel maliyet tablosu [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).
>
> **Adlar (23 Aralık 2026):** `B3a` satırları bizim yönlendiricilerimizdir ve artık `B3c` ile başlar; `B3a` adı plandaki gibi hazır RouteLLM'e ayrıldı. `B2_random` yalnızca anahtar kelime kuralının katman oranını kopyalayan tek bir çekiliştir, öteki satırların rastgele karşılığı değildir. Her politikanın kendi rastgele karşılığı [temel çizgi raporunda](../2026-12-23-1.4-temel-cizgiler/README.md).
>
> Yeni B3c satırının trafik karışımı ve fiyat duyarlılığı [AUROC taraması ve B3c raporunda](../2026-12-17-1.4-yonlendirici-auroc/README.md) yer alıyor.

## Kapsam

Maliyetler Adım 2'nin train'de kalibre edilmiş cascade çıktısından ve 244 puanlanabilir val öğesinden hesaplandı; 68 comparison etiketi ertelendi. `state_match` scorer v1.4 `first_step` ile hizalandı ve resmi etiketli 1.376 öğede 0 uyuşmazlık verdi. Test öğeleri okunmadı.

Aşağıdaki `CR/öğe` ve `CR/1M token` değerleri model kayıtlarındaki EVREN CR fiyatlarına dayanır. JSON içindeki legacy `*_usd` alan adları USD dönüşümü değildir. Makro sütunu trafik ağırlıklı skor özetidir.

| Politika | Trafik ağırlıklı skor | Yanıt maliyeti (CR/öğe) | Token/öğe | CR/1M token |
| :--- | ---: | ---: | ---: | ---: |
| B0_small | 77.05 | 0.00011430 | 274.0 | 0.4172 |
| B1_large | 84.64 | 0.00876520 | 733.9 | 11.9434 |
| B2_random | 77.35 | 0.00078858 | 344.5 | 2.2888 |
| B3a_rule | 75.45 | 0.00037171 | 330.7 | 1.1240 |
| B4_cascade | 79.43 | 0.00155242 | 382.0 | 4.0643 |
| B6_oracle | 91.98 | 0.00348079 | 476.2 | 7.3101 |

## Embedding yönlendiricilerinin yanıt maliyeti

Aşağıdaki tutarlar yalnızca seçilen yanıt modellerinin response maliyetidir. qwen3 embedding çağrıları, yerel router çalışması ve GPU maliyeti dahil değildir.

| Yönlendirici | Makro skor | Yanıt CR/öğe | Yanıt CR/1M token |
| :--- | ---: | ---: | ---: |
| B3a embedding LR | 77.05 | 0.00011473 | 0.4177 |
| B3b kNN embedding | 79.83 | 0.00058190 | 1.9304 |

## Fiyat oranı duyarlılığı

Tablo, her politikanın B1'e göre maliyet azalmasını gösterir. Fiyat oranları ön kayıttaki `[1, 5, 14, 25]` ızgarasından alınmıştır.

| Fiyat oranı | B0 | B2 | B3a RuleRouter | B4 cascade | B6 oracle |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 82.88% | 66.08% | 68.53% | 65.22% | 44.27% |
| 5 | 96.58% | 87.64% | 92.15% | 79.86% | 57.83% |
| 14 | 98.78% | 91.11% | 95.94% | 82.21% | 60.01% |
| 25 | 99.32% | 91.96% | 96.87% | 82.78% | 60.54% |

B4 eşik seçimi train'de `0.60` oldu. B3a maliyet satırı `evaluate_val_with_cost_model` içindeki RuleRouter varsayılan eşiklerini kullanır; Adım 1'deki train-seçilmiş RuleRouter eşiği değildir.

## Açık sınırlılıklar

- Embedding çağrısının API `total_tokens` değeri `529.874`; manifest tahmini üst sınırı `1.516.383` token, bütçe sınırı `2.000.000`. Ayrı weighted-token alanı kaydedilmedi. Embedding API fiyatı `TODO(ölçülecek)` ve response-only maliyetlere dahil değil.
- GPU-saniye izole ve amorti değerleri `TODO(ölçülecek)`; bu gece ölçülmedi.
- Comparison hariç tutuldu ve kalan paket ağırlıkları yeniden ölçeklendi; bu geçici seçenek senin kararını bekliyor.
- USD kur dönüşümü yapılmadı; maliyet birimi EVREN CR olarak kaldı.

Yeniden üretim: `uv run python scripts/faz1_val_analysis.py routing --out-dir runs/<yeni-klasör>`. Yerel `runs/store-v1`, `runs/release/tr-routebench-v1-draft4-trainval/items/` ve `runs/faz1.4-router-val-20261217/embeddings.jsonl` önbelleği gerekir; API çağrısı yapmaz, test bölümünü okumaz ve var olan çıktı klasörünü yeniden kullanmayı reddeder. `routing` yaklaşık 10 dakika sürer. Bu raporun sayıları `runs/faz1-val-routing-20261217/` koşusunda birebir yeniden üretildi.

Detaylı JSON: `runs/faz1-val-routing-20261217/cost/cost_report.json`.
