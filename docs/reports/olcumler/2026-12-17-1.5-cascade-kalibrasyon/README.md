# Faz 1.5 — Cascade kalibrasyonu (2026-12-17)

> **Güncelleme (23 Aralık 2026):** Sayılar, yanlış sayısal altınlar içeren `v1_draft4` ile hesaplandı. Güncel kalibrasyon [yeniden hesap raporunda](../2026-12-23-1.4-yeniden-hesap/README.md).

## Yöntem

Kalibrasyon yalnızca train'de yapıldı; val yalnızca son kontrol için kullanıldı. `state_match` skorları scorer v1.4 ile hizalandı: `first_step` override'ı, resmi etiketli 1.376 öğede 0 uyuşmazlık. Test öğeleri okunmadı. Train'de 1.456 öğe içinden 324 comparison ertelendi; kalibrasyon örneklemi `1132` öğeydi.

## Kalibrasyon sonuçları

| Katman | Sıcaklık | n | Eksik logprob | ECE önce | ECE sonra |
| :--- | ---: | ---: | ---: | ---: | ---: |
| small | 0.50 | 1132 | 0 | 0.2009 | 0.1888 |
| medium | 0.50 | 1132 | 0 | 0.1262 | 0.1049 |

Train'de seçilen cascade eşiği `0.60`; B1 makro skoru `83.45`, marj `3.0` puan ve koşul `True`. Val'de 244/312 öğe puanlandı; 68 comparison ertelendi. Val AUC `[0,B1]` `80.2730`.

## Sınırlılıklar

- Comparison yargıcı ve bütçesi için senin kararın bekleniyor; ertelenen öğeler dışarıda kaldı.
- Test split okunmadı ve doğrudan test-overlap denetimi yapılmadı.
- `sim.calibration.evaluate_val_with_cost_model` içindeki sonuçlar maliyet raporuna bağlanmıştır; CR/USD dönüşümü yapılmadı.

Yeniden üretim: `uv run python scripts/faz1_val_analysis.py routing --out-dir runs/<yeni-klasör>`. Yerel `runs/store-v1`, `runs/release/tr-routebench-v1-draft4-trainval/items/` ve `runs/faz1.4-router-val-20261217/embeddings.jsonl` önbelleği gerekir; API çağrısı yapmaz, test bölümünü okumaz ve var olan çıktı klasörünü yeniden kullanmayı reddeder. `routing` yaklaşık 10 dakika sürer. Bu raporun sayıları `runs/faz1-val-routing-20261217/` koşusunda birebir yeniden üretildi.

Detaylı JSON: `runs/faz1-val-routing-20261217/calibration/calibration_report.json`.
