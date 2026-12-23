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

## Uygulama (Faz 1.6, maliyet modeli v1 — `2026-12-04`)
- Kod: `src/sayzek/sim/cost.py`; testler `tests/unit/test_cost_model.py` (yalnızca sentetik veri; hiçbir EVREN fiyatı veya GPU ölçümü kullanılmadı).
- **Girdi:** öğe başına çağrı listesi (`ItemCost.calls`). Cascade öğesi çağırdığı her katmanı, yardımcı bileşenler (embedding, guard, yönlendirici) kendi fiyatlarıyla ayrı çağrı olarak sayılır.
- **Trafik karışımı:** `PREREG §3` ağırlıkları (`PREREG_TRAFFIC_WEIGHTS`, `package` adlarıyla). Ortalama **paket bazında** alınıp ağırlıklandırılır; öğe sayısı fazla olan paket sonucu domine etmez. Ağırlıkların toplamı 1 değilse, ağırlıklı bir pakette öğe yoksa veya ağırlık dışında paket varsa hata verilir. Eksik paketli kümelerde (ör. pilot) `restrict_weights` açıkça çağrılarak yeniden normalize edilir.
- **Bilinmeyen fiyat:** fiyatı `None` olan bileşenin (ör. `qwen3-embedding-8b`, `TODO(ölçülecek)`) maliyeti sıfır sayılmaz; özet `cost_complete = false` ve `unpriced_components` ile eksikliği bildirir.
- **GPU-saniye:** izole ve amorti görünümler ayrı alanlardır ve dolar maliyetine eklenmez. Bir çağrının ölçümü eksikse ilgili görünüm `None` döner (kısmi toplam GPU süresini olduğundan az gösterirdi).
- **Fiyat oranı duyarlılık eğrisi:** `price_ratio_curve`, oran `r` için `large` katman fiyatını `r × small` (girdi ve çıktı ayrı) yapar, diğer fiyatlar sabit kalır; politika ve taban (ör. B1) karışım maliyetini ve yüzde düşüşü verir.
- **Offline değerlendirici bağlantısı (`2026-12-05`):** `OfflineEvalResult.item_costs` her politika için öğe başına çağrı listesini verir (B0–B3 tek çağrı, B4 cascade denenen her katman; bileşen adı katman adıdır). Alan serileştirmeden hariç tutulur, rapor JSON biçimi değişmez. Öğe listesinin token, dolar, GPU-saniye ve kalite toplamlarının mevcut toplu alanlarla birebir tuttuğu `tests/unit/test_baselines_offline.py` ile denetlenir.
- **Kalan:** 1.3 sonrası tabloların üretimi; GPU-saniye değerleri Kaggle profilleme koşusuna kadar `None`, `qwen3-embedding-8b` fiyatı `TODO(ölçülecek)` olarak bırakılmıştır.
- **Embedding fiyatı (`2026-12-23`):** EVREN `GET /v1/models` yanıtına göre `qwen3-embedding-8b` 1 milyon token'a `0,037 CR` (hafta içi 09:00–18:00 iki katı, çıktı ücretsiz). Altı deneme çağrısında tek soruluk her istek en az `0,0001 CR` yazıldı. `scripts/rq1_table.py` liste fiyatını embedding kullanan politikaların maliyetine ekler.
- **GPU-saniye (`2026-12-23`):** Büyük model Kaggle'a sığmadığı için iki görünüm kayıtlı yanıtlardan hesaplandı. İzole görünüm bir üst tahmin (yanıt süresi × sunucu imzasındaki GPU sayısı), amorti görünüm yalnızca %40 düşüş için gereken en düşük büyük/küçük oranı (`cost_views.csv`). [Rapor](../reports/olcumler/2026-12-23-1.6-gpu-gorunumu/README.md). Kaggle ölçümünün yerini tutup tutmayacağı [proje sahibinin kararı](../proje-sahibi/21-ertelenen-kararlar.md) (11).

## Durum
Kabul Edildi (`2026-12-06`)

## Tarih
2026-12-02

## Bağlantılar
- [docs/PLAN.md](../PLAN.md)
- [docs/metrics.md](../metrics.md)
- [docs/phases/faz-1.md](../phases/faz-1.md) (Görev 1.6)
