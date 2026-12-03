# ADR-005: Token Bazlı Maliyet Modeli ve İki GPU-Saniye Görünümü

## Bağlam
v2 denetiminde maliyetin istek bazında tanımlanmasının çıktı uzunluğu farklılıklarını ve yardımcı bileşen (embedding, guard, yönlendirici, ablasyonda self-consistency) maliyetlerini gizlediği tespit edilmiştir. Ayrıca yerel GPU kullanımını keyfi bir bulut fiyatıyla tek bir dolar sayısına sıkıştırmak sonuçları dönüşüm katsayısına duyarlı hale getirmektedir.

## Karar
Maliyet modeli token bazında ve **iki ayrı görünümle** raporlanır; bu iki görünüm zorla tek bir sayıya birleştirilmez:
1. **Token bazlı maliyet (`$/1M` girdi + çıktı token):** Referans fiyat tarifesi üzerinden tüm model katmanları ile embedding, guard, yönlendirici ve (ablasyonda) self-consistency maliyetlerini içerir.
2. **GPU-saniye görünümü (iki ayrı tanım; yerel donanımda değil, Kaggle 2× T4 profilleme koşusunda ölçülür, ADR-004):**
   - **İzole tek istek GPU-saniyesi:** Tek bir isteğin model yürütmesinde tükettiği GPU süresi.
   - **Amorti throughput GPU-saniyesi:** Hedef eşzamanlılıkta ölçülen throughput üzerinden istek başına düşen amorti GPU süresi.
- Referans bulut GPU fiyatıyla yapılan TL/USD dönüşümleri yalnızca duyarlılık analizi olarak verilir; dönüşüm katsayısına bağlı hiçbir ana iddia kurulmaz.

## Alternatifler
- **İstek sayısı bazlı maliyet:** Uzun ve kısa yanıtları eşit saydığı için yanıltıcıdır.
- **Tek bir birleşik karma maliyet skoru:** Referans GPU fiyat varsayımına göre sıralamayı değiştirebilir.

## Sonuçlar
- `configs/models.yaml` şu an yalnızca token fiyatını taşır. Fiyatlar EVREN kredisi (`CR`/1M) cinsinden, geçici olarak `*_usd` alanlarında tutuluyor. Para birimi alanı ve `gpu_sec_profile` alanları Faz 1.6 profilleme koşusunda eklenecek. `TODO(ölçülecek)`
- Pareto eğrileri her iki maliyet görünümü için ayrı çizilir.
- **EVREN / Kaggle ayrımı (Onaylı 4A):** EVREN API GPU-saniye raporlamadığından birincil RQ1 maliyet görünümü `$/1M` token / `CR` olarak ölçülür; izole ve amorti GPU-saniye görünümleri Kaggle 2× T4 (vLLM) üzerinde ayrı profilleme koşusuyla elde edilip raporlanır.

## Durum
Taslak

## Tarih
2026-12-02

## Bağlantılar
- [docs/PLAN.md](../PLAN.md)
- [docs/metrics.md](../metrics.md)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.6)
