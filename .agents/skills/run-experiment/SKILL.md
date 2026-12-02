---
name: run-experiment
description: Deney yapılandırmasını çalıştırır, T05 koşu manifestini doğrular ve runs/ altındaki çıktıyı özetler.
---

# Deney Koş (`/run-experiment`)

1. Hedef deney YAML dosyasının (`configs/experiments/<ad>.yaml`) sürümünü, tohumunu ve veri/model revizyonunu kontrol et. Çalışma ağacı kirliyse uyarıyı kaydet.
2. `uv run sayzek eval run <config>.yaml` komutunu çalıştır.
3. `runs/<tarih>-<kısa_hash>/` altında `manifest.json` (T05 şemasına uygun), `telemetry.jsonl` ve `tables/` dosyalarının üretildiğini doğrula.
4. Üretilen metrikleri, güven aralıklarını ve maliyet görünümlerini (`$/1M token` ve `GPU-saniye` ayrı) özetle; test kümesi söz konusuysa tek koşu kuralını ihlal etme.
